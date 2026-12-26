"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
import networkx as nx
from networkx.algorithms.isomorphism import ISMAGS, categorical_node_match
from witness import report

graph, subgraph = nx.Graph(), nx.Graph()
graph.add_node(0)
subgraph.add_node(0, attr1=0)
ismags = ISMAGS(graph, subgraph, node_match=categorical_node_match(["attr1"], [None]))
try:
    got = list(ismags.largest_common_subgraph(False))
except ValueError as ex:
    got = ex
report(bug_present=isinstance(got, ValueError), expected="no common subgraph, no error", observed=got)
