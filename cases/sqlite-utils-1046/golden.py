"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
from sqlite_utils import Database
from witness import report


def count(wrap):
    db = Database(memory=True)
    db["authors"].insert({"id": 1}, pk="id")
    db["books"].insert({"title": "Valid", "author_id": 1})
    db.add_foreign_keys(wrap([("books", "author_id", "authors", "id")]))
    return len(db["books"].foreign_keys)


as_list, as_iterator = count(list), count(iter)
report(bug_present=as_list == 1 and as_iterator == 0, expected=as_list, observed=as_iterator)
