"""Load levels as a share of N, the highest user count that met all criteria in the stress test.

Low, average and high load are 10 %, 50 % and 90 % of N: well below, halfway to
and just under the limit. The load and spike tests share this so they agree.
"""

import math

LEVELS = {"low": 0.10, "average": 0.50, "high": 0.90}


def users_for_level(limit, level):
    """The user count for a load level, rounded to the nearest whole number and at least 1."""
    # floor(x + 0.5) rounds 2.5 up to 3; Python's round() would give 2.
    return max(1, math.floor(limit * LEVELS[level] + 0.5))


def read_stress_limit(environ):
    """N from STRESS_LIMIT. Returns (N, None), or (None, error text) if it is missing or not a whole number."""
    limit = environ.get("STRESS_LIMIT", "")
    if not limit.isdigit() or int(limit) < 1:
        return None, f"STRESS_LIMIT must be the limit N from the stress test (a whole number of at least 1), got {limit!r}"
    return int(limit), None
