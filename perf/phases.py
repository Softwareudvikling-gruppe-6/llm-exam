"""The acceptance criteria, and one result row per phase of a test (a stress step, or a load/spike phase).

Locust's statistics add up over the whole run, so a phase copies them when it starts and
subtracts that copy when it ends. The rows go to <csv-prefix>_steps.csv or <csv-prefix>_phases.csv.
"""

import csv
import math
import sys
import time

from locust.stats import calculate_response_time_percentile

# Acceptance criteria: each value must be below its limit. p95 = 95 % of requests are faster.
LIMITS = {
    "fail_rate_pct": 1,          # failure rate, %
    "get_p95_ms": 1000,          # GET / p95
    "ttft_p95_ms": 5000,         # /ask time to first text p95
    "ask_full_p95_ms": 30000,    # /ask full answer p95
}

COLUMNS = ["phase", "users", "start", "end", "requests", "failures", "fail_rate_pct",
           "get_p95_ms", "ask_full_p95_ms", "ttft_p95_ms", "meets_criteria"]


class PhaseRecorder:
    def __init__(self, runner, file_name):
        self.runner = runner
        self.path = f"{runner.environment.parsed_options.csv_prefix}_{file_name}.csv"
        self.rows = []

    def start(self, phase, users):
        self.phase, self.users = phase, users
        self.phase_start = time.time()
        self.before = self.snapshot()

    def finish(self):
        now, before, end = self.snapshot(), self.before, time.time()
        requests = now["total"][0] - before["total"][0]
        failures = now["total"][1] - before["total"][1]

        # New response times in this phase, GET (page) and POST (/ask) kept apart.
        times = {"GET": {}, "POST": {}}
        for key, (method, response_times) in now["entries"].items():
            earlier = before["entries"].get(key, (method, {}))[1]
            for ms, count in response_times.items():
                new = count - earlier.get(ms, 0)
                if new and method in times:
                    times[method][ms] = times[method].get(ms, 0) + new

        # A request counts in the phase it finishes in; TTFT in the phase the request started in.
        ttft = [r["ttft_ms"] for r in sys.modules["locustfile"].ttft_rows if self.phase_start <= r["timestamp"] < end]
        row = {
            "phase": self.phase, "users": self.users,
            "start": round(self.phase_start, 3), "end": round(end, 3),
            "requests": requests, "failures": failures,
            "fail_rate_pct": round(100 * failures / requests if requests else 0.0, 2),
            "get_p95_ms": p95_of_buckets(times["GET"]),
            "ask_full_p95_ms": p95_of_buckets(times["POST"]),
            "ttft_p95_ms": p95_of_list(ttft),
        }
        # Nothing measured (e.g. no GET / at 1 user) does not count as failed.
        row["meets_criteria"] = all(row[key] is None or row[key] < limit for key, limit in LIMITS.items())
        self.rows.append(row)

        # Written after every phase, so the rows so far are kept if the test is stopped early.
        with open(self.path, "w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(self.rows)
        return row

    def snapshot(self):
        stats = self.runner.stats
        return {
            "total": (stats.total.num_requests, stats.total.num_failures),
            "entries": {key: (e.method, dict(e.response_times)) for key, e in stats.entries.items()},
        }


def p95_of_buckets(response_times):
    """p95 from Locust's {rounded ms: count} table, computed the way Locust does."""
    count = sum(response_times.values())
    return calculate_response_time_percentile(response_times, count, 0.95) if count else None


def p95_of_list(values):
    """p95 of exact times (nearest rank)."""
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[math.ceil(0.95 * len(ordered)) - 1], 1)
