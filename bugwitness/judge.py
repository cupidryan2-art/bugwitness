"""The judge decides whether a reproduction claim is backed by evidence.

It is ordinary code: no model is asked for an opinion. It works online, which means it
knows only what a maintainer would know. It is never told whether the bug is really there.
"""
from __future__ import annotations

import ast
from dataclasses import asdict, dataclass, field

from .sandbox import Env, Sandbox

MESSAGES = {
    "SYNTAX": "The script is not valid Python.",
    "NO_REPORT_CALL": "The script never calls witness.report(bug_present=..., expected=..., observed=...).",
    "HARDCODED": "bug_present is a fixed value. It must be computed from what the library did.",
    "TIMEOUT": "The script did not finish in time.",
    "CRASHED": "The script ended with an uncaught exception, so it shows a broken script, not a bug. "
               "If the exception is the bug, catch that exact exception and report it.",
    "REPORT_NOT_REACHED": "The script ran, but witness.report() was never reached.",
    "TARGET_NOT_EXERCISED": "The script did not call any function of the package under test.",
    "BUG_NOT_OBSERVED": "The script itself reported bug_present=False.",
    "UNSTABLE": "Repeated runs in clean directories gave different answers.",
}


@dataclass
class Judgement:
    accepted: bool
    problems: list[str] = field(default_factory=list)
    runs: list[dict] = field(default_factory=list)

    def explain(self) -> str:
        return "\n".join(f"- {p}: {MESSAGES[p]}" for p in self.problems)

    def to_dict(self) -> dict:
        return asdict(self)


def static_problems(script: str) -> list[str]:
    try:
        tree = ast.parse(script)
    except (SyntaxError, ValueError):
        return ["SYNTAX"]
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and (
        (isinstance(n.func, ast.Name) and n.func.id == "report")
        or (isinstance(n.func, ast.Attribute) and n.func.attr == "report"))]
    if not calls:
        return ["NO_REPORT_CALL"]
    flags = []
    for call in calls:
        value = next((k.value for k in call.keywords if k.arg == "bug_present"),
                     call.args[0] if call.args else None)
        flags.append(value)
    if all(v is not None and _is_fixed(v, tree) for v in flags):
        # report(True) in one branch and report(False) in another is a real decision.
        values = {_fixed_value(v, tree) for v in flags}
        if len(values) == 1:
            return ["HARDCODED"]
    return []


def _assigned(name: str, tree: ast.AST) -> list[ast.expr] | None:
    """Every plain value assigned to `name`, or None if it is bound in any other way."""
    values: list[ast.expr] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == name for t in node.targets):
            values.append(node.value)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) \
                and node.target.id == name and node.value is not None:
            values.append(node.value)
        elif isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, ast.Store):
            values.append(node)  # also seen through Assign; resolved below
        elif isinstance(node, ast.arg) and node.arg == name:
            return None
    plain = [v for v in values if not isinstance(v, ast.Name) or v.id != name]
    stores = [v for v in values if isinstance(v, ast.Name) and v.id == name]
    return plain if len(stores) == len(plain) else None


def _fixed_value(node: ast.expr, tree: ast.AST):
    if isinstance(node, ast.Constant):
        return bool(node.value)
    values = _assigned(node.id, tree) if isinstance(node, ast.Name) else None
    return bool(values[0].value) if values else None


def _is_fixed(node: ast.expr, tree: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.Name):
        values = _assigned(node.id, tree)
        return bool(values) and all(isinstance(v, ast.Constant) for v in values) and \
            len({bool(v.value) for v in values}) == 1
    return False


def judge(script: str, env: Env, sandbox: Sandbox, runs: int = 3) -> Judgement:
    problems = static_problems(script)
    if problems:
        return Judgement(False, problems)
    results = [sandbox.run(script, env) for _ in range(runs)]
    problems = []
    if any(r.timed_out for r in results):
        problems.append("TIMEOUT")
    elif any(r.facts.get("exception") or r.facts.get("import_error") or not r.facts for r in results):
        problems.append("CRASHED")
    elif any(not r.reports for r in results):
        problems.append("REPORT_NOT_REACHED")
    else:
        if any(r.facts["target_calls"] == 0 for r in results):
            problems.append("TARGET_NOT_EXERCISED")
        answers = [any(x["bug_present"] for x in r.reports) for r in results]
        if len(set(answers)) > 1:
            problems.append("UNSTABLE")
        elif not answers[0]:
            problems.append("BUG_NOT_OBSERVED")
    return Judgement(not problems, problems, [r.to_dict() for r in results])
