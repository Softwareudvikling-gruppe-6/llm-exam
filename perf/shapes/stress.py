"""Stress test: more and more users, 2 minutes per step, to find N.

N = the last step where all criteria hold, before the first step where one breaks.
Each step becomes one row in <csv-prefix>_steps.csv.
"""

import sys
from pathlib import Path

from locust import LoadTestShape

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # to find perf/phases.py
from phases import PhaseRecorder  # noqa: E402

STEPS = [1, 2, 4, 8, 16, 32, 48, 64, 96, 128, 192, 256]
STEP_SECONDS = 120


class StressShape(LoadTestShape):
    def reset_time(self):  # called when the test starts
        super().reset_time()
        self.recorder = PhaseRecorder(self.runner, "steps")
        self.current_step = None

    def tick(self):
        step = int(self.get_run_time() // STEP_SECONDS)
        if step != self.current_step:
            if self.current_step is not None:
                self.recorder.finish()
            if step < len(STEPS):
                self.recorder.start(phase=step + 1, users=STEPS[step])
            self.current_step = step
        if step >= len(STEPS):
            return None
        return (STEPS[step], STEPS[step])  # all the step's users start within one second
