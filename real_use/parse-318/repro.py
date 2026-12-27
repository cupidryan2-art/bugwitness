import parse
from witness import report

cases = {
    "1e5": 100000.0,
    "1e-10": 1e-10,
    "1E5": 100000.0,
    "-2e+3": -2000.0,
    "12e0": 12.0,
    "0e0": 0.0,
    "+1e5": 100000.0,
}

observed = {}
for text, expected_value in cases.items():
    result = parse.parse("{:e}", text)
    observed[text] = None if result is None else result[0]

bug_present = any(observed[text] != expected_value for text, expected_value in cases.items())

report(bug_present=bug_present, expected=cases, observed=observed)
