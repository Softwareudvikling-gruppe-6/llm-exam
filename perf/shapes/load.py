"""Load test profile: low, average or high load, held steady, to see if the app keeps up.

The user count is a share of N, the limit from the stress test (see levels.py):
low = 10 %, average = 50 % and high = 90 % of N, rounded, at least 1.
1 minute ramp-up, 10 minutes stable, 1 minute ramp-down. The test is judged on the stable part.

    STRESS_LIMIT=<N> LOAD_LEVEL=average locust -f perf/locustfile.py,perf/shapes/load.py --host http://localhost:8000 ...

Settings (environment variables):
    STRESS_LIMIT         N from the stress test        (required)
    LOAD_LEVEL           low, average or high          (required)
    LOAD_RAMP_SECONDS    length of each ramp           (default 60)
    LOAD_STABLE_SECONDS  length of the stable part     (default 600)

Each phase (ramp-up, stable, ramp-down) becomes one row in <csv-prefix>_phases.csv.
"""

import logging
import math
import os
import sys
from pathlib import Path

from locust import LoadTestShape

# perf/ on the import path, so levels.py and phases.py are found however Locust loads this file.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from levels import LEVELS, read_stress_limit, users_for_level  # noqa: E402
from phases import PhaseRecorder  # noqa: E402


class LoadShape(LoadTestShape):
    ramp_seconds = int(os.environ.get("LOAD_RAMP_SECONDS", 60))
    stable_seconds = int(os.environ.get("LOAD_STABLE_SECONDS", 600))

    def reset_time(self):
        # Settings are read when the test starts, not when the file loads, so the file
        # can be loaded (e.g. with --class-picker) before STRESS_LIMIT and LOAD_LEVEL are set.
        super().reset_time()
        self.phase = None
        self.recorder = PhaseRecorder(self.runner, "load", "phases")
        limit, self.error = read_stress_limit(os.environ)
        self.level = os.environ.get("LOAD_LEVEL", "")
        if not self.error and self.level not in LEVELS:
            self.error = f"LOAD_LEVEL must be one of {', '.join(LEVELS)}, got {self.level!r}"
        if not self.error:
            self.users = users_for_level(limit, self.level)
            logging.info(f"Load: level {self.level}, N = {limit}, {self.users} users")

    def tick(self):
        # Locust calls tick() about once a second: return (users, users started per second), or None to stop.
        if self.error:
            logging.error(f"Load: {self.error}")
            self.runner.environment.process_exit_code = 1  # so a script running Locust sees the error
            return None

        run_time = self.get_run_time()
        ramp_up_end = self.ramp_seconds
        stable_end = ramp_up_end + self.stable_seconds
        ramp_down_end = stable_end + self.ramp_seconds

        # The ramps add or remove users a little every second, instead of all at once.
        if run_time < ramp_up_end:
            phase = "ramp-up"
            users = math.ceil(self.users * run_time / self.ramp_seconds)
        elif run_time < stable_end:
            phase = "stable"
            users = self.users
        elif run_time < ramp_down_end:
            phase = "ramp-down"
            users = math.ceil(self.users * (ramp_down_end - run_time) / self.ramp_seconds)
        else:
            phase = None

        if phase != self.phase:
            if self.phase is not None:
                self.recorder.finish()
            if phase is not None:
                self.recorder.start(phase=phase, users=self.users)
                logging.info(f"Load: {phase}")
            self.phase = phase

        if phase is None:
            return None
        # The count is set every second, so starting up to all users per second is always fast enough.
        return (users, self.users)
