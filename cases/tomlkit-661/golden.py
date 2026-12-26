"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
import tomlkit
from tomlkit.exceptions import ParseError
from witness import report

try:
    got = tomlkit.parse(" [a.b.c.d]\n[a.b.c]").unwrap()
except ParseError as ex:
    got = str(ex)
report(bug_present="has no attribute" in str(got), expected={"a": {"b": {"c": {"d": {}}}}}, observed=got)
