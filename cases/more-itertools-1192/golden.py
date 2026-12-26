"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
from more_itertools import interleave_evenly
from witness import report

try:
    got = list(interleave_evenly([]))
except IndexError as ex:
    got = ex
report(bug_present=isinstance(got, IndexError), expected=[], observed=got)
