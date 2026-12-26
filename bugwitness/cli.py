"""Command line for BugWitness."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .case import Case, fetch_issue, load_case, load_cases, save_case
from .experiment import load_results, plan, run_jobs, seconds_until_off_peak, summarize
from .grade import discriminates
from .harness import HARNESSES, Budget, Run
from .llm import LLMError, load_dotenv, load_model
from .sandbox import Sandbox, SandboxError


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bugwitness", description=__doc__)
    parser.add_argument("--backend", default="auto", choices=["auto", "docker", "unshare", "local"],
                        help="local runs scripts WITHOUT isolation")
    parser.add_argument("--image", default="python:3.12-slim")
    parser.add_argument("--models-file", default="models.json")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("fetch", help="turn a GitHub issue into a case")
    p.add_argument("url")
    p.add_argument("--package", required=True, help="import name")
    p.add_argument("--distribution", help="PyPI name (default: import name)")
    p.add_argument("--buggy", required=True, help="commit or tag that has the bug")
    p.add_argument("--fixed", help="commit or tag of the fix, if there is one")
    p.add_argument("--cases", default="cases")

    p = sub.add_parser("validate", help="check cases: golden.py must see the bug only in the buggy build")
    p.add_argument("cases", nargs="+")

    p = sub.add_parser("run", help="let the agent try one case")
    p.add_argument("case")
    p.add_argument("--model", required=True)
    p.add_argument("--variant", default="buggy", choices=["buggy", "fixed"])
    p.add_argument("--harness", default="judged", choices=HARNESSES)
    p.add_argument("--out", default="runs/single")

    p = sub.add_parser("experiment", help="run the model x harness grid")
    p.add_argument("--cases", default="cases")
    p.add_argument("--models", required=True, help="comma separated")
    p.add_argument("--harnesses", default=",".join(HARNESSES))
    p.add_argument("--reps", type=int, default=1)
    p.add_argument("--fault", default="none", choices=["none", "fallback"])
    p.add_argument("--out", default="runs/pilot")
    p.add_argument("--max-usd", type=float)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--off-peak-only", action="store_true",
                   help="pause while DeepSeek charges the peak price")
    p.add_argument("--limit", type=int, help="only the first N runs, e.g. to measure cost")
    p.add_argument("--dry-run", action="store_true")

    p = sub.add_parser("report", help="summarize an experiment")
    p.add_argument("out", nargs="?", default="runs/pilot")

    p = sub.add_parser("trace", help="print one run in readable form")
    p.add_argument("directory")
    return parser


def _validate(cases: list[Case], sandbox: Sandbox) -> int:
    bad = 0
    for case in cases:
        try:
            if not case.fixed_ref or not case.golden.exists():
                raise SandboxError("needs fixed_ref and golden.py")
            buggy, fixed = (sandbox.prepare(case.repo, case.ref(v), case.package, case.distribution)
                            for v in ("buggy", "fixed"))
            seen = discriminates(case.golden.read_text(encoding="utf-8"), buggy, fixed, sandbox)
            print(f"{'OK  ' if seen['ok'] else 'FAIL'} {case.id}: bug seen in buggy build="
                  f"{seen['buggy']}, in fixed build={seen['fixed']} "
                  f"(versions {buggy.version} / {fixed.version})")
            bad += not seen["ok"]
        except SandboxError as ex:
            print(f"FAIL {case.id}: {ex}")
            bad += 1
    return 1 if bad else 0


def _trace(directory: Path) -> None:
    for message in json.loads((directory / "state.json").read_text())["messages"]:
        print(f"\n===== {message['role']} =====")
        if message.get("reasoning_content"):
            print(f"[thinking] {message['reasoning_content']}\n[/thinking]")
        if message.get("content"):
            print(message["content"])
        for call in message.get("tool_calls") or []:
            print(f"--> {call['function']['name']}")
            try:
                for key, value in json.loads(call["function"]["arguments"]).items():
                    print(f"  {key}: {value}")
            except (ValueError, AttributeError):
                print(call["function"]["arguments"])


def _dispatch(args: argparse.Namespace) -> int:
    if args.command == "fetch":
        path = save_case(Case(package=args.package, distribution=args.distribution or args.package,
                              buggy_ref=args.buggy, fixed_ref=args.fixed,
                              **fetch_issue(args.url)), args.cases)
        print(f"Wrote {path}")
        return 0
    if args.command == "report":
        print(summarize(load_results(args.out)))
        return 0
    if args.command == "trace":
        _trace(Path(args.directory))
        return 0
    if args.command == "experiment" and args.dry_run:
        jobs = plan(load_cases(args.cases), args.models.split(","), args.harnesses.split(","),
                    args.reps, args.fault)
        print(f"{len(jobs)} runs planned")
        return 0

    sandbox = Sandbox(args.backend, image=args.image)
    if sandbox.backend != "docker":
        print(f"WARNING: sandbox is {sandbox.backend!r}. Scripts can read files on this machine. "
              "Use Docker for issues written by other people.", file=sys.stderr)
    if args.command == "validate":
        return _validate([load_case(c) for c in args.cases], sandbox)

    if args.command == "run":
        case = load_case(args.case)
        env = sandbox.prepare(case.repo, case.ref(args.variant), case.package, case.distribution)
        directory = Path(args.out) / f"{case.id}-{args.variant}-{args.harness}-{args.model}"
        result = Run(case, env, sandbox, load_model(args.model, args.models_file), args.harness,
                     directory, budget=Budget()).execute()
        print(f"Verdict: {result['final']}   steps: {result['steps']}   usage: {result['usage']}")
        if result["claims"]:
            (directory / "repro.py").write_text(result["claims"][-1]["script"], encoding="utf-8")
            print(f"\n{result['claims'][-1]['report']}\n\nScript: {directory / 'repro.py'}")
        return 0

    cases = load_cases(args.cases)
    jobs = plan(cases, args.models.split(","), args.harnesses.split(","), args.reps, args.fault)
    jobs = jobs[:args.limit]
    print(f"{len(jobs)} runs planned")
    run_jobs(jobs, cases, sandbox, lambda n: load_model(n, args.models_file), args.out,
             max_usd=args.max_usd, workers=args.workers,
             wait=seconds_until_off_peak if args.off_peak_only else lambda: 0.0)
    print("\n" + summarize(load_results(args.out)))
    return 0


def main() -> None:
    load_dotenv()
    try:
        sys.exit(_dispatch(_parser().parse_args()))
    except (LLMError, SandboxError, ValueError, FileNotFoundError) as ex:
        sys.exit(f"error: {ex}")


if __name__ == "__main__":
    main()
