"""Stress test profile: more and more users, to find N, the highest user count where all criteria hold.

The users go up in steps: 1, 2, 4, 8, 16, 32, 48, 64. The steps double at first to find the
rough limit fast. Each step is held 2 minutes, so it gets enough requests to measure p95
(the response time 95 % of requests are faster than).

    locust -f perf/locustfile.py,perf/shapes/stress.py --host http://localhost:8000 ...

Settings (environment variables):
    STRESS_STEPS         user counts of the steps    (default "1,2,4,8,16,32,48,64")
    STRESS_STEP_SECONDS  length of each step         (default 120)
    STRESS_AUTO_STOP     "1" stops the test after a step with over 5 % failures  (default off)

Each step becomes one row in <csv-prefix>_steps.csv. N is the last step that meets all
criteria before the first step that does not.
"""

import logging
import os
import sys
from pathlib import Path

from locust import LoadTestShape

# perf/ on the import path, so phases.py is found however Locust loads this file.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from phases import PhaseRecorder  # noqa: E402

# Only to save time once the system is clearly overloaded. It is not an acceptance criterion.
AUTO_STOP_FAIL_RATE_PCT = 5


class StressShape(LoadTestShape):
    steps = [int(users) for users in os.environ.get("STRESS_STEPS", "1,2,4,8,16,32,48,64").split(",")]
    step_seconds = int(os.environ.get("STRESS_STEP_SECONDS", 120))
    auto_stop = os.environ.get("STRESS_AUTO_STOP", "0") == "1"

    def reset_time(self):
        # Locust calls this when a test starts, also when started again in the web UI.
        super().reset_time()
        self.current_step = None
        self.recorder = PhaseRecorder(self.runner, "stress", "steps")

    def tick(self):
        # Locust calls tick() about once a second: return (users, users started per second), or None to stop.
        step = int(self.get_run_time() // self.step_seconds)

        if self.current_step is not None and step != self.current_step:
            row = self.recorder.finish()
            self.current_step = None
            if self.auto_stop and row["fail_rate_pct"] > AUTO_STOP_FAIL_RATE_PCT:
                logging.info(
                    f"Stress: stopping, step {row['phase']} ({row['users']} users) had "
                    f"{row['fail_rate_pct']} % failures (over {AUTO_STOP_FAIL_RATE_PCT} %)"
                )
                return None

        if step >= len(self.steps):
            return None

        users = self.steps[step]
        if step != self.current_step:
            self.current_step = step
            self.recorder.start(phase=step + 1, users=users)
            logging.info(f"Stress: step {step + 1}/{len(self.steps)}, {users} users")

        # Starting all the step's users in one second makes the step's full load start at once.
        return (users, users)
