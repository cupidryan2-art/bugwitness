"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
from sqlite_utils import Database
from witness import report

db = Database(memory=True)
db.execute("PRAGMA foreign_keys = ON")
db.execute("CREATE TABLE authors (id INTEGER PRIMARY KEY, name TEXT)")
db.execute("CREATE TABLE books (id INTEGER PRIMARY KEY, author_id INTEGER "
           "REFERENCES AUTHORS(id) ON DELETE CASCADE)")
db["authors"].insert({"id": 1, "name": "Ada"})
db["books"].insert({"id": 1, "author_id": 1})

refused = False
try:
    with db.atomic():
        db["authors"].transform(rename={"name": "author_name"})
except Exception as ex:
    if type(ex).__name__ != "TransactionError":
        raise
    refused = True

rows = db["books"].count
report(bug_present=rows == 0 and not refused, expected="refused, 1 child row kept",
       observed=f"refused={refused}, {rows} child rows left")
