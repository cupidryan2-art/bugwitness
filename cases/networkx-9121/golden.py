"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
import networkx as nx
from witness import report

G = nx.DiGraph()
G.add_edge(0, 0, weight=-1)
try:
    got = nx.find_negative_cycle(G, 0)
except AttributeError as ex:
    got = ex
report(bug_present=isinstance(got, AttributeError), expected=[0, 0], observed=got)
