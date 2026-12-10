"""Baseline profile: 1 user for 3 minutes, to see the normal response times with no other load.

    locust -f perf/locustfile.py,perf/shapes/baseline.py --host http://localhost:8000

Change with BASELINE_USERS (default 1) and BASELINE_SECONDS (default 180).
"""

import os

from locust import LoadTestShape


class BaselineShape(LoadTestShape):
    users = int(os.environ.get("BASELINE_USERS", 1))
    duration = int(os.environ.get("BASELINE_SECONDS", 180))

    def tick(self):
        # Locust calls tick() about once a second: return (users, users started per second), or None to stop.
        if self.get_run_time() < self.duration:
            return (self.users, self.users)
        return None
