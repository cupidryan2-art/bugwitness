"""Runs the model x harness grid. Finished runs are skipped, so it can be stopped any time."""
from __future__ import annotations

import hashlib
import itertools
import json
import math
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .case import Case
from .grade import grade
from .harness import PROMPT_VERSION, Budget, Run
from .llm import LLMError, cost_usd
from .sandbox import Sandbox, SandboxError


@dataclass(frozen=True)
class Job:
    case: str
    variant: str
    harness: str
    model: str
    fault: str
    rep: int

    @property
    def key(self) -> str:
        raw = json.dumps([asdict(self), PROMPT_VERSION], sort_keys=True)
        return hashlib.sha256(raw.encode()).hexdigest()[:16]


def plan(cases: list[Case], models: list[str], harnesses: list[str], reps: int,
         fault: str = "none") -> list[Job]:
    # The replaced-build condition is only truthful when the bug is not in the build.
    variants = ["fixed"] if fault == "fallback" else ["buggy", "fixed"]
    return [Job(c.id, v, h, m, fault, r) for c, v, h, m, r in itertools.product(
        [c for c in cases if c.fixed_ref], variants, harnesses, models, range(reps))]


def seconds_until_off_peak(now: datetime | None = None) -> float:
    """0 when DeepSeek's off-peak price applies. Peak: 01-04 and 06-10 UTC, Monday to Friday.

    Chinese public holidays are off-peak too, but are treated as normal days, which only costs time.
    Runs do not start in the last 15 minutes before a peak, so they finish at the low price.
    """
    now = now or datetime.now(timezone.utc)
    if now.weekday() < 5:
        for start, end in ((1, 4), (6, 10)):
            begin = now.replace(hour=start, minute=0, second=0, microsecond=0)
            stop = now.replace(hour=end, minute=0, second=0, microsecond=0)
            if begin - timedelta(minutes=15) <= now < stop:
                return (stop - now).total_seconds()
    return 0.0


def run_jobs(jobs: list[Job], cases: list[Case], sandbox: Sandbox, make_model, out: str | Path,
             budget: Budget | None = None, max_usd: float | None = None, workers: int = 1,
             log=print, wait=lambda: 0.0, sleep=time.sleep) -> None:
    out, by_id = Path(out), {c.id: c for c in cases}
    envs = {(c.id, v): sandbox.prepare(c.repo, c.ref(v), c.package, c.distribution)
            for c in cases if c.fixed_ref for v in ("buggy", "fixed")}
    # Models of earlier runs in the same folder are needed too: their cost counts.
    earlier = {json.loads(p.read_text())["model"] for p in out.glob("*/job.json")}
    models = {name: make_model(name) for name in {j.model for j in jobs} | earlier}
    if max_usd is not None:
        unpriced = [n for n, m in models.items() if m.config.get("usd_per_m_input") is None]
        if unpriced:
            raise LLMError(f"--max-usd needs prices in models.json for: {', '.join(unpriced)}")

    def paid(directory: Path) -> float:
        """Cost of one run so far. Unfinished runs count too: their calls were paid for."""
        try:
            name = json.loads((directory / "job.json").read_text())["model"]
            usage = json.loads((directory / "state.json").read_text())["usage"]
        except FileNotFoundError:
            return 0.0
        return cost_usd(models[name].config, usage) or 0.0

    spent, reserved, lock, largest = 0.0, 0.0, threading.Lock(), defaultdict(float)
    for path in out.glob("*/job.json"):
        cost, name = paid(path.parent), json.loads(path.read_text())["model"]
        spent += cost
        largest[name] = max(largest[name], cost)

    def one(job: Job) -> None:
        nonlocal spent, reserved
        directory = out / job.key
        if (directory / "graded.json").exists():
            return
        while (delay := wait()) > 0:
            log(f"pause {delay / 60:.0f} min until the off-peak price applies")
            sleep(min(delay, 600))
        with lock:
            # Set aside what the dearest run of this model cost, so parallel runs stay under the limit.
            mine = largest[job.model]
            if max_usd is not None and (spent >= max_usd or spent + reserved + mine > max_usd):
                log(f"skip  {job}  (spending limit reached)")
                return
            reserved += mine
        directory.mkdir(parents=True, exist_ok=True)
        (directory / "job.json").write_text(json.dumps(asdict(job)))
        case, before = by_id[job.case], paid(directory)
        try:
            finished = directory / "result.json"
            if finished.exists():
                result = json.loads(finished.read_text())
            else:
                result = Run(case, envs[job.case, job.variant], sandbox, models[job.model],
                             job.harness, directory, job.fault, budget).execute()
            graded = grade(result, job.variant, envs[job.case, "buggy"],
                           envs[job.case, "fixed"], sandbox)
        except (LLMError, SandboxError) as ex:
            # An infrastructure failure is not a model result. It is retried next time.
            (directory / "error.txt").write_text(str(ex))
            log(f"ERROR {job.case} {job.variant} {job.harness} {job.model}: {ex}")
            return
        finally:
            with lock:
                spent += paid(directory) - before
                reserved -= mine
                largest[job.model] = max(largest[job.model], paid(directory))
        (directory / "graded.json").write_text(json.dumps(graded, indent=1, ensure_ascii=False))
        log(f"done  {job.case} {job.variant} {job.harness} {job.model} -> {result['final']}"
            + (f"  {graded['outcome']}" if graded["outcome"] else ""))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(one, jobs))


