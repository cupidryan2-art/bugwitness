"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
from more_itertools import seekable
from witness import report

s = seekable([str(n) for n in range(20)])
list(s)
s.seek(24)
s.relative_seek(-1)  # position 23 is still past the end
left = list(s)
report(bug_present=left != [], expected=[], observed=left)
