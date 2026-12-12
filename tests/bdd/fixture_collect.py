import json
from datetime import date
from pathlib import Path

from dataset_collection.collect import (
    APP_COLUMNS,
    apply_index_rules,
    candidates_from_entities,
    movie_row,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
CAPTURES = json.loads((FIXTURES / "capture_films.json").read_text(encoding="utf-8"))
KNOWN_FILMS = tuple(CAPTURES)


def _load(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def collect_film(title: str, _coll_root: Path) -> dict:
    """Build one film row with the same functions main() uses, from that film's saved sources."""
    entry = CAPTURES[title]
    slug, qid = entry["slug"], entry["qid"]
    entity = _load(f"wikidata/{slug}_entity.json")["entities"][qid]
    labels = _load(f"wikidata/{slug}_label_entities.json")["entities"]
    imdb = _load(f"imdb/{slug}_subset.json")
    wiki = _load(f"dawiki/{slug}_extract_query.json")
    dawiki_title = entity.get("sitelinks", {}).get("dawiki", {}).get("title", "")
    extract = ""
    for page in wiki["query"]["pages"].values():
        if page.get("title") == dawiki_title:
            extract = page.get("extract") or ""
    candidates = candidates_from_entities([qid], {qid: entity})
    apply_index_rules(candidates, imdb, date.today())
    if candidates[0].get("excluded"):
        raise AssertionError(candidates[0]["excluded"])
    row = movie_row(entity, candidates[0], imdb, labels, {dawiki_title: extract} if dawiki_title else {})
    return {column: row[column] for column in APP_COLUMNS}