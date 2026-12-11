"""Baseline: 1 user for 3 minutes, to see the normal response times with no other load."""

from locust import LoadTestShape


class BaselineShape(LoadTestShape):
    def tick(self):
        # Called about once a second: (users, users started per second), or None to stop.
        return (1, 1) if self.get_run_time() < 180 else None
