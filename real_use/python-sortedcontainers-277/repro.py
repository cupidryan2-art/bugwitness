from sortedcontainers import SortedKeyList
from witness import report


class Tracked:
    comparisons = 0

    def __init__(self, label):
        self.label = label

    def __eq__(self, other):
        type(self).comparisons += 1
        return isinstance(other, Tracked) and self.label == other.label

    def __repr__(self):
        return f"Tracked({self.label})"


values = [Tracked(i) for i in range(100_000)]
skl = SortedKeyList(values, key=lambda value: 0)
target = values[-1]

Tracked.comparisons = 0
found = skl.index(target, 99_999, 100_000)
observed = Tracked.comparisons

# Only the element at index 99_999 is within [99_999, 100_000), so a
# bounds-respecting search needs just one equality check against target.
expected = 1
bug_present = found == 99_999 and observed > expected

report(bug_present=bug_present, expected=expected, observed=observed)
