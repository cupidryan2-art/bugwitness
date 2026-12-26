"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
import tomlkit
from witness import report

doc = tomlkit.parse("[y.y.b]\nc = 1\n[y]\nd = 1\n[y.b]\ne = 2\n[y.y]\n")
doc["y"]["y"].pop("b")
try:
    doc["y"].update({"y": [{"z": 1}], "b": {"e": -0.5}})
    got = tomlkit.dumps(doc)
except IndexError as ex:
    got = ex
report(bug_present=isinstance(got, IndexError), expected="update succeeds", observed=got)
