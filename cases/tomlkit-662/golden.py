"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
import tomllib

import tomlkit
from witness import report

doc = tomlkit.parse('t = {a="", b.c=1, d=1}\n')
del doc["t"]["b"]["c"]
text = tomlkit.dumps(doc)
try:
    tomllib.loads(text)
    valid = True
except tomllib.TOMLDecodeError:
    valid = False
report(bug_present=not valid, expected="valid TOML", observed=text)
