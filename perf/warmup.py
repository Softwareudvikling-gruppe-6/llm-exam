"""Warm-up before every test run, and a one-time check of the questions.

Warm-up: the first question with RAG builds the app's whole note index, which is slow
and must not count in a test. One question is sent and must give a correct UC01 answer.

    python perf/warmup.py http://localhost:8000
    python perf/warmup.py http://localhost:8000 --check-questions

--check-questions then sends every question in questions.csv once and lists those that
do not get the answer their use case expects, so they can be replaced before testing.
"""

import argparse
import csv
import json
import sys
import time
from pathlib import Path

import requests  # installed together with Locust

from usecases import check_uc01, check_uc03, sources_of

QUESTIONS_FILE = Path(__file__).with_name("questions.csv")

# Give up quickly if the app cannot be reached, but wait as long as it takes for the
# answer: the first question embeds every film before it is answered.
CONNECT_TIMEOUT_SECONDS = 10


def ask_and_read_answer(host, question, notes=True):
    """POST /ask and read the streamed answer to the end. Returns (JSON lines, seconds)."""
    start = time.perf_counter()
    with requests.post(
        f"{host.rstrip('/')}/ask",
        json={"question": question, "notes": notes},
        stream=True,
        timeout=(CONNECT_TIMEOUT_SECONDS, None),
    ) as response:
        response.raise_for_status()
        lines = []
        # chunk_size=None: show each line as it arrives instead of waiting for 512 bytes.
        for line in response.iter_lines(chunk_size=None):
            if not line:
                continue
            event = json.loads(line)
            if "status" in event:
                print(f"  status: {event['status']}")
            lines.append(event)
    return lines, time.perf_counter() - start


def describe_scores(lines):
    """The notes' similarity scores, highest first, to see how close a question was to the 0.63 cut-off."""
    if lines is None:
        return "no scores, the request failed"
    scores = sorted((source["score"] for source in sources_of(lines)), reverse=True)
    if not scores:
        return "no note scored 0.63 or more (the app sends no scores below the cut-off)"
    return "scores " + ", ".join(f"{score:.3f}" for score in scores)


def warm_up(host, question):
    print(f"Warm-up: {question!r}")
    try:
        lines, seconds = ask_and_read_answer(host, question)
    except (requests.RequestException, ValueError) as error:  # connection, HTTP or JSON error
        print(f"Warm-up failed: {type(error).__name__}: {error}")
        sys.exit(1)
    problem = check_uc01(lines)
    if problem:
        print(f"Warm-up failed after {seconds:.1f} s: {problem} ({describe_scores(lines)})")
        sys.exit(1)
    print(f"Warm-up done in {seconds:.1f} s")


def check_questions(host, rows):
    """Send each question once and list those that do not match their use case. True if all match."""
    mismatches = []
    for number, row in enumerate(rows, start=1):
        question = row["question"]
        covered = row["covered"] == "true"
        check = check_uc01 if covered else check_uc03
        try:
            lines, seconds = ask_and_read_answer(host, question)
            problem = check(lines)
        except (requests.RequestException, ValueError) as error:
            lines, seconds = None, 0.0
            problem = f"{type(error).__name__}: {error}"
        result = "ok" if problem is None else "MISMATCH"
        print(f"[{number}/{len(rows)}] {result} ({seconds:.1f} s) covered={row['covered']}: {question}")
        if problem:
            mismatches.append((question, row["covered"], problem, describe_scores(lines)))

    print()
    if not mismatches:
        print(f"All {len(rows)} questions match their use case.")
        return True
    print(f"{len(mismatches)} of {len(rows)} questions do not match their use case and should be replaced:")
    for question, covered, problem, scores in mismatches:
        print(f"- covered={covered}: {question}")
        print(f"    {problem}; {scores}")
    return False


def main():
    parser = argparse.ArgumentParser(description="Warm up the app before a test, or check the question pool.")
    parser.add_argument("host", help="the app's address, e.g. http://192.168.1.20:8000")
    parser.add_argument(
        "--check-questions",
        action="store_true",
        help="after the warm-up, send every question in questions.csv once and check it against its use case",
    )
    args = parser.parse_args()

    with open(QUESTIONS_FILE, encoding="utf-8") as file:
        rows = list(csv.DictReader(file))

    warm_up(args.host, next(row["question"] for row in rows if row["covered"] == "true"))

    # Exit code 1 if a question must be replaced, so a script running this can stop.
    if args.check_questions and not check_questions(args.host, rows):
        sys.exit(1)


if __name__ == "__main__":
    main()
