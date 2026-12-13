"""Spike test: 3 min at average load (50 % of N), 1 min at 2 x N, then 5 min back at average load.

    STRESS_LIMIT=<N> locust -f perf/locustfile.py,perf/shapes/spike.py ... --csv-full-history

Each phase becomes one row in <csv-prefix>_phases.csv.
"""

import math
import os
import sys
from pathlib import Path

from locust import LoadTestShape

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # to find perf/phases.py
from phases import PhaseRecorder  # noqa: E402

BEFORE_SECONDS, SPIKE_SECONDS, RECOVERY_SECONDS = 180, 60, 300


class SpikeShape(LoadTestShape):
    def reset_time(self):  # called when the test starts
        super().reset_time()
        limit = int(os.environ["STRESS_LIMIT"])
        self.average = max(1, math.floor(limit * 0.5 + 0.5))
        self.spike = 2 * limit
        self.spike_rate = math.ceil((self.spike - self.average) / 5)  # all extra users within 5 s
        self.recorder = PhaseRecorder(self.runner, "phases")
        self.phase = None

    def tick(self):
        t = self.get_run_time()
        if t < BEFORE_SECONDS:
            phase, users, rate = "before", self.average, self.average
        elif t < BEFORE_SECONDS + SPIKE_SECONDS:
            phase, users, rate = "spike", self.spike, self.spike_rate
        elif t < BEFORE_SECONDS + SPIKE_SECONDS + RECOVERY_SECONDS:
            phase, users, rate = "recovery", self.average, self.spike  # extra users stop at once
        else:
            phase = None

        if phase != self.phase:
            if self.phase is not None:
                self.recorder.finish()
            if phase is not None:
                self.recorder.start(phase=phase, users=users)
            self.phase = phase
        return (users, rate) if phase else None
