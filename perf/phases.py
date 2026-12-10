"""Results per phase of a test (one stress step, or the stable part of a load test).

Locust's statistics add up over the whole run, so a profile copies them when a phase starts
and subtracts that copy when it ends. Each phase becomes one row in <csv-prefix>_<name>.csv.
"""

import csv
import math
import sys
import time
from pathlib import Path

from locust.stats import calculate_response_time_percentile

import criteria

RESULTS_FOLDER = Path(__file__).resolve().parent / "results"

COLUMNS = [
    "phase", "users", "start", "end", "requests", "failures", "fail_rate_pct",
    "get_p95_ms", "ask_full_p95_ms", "ttft_p95_ms", "meets_criteria",
]


class PhaseRecorder:
    """Writes one row per phase, judged against the acceptance criteria in criteria.py."""

    def __init__(self, runner, test_name, file_name):
        # test_name "stress" and file_name "steps" give stress_steps.csv without --csv.
        self.runner = runner
        self.test_name = test_name
        self.file_name = file_name
        self.rows = []
        self.phase = None

    def start(self, phase, users):
        self.phase = phase
        self.users = users
        self.phase_start = time.time()
        self.snapshot = self.snapshot_stats()

    def finish(self):
        """End the current phase, write its row to the file and return the row."""
        now = self.snapshot_stats()
        before = self.snapshot
        end = time.time()

        requests = now["total"][0] - before["total"][0]
        failures = now["total"][1] - before["total"][1]
        fail_rate = 100 * failures / requests if requests else 0.0

        # GET (the page) and POST (/ask) are kept apart, because they have different limits.
        times = {"GET": {}, "POST": {}}
        for key, (method, response_times) in now["entries"].items():
            earlier = before["entries"].get(key, (method, {}))[1]
            for ms, count in response_times.items():
                new = count - earlier.get(ms, 0)
                if new and method in times:
                    times[method][ms] = times[method].get(ms, 0) + new

        # A request counts in the phase it finishes in; TTFT in the phase the request started in.
        row = {
            "phase": self.phase,
            "users": self.users,
            "start": round(self.phase_start, 3),
            "end": round(end, 3),
            "requests": requests,
            "failures": failures,
            "fail_rate_pct": round(fail_rate, 2),
            "get_p95_ms": p95_of_buckets(times["GET"]),
            "ask_full_p95_ms": p95_of_buckets(times["POST"]),
            "ttft_p95_ms": p95_of_list(ttft_values_between(self.phase_start, end)),
        }
        row["meets_criteria"] = criteria.meets_all(criteria.results_per_criterion(row))
        self.rows.append(row)
        self.phase = None
        # Written after every phase, so the rows so far are kept if the test is stopped early.
        self.write_csv()
        return row

    def snapshot_stats(self):
        stats = self.runner.stats
        return {
            "total": (stats.total.num_requests, stats.total.num_failures),
            "entries": {key: (entry.method, dict(entry.response_times)) for key, entry in stats.entries.items()},
        }

    def write_csv(self):
        options = self.runner.environment.parsed_options
        prefix = options.csv_prefix if options else None
        if prefix:
            path = Path(f"{prefix}_{self.file_name}.csv")
        else:
            path = RESULTS_FOLDER / f"{self.test_name}_{self.file_name}.csv"
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(self.rows)


def ttft_values_between(start, end):
    # Locust loads locustfile.py as the module "locustfile"; reading it from there
    # uses the same list instead of importing the file a second time.
    locustfile = sys.modules.get("locustfile")
    rows = getattr(locustfile, "ttft_rows", [])
    return [row["ttft_ms"] for row in rows if start <= row["timestamp"] < end]


def p95_of_buckets(response_times):
    """p95 from Locust's {rounded ms: count} table, computed the same way as Locust does."""
    count = sum(response_times.values())
    return calculate_response_time_percentile(response_times, count, 0.95) if count else None


def p95_of_list(values):
    """p95 of a list of times: the value 95 % of the list is at or below (nearest rank)."""
    if not values:
        return None
    ordered = sorted(values)
    return round(ordered[math.ceil(0.95 * len(ordered)) - 1], 1)
