import subprocess
import sys


def test_performance_scenario_runs_only_when_asked():
    cmd = [sys.executable, "-m", "pytest", "tests/test_bdd.py", "--collect-only", "-q"]
    default = subprocess.run(cmd, capture_output=True, text=True)
    chosen = subprocess.run(cmd + ["-m", "performance"], capture_output=True, text=True)
    name = "test_users_ask_questions_at_the_same_time"
    assert default.returncode == 0 and chosen.returncode == 0, default.stderr + chosen.stderr
    assert name not in default.stdout and name in chosen.stdout
