import csv
import json
import shutil
import sys
from pathlib import Path
from unittest.mock import patch

from dataset_collection import collect as col

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
CAPTURES = json.loads((FIXTURES / "capture_films.json").read_text(encoding="utf-8"))
KNOWN_FILMS = tuple(CAPTURES)
_COLLECT_DATE = {"festen": "2099-01-01", "idioterne": "2099-01-02", "olsen-banden": "2099-01-03"}


def collect_film(title: str, coll_root: Path) -> dict:
    """Run collect.main() for one captured film (fixtures are partial; see BDD report)."""
    entry = CAPTURES[title]
    qid, slug = entry["qid"], entry["slug"]
    date = _COLLECT_DATE[slug]
    raw = coll_root / "raw" / date
    out = coll_root / "out" / slug
    out.mkdir(parents=True, exist_ok=True)
    raw.mkdir(parents=True, exist_ok=True)
    derived = raw / "derived"
    derived.mkdir(parents=True, exist_ok=True)
    # Fixtures ship imdb_subset output, not raw datasets.imdbws.com HTTP bodies.
    shutil.copyfile(FIXTURES / "imdb" / f"{slug}_subset.json", derived / "imdb_subset.json")

    entity_doc = json.loads((FIXTURES / "wikidata" / f"{slug}_entity.json").read_text(encoding="utf-8"))
    dawiki_title = entity_doc["entities"][qid]["sitelinks"]["dawiki"]["title"]
    label_doc = json.loads((FIXTURES / "wikidata" / f"{slug}_label_entities.json").read_text(encoding="utf-8"))
    wiki_doc = json.loads((FIXTURES / "dawiki" / f"{slug}_extract_query.json").read_text(encoding="utf-8"))
    wiki_pages = wiki_doc.get("query", {}).get("pages", {})
    extract = ""
    for page in wiki_pages.values():
        if page.get("title") == dawiki_title:
            extract = page.get("extract", "")
            break
    if not extract and wiki_pages:
        extract = next(iter(wiki_pages.values())).get("extract", "")
    dawiki_dir = raw / "dawiki"
    dawiki_dir.mkdir(parents=True, exist_ok=True)
    dawiki_dir.joinpath("batch_00000_1.json").write_text(
        json.dumps(
            {"titles": [dawiki_title], "pages": {dawiki_title: extract}, "normalized": [], "redirects": [], "extract": "intro"},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    def api_get(url, params):
        if params.get("action") == "wbgetentities":
            pool = {**entity_doc.get("entities", {}), **label_doc.get("entities", {})}
            return {"entities": {item_id: pool[item_id] for item_id in params["ids"].split("|") if item_id in pool}}
        if params.get("action") == "query":
            raise AssertionError("dawiki fixtures are not fv2 HTTP replay; batch cache is preloaded")
        raise AssertionError(f"unexpected collect.api_get URL={url!r} params={params!r}")

    def fake_get(url, params=None, stream=False, tries=8, deadline=90):
        raise AssertionError(f"unexpected collect.get URL={url!r} (fixture replay only)")

    def single_qid_index(_raw):
        return [qid]

    argv = ["collect", "--date", date, "--out", str(out)]
    with patch.object(col, "ROOT", coll_root), patch.object(col, "stage_index", single_qid_index), patch.object(
        col, "api_get", api_get
    ), patch.object(col, "get", fake_get), patch.object(sys, "argv", argv):
        col.main()

    csv_path = out / "danish_movies.csv"
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    if len(rows) != 1:
        raise AssertionError(f"expected one row in {csv_path}, got {len(rows)}")
    return rows[0]