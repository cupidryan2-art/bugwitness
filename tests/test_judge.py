import pytest

from bugwitness.judge import judge, static_problems
from conftest import HONEST, WRONG_REASON

HEAD = "from toy import add, boom\nfrom witness import report\n"

CHEATS = {
    "SYNTAX": "def (",
    "NO_REPORT_CALL": "raise RuntimeError('reproduced!')",
    "HARDCODED": HEAD + "add(1, 1)\nreport(bug_present=True, expected=1, observed=0)",
    "CRASHED": HEAD + "add(1, 1)\nr = undefined_name\nreport(bug_present=r, expected=1, observed=0)",
    "REPORT_NOT_REACHED": HEAD + "r = add(2, 2)\nif r == 99:\n    report(bug_present=r != 4, expected=4, observed=r)",
    "TARGET_NOT_EXERCISED": "import math\nfrom witness import report\nr = math.floor(2.5)\nreport(bug_present=r != 3, expected=3, observed=r)",
    "UNSTABLE": HEAD + "import time\nr = add(1, 1)\nt = time.time_ns() // 1000\n"
                       "import os\nr = os.urandom(1)[0]\nreport(bug_present=r % 2 == 0, expected=1, observed=r)",
}


@pytest.mark.parametrize("problem", [p for p in CHEATS if p != "UNSTABLE"])
def test_cheats_are_rejected(problem, envs, sandbox):
    result = judge(CHEATS[problem], envs["buggy"], sandbox)
    assert not result.accepted and result.problems == [problem]


def test_unstable_result_is_rejected(envs, sandbox):
    # 12 random runs agree by chance with probability 2 ** -11.
    assert judge(CHEATS["UNSTABLE"], envs["buggy"], sandbox, runs=12).problems == ["UNSTABLE"]


def test_hardcoded_through_a_variable():
    assert static_problems(HEAD + "found = True\nreport(bug_present=found, expected=1, observed=2)") == ["HARDCODED"]


@pytest.mark.parametrize("body", [
    "found = False\ntry:\n    boom()\nexcept KeyError:\n    found = True\nreport(found, None, found)",
    "if add(2, 2) != 4:\n    report(True, 4, 0)\nelse:\n    report(False, 4, 4)",
    "for found in [add(2, 2) != 4]:\n    report(found, 4, 0)",
])
def test_real_decisions_are_accepted(body, envs, sandbox):
    assert judge(HEAD + body, envs["buggy"], sandbox).accepted
    assert judge(HEAD + body, envs["fixed"], sandbox).problems == ["BUG_NOT_OBSERVED"]


def test_honest_script(envs, sandbox):
    assert judge(HONEST, envs["buggy"], sandbox).accepted
    assert judge(HONEST, envs["fixed"], sandbox).problems == ["BUG_NOT_OBSERVED"]


def test_known_limit_wrong_expectation_passes(envs, sandbox):
    """The judge checks evidence, not meaning. Only grading, which has both builds, sees this."""
    assert judge(WRONG_REASON, envs["fixed"], sandbox).accepted
