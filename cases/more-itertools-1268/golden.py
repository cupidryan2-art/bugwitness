"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
from more_itertools import seekable
from witness import report

s = seekable([10, 20, 30], maxlen=0)
s.peek()
left = list(s)
report(bug_present=left == [20, 30], expected=[10, 20, 30], observed=left)
