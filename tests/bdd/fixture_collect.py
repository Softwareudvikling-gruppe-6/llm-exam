import csv
import json
from datetime import date
from pathlib import Path

from dataset_collection.collect import (
    APP_COLUMNS,
    apply_index_rules,
    candidates_from_entities,
    movie_row,
)

# Three rows copied from data/danish_movies.csv. Answering and retrieval read these.
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
ROWS = {row["title"]: row for row in csv.DictReader((FIXTURES / "three_films.csv").open(encoding="utf-8"))}
KNOWN_FILMS = tuple(ROWS)
RETRIEVAL_DATE = date(2026, 12, 12)
CAPTURES = json.loads((FIXTURES / "capture_films.json").read_text(encoding="utf-8"))


def film_row(title: str) -> dict:
    try:
        return dict(ROWS[title])
    except KeyError:
        raise AssertionError(f"no row for {title}") from None


def _saved(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def collect_film(title: str) -> dict:
    entry = CAPTURES[title]
    slug, qid = entry["slug"], entry["qid"]
    entity = _saved(f"wikidata/{slug}_entity.json")["entities"][qid]
    labels = _saved(f"wikidata/{slug}_label_entities.json")["entities"]
    imdb = _saved(f"imdb/{slug}_subset.json")
    wiki = _saved(f"dawiki/{slug}_extract_query.json")
    dawiki_title = entity.get("sitelinks", {}).get("dawiki", {}).get("title", "")
    extract = next(
        (page.get("extract") or "" for page in wiki["query"]["pages"].values() if page.get("title") == dawiki_title),
        "",
    )
    candidates = candidates_from_entities([qid], {qid: entity})
    apply_index_rules(candidates, imdb, RETRIEVAL_DATE)
    if candidates[0].get("excluded"):
        raise AssertionError(candidates[0]["excluded"])
    row = movie_row(entity, candidates[0], imdb, labels, {dawiki_title: extract} if dawiki_title else {})
    return {column: row[column] for column in APP_COLUMNS}
