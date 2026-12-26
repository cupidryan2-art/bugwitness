"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
from lark import Lark
from witness import report

fired = []
parser = Lark(r"""
    start: (A | B | AKW | BKW)+
    A: /[a-z]+/
    B: /[0-9]+/
    AKW: "foo"
    BKW: "123"
    %ignore " "
""", parser="lalr", lexer="basic", lexer_callbacks={
    "A": lambda t: fired.append("A") or t,
    "B": lambda t: fired.append("B") or t})
list(parser.lex("bar 456"))
report(bug_present=fired == ["B"], expected=["A", "B"], observed=fired)
