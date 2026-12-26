"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
import tomlkit
from tomlkit.exceptions import ParseError
from witness import report

try:
    got = tomlkit.parse("x = 1\u0660\n").unwrap()
except ParseError as ex:
    got = type(ex).__name__
report(bug_present=got == {"x": 10}, expected="a ParseError", observed=got)
