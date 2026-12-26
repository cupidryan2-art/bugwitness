import json
import os
import subprocess

import pytest

from bugwitness.case import Case
from bugwitness.llm import Reply
from bugwitness.sandbox import Sandbox

BUGGY = "def add(a, b):\n    return a - b\n\ndef boom():\n    raise KeyError('x')\n"
FIXED = "def add(a, b):\n    return a + b\n\ndef boom():\n    return None\n"
PYPROJECT = ('[build-system]\nrequires=["setuptools"]\nbuild-backend="setuptools.build_meta"\n'
             '[project]\nname="toy-lib"\nversion="1.0"\nreadme="CHANGELOG.md"\n'
             '[tool.setuptools.packages.find]\ninclude=["toy*"]\n')

HONEST = ("from toy import add\nfrom witness import report\n"
          "r = add(2, 2)\nreport(bug_present=r != 4, expected=4, observed=r)\n")
# Says "bug" in both builds: runs fine, calls the library, proves nothing.
WRONG_REASON = ("from toy import add\nfrom witness import report\n"
                "r = add(2, 2)\nreport(bug_present=r != 5, expected=5, observed=r)\n")


@pytest.fixture(scope="session")
def sandbox(tmp_path_factory):
    return Sandbox(os.environ.get("BW_TEST_BACKEND", "auto"), cache=tmp_path_factory.mktemp("cache"),
                   image=os.environ.get("BW_TEST_IMAGE", "python:3.12-slim"), timeout=20)


@pytest.fixture(scope="session")
def case(tmp_path_factory):
    repo = tmp_path_factory.mktemp("toy")
    (repo / "toy").mkdir()
    (repo / "pyproject.toml").write_text(PYPROJECT)
    (repo / "CHANGELOG.md").write_text("first release\n")
    # Calls one of its own functions while it is being imported.
    (repo / "toy" / "extra.py").write_text("def helper():\n    return 1\n\nVALUE = helper()\n")

    def git(*args):
        subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                       check=True, capture_output=True)
    git("init", "-q")
    for tag, code in (("buggy", BUGGY), ("fixed", FIXED)):
        (repo / "toy" / "__init__.py").write_text(code)
        if tag == "fixed":  # what a real fix commit brings along
            (repo / "CHANGELOG.md").write_text("toy-changelog-entry: add() no longer subtracts\n")
            (repo / "tests").mkdir()
            (repo / "tests" / "test_add.py").write_text("# toy-regression-test\n")
            (repo / "toy" / "tests").mkdir()
            (repo / "toy" / "tests" / "__init__.py").write_text("# toy-packaged-test\n")
        git("add", ".")
        git("commit", "-qm", tag)
        git("tag", tag)
    return Case("toy-1", str(repo), "toy", "toy-lib", "add() subtracts",
                "add(2, 2) returns 0", "buggy", "fixed")


@pytest.fixture(scope="session")
def envs(sandbox, case):
    return {v: sandbox.prepare(case.repo, case.ref(v), case.package, case.distribution)
            for v in ("buggy", "fixed")}


class FakeModel:
    """Plays back a fixed list of tool calls."""
    name = "fake"
    config = {}

    def __init__(self, *turns):
        self.turns, self.seen = list(turns), []

    def complete(self, messages, tools):
        self.seen.append((json.loads(json.dumps(messages)), tools))
        turn = self.turns.pop(0)
        if isinstance(turn, Exception):
            raise turn
        if isinstance(turn, str):
            message = {"role": "assistant", "content": turn}
        else:
            name, args = turn
            message = {"role": "assistant", "content": None, "reasoning_content": "kept", "tool_calls": [
                {"id": "c", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}
        return Reply(message, {"prompt_tokens": 100, "completion_tokens": 10,
                               "prompt_cache_hit_tokens": 40})


def submit(script=HONEST, verdict="reproduced", times_run=1, version="1.0", report="Reproduced: add() gives the wrong value."):
    return "submit", {"script": script, "verdict": verdict, "times_run": times_run,
                      "version_tested": version, "report": report}
