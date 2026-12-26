"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
import networkx as nx
from witness import report

G = nx.DiGraph([(1, 0), (0, 2)])
real = [set(c) for c in nx.strongly_connected_components(G)]
got = [set(c) for c in nx.kosaraju_strongly_connected_components(G, source=0)]
report(bug_present=any(c not in real for c in got), expected=f"only sets from {real}", observed=got)
