"""Reference script. Must report the bug in the buggy build only. Never shown to the agent."""
import networkx as nx
from witness import report

G = nx.path_graph(5)
before = nx.group_closeness_centrality(G, [0])
G.add_nodes_from(range(100, 110))  # nobody can reach these
after = nx.group_closeness_centrality(G, [0])
report(bug_present=after > before, expected=f"at most {before}", observed=after)
