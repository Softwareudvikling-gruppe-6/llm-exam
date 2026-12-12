import csv
import json
import re
from pathlib import Path

from dataset_collection.collect import APP_COLUMNS, collect_row_from_fixtures

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
KNOWN_FILMS = ("Festen", "Idioterne", "Olsen-banden")


def collect_film(title: str) -> dict:
    return collect_row_from_fixtures(title, FIXTURES)


def read_csv(path: Path) -> list[dict]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def csv_row(path: Path, title: str) -> dict:
    for row in read_csv(path):
        if row["title"] == title:
            return row
    collected = collect_film(title)
    for row in read_csv(path):
        if row["title"] == collected["title"]:
            return row
    raise AssertionError(f"no row for {title!r} in dataset")


def read_ask_response(payload: str):
    answer = ""
    sources = []
    for line in payload.splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("answer"):
            answer = event["answer"]
        if "sources" in event:
            sources = event["sources"]
        answer += event.get("delta", "")
    return answer.strip(), sources


def answer_contains(answer: str, phrase: str) -> bool:
    return phrase.casefold() in answer.casefold()


def answer_names(answer: str, phrase: str) -> bool:
    words = re.findall(r"[A-Za-zÀ-ÿ]+", phrase)
    return all(answer_contains(answer, word) for word in words)