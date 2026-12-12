import csv
import json
import sys
from pathlib import Path
from unittest.mock import patch

from dataset_collection import collect as col
from tests.bdd import http_replay as hr

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
KNOWN_FILMS = tuple(json.loads((FIXTURES / "capture_films.json").read_text(encoding="utf-8")))
COLLECT_DATE = "2026-12-12"


class _Stream:
    def __init__(self, data: bytes):
        self._data = data

    def iter_content(self, _size):
        yield self._data


class _Json:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


def _api_get(url, params):
    _meta, body = hr.load(url, dict(params))
    return json.loads(body)


def _get(url, params=None, stream=False, tries=8, deadline=90):
    meta, body = hr.load(url, params)
    if stream or meta.get("kind") == "stream":
        return _Stream(body)
    return _Json(json.loads(body))


def _rows(coll_root: Path) -> list[dict]:
    marker = coll_root / ".main_done"
    out = coll_root / "data"
    csv_path = out / "danish_movies.csv"
    if marker.exists():
        return list(csv.DictReader(csv_path.open(encoding="utf-8")))
    out.mkdir(parents=True, exist_ok=True)
    argv = ["collect", "--date", COLLECT_DATE, "--out", str(out)]
    with patch.object(col, "ROOT", coll_root), patch.object(col, "get", _get), patch.object(col, "api_get", _api_get), patch.object(
        sys, "argv", argv
    ):
        col.main()
    marker.write_text("ok", encoding="utf-8")
    return list(csv.DictReader(csv_path.open(encoding="utf-8")))


def collect_film(title: str, coll_root: Path) -> dict:
    for row in _rows(coll_root):
        if row["title"] == title:
            return row
    raise AssertionError(f"no collected row titled {title!r}")