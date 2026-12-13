import csv
from datetime import date
from pathlib import Path

from dataset_collection.collect import APP_COLUMNS, ROOT, collect_films, stage_index

# Answering and retrieval still read these three rows.
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
ROWS = {row["title"]: row for row in csv.DictReader((FIXTURES / "three_films.csv").open(encoding="utf-8"))}
KNOWN_FILMS = tuple(ROWS)
# Wikidata ids of the films named in the collection feature.
FILM_IDS = {
    "Festen": "Q841958",
    "Idioterne": "Q775356",
    "Olsen-banden": "Q897561",
}


def film_row(title: str) -> dict:
    try:
        return dict(ROWS[title])
    except KeyError:
        raise AssertionError(f"no row for {title}") from None


def collect_film(title: str) -> dict:
    """Collect one named film through collect.py's own download path."""
    day = date.today()
    raw = ROOT / "raw" / day.isoformat()
    qid = FILM_IDS[title]
    if qid not in stage_index(raw):
        raise AssertionError(f"{qid} is not in the Wikidata index")
    candidates, rows = collect_films(list(FILM_IDS.values()), raw, day)
    row = next((item for item in rows if item["qid"] == qid), None)
    if row is None:
        reason = next((item["excluded"] for item in candidates if item["qid"] == qid), "")
        raise AssertionError(reason or f"no row for {title}")
    return {column: row[column] for column in APP_COLUMNS}
