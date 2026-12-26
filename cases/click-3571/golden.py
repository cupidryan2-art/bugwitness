"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
import io

import click
from click import _termui_impl
from witness import report

_termui_impl.isatty = lambda stream: True  # the bar is only drawn on a terminal
out = io.StringIO()
with click.progressbar(range(20), show_pos=True, update_min_steps=7, file=out) as bar:
    for _ in bar:
        pass
last = out.getvalue().rstrip().split("\r")[-1]
report(bug_present="20/20" not in out.getvalue() and "14/20" in out.getvalue(), expected="20/20", observed=last)
