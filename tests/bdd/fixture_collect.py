import gzip
import json
import shutil
from pathlib import Path

from dataset_collection import collect as col

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
CAPTURES = json.loads((FIXTURES / "capture_films.json").read_text(encoding="utf-8"))
KNOWN_FILMS = tuple(CAPTURES)


def write_gz_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    gz = path.with_name(path.name + ".gz")
    with gzip.open(gz, "wt", encoding="utf-8") as handle:
        json.dump(data, handle, ensure_ascii=False)


def seed_collect_raw(raw: Path, slug: str, qid: str):
    """Pre-populate collect.py cache paths so cached_json never calls the network."""
    entity_file = FIXTURES / "wikidata" / f"{slug}_entity.json"
    entities = {
        key: value for key, value in json.loads(entity_file.read_text(encoding="utf-8"))["entities"].items()
        if key != "-"
    }
    film = entities[qid]
    write_gz_json(raw / "wikidata" / "film_entities" / f"{qid}_{qid}_1.json", entities)

    derived = raw / "derived"
    derived.mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / "imdb" / f"{slug}_subset.json", derived / "imdb_subset.json")

    imdb = json.loads((FIXTURES / "imdb" / f"{slug}_subset.json").read_text(encoding="utf-8"))
    need = col.label_ids_for_details(film, imdb["requested"][0], imdb)
    if need:
        labels = json.loads(
            (FIXTURES / "wikidata" / f"{slug}_label_entities.json").read_text(encoding="utf-8")
        )["entities"]
        batch = f"{need[0]}_{need[-1]}_{len(need)}"
        write_gz_json(raw / "wikidata" / "label_entities" / f"{batch}.json", labels)

    wiki = json.loads((FIXTURES / "dawiki" / f"{slug}_extract_query.json").read_text(encoding="utf-8"))
    page = next(iter(wiki["query"]["pages"].values()))
    title = page["title"]
    write_gz_json(
        raw / "dawiki" / "batch_00000_1.json",
        {"titles": [title], "pages": {title: page.get("extract", "")}, "normalized": [], "redirects": [], "extract": "intro"},
    )


def collect_film(title: str, raw_root: Path) -> dict:
    entry = CAPTURES[title]
    raw = raw_root / entry["slug"]
    raw.mkdir(parents=True, exist_ok=True)
    seed_collect_raw(raw, entry["slug"], entry["qid"])
    return col.collect_film_row(entry["qid"], raw)