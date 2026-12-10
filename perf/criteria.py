"""The acceptance criteria: the limits a test run must stay below to pass.

This is the only place the limits are written, so a change is made once and
every script (stress, load, spike and summary) judges by the same numbers.
p95 = the response time that 95 % of the requests are faster than.
"""

# Failure rate, in percent of all requests.
MAX_FAIL_RATE_PCT = 1

# GET / p95, in milliseconds.
MAX_GET_P95_MS = 1000

# /ask TTFT (time to first text = time until the first {"delta"} line) p95, in milliseconds.
MAX_TTFT_P95_MS = 5000

# /ask time until the whole answer has arrived, p95, in milliseconds.
MAX_ASK_FULL_P95_MS = 30000


# (key, Danish description, limit). The keys are the column names in *_steps.csv and *_phases.csv.
CRITERIA = [
    ("fail_rate_pct", f"Fejlrate under {MAX_FAIL_RATE_PCT} %", MAX_FAIL_RATE_PCT),
    ("get_p95_ms", f"GET / p95 under {MAX_GET_P95_MS} ms", MAX_GET_P95_MS),
    ("ttft_p95_ms", f"/ask tid til første tekststykke p95 under {MAX_TTFT_P95_MS} ms", MAX_TTFT_P95_MS),
    ("ask_full_p95_ms", f"/ask fuldt svar p95 under {MAX_ASK_FULL_P95_MS} ms", MAX_ASK_FULL_P95_MS),
]


def results_per_criterion(values):
    """{key: True if below the limit, False if not, None if nothing was measured}."""
    return {key: (None if values.get(key) is None else values[key] < limit) for key, _, limit in CRITERIA}


def meets_all(results):
    """True when no criterion failed. A criterion with nothing measured does not count as failed."""
    return all(result is not False for result in results.values())
