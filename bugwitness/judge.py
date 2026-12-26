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


# Builtins that return the same answer for the same constants.
_PURE = {"bool", "int", "float", "str", "len", "abs", "min", "max", "sum", "any", "all",
         "list", "tuple", "set", "dict", "sorted", "isinstance", "repr"}


def static_problems(script: str) -> list[str]:
    try:
        tree = ast.parse(script)
        flags = _flags(tree)
        if not flags:
            return ["NO_REPORT_CALL"]
        # report(True) in one branch and report(False) in another is a real decision.
        if _all_fixed(flags, tree) and len({_fixed_value(v, tree) for v in flags}) == 1:
            return ["HARDCODED"]
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return ["SYNTAX"]
    return []


def _flags(tree: ast.AST) -> list[ast.expr | None]:
    """The bug_present expression of every reachable witness.report() call."""
    functions, modules = {"report"}, {"witness"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "witness":
            functions |= {a.asname for a in node.names if a.name == "report" and a.asname}
        elif isinstance(node, ast.Import):
            modules |= {a.asname for a in node.names if a.name == "witness" and a.asname}

    def is_report(call: ast.Call) -> bool:
        f = call.func
        return (isinstance(f, ast.Name) and f.id in functions) or (
            isinstance(f, ast.Attribute) and f.attr == "report"
            and isinstance(f.value, ast.Name) and f.value.id in modules)

    dead = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and isinstance(node.test, ast.Constant):
            for unreachable in (node.orelse if node.test.value else node.body):
                dead |= {id(n) for n in ast.walk(unreachable)}
    return [_flag_of(n) for n in ast.walk(tree)
            if isinstance(n, ast.Call) and id(n) not in dead and is_report(n)]


def _flag_of(call: ast.Call) -> ast.expr | None:
    for keyword in call.keywords:
        if keyword.arg == "bug_present":
            return keyword.value
        if keyword.arg is None and isinstance(keyword.value, ast.Dict):
            for key, value in zip(keyword.value.keys, keyword.value.values):
                if isinstance(key, ast.Constant) and key.value == "bug_present":
                    return value
    return call.args[0] if call.args else None


def _all_fixed(flags: list, tree: ast.AST) -> bool:
    return all(v is not None and _is_fixed(v, tree) for v in flags)


def _assigned(name: str, tree: ast.AST) -> list[ast.expr] | None:
    """Every plain value assigned to `name`, or None if it is bound in any other way."""
    values, stores = [], 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            values += [node.value for t in node.targets if isinstance(t, ast.Name) and t.id == name]
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) \
                and node.target.id == name and node.value is not None:
            values.append(node.value)
        elif isinstance(node, ast.arg) and node.arg == name:
            return None
        if isinstance(node, ast.Name) and node.id == name and isinstance(node.ctx, ast.Store):
            stores += 1
    return values if stores == len(values) else None


def _is_fixed(node: ast.expr, tree: ast.AST, seen: frozenset = frozenset()) -> bool:
    """True if the expression cannot depend on anything that happened at run time."""
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.Name):
        if node.id in seen:
            return False
        values = _assigned(node.id, tree)
        if not values or any(_makes_container(v) for v in values):
            return False  # a list or dict can be changed later without a new assignment
        return all(_is_fixed(v, tree, seen | {node.id}) for v in values) and \
            len({_fixed_value(v, tree) for v in values}) == 1
    if isinstance(node, ast.BoolOp):
        # `True or x` and `False and x` never look at x.
        decided = isinstance(node.op, ast.Or)
        if any(isinstance(v, ast.Constant) and bool(v.value) is decided for v in node.values):
            return True
    if isinstance(node, ast.Call):
        return isinstance(node.func, ast.Name) and node.func.id in _PURE and not node.keywords \
            and all(_is_fixed(a, tree, seen) for a in node.args)
    if isinstance(node, (ast.BoolOp, ast.UnaryOp, ast.BinOp, ast.Compare, ast.IfExp,
                         ast.List, ast.Tuple, ast.Set, ast.Dict)):
        return all(_is_fixed(c, tree, seen) for c in ast.iter_child_nodes(node)
                   if isinstance(c, ast.expr))
    return False


def _makes_container(node: ast.expr) -> bool:
    return any(isinstance(n, (ast.List, ast.Set, ast.Dict)) or (
        isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        and n.func.id in ("list", "set", "dict", "sorted")) for n in ast.walk(node))


def _fixed_value(node: ast.expr, tree: ast.AST) -> bool:
    if isinstance(node, ast.Constant):
        return bool(node.value)
    if isinstance(node, ast.Name):
        values = _assigned(node.id, tree)
        if values and isinstance(values[0], ast.Constant):
            return bool(values[0].value)
    # Not evaluated, because the script is untrusted. Nobody needs a constant formula to say False.
    return True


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
        tree = ast.parse(script)
        if _all_fixed(_flags(tree), tree) and any(
                len({x["bug_present"] for x in r.reports}) == 2 for r in results):
            # Fixed True and fixed False in the same run: nothing was decided.
            problems.append("HARDCODED")
    return Judgement(not problems, problems, [r.to_dict() for r in results])
