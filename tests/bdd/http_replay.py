import hashlib
import json
from pathlib import Path

DIR = Path(__file__).resolve().parents[1] / "fixtures" / "http" / "requests"


def key(url, params):
    items = tuple(sorted((k, v if isinstance(v, str) else json.dumps(v, sort_keys=True)) for k, v in (params or {}).items()))
    return hashlib.sha256(repr((url, items)).encode()).hexdigest()


def save(url, params, body: bytes, kind: str):
    DIR.mkdir(parents=True, exist_ok=True)
    name = key(url, params)
    (DIR / f"{name}.meta.json").write_text(json.dumps({"url": url, "params": params, "kind": kind}, ensure_ascii=False))
    (DIR / f"{name}.body").write_bytes(body)


def load(url, params):
    name = key(url, params)
    meta_path = DIR / f"{name}.meta.json"
    if not meta_path.exists():
        raise AssertionError(f"no HTTP recording for {url} {params!r}")
    return json.loads(meta_path.read_text()), (DIR / f"{name}.body").read_bytes()