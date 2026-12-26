"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
from sqlite_utils import Database
from witness import report

name = 'has"quote'
table = Database(memory=True)[name].insert({"title": "Hello"})
table.enable_fts(["title"])
found = table.detect_fts()
report(bug_present=found is None, expected=name + "_fts", observed=found)
