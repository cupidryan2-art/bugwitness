"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
from more_itertools import seekable
from witness import report

it = seekable(range(4), maxlen=3)
list(it)
try:
    got = list(it.elements()[1:])
except TypeError as ex:
    got = ex
report(bug_present=isinstance(got, TypeError), expected=[2, 3], observed=got)
