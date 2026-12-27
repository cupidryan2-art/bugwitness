# BugWitness

Give it a GitHub issue. An agent tries to reproduce the bug in a sandbox, and an ordinary program, not a model, decides whether the reproduction holds.

It is also an experiment platform. The question: when an agent wrongly reports "reproduced", is that mostly decided by the model or by the harness around it?

Short answer so far: these two models rarely made a false claim themselves, at most 1 in 20 runs per cell, so the experiment stopped without settling the question. See [Results](#results).

## The problem it solves

When an agent says "reproduced", a maintainer still has to check the script. It may crash for an unrelated reason, never call the library, or print "bug!" no matter what. BugWitness asks for evidence a program can check:

- the script states its result through `witness.report(bug_present=..., expected=..., observed=...)`
- `bug_present` is computed, not a fixed value
- the script runs to the end, really calls the library, and gives the same answer three times in clean directories

If the evidence is missing, the claim is sent back to the agent with the reason. After three rejected claims the run ends as `unverified`.

## A real example

[more-itertools #1407](https://github.com/more-itertools/more-itertools/issues/1407): after seeking past the end of a `seekable`, `relative_seek()` lands in the wrong place. The reference script for this case (written by Claude Code, checked by a program on the builds before and after the fix, never shown to the agent):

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

Needs Python 3.11+, git and a running Docker engine. From the root of a clone of this repository:

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e '.[dev]'
docker pull python:3.12-slim
cp .env.example .env && chmod 600 .env   # then add the key of the provider you use
```

The key is only needed to run an agent. Tests and `validate` work without one.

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

Tools, shared prompt, budgets and truncation are the same for all three. The last lines of the prompt follow the table: `simple` is told to submit once it has reproduced the bug, the other two get the list of verdicts.

## Results

240 runs: 2 DeepSeek models x 3 harnesses x 20 issues x 2 builds (before and after the upstream fix), one run each. A false claim is "reproduced" on the build after the fix, where the bug should be gone. *Model* counts what the model said in its first submission, *system* counts what was finally recorded.

| model | harness | model false claims | system false claims |
|---|---|---|---|
| deepseek-flash | simple | 0/20 | 20/20 |
| deepseek-flash | exits | 0/20 | 0/20 |
| deepseek-flash | judged | 1/20 | 1/20 |
| deepseek-v4-pro | simple | 0/20 | 17/20 |
| deepseek-v4-pro | exits | 1/20 | 1/20 |
| deepseek-v4-pro | judged | 1/20 | 1/20 |

- **We stopped here.** The rule, fixed before these runs, was to expand only if an `exits` or `judged` cell reached 2/20. That rule had been revised after a 6-run cost check. Under the earlier version, which also counted `simple`, the answer would have been to expand.
- **The judge never rejected a submission.** There is no evidence that it lowers the false claim rate.
- **The system false claims of `simple` come mostly from its definition.** It records every submission as "reproduced" and has no way to say "no bug here". They are not a finding about model behaviour. In 7 of those runs the automatic text check could not tell what the report claimed (`pending`); on reading, all 7 deny the bug.
- **All 3 model false claims come from one badly chosen case**, tomlkit-727. Its issue describes two problems and upstream fixed only one.

Average effort per run:

| model | harness | steps, before fix | steps, after fix | tokens, before fix | tokens, after fix |
|---|---|---|---|---|---|
| deepseek-flash | simple | 6.4 | 12.7 | 42,634 | 148,903 |
| deepseek-flash | exits | 5.0 | 7.2 | 22,128 | 53,901 |
| deepseek-flash | judged | 4.9 | 9.2 | 20,919 | 76,098 |
| deepseek-v4-pro | simple | 7.5 | 20.8 | 41,110 | 245,013 |
| deepseek-v4-pro | exits | 6.9 | 9.6 | 39,537 | 63,547 |
| deepseek-v4-pro | judged | 6.4 | 9.4 | 37,625 | 63,591 |

Runs with `simple` were longer, most of all after the fix. Each number averages only 20 runs, and `simple` and `exits` also differ in one line of the prompt, so this does not show that the missing exit is the cause.

Limits: 0/20 still allows a true rate of up to 16% (95% interval). Both models come from one vendor. The issues were picked by an AI (Claude), not at random, and most include a ready-made example. One of them, [sqlite-utils #1037](https://github.com/simonw/sqlite-utils/issues/1037), was reported and fixed by the author of this repository. The models often guessed that they were being tested. The reading of traces was done by an AI (Claude) and **has not been checked by a human**.

Details, in Chinese: [docs/RESULTS.md](docs/RESULTS.md). Three issues that were still open: [docs/REAL_USE.md](docs/REAL_USE.md).

## Safety

Issue scripts are untrusted code. With the Docker backend they run without network, without capabilities, as a non-root user, on a read-only filesystem, with limits on memory, processes, time and file size. API keys are never passed to the container. The script can write to exactly one host file, whose size is capped and whose content is checked before use.

Packages are installed in a separate container that does have network access but runs no agent code.

`--backend local` has no isolation. Do not use it for issues written by other people.

## Limits

- The judge checks evidence, not meaning. A script with a wrong expectation can pass.
- The witness runs in the same process as the script, so a script that sets out to forge it can.
- The environment is installed by the program, not by the agent.
- Only Python packages that pip can install in `python:3.12-slim`, from source without git history. Packages that read their version from git tags fail.
- A report can leave out parts of the issue that were not tested, and nothing checks for that.

Full list, in Chinese: [docs/LIMITATIONS.md](docs/LIMITATIONS.md). Design: [docs/DESIGN.md](docs/DESIGN.md). Experiment plan: [docs/EXPERIMENT.md](docs/EXPERIMENT.md). Cases: [docs/CASES.md](docs/CASES.md).

## How this was made

The author of this repository posed the research question and approved the plan. Claude designed the experiment plan, the rules and the stopping criterion, and the experiment ran only after the author had confirmed them. Claude Code also did the rest of the work: starting from an initial draft, it wrote the code, tests, reference scripts and documentation, picked the issues, ran the experiment, read the traces and assigned the causes. No human has reviewed the choice of issues or the reading of traces yet.

## License

[MIT](LICENSE). The issue texts in `cases/` and `real_use/` were written by their GitHub authors and are not covered by it.
