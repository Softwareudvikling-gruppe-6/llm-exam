"""Spike test profile: a sudden jump above the limit, to see how the app copes and recovers.

N is the limit from the stress test.
    1. before    3 minutes at average load (50 % of N), to see the normal response times
    2. spike     2 x N, reached within 5 seconds and held 1 minute: clearly more than the app can handle
    3. recovery  straight back to average load for 5 minutes, to see if response times return to normal

    STRESS_LIMIT=<N> locust -f perf/locustfile.py,perf/shapes/spike.py --host http://localhost:8000 ...

Settings (environment variables):
    STRESS_LIMIT            N from the stress test   (required)
    SPIKE_BEFORE_SECONDS    default 180
    SPIKE_SECONDS           default 60
    SPIKE_RECOVERY_SECONDS  default 300

Each phase becomes one row in <csv-prefix>_phases.csv.
"""

import logging
import math
import os
import sys
from pathlib import Path

from locust import LoadTestShape

# perf/ on the import path, so levels.py and phases.py are found however Locust loads this file.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from levels import read_stress_limit, users_for_level  # noqa: E402
from phases import PhaseRecorder  # noqa: E402

SPIKE_FACTOR = 2
SPIKE_RAMP_SECONDS = 5


class SpikeShape(LoadTestShape):
    before_seconds = int(os.environ.get("SPIKE_BEFORE_SECONDS", 180))
    spike_seconds = int(os.environ.get("SPIKE_SECONDS", 60))
    recovery_seconds = int(os.environ.get("SPIKE_RECOVERY_SECONDS", 300))

    def reset_time(self):
        # STRESS_LIMIT is read when the test starts, not when the file loads, so the file
        # can be loaded (e.g. with --class-picker) before it is set.
        super().reset_time()
        self.phase = None
        self.recorder = PhaseRecorder(self.runner, "spike", "phases")
        limit, self.error = read_stress_limit(os.environ)
        if not self.error:
            self.average_users = users_for_level(limit, "average")
            self.spike_users = SPIKE_FACTOR * limit
            # Users started per second, so all the extra users are running within 5 seconds.
            self.spike_rate = math.ceil((self.spike_users - self.average_users) / SPIKE_RAMP_SECONDS)
            logging.info(
                f"Spike: N = {limit}, average {self.average_users} users, spike {self.spike_users} users"
            )

    def tick(self):
        # Locust calls tick() about once a second: return (users, users started per second), or None to stop.
        if self.error:
            logging.error(f"Spike: {self.error}")
            self.runner.environment.process_exit_code = 1  # so a script running Locust sees the error
            return None

        run_time = self.get_run_time()
        spike_start = self.before_seconds
        spike_end = spike_start + self.spike_seconds
        recovery_end = spike_end + self.recovery_seconds

        if run_time < spike_start:
            phase, users, rate = "before", self.average_users, self.average_users
        elif run_time < spike_end:
            phase, users, rate = "spike", self.spike_users, self.spike_rate
        elif run_time < recovery_end:
            # A rate this high stops the extra users at once, so the load drops straight back.
            phase, users, rate = "recovery", self.average_users, self.spike_users
        else:
            phase = None

        if phase != self.phase:
            if self.phase is not None:
                self.recorder.finish()
            if phase is not None:
                self.recorder.start(phase=phase, users=users)
                logging.info(f"Spike: {phase}, {users} users")
            self.phase = phase

        if phase is None:
            return None
        return (users, rate)
