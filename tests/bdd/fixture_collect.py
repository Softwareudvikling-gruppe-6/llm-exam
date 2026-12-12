import csv
from pathlib import Path

# Three rows copied from data/danish_movies.csv.
FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "three_films.csv"
ROWS = {row["title"]: row for row in csv.DictReader(FIXTURE.open(encoding="utf-8"))}
KNOWN_FILMS = tuple(ROWS)


def film_row(title: str) -> dict:
    try:
        return dict(ROWS[title])
    except KeyError:
        raise AssertionError(f"no row for {title}") from None
