"""One simulated user of the Danish film Q&A app, for Locust.

Each task covers one group of inputs the app treats alike (an equivalence
partition, P1-P4) and checks the answer against its use case (UC01-UC03).

The load profiles (how many users over time) live in perf/shapes/, one per file:

    locust -f perf/locustfile.py,perf/shapes/stress.py --host http://localhost:8000
    locust -f perf/locustfile.py,perf/shapes --class-picker --host http://localhost:8000

Without --class-picker Locust silently uses the first profile it finds, so load at most one profile file.
"""

import csv
import json
import random
import time
from pathlib import Path

from locust import HttpUser, between, events, task

from usecases import check_uc01, check_uc02, check_uc03

# A request still running after 60 seconds counts as failed, so a stuck answer cannot hold a user forever.
TIMEOUT_SECONDS = 60

QUESTIONS_FILE = Path(__file__).with_name("questions.csv")
with open(QUESTIONS_FILE, encoding="utf-8") as file:
    rows = list(csv.DictReader(file))
COVERED_QUESTIONS = [row["question"] for row in rows if row["covered"] == "true"]
UNCOVERED_QUESTIONS = [row["question"] for row in rows if row["covered"] == "false"]

# TTFT (time to first text) per successful answer. Kept out of Locust's statistics so its
# charts only count real requests; written to its own CSV file when the test stops.
ttft_rows = []

DEFAULT_TTFT_FILE = Path(__file__).with_name("results") / "ttft.csv"


class FilmUser(HttpUser):
    # Think time: a real user reads the answer before doing something else.
    wait_time = between(5, 15)

    # P4: open the page.
    @task(1)
    def open_page(self):
        self.client.get("/", name="P4 GET /", timeout=TIMEOUT_SECONDS)

    # P1: a question about a film in the data, answered with RAG (the app looks up film notes first).
    @task(6)
    def ask_covered_question_with_rag(self):
        self.ask_and_check("UC01 /ask rag", random.choice(COVERED_QUESTIONS), notes=True, check=check_uc01)

    # P2: a question sent straight to the LLM, without looking up notes.
    @task(2)
    def ask_question_without_rag(self):
        self.ask_and_check("UC02 /ask no-rag", random.choice(COVERED_QUESTIONS), notes=False, check=check_uc02)

    # P3: a question no note covers, so the app gives a fixed answer without calling the LLM.
    @task(1)
    def ask_uncovered_question(self):
        self.ask_and_check("UC03 /ask uncovered", random.choice(UNCOVERED_QUESTIONS), notes=True, check=check_uc03)

    def ask_and_check(self, name, question, notes, check):
        """POST /ask, read the streamed answer to the end, time it and check it against its use case.

        The answer is NDJSON (one JSON object per line) sent bit by bit. Locust alone would stop
        the clock when the first bytes arrive, so we time the whole answer ourselves.
        """
        start_time = time.time()  # clock time, written in the TTFT file
        start = time.perf_counter()  # precise timer for durations
        first_delta_ms = None
        lines = []
        length = 0

        with self.client.post(
            "/ask",
            json={"question": question, "notes": notes},
            name=name,
            stream=True,
            timeout=TIMEOUT_SECONDS,
            catch_response=True,  # we decide success or failure after checking the answer
        ) as response:
            try:
                if response.status_code != 200:
                    response.failure(f"HTTP {response.status_code}: {getattr(response, 'error', None) or response.reason}")
                    return

                # chunk_size=None passes on each piece as it arrives. The default waits for
                # 512 bytes, which would make the first text look as late as the whole answer.
                for line in response.iter_lines(chunk_size=None):
                    if not line:
                        continue
                    length += len(line)
                    event = json.loads(line)
                    lines.append(event)
                    if "delta" in event and first_delta_ms is None:
                        first_delta_ms = (time.perf_counter() - start) * 1000
                    if time.perf_counter() - start > TIMEOUT_SECONDS:
                        raise TimeoutError(f"answer not finished after {TIMEOUT_SECONDS} s")
                full_ms = (time.perf_counter() - start) * 1000

                # Locust's statistics, charts and report then show the time for the whole answer.
                response.request_meta["response_time"] = full_ms
                response.request_meta["response_length"] = length

                problem = check(lines)
                if full_ms > TIMEOUT_SECONDS * 1000:
                    problem = f"answer not finished after {TIMEOUT_SECONDS} s"
                if problem:
                    response.failure(problem)
                else:
                    response.success()
                    # Only successful answers with text (UC01, UC02), so failures do not skew TTFT.
                    if first_delta_ms is not None:
                        ttft_rows.append({
                            "timestamp": round(start_time, 3),  # Unix seconds, like Locust's own CSV files
                            "use_case": name.split()[0],
                            "ttft_ms": round(first_delta_ms, 1),
                            "success": True,
                        })
            except Exception as error:  # broken stream, bad JSON or over 60 s
                response.request_meta["response_time"] = (time.perf_counter() - start) * 1000
                response.request_meta["response_length"] = length
                response.failure(f"{type(error).__name__}: {error}")
            finally:
                # Drops the connection if the answer was not read to the end. A request that failed
                # before any answer (e.g. timeout) has no connection, and is already marked as failed above.
                if response.raw is not None:
                    response.close()


@events.test_start.add_listener
def clear_ttft_rows_on_test_start(environment, **kwargs):
    # A new run in the same Locust session (Start again in the web UI) starts with no TTFT values.
    ttft_rows.clear()


@events.test_stop.add_listener
def write_ttft_csv_on_test_stop(environment, **kwargs):
    # Next to Locust's own files when --csv is given, so each test's files stay together.
    prefix = environment.parsed_options.csv_prefix if environment.parsed_options else None
    path = Path(f"{prefix}_ttft.csv") if prefix else DEFAULT_TTFT_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=["timestamp", "use_case", "ttft_ms", "success"])
        writer.writeheader()
        writer.writerows(ttft_rows)
    print(f"Wrote {len(ttft_rows)} TTFT measurements to {path}")
