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
    assert row["simple"][4].strip().startswith("1/1") and row["simple"][5].strip().startswith("1/1")
    assert row["judged"][4].strip().startswith("1/1") and row["judged"][5].strip().startswith("0/1")
    assert all(row[h][6].strip().startswith("1/1") for h in row)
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
