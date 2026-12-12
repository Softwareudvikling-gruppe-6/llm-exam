import gzip
import io
import json
from pathlib import Path
from unittest.mock import patch

from dataset_collection import collect as col

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
CAPTURES = json.loads((FIXTURES / "capture_films.json").read_text(encoding="utf-8"))
KNOWN_FILMS = tuple(CAPTURES)


def _wiki_api_payload(fixture: dict) -> dict:
    pages = [{"title": p["title"], "extract": p.get("extract", "")} for p in fixture["query"]["pages"].values()]
    q = fixture["query"]
    return {"query": {"pages": pages, "normalized": q.get("normalized", []), "redirects": []}}


def _gzip_tsv(rows: list[str]) -> bytes:
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb") as handle:
        handle.write(("\n".join(rows) + "\n").encode())
    return buf.getvalue()


def _imdb_http_bodies(subset: dict) -> dict[str, bytes]:
    ratings = ["tconst\taverageRating\tnumVotes"] + [
        f"{t}\t{r['rating']}\t{r['votes']}" for t, r in subset["ratings"].items()
    ]
    basics = ["tconst\ttitleType\tprimaryTitle\toriginalTitle\tisAdult\tstartYear\tendYear\truntimeMinutes\tgenres"]
    for t, r in subset["basics"].items():
        basics.append(
            f"{t}\t{r['titleType']}\t{r['primaryTitle']}\t{r['originalTitle']}\t0\t{r['startYear']}\t\\N\t"
            f"{r['runtimeMinutes']}\t{r['genres']}"
        )
    principals = ["tconst\tordering\tnconst\tcategory\tjob\tcharacters"]
    for t, rows in subset["principals"].items():
        for p in rows:
            chars = p["characters"] if p["characters"] not in ("", "\\N") else "\\N"
            principals.append(f"{t}\t{p['ordering']}\t{p['nconst']}\t{p['category']}\t{p.get('job', '\\N')}\t{chars}")
    names = ["nconst\tprimaryName\tbirthYear\tdeathYear\tprimaryProfession\tknownForTitles"] + [
        f"{n}\t{name}\t\\N\t\\N\t\\N\t\\N" for n, name in subset["names"].items()
    ]
    return {f: _gzip_tsv(body) for f, body in (
        ("title.ratings.tsv.gz", ratings),
        ("title.basics.tsv.gz", basics),
        ("title.principals.tsv.gz", principals),
        ("name.basics.tsv.gz", names),
    )}


class _StreamResponse:
    def __init__(self, data: bytes):
        self._data = data

    def iter_content(self, _chunk_size):
        yield self._data


def collect_film(title: str, raw_root: Path) -> dict:
    entry = CAPTURES[title]
    raw = raw_root / entry["slug"]
    raw.mkdir(parents=True, exist_ok=True)
    slug, qid = entry["slug"], entry["qid"]
    entity = json.loads((FIXTURES / "wikidata" / f"{slug}_entity.json").read_text(encoding="utf-8"))
    labels = json.loads((FIXTURES / "wikidata" / f"{slug}_label_entities.json").read_text(encoding="utf-8"))
    imdb = json.loads((FIXTURES / "imdb" / f"{slug}_subset.json").read_text(encoding="utf-8"))
    wiki_api = _wiki_api_payload(json.loads((FIXTURES / "dawiki" / f"{slug}_extract_query.json").read_text()))
    imdb_http = _imdb_http_bodies(imdb)

    def api_get(url, params):
        if params.get("action") == "wbgetentities":
            pool = {**entity.get("entities", {}), **labels.get("entities", {})}
            return {"entities": {i: pool[i] for i in params["ids"].split("|") if i in pool}}
        if params.get("action") == "query" and "extracts" in params.get("prop", ""):
            return wiki_api
        raise AssertionError(f"unexpected collect.api_get URL={url!r} params={params!r}")

    def fake_get(url, params=None, stream=False, tries=8, deadline=90):
        if url.startswith(col.IMDB_BASE) and stream:
            name = url.removeprefix(col.IMDB_BASE)
            return _StreamResponse(imdb_http[name])
        raise AssertionError(f"unexpected collect.get URL={url!r}")

    with patch.object(col, "api_get", api_get), patch.object(col, "get", fake_get):
        return col.collect_film_row(qid, raw)