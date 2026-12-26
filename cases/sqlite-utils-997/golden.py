"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
from sqlite_utils import Database
from witness import report

rows = [["name", "twitter"], ["Cleo", "cleopaws"]]
as_lists, as_dicts = Database(memory=True), Database(memory=True)
as_lists["dogs"].insert_all(rows, hash_id="id")
as_dicts["dogs"].insert_all([dict(zip(rows[0], rows[1]))], hash_id="id")
expected, observed = list(as_dicts["dogs"].rows), list(as_lists["dogs"].rows)
report(bug_present=observed != expected, expected=expected, observed=observed)
