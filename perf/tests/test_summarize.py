"""Tests for perf/summarize.py on the hand-made sample results in perf/tests/sample_results/.

The samples: a baseline that passes, a stress test that meets all criteria up to 8 users and
breaks TTFT at 16, a high load test whose stable phase has too many failures, and a spike test.

    python -m unittest discover perf/tests
"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

PERF = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PERF))

import criteria  # noqa: E402
import summarize  # noqa: E402

SAMPLES = Path(__file__).resolve().parent / "sample_results"


def summary_of(test):
    return "\n".join(summarize.summarize_test(SAMPLES / test))


class StressTest(unittest.TestCase):
    def test_stress_finds_n_and_break_point(self):
        text = summary_of("stress")
        self.assertIn("**N = 8 brugere**", text)
        self.assertIn("**Brudpunkt = 16 brugere**", text)

    def test_stress_names_the_broken_criterion(self):
        # Step 5 (16 users) has TTFT p95 6200 ms, over the 5000 ms limit.
        line = next(line for line in summary_of("stress").splitlines() if line.startswith("| 5 |"))
        self.assertIn("ikke bestået", line)
        self.assertIn("tid til første tekststykke", line)

    def test_stress_verdict_follows_a_limit_changed_in_criteria_py(self):
        # With a looser TTFT limit no step fails, so N is the last step and there is no break point.
        looser = [
            (key, text, 10_000 if key == "ttft_p95_ms" else limit) for key, text, limit in criteria.CRITERIA
        ]
        with mock.patch.object(criteria, "CRITERIA", looser):
            text = summary_of("stress")
        self.assertIn("**N = 16 brugere**", text)
        self.assertIn("Brudpunkt: ikke nået", text)


class DockerStatsTest(unittest.TestCase):
    def test_docker_stats_shows_highest_cpu_and_ram_for_api_and_embed(self):
        # Also checks GiB is converted (1.02GiB = 1044.5 MiB) and embed's "--" row is skipped.
        text = summary_of("stress")
        self.assertIn("| api | 14.5 % | 1044.5 MiB |", text)
        self.assertIn("| embed | 121.3 % | 160.4 MiB |", text)

    def test_docker_stats_ignores_other_containers(self):
        # buildx_buildkit_default uses 95 % CPU and 2.5 GiB in the sample.
        text = summary_of("stress")
        self.assertNotIn("buildkit", text)
        self.assertNotIn("2560.0 MiB", text)

    def test_docker_stats_csv_not_mistaken_for_locust_stats(self):
        self.assertEqual(summarize.locust_stats_file(SAMPLES / "stress").name, "stress_stats.csv")

    def test_no_container_section_when_docker_stats_csv_is_missing(self):
        self.assertNotIn("docker_stats.csv", summary_of("baseline"))


class RequestTableTest(unittest.TestCase):
    def test_request_table_has_one_row_per_use_case(self):
        # Also checks that Locust's "Aggregated" row is left out.
        text = summary_of("stress")
        for name in ["GET P4 GET /", "POST UC01 /ask rag", "POST UC02 /ask no-rag", "POST UC03 /ask uncovered",
                     "TTFT UC01", "TTFT UC02"]:
            self.assertIn(f"| {name} |", text)
        self.assertNotIn("Aggregated", text)

    def test_ttft_row_shows_median_p95_and_max(self):
        # Baseline UC01 TTFT: 610.5, 655.0, 702.3, 980.4 -> median 655, p95 980.
        line = next(line for line in summary_of("baseline").splitlines() if line.startswith("| TTFT UC01 |"))
        self.assertEqual(line, "| TTFT UC01 | 4 | - | - | 655 | 980 | 980 | bestået |")

    def test_failure_rate_counts_failures_from_both_get_and_post_rows(self):
        # Load-high: 4 + 2 failures of 40 + 230 + 80 + 38 = 388 requests = 1.55 %.
        self.assertIn("| Fejlrate under 1 % | 1.55 % (GET og POST) | **ikke bestået** |", summary_of("load-high"))


class DurationTest(unittest.TestCase):
    def test_duration_ignores_zero_user_rows_after_profile(self):
        # The baseline file runs 8 min 1 s: 3 min with 1 user, then 0 users until Ctrl+C.
        self.assertIn("Varighed: 3 min 0 s.", summary_of("baseline"))
        self.assertNotIn("8 min 1 s", summary_of("baseline"))

    def test_duration_ignores_zero_user_rows_in_load_test(self):
        # Also checks the highest user count (14).
        self.assertIn("Varighed: 11 min 59 s. Højeste antal brugere: 14.", summary_of("load-high"))


class MedianAndP95Test(unittest.TestCase):
    def test_get_median_never_above_p95(self):
        # The spike sample has "Median Response Time" 31.7 but "95%" 31, which once showed median 32, p95 31.
        line = next(line for line in summary_of("spike").splitlines() if line.startswith("| GET P4 GET / |"))
        self.assertEqual(line, "| GET P4 GET / | 6 | 0 | 0.00 % | 31 | 31 | 31 | bestået |")

    def test_median_p95_max_in_order_in_every_row(self):
        for test in ["baseline", "stress", "load-high", "spike"]:
            for line in summary_of(test).splitlines():
                if line.startswith(("| GET P4 ", "| POST UC", "| TTFT UC")):
                    median, p95, highest = (float(cell) for cell in line.split(" | ")[4:7])
                    with self.subTest(test=test, row=line):
                        self.assertLessEqual(median, p95)
                        self.assertLessEqual(p95, highest)


class VerdictTest(unittest.TestCase):
    def test_baseline_meets_all_criteria(self):
        self.assertIn("Alle kriterier: bestået.", summary_of("baseline"))

    def test_load_test_fails_when_its_stable_phase_breaks_a_criterion(self):
        # The stable phase has 1.82 % failures, over the 1 % limit.
        self.assertIn("**Load testen vurderes på fasen `stable`: **ikke bestået**.**", summary_of("load-high"))


class CommandLineTest(unittest.TestCase):
    def test_summary_has_one_section_per_test_in_run_order(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "summary.md"
            subprocess.run(
                [sys.executable, str(PERF / "summarize.py"), str(SAMPLES), "--output", str(output)],
                check=True, capture_output=True,
            )
            text = output.read_text(encoding="utf-8")
        headings = [line for line in text.splitlines() if line.startswith("## ")]
        self.assertEqual(headings, ["## baseline", "## stress", "## load-high", "## spike"])


if __name__ == "__main__":
    unittest.main()
