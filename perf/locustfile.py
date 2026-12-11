"""One simulated user of the Danish film Q&A app.

Each task is one partition (P1-P4) and checks the answer against its use case (UC01-UC03).
Run together with one load profile from perf/shapes/, e.g.:

    locust -f perf/locustfile.py,perf/shapes/stress.py --host http://localhost:8000 \
      --autostart --csv perf/results/stress/stress
"""

import csv
import json
import random
import time
from pathlib import Path

from locust import HttpUser, between, events, task

TIMEOUT_SECONDS = 60  # an answer still running after 60 s counts as failed
NOT_COVERED = "The notes do not cover it."

with open(Path(__file__).with_name("questions.csv"), encoding="utf-8") as file:
    rows = list(csv.DictReader(file))
COVERED = [row["question"] for row in rows if row["covered"] == "true"]
UNCOVERED = [row["question"] for row in rows if row["covered"] == "false"]

# Time to first text (TTFT) per successful answer, written to <csv-prefix>_ttft.csv when the test stops.
ttft_rows = []


# The use cases: None if the answer is right, else a short error text.
def check_uc01(sources, deltas, answers):  # covered question with RAG
    if not sources:
        return "UC01: expected at least one source"
    if deltas == 0:
        return "UC01: expected at least one delta"


def check_uc02(sources, deltas, answers):  # question without RAG
    if sources:
        return "UC02: expected no sources"
    if deltas == 0:
        return "UC02: expected at least one delta"


def check_uc03(sources, deltas, answers):  # uncovered question: fixed answer, no LLM call
    if answers != [NOT_COVERED]:
        return f"UC03: expected answer {NOT_COVERED!r}, got {answers}"
    if sources:
        return "UC03: expected no sources"
    if deltas > 0:
        return "UC03: expected no delta"


class FilmUser(HttpUser):
    wait_time = between(5, 15)  # think time: the user reads the answer

    @task(1)  # P4
    def open_page(self):
        self.client.get("/", name="P4 GET /", timeout=TIMEOUT_SECONDS)

    @task(6)  # P1
    def ask_with_rag(self):
        self.ask("UC01 /ask rag", random.choice(COVERED), True, check_uc01)

    @task(2)  # P2
    def ask_without_rag(self):
        self.ask("UC02 /ask no-rag", random.choice(COVERED), False, check_uc02)

    @task(1)  # P3
    def ask_uncovered(self):
        self.ask("UC03 /ask uncovered", random.choice(UNCOVERED), True, check_uc03)

    def ask(self, name, question, notes, check):
        """POST /ask, read the streamed NDJSON answer to the end, time it and check it.

        Locust alone stops the clock at the first bytes, so we time the whole answer ourselves.
        """
        start_time = time.time()
        start = time.perf_counter()
        first_delta_ms = None
        sources, deltas, answers, length = [], 0, [], 0

        with self.client.post("/ask", json={"question": question, "notes": notes}, name=name,
                              stream=True, timeout=TIMEOUT_SECONDS, catch_response=True) as response:
            try:
                if response.status_code != 200:
                    response.failure(f"HTTP {response.status_code}: {getattr(response, 'error', None) or response.reason}")
                    return
                # chunk_size=None: each line as it arrives, so the first text is timed correctly.
                for line in response.iter_lines(chunk_size=None):
                    if not line:
                        continue
                    length += len(line)
                    event = json.loads(line)
                    sources += event.get("sources", [])
                    if "answer" in event:
                        answers.append(event["answer"])
                    if "delta" in event:
                        deltas += 1
                        if first_delta_ms is None:
                            first_delta_ms = (time.perf_counter() - start) * 1000
                    if time.perf_counter() - start > TIMEOUT_SECONDS:
                        raise TimeoutError(f"answer not finished after {TIMEOUT_SECONDS} s")
                full_ms = (time.perf_counter() - start) * 1000

                # Locust's statistics and charts then show the time for the whole answer.
                response.request_meta["response_time"] = full_ms
                response.request_meta["response_length"] = length

                problem = check(sources, deltas, answers)
                if full_ms > TIMEOUT_SECONDS * 1000:
                    problem = f"answer not finished after {TIMEOUT_SECONDS} s"
                if problem:
                    response.failure(problem)
                else:
                    response.success()
                    if first_delta_ms is not None:  # UC01 and UC02 only
                        ttft_rows.append({"timestamp": round(start_time, 3), "use_case": name.split()[0],
                                          "ttft_ms": round(first_delta_ms, 1), "success": True})
            except Exception as error:  # broken stream, bad JSON or over 60 s
                response.request_meta["response_time"] = (time.perf_counter() - start) * 1000
                response.request_meta["response_length"] = length
                response.failure(f"{type(error).__name__}: {error}")
            finally:
                if response.raw is not None:  # no connection if the request failed before any answer
                    response.close()


@events.test_stop.add_listener
def write_ttft_csv(environment, **kwargs):
    if not environment.parsed_options.csv_prefix:
        return
    path = f"{environment.parsed_options.csv_prefix}_ttft.csv"
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=["timestamp", "use_case", "ttft_ms", "success"])
        writer.writeheader()
        writer.writerows(ttft_rows)
