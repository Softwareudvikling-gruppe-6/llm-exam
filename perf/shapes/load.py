"""Load test: low, average or high load (10/50/90 % of N), held for 10 minutes.

    STRESS_LIMIT=<N> LOAD_LEVEL=high locust -f perf/locustfile.py,perf/shapes/load.py ...

1 minute ramp-up, 10 minutes stable, 1 minute ramp-down. Judged on the stable phase.
Each phase becomes one row in <csv-prefix>_phases.csv.
"""

import math
import os
import sys
from pathlib import Path

from locust import LoadTestShape

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # to find perf/phases.py
from phases import PhaseRecorder  # noqa: E402

LEVELS = {"low": 0.10, "average": 0.50, "high": 0.90}
RAMP_SECONDS = 60
STABLE_SECONDS = 600


class LoadShape(LoadTestShape):
    def reset_time(self):  # called when the test starts
        super().reset_time()
        share = LEVELS[os.environ["LOAD_LEVEL"]]
        self.users = max(1, math.floor(int(os.environ["STRESS_LIMIT"]) * share + 0.5))  # rounds .5 up
        self.recorder = PhaseRecorder(self.runner, "phases")
        self.phase = None

    def tick(self):
        t = self.get_run_time()
        stable_end = RAMP_SECONDS + STABLE_SECONDS
        if t < RAMP_SECONDS:
            phase, users = "ramp-up", math.ceil(self.users * t / RAMP_SECONDS)
        elif t < stable_end:
            phase, users = "stable", self.users
        elif t < stable_end + RAMP_SECONDS:
            phase, users = "ramp-down", math.ceil(self.users * (stable_end + RAMP_SECONDS - t) / RAMP_SECONDS)
        else:
            phase, users = None, 0

        if phase != self.phase:
            if self.phase is not None:
                self.recorder.finish()
            if phase is not None:
                self.recorder.start(phase=phase, users=self.users)
            self.phase = phase
        return (users, self.users) if phase else None
