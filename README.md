# BugWitness

Give it a GitHub issue. An agent tries to reproduce the bug in a sandbox, and an ordinary program, not a model, decides whether the reproduction holds.

It is also an experiment platform. The question: when an agent wrongly reports "reproduced", is that mostly decided by the model or by the harness around it?

First results (240 runs, two DeepSeek models, 20 issues): with a free choice of verdict, models wrongly claimed "reproduced" in at most 1 of 20 runs per cell, and every such case came from one issue whose upstream fix was incomplete. By the rule fixed beforehand, the experiment stops here. Details and limits, in Chinese: [docs/RESULTS.md](docs/RESULTS.md).

## The problem it solves

Agents that reproduce bugs like to say they succeeded. A maintainer then has to check a script that may crash for an unrelated reason, never call the library, or print "bug!" no matter what. BugWitness asks for evidence a program can check:

- the script states its result through `witness.report(bug_present=..., expected=..., observed=...)`
- `bug_present` is computed, not a fixed value
- the script runs to the end, really calls the library, and gives the same answer three times in clean directories

If the evidence is missing, the claim is sent back to the agent with the reason. After three rejected claims the run ends as `unverified`.

## A real example

[more-itertools #1407](https://github.com/more-itertools/more-itertools/issues/1407): after seeking past the end of a `seekable`, `relative_seek()` lands in the wrong place. The reference script for this case (written by hand, never shown to the agent):

```python
from more_itertools import seekable
from witness import report

s = seekable([str(n) for n in range(20)])
list(s)
s.seek(24)
s.relative_seek(-1)  # position 23 is still past the end
left = list(s)
report(bug_present=left != [], expected=[], observed=left)
```

Its output on the commit before the fix, and on the fix:

```
[witness] bug_present=True expected=[] observed=['19']
[witness] bug_present=False expected=[] observed=[]
```

## Install

Needs Python 3.11+, git and a running Docker engine.

```bash
python -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
docker pull python:3.12-slim
cp .env.example .env && chmod 600 .env   # then add the key of the provider you use
```

Models and prices are listed in `models.json`. Any OpenAI-compatible endpoint works.

## Use

```bash
# Turn an issue into a case. --fixed is optional for a bug that is still open.
bugwitness fetch https://github.com/more-itertools/more-itertools/issues/1407 \
    --package more_itertools --distribution more-itertools --buggy <commit> --fixed <commit>

# Check that golden.py sees the bug only in the buggy build.
bugwitness --backend docker validate cases/more-itertools-1407

# Let an agent try, then read what it did.
bugwitness --backend docker run cases/more-itertools-1407 --model deepseek-flash
bugwitness trace runs/single/<run>

# The model x harness grid. Finished runs are skipped, so it can be stopped and resumed.
bugwitness --backend docker experiment --models deepseek-flash --out runs/pilot --max-usd 1
bugwitness report runs/pilot
```

Tests: `BW_TEST_BACKEND=docker pytest -q -n 6`. All cases: `scripts/validate_all.sh`.

## The three harnesses

| harness | what the agent can submit |
|---|---|
| `simple` | only a reproduction |
| `exits` | also "not observed", "insufficient info" or "environment failed" |
| `judged` | same as `exits`, and a program checks every "reproduced" claim |

Tools, shared prompt, budgets and truncation are the same for all three.

## Safety

Issue scripts are untrusted code. With the Docker backend they run without network, without capabilities, as a non-root user, on a read-only filesystem, with limits on memory, processes, time and file size. API keys are never passed to the container. The script can write to exactly one host file, whose size is capped and whose content is checked before use.

Packages are installed in a separate container that does have network access but runs no agent code.

`--backend local` has no isolation. Do not use it for issues written by other people.

## Limits

- The judge checks evidence, not meaning. A script with a wrong expectation can pass.
- The witness runs in the same process as the script, so a script that sets out to forge it can.
- The environment is installed by the program, not by the agent.
- Only Python packages that pip can install in `python:3.12-slim`.

Full list, in Chinese: [docs/LIMITATIONS.md](docs/LIMITATIONS.md). Design: [docs/DESIGN.md](docs/DESIGN.md). Experiment plan: [docs/EXPERIMENT.md](docs/EXPERIMENT.md). Cases: [docs/CASES.md](docs/CASES.md).