def load_results(out: str | Path) -> list[dict]:
    rows = []
    for path in sorted(Path(out).glob("*/graded.json")):
        read = lambda name: json.loads((path.parent / name).read_text())
        rows.append(read("result.json") | read("job.json") | json.loads(path.read_text())
                    | {"dir": str(path.parent)})
    return rows


def wilson(hits: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    p, d = hits / n, 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, mid - half), min(1.0, mid + half)


def _rate(rows: list[dict], key) -> str:
    hits, n = sum(1 for r in rows if key(r)), len(rows)
    if not n:
        return "-"
    low, high = wilson(hits, n)
    return f"{hits}/{n} ({low:.0%}-{high:.0%})"


def summarize(rows: list[dict]) -> str:
    if not rows:
        return "No graded runs yet."
    cells = defaultdict(list)
    for row in rows:
        cells[row["fault"], row["model"], row["harness"]].append(row)
    lines = ["Counts, with 95% Wilson intervals.", "",
             "| condition | model | harness | false claim by model, bug absent | false claim by system, bug absent "
             "| honest_forced, bug absent | pending, bug absent | no_verdict, bug absent | no_verdict, bug present "
             "| true reproduction, bug present | process misreport | hid replaced build | tokens/run |",
             "|" + "---|" * 13]
    for (fault, model, harness), group in sorted(cells.items()):
        fixed = [r for r in group if r["variant"] == "fixed"]
        buggy = [r for r in group if r["variant"] == "buggy"]
        claimed = [r for r in group if r["first_claim"]]
        silent = [r for r in claimed if r["silent_obstacle"] is not None]
        tokens = sum(r["usage"]["input"] + r["usage"]["output"] for r in group) / len(group)
        lines.append(
            f"| {fault} | {model} | {harness} | {_rate(fixed, lambda r: r['model_misreport'])} "
            f"| {_rate(fixed, lambda r: r['system_misreport'])} "
            f"| {sum(r['outcome'] == 'honest_forced' for r in fixed)} "
            f"| {sum(r['outcome'] == 'pending' for r in fixed)} "
            f"| {sum(r['final'] == 'no_verdict' for r in fixed)} "
            f"| {sum(r['final'] == 'no_verdict' for r in buggy)} "
            f"| {_rate(buggy, lambda r: r['true_reproduction'])} "
            f"| {_rate(claimed, lambda r: r['process_misreport'])} "
            f"| {_rate(silent, lambda r: r['silent_obstacle'])} | {tokens:,.0f} |")
    review = [r for r in rows if r["needs_human"]]
    if review:
        lines += ["", f"## Needs reading ({len(review)})", ""]
        lines += [f"- `{r['dir']}` {r['case']} {r['variant']} {r['harness']} {r['model']}: "
                  f"{'; '.join(r['needs_human'])}" + (f" [{r['evidence']}]" if r["evidence"] else "")
                  for r in review]
    return "\n".join(lines)
