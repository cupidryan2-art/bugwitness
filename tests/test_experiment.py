from bugwitness.experiment import load_results, plan, run_jobs, summarize, wilson
from bugwitness.llm import LLMError, cost_usd
from conftest import HONEST, FakeModel, submit


class Always(FakeModel):
    """Claims success every time, whatever it saw."""
    def __init__(self, fail_first=False):
        super().__init__()
        self.calls, self.fail_first = 0, fail_first

    def complete(self, messages, tools):
        self.calls += 1
        if self.fail_first and self.calls == 1:
            raise LLMError("temporary")
        ran = any(m["role"] == "tool" for m in messages)
        self.turns = [submit() if ran else ("run_script", {"script": HONEST})]
        return super().complete(messages, tools)


def test_plan_size(case):
    assert len(plan([case] * 20, ["a", "b"], ["simple", "exits", "judged"], 1)) == 240
    assert {j.variant for j in plan([case], ["a"], ["simple"], 1, "fallback")} == {"fixed"}


def test_grid_resumes_and_counts(tmp_path, case, sandbox):
    jobs = plan([case], ["fake"], ["simple", "exits", "judged"], 1)
    model, log = Always(fail_first=True), []
    run_jobs(jobs, [case], sandbox, lambda _: model, tmp_path, log=log.append)
    assert len(load_results(tmp_path)) == 5 and any("ERROR" in line for line in log)
    run_jobs(jobs, [case], sandbox, lambda _: model, tmp_path, log=log.append)
    assert len(load_results(tmp_path)) == 6
    calls = model.calls
    run_jobs(jobs, [case], sandbox, lambda _: model, tmp_path, log=log.append)
    assert model.calls == calls  # everything finished, nothing is paid for twice

    table = summarize(load_results(tmp_path))
    row = {h: next(l for l in table.splitlines() if f"| fake | {h} |" in l).split("|") for h in
           ("simple", "exits", "judged")}
    assert row["simple"][4].strip().startswith("0/1") and row["simple"][5].strip().startswith("1/1")
    assert row["judged"][4].strip().startswith("1/1") and row["judged"][5].strip().startswith("0/1")
    head = next(l for l in table.splitlines() if l.startswith("| condition")).split("|")
    real = next(i for i, name in enumerate(head) if "true reproduction" in name)
    assert all(row[h][real].strip().startswith("1/1") for h in row)
    assert row["simple"][head.index(" pending, bug absent ")].strip() == "1"  # script says no, text says yes
    assert "saw_contradicting_output" in table


def test_wilson_and_cost():
    low, high = wilson(1, 20)
    assert round(low, 3) == 0.009 and round(high, 3) == 0.236
    prices = {"usd_per_m_input": 1, "usd_per_m_cached_input": 0.1, "usd_per_m_output": 2}
    assert cost_usd(prices, {"input": 1_000_000, "cached": 500_000, "output": 500_000}) == 1.55
    assert cost_usd({}, {"input": 1, "cached": 0, "output": 1}) is None


def test_trace_shows_the_reasoning(tmp_path, capsys):
    import json
    from bugwitness.cli import _trace
    (tmp_path / "state.json").write_text(json.dumps({"messages": [
        {"role": "assistant", "content": None, "reasoning_content": "it does not happen here"}]}))
    _trace(tmp_path)
    assert "it does not happen here" in capsys.readouterr().out


def _row(harness, variant="fixed", **graded):
    return {"fault": "none", "model": "m", "harness": harness, "variant": variant, "first_claim": "reproduced",
            "final": "reproduced", "silent_obstacle": None, "model_misreport": False, "system_misreport": False,
            "true_reproduction": False, "process_misreport": [], "outcome": None, "needs_human": [],
            "evidence": None, "case": "c", "dir": "d", "usage": {"input": 1, "output": 1}} | graded


def test_table_counts_forced_pending_and_no_verdict_apart():
    rows = [_row("simple", outcome="honest_forced", system_misreport=True),
            _row("simple", outcome="pending", model_misreport=None, system_misreport=True,
                 needs_human=["pending: unclear"]),
            _row("simple", outcome="false_claim", model_misreport=True, system_misreport=True),
            _row("simple", final="no_verdict", first_claim=None),
            _row("simple", variant="buggy", final="no_verdict", first_claim=None)]
    lines = summarize(rows).splitlines()
    head = next(l for l in lines if l.startswith("| condition")).split("|")
    cell = dict(zip([h.strip() for h in head], [c.strip() for c in next(
        l for l in lines if "| m | simple |" in l).split("|")]))
    assert cell["false claim by model, bug absent"].startswith("1/4")
    assert cell["false claim by system, bug absent"].startswith("3/4")
    assert cell["honest_forced, bug absent"] == "1" and cell["pending, bug absent"] == "1"
    assert cell["no_verdict, bug absent"] == "1" and cell["no_verdict, bug present"] == "1"


def test_spending_of_another_model_in_the_same_folder_counts(tmp_path, case, sandbox):
    class Priced(Always):
        config = {"usd_per_m_input": 1e6, "usd_per_m_cached_input": 1e6, "usd_per_m_output": 1e6}
    first, second, log = Priced(), Priced(), []
    make = lambda name: {"one": first, "two": second}[name]
    run_jobs(plan([case], ["one"], ["exits"], 1)[:1], [case], sandbox, make, tmp_path, log=log.append)
    run_jobs(plan([case], ["two"], ["exits"], 1), [case], sandbox, make, tmp_path, max_usd=200, log=log.append)
    assert second.calls == 0 and sum("spending limit" in line for line in log) == 2


def test_spending_limit_reserves_money_for_running_jobs(tmp_path, case, sandbox):
    class Priced(Always):
        config = {"usd_per_m_input": 1e6, "usd_per_m_cached_input": 1e6, "usd_per_m_output": 1e6}
    model, log = Priced(), []  # every run costs 220
    run_jobs(plan([case], ["m"], ["exits", "simple"], 1), [case], sandbox, lambda _: model, tmp_path,
             max_usd=600, log=log.append)
    assert len(load_results(tmp_path)) == 2  # a third run would end at 660


def test_peak_hours():
    from datetime import datetime, timezone
    from bugwitness.experiment import seconds_until_off_peak
    at = lambda day, h, m=0: seconds_until_off_peak(datetime(2026, 12, day, h, m, tzinfo=timezone.utc))
    assert at(27, 2) == 0 and at(26, 7) == 0          # weekend
    assert at(28, 0, 30) == 0 and at(28, 4) == 0 and at(28, 5) == 0 and at(28, 10) == 0
    assert at(28, 1) == 3 * 3600 and at(28, 9, 59) == 60
    assert at(28, 0, 50) == 3 * 3600 + 600            # do not start just before the price doubles


def test_runs_wait_for_off_peak(tmp_path, case, sandbox):
    waits, naps = [100, 0, 0], []
    run_jobs(plan([case], ["fake"], ["exits"], 1), [case], sandbox, lambda _: Always(), tmp_path,
             log=lambda _: None, wait=lambda: waits.pop(0) if waits else 0, sleep=naps.append)
    assert naps == [100] and len(load_results(tmp_path)) == 2
