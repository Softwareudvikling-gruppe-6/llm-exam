#!/usr/bin/env python3
"""
Repeatable collection of the Danish film dataset for the LLM exam project.

    python collect.py                 # run every stage, reusing cached downloads for today's date
    python collect.py --date 2026-12-04   # rebuild from the raw files saved on that date (no network if complete)
    python collect.py --refresh       # ignore the cache for the chosen date and download again

Stages (all downloads are saved under raw/<date>/ and reused on the next run):

  1. Index      Wikidata SPARQL: every item that is a film (instance of film Q11424 or of a
                subclass of it) and has Denmark (Q35) among its countries of origin (P495).
                Each candidate's full Wikidata entity is then downloaded (wbgetentities) and the
                index rule below decides which candidates are kept.
  2. Details    From the same Wikidata entities: runtime (P2047), genres (P136, Danish labels),
                directors (P57), screenwriters (P58), cast (P161) with character role (P453 / P4633).
  3. Plot       Danish Wikipedia (MediaWiki API, prop=extracts&exintro&explaintext, 20 titles per
                request). The plot is the article's introduction. Full-article extracts cannot be
                batched (the API returns only one extract per request unless exintro is set), and
                were rate-limited; if a cached full extract is present and has a "Handling" section,
                that section is used instead.
  4. IMDb       IMDb's official non-commercial dataset files (datasets.imdbws.com), joined on the
                IMDb ID stored in Wikidata (P345): rating and votes (title.ratings), title type and
                runtime (title.basics), billed cast with character names (title.principals +
                name.basics). IMDb web pages are never scraped.

Index rule (applied in this order; the reason for every exclusion is written to
data/index_candidates.csv):
  - Denmark must be one of the countries of origin (P495). Co-productions are kept.
  - Excluded if any "instance of" (P31) value is a non-feature type: short film, animated short
    film, television film, television series/season/episode/programme/special, music video,
    advertisement, film project, abandoned project, Wikimedia duplicated page (see EXCLUDED_TYPES).
  - Excluded if IMDb's title type (title.basics) is not 'movie' or 'video'
    (e.g. short, tvMovie, tvSeries, tvEpisode, tvSpecial).
  - Excluded if the runtime is known and below 40 minutes (Wikidata runtime, else IMDb runtime).
    40 minutes is the usual feature-film length limit (e.g. the Academy's and BFI's definitions).
  - Excluded if the earliest publication date (P577) is after the retrieval date (not yet released).
  Films with no known runtime or no publication date are kept (and counted in the coverage report).

Field sources in danish_movies.csv (same columns as the app's original file):
  title     Wikidata Danish label (fallback: original title P1476, then 'mul', then English label)
  year      earliest year of publication date (P577)
  runtime   Wikidata P2047 in minutes; fallback IMDb title.basics runtimeMinutes
  genres    Wikidata P136, Danish labels (fallback English label), comma separated
  director  Wikidata P57; fallback IMDb principals (category director)
  writers   Wikidata P58; fallback IMDb principals (category writer)
  actors    IMDb principals (actor/actress/self, in IMDb's billing order) with character names,
            "Name as Role; ..."; fallback Wikidata P161 with P453/P4633 role qualifiers.
            IMDb is primary because Wikidata's cast lists have no billing order and very few roles.
  rating    IMDb title.ratings averageRating
  votes     IMDb title.ratings numVotes
  plot      Danish Wikipedia, cleaned plain text, cut at a sentence end to at most PLOT_MAX_CHARS
            (the uncut text is in danish_movies_full.csv)
Nothing is filled in by hand: a field with no value in its sources is left empty.
"""
import argparse
import csv
import datetime as dt
import gzip
import json
import os
import re
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
# Wikimedia asks for a descriptive User-Agent with a contact. Set COLLECT_CONTACT to an e-mail or URL.
_CONTACT = os.environ.get("COLLECT_CONTACT", "student-exam-dataset (no e-mail configured)")
USER_AGENT = (f"EKDanishFilmDataset/1.0 (student exam project, LLMs for Developers, EK; contact: {_CONTACT}) "
              f"python-requests/{requests.__version__}")
WDQS = "https://query.wikidata.org/sparql"
WD_API = "https://www.wikidata.org/w/api.php"
DAWIKI_API = "https://da.wikipedia.org/w/api.php"
IMDB_BASE = "https://datasets.imdbws.com/"
IMDB_FILES = ["title.ratings.tsv.gz", "title.basics.tsv.gz", "title.principals.tsv.gz", "name.basics.tsv.gz"]

DENMARK = "Q35"
FILM = "Q11424"
INDEX_QUERY = """
SELECT DISTINCT ?film WHERE {
  ?film wdt:P495 wd:Q35 .                 # country of origin includes Denmark
  ?film wdt:P31/wdt:P279* wd:Q11424 .     # instance of film, or of any subclass of film
}
"""
EXCLUDED_TYPES = {
    "Q24862": "short film",
    "Q17517379": "animated short film",
    "Q506240": "television film",
    "Q5398426": "television series",
    "Q3464665": "television series season",
    "Q21191270": "television series episode",
    "Q15416": "television program",
    "Q1261214": "television special",
    "Q193977": "music video",
    "Q108387267": "fictional music video",
    "Q131857061": "live-action animated music video",
    "Q854995": "television advertisement",
    "Q11997526": "video advertisement",
    "Q18011172": "film project",
    "Q21514702": "abandoned project",
    "Q17362920": "Wikimedia duplicated page",
    "Q10590726": "video album",
}
IMDB_KEPT_TYPES = {"movie", "video"}
MIN_RUNTIME = 40
PLOT_MAX_CHARS = 600
PLOT_HEADINGS = re.compile(r"^(handling|handlingen|plot|resumé|resume|synopsis|historie|historien|indhold)$", re.I)
LABEL_LANGS = ["da", "mul", "en", "nb", "sv", "de", "fr"]
APP_COLUMNS = ["title", "year", "runtime", "genres", "director", "writers", "actors", "rating", "votes", "plot"]

session = requests.Session()
session.headers["User-Agent"] = USER_AGENT


def log(msg):
    print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


def get(url, params=None, stream=False, tries=8, deadline=90):
    """GET with retries. Honours Retry-After on 429/5xx. Non-streamed responses must arrive within
    `deadline` seconds in total (a stalled connection is dropped and retried)."""
    for attempt in range(tries):
        try:
            r = session.get(url, params=params, timeout=(15, 30), stream=True)
            if r.status_code in (429, 500, 502, 503, 504):
                wait = int(r.headers.get("Retry-After", 0) or 0) or 5 * (attempt + 1)
                log(f"  HTTP {r.status_code}, waiting {wait}s")
                r.close()
                if r.status_code == 429:
                    # Keep later requests further apart after a throttle.
                    globals()["_wiki_gap"] = max(globals().get("_wiki_gap", 1.2), min(8.0, wait / 8))
                time.sleep(wait)
                continue
            r.raise_for_status()
            if stream:
                return r
            start, body = time.time(), bytearray()
            for block in r.iter_content(1 << 16):
                body += block
                if time.time() - start > deadline:
                    r.close()
                    raise requests.Timeout(f"response took over {deadline}s")
            r._content, r._content_consumed = bytes(body), True
            return r
        except requests.RequestException as e:
            log(f"  request error {e}, retry {attempt + 1}")
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"giving up on {url}")


def api_get(url, params):
    """MediaWiki API call that honours maxlag: wait and retry while the servers report lag.
    Reads are retried without maxlag after 3 lagged attempts so a long lag cannot stall the run."""
    for attempt in range(4):
        p = dict(params)
        if attempt == 3:
            p.pop("maxlag", None)
        data = get(url, params=p).json()
        err = data.get("error", {})
        if err.get("code") == "maxlag":
            wait = max(5, min(60, int(float(err.get("lag", 5)))))
            log(f"  servers lagged ({err.get('lag')}s), waiting {wait}s")
            time.sleep(wait)
            continue
        return data
    return data


def cached_json(path: Path, fetch):
    """Return the cached download at path (stored gzip-compressed as path + '.gz'), or fetch and save it."""
    gz = path.with_name(path.name + ".gz")
    if gz.exists():
        with gzip.open(gz, "rt", encoding="utf-8") as fh:
            return json.load(fh)
    if path.exists():  # uncompressed cache from an earlier version of this script
        return json.loads(path.read_text(encoding="utf-8"))
    data = fetch()
    gz.parent.mkdir(parents=True, exist_ok=True)
    tmp = gz.with_name(gz.name + ".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    tmp.replace(gz)
    return data


def chunks(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


# ---------------------------------------------------------------- Wikidata helpers
def claims(entity, prop):
    """Statement list for a property, best rank only (preferred if any, else normal; never deprecated)."""
    sts = [s for s in entity.get("claims", {}).get(prop, []) if s.get("rank") != "deprecated"]
    pref = [s for s in sts if s.get("rank") == "preferred"]
    return pref or sts


def snak_value(snak):
    if snak.get("snaktype") != "value":
        return None
    return snak["datavalue"]["value"]


def item_ids(entity, prop):
    out = []
    for s in claims(entity, prop):
        v = snak_value(s["mainsnak"])
        if isinstance(v, dict) and "id" in v and v["id"] not in out:
            out.append(v["id"])
    return out


def label_of(entity, langs=LABEL_LANGS):
    labels = entity.get("labels", {})
    for lang in langs:
        if lang in labels:
            return labels[lang]["value"]
    return ""


def earliest_date(entity):
    best = None
    for s in entity.get("claims", {}).get("P577", []):  # all ranks except deprecated
        if s.get("rank") == "deprecated":
            continue
        v = snak_value(s["mainsnak"])
        if not v:
            continue
        m = re.match(r"([+-]\d+)-(\d\d)-(\d\d)", v["time"])
        if not m:
            continue
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        key = (y, mo or 1, d or 1)
        if best is None or key < best:
            best = key
    return best


def runtime_minutes(entity):
    for s in claims(entity, "P2047"):
        v = snak_value(s["mainsnak"])
        if not v:
            continue
        amount = float(v["amount"])
        unit = v.get("unit", "").rsplit("/", 1)[-1]
        factor = {"Q7727": 1, "Q11574": 1 / 60, "Q25235": 60}.get(unit)
        if factor is None:
            continue
        return round(amount * factor)
    return None


# ---------------------------------------------------------------- stage 1: index
def stage_index(raw: Path):
    log("Stage 1: Wikidata index query")
    def fetch():
        r = get(WDQS, params={"query": INDEX_QUERY, "format": "json"})
        return r.json()
    res = cached_json(raw / "wikidata" / "index_query_result.json", fetch)
    qids = sorted({b["film"]["value"].rsplit("/", 1)[-1] for b in res["results"]["bindings"]},
                  key=lambda q: int(q[1:]))
    log(f"  {len(qids)} candidate items (film or subclass, country of origin includes Denmark)")
    return qids


def fetch_entities(raw: Path, ids, subdir, props, langs):
    """wbgetentities in batches of 50, one cached file per batch."""
    out = {}
    ids = list(dict.fromkeys(ids))
    batches = list(chunks(ids, 50))
    for i, batch in enumerate(batches):
        # batch file name is a stable hash of its ids so reruns reuse it
        key = f"{batch[0]}_{batch[-1]}_{len(batch)}"
        path = raw / "wikidata" / subdir / f"{key}.json"
        def fetch(batch=batch):
            time.sleep(0.2)
            data = api_get(WD_API, {"action": "wbgetentities", "ids": "|".join(batch), "format": "json",
                                    "props": props, "languages": "|".join(langs)})
            # no maxlag here: Wikidata folds query-service lag (often minutes) into maxlag, which would
            # stall a read-only run; requests are instead sent one at a time with a pause between them.
            if "error" in data:
                raise RuntimeError(data["error"])
            return data["entities"]
        ents = cached_json(path, fetch)
        out.update(ents)
        if (i + 1) % 50 == 0 or i + 1 == len(batches):
            log(f"  {subdir}: {i + 1}/{len(batches)} batches")
    return out


# ---------------------------------------------------------------- stage 4 (part): IMDb files
def download_imdb(raw: Path):
    d = raw / "imdb"
    d.mkdir(parents=True, exist_ok=True)
    for f in IMDB_FILES:
        p = d / f
        if p.exists():
            continue
        log(f"  downloading {f}")
        r = get(IMDB_BASE + f, stream=True)
        tmp = p.with_suffix(".part")
        with open(tmp, "wb") as fh:
            for block in r.iter_content(1 << 20):
                fh.write(block)
        tmp.replace(p)
    return d


def read_tsv_gz(path):
    with gzip.open(path, "rt", encoding="utf-8", newline="") as fh:
        header = fh.readline().rstrip("\n").split("\t")
        for line in fh:
            yield dict(zip(header, line.rstrip("\n").split("\t")))


def imdb_subset(raw: Path, tconsts):
    """Filter the big IMDb files to our titles once; cache the result as JSON."""
    path = raw / "derived" / "imdb_subset.json"
    want = set(tconsts)
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        if set(data["requested"]) >= want:
            return data
    d = download_imdb(raw)
    log("  filtering IMDb title.ratings / title.basics")
    ratings, basics = {}, {}
    for row in read_tsv_gz(d / "title.ratings.tsv.gz"):
        if row["tconst"] in want:
            ratings[row["tconst"]] = {"rating": row["averageRating"], "votes": row["numVotes"]}
    for row in read_tsv_gz(d / "title.basics.tsv.gz"):
        if row["tconst"] in want:
            basics[row["tconst"]] = {"titleType": row["titleType"], "primaryTitle": row["primaryTitle"],
                                     "originalTitle": row["originalTitle"], "startYear": row["startYear"],
                                     "runtimeMinutes": row["runtimeMinutes"], "genres": row["genres"]}
    log("  filtering IMDb title.principals (large file, a few minutes)")
    principals = {}
    nconsts = set()
    for row in read_tsv_gz(d / "title.principals.tsv.gz"):
        if row["tconst"] in want and row["category"] in ("actor", "actress", "self", "director", "writer"):
            principals.setdefault(row["tconst"], []).append(
                {"ordering": int(row["ordering"]), "nconst": row["nconst"], "category": row["category"],
                 "characters": row["characters"]})
            nconsts.add(row["nconst"])
    log("  filtering IMDb name.basics")
    names = {}
    for row in read_tsv_gz(d / "name.basics.tsv.gz"):
        if row["nconst"] in nconsts:
            names[row["nconst"]] = row["primaryName"]
    data = {"requested": sorted(want), "ratings": ratings, "basics": basics,
            "principals": principals, "names": names}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return data


# ---------------------------------------------------------------- stage 3: Danish Wikipedia
# Minimum pause between live Danish-Wikipedia requests. Raised after a 429.
_wiki_gap = 1.2
_wiki_last = 0.0


def fetch_dawiki(raw: Path, titles):
    """Plain-text article introductions, 20 titles per request (exintro is required to batch).

    Cached full-article extracts from an earlier run are reused as-is: if they contain a
    Handling section, plot_from_extract will use it. New downloads request only the intro,
    because the extracts API returns at most one full article per request and that pattern
    was rate-limited (HTTP 429) on this network.
    """
    global _wiki_gap, _wiki_last
    out = {}
    titles = sorted(set(titles))
    batches = list(chunks(titles, 20))

    def polite_pause():
        global _wiki_last
        wait = _wiki_gap - (time.time() - _wiki_last)
        if wait > 0:
            time.sleep(wait)
        _wiki_last = time.time()

    for i, batch in enumerate(batches):
        path = raw / "dawiki" / f"batch_{i:05d}_{len(batch)}.json"

        def fetch(batch=batch):
            global _wiki_gap, _wiki_last
            polite_pause()
            result = {"pages": {}, "normalized": [], "redirects": [], "extract": "intro"}
            # exintro lets the API return up to 20 extracts in one response.
            params = {"action": "query", "prop": "extracts", "explaintext": 1, "exintro": 1,
                      "exlimit": "max", "titles": "|".join(batch), "redirects": 1, "format": "json",
                      "formatversion": 2}
            data = api_get(DAWIKI_API, params)
            if "error" in data:
                raise RuntimeError(data["error"])
            q = data.get("query", {})
            result["normalized"] += q.get("normalized", [])
            result["redirects"] += q.get("redirects", [])
            for p in q.get("pages", []):
                result["pages"][p["title"]] = p.get("extract") or ""
            if "continue" in data:
                # Should not happen with exintro + 20 titles; if it does, finish the batch slowly.
                params.update(data["continue"])
                polite_pause()
                more = api_get(DAWIKI_API, params)
                for p in more.get("query", {}).get("pages", []):
                    result["pages"][p["title"]] = p.get("extract") or ""
                result["normalized"] += more.get("query", {}).get("normalized", [])
                result["redirects"] += more.get("query", {}).get("redirects", [])
            return {"titles": batch, **result}

        data = cached_json(path, fetch)
        if data.get("titles") != batch:  # cache from a different title list: refetch
            for stale in (path, path.with_name(path.name + ".gz")):
                stale.unlink(missing_ok=True)
            data = cached_json(path, fetch)
        mapping = {t: t for t in batch}
        for n in data["normalized"]:
            for k, v in mapping.items():
                if v == n["from"]:
                    mapping[k] = n["to"]
        for rd in data["redirects"]:
            for k, v in mapping.items():
                if v == rd["from"]:
                    mapping[k] = rd["to"]
        for t in batch:
            out[t] = data["pages"].get(mapping[t], "")
        if (i + 1) % 20 == 0 or i + 1 == len(batches):
            log(f"  dawiki: {i + 1}/{len(batches)} batches")
    return out


def clean_text(text):
    text = re.sub(r"\{\{[^{}]*\}\}", "", text)          # leftover templates
    text = re.sub(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]", r"\1", text)  # leftover links
    text = re.sub(r"<[^>]+>", "", text)                  # html / ref tags
    text = re.sub(r"'{2,}", "", text)                    # bold / italic quotes
    text = re.sub(r"\(\s*[,;]?\s*\)", "", text)          # empty brackets left by removed templates
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([,.;:])", r"\1", text)
    return text


def plot_from_extract(extract):
    """Return (plot_text, source) where source is 'handling' or 'intro'."""
    if not extract:
        return "", ""
    parts = re.split(r"^(=+)\s*(.*?)\s*\1\s*$", extract, flags=re.M)
    intro = parts[0]
    # parts after the intro come in triples: level-marks, heading, body
    for j in range(1, len(parts) - 2, 3):
        level, heading = len(parts[j]), parts[j + 1]
        if level == 2 and PLOT_HEADINGS.match(heading.strip()):
            body = [parts[j + 2]]
            k = j + 3
            while k < len(parts) - 2 and len(parts[k]) > 2:   # include sub-sections
                body.append(parts[k + 2])
                k += 3
            text = clean_text(" ".join(body))
            if text:
                return text, "handling"
    return clean_text(intro), "intro" if clean_text(intro) else ""


def cut_at_sentence(text, limit=PLOT_MAX_CHARS):
    if len(text) <= limit:
        return text
    head = text[:limit]
    m = list(re.finditer(r"[.!?](?=\s+[A-ZÆØÅ0-9\"“«])", head))
    if m:
        return head[:m[-1].end()]
    return head.rsplit(" ", 1)[0] + " …"


def assemble_app_row(e, c, imdb, lab, extracts):
    tc = c["imdb_id"]
    princ = sorted(imdb["principals"].get(tc, []), key=lambda p: p["ordering"])
    names = imdb["names"]

    def imdb_people(cats):
        out_ = []
        for p in princ:
            if p["category"] in cats:
                n = names.get(p["nconst"])
                if n and n not in out_:
                    out_.append(n)
        return out_

    directors = [lab(q) for q in item_ids(e, "P57") if lab(q)]
    dsrc = "wikidata" if directors else ""
    if not directors:
        directors = imdb_people({"director"})
        dsrc = "imdb" if directors else ""
    writers = [lab(q) for q in item_ids(e, "P58") if lab(q)]
    wsrc = "wikidata" if writers else ""
    if not writers:
        writers = imdb_people({"writer"})
        wsrc = "imdb" if writers else ""
    genres = [lab(q) for q in item_ids(e, "P136") if lab(q)]
    actors = []
    for p in princ:
        if p["category"] in ("actor", "actress", "self"):
            n = names.get(p["nconst"])
            if not n:
                continue
            roles = []
            if p["characters"] not in ("\\N", ""):
                try:
                    roles = json.loads(p["characters"])
                except json.JSONDecodeError:
                    roles = [p["characters"]]
            actors.append(f"{n} as {' / '.join(roles)}" if roles else n)
    asrc = "imdb" if actors else ""
    if not actors:
        for s in claims(e, "P161"):
            v = snak_value(s["mainsnak"])
            if not v or not lab(v["id"]):
                continue
            roles = [lab(snak_value(qs)["id"]) for qs in s.get("qualifiers", {}).get("P453", [])
                     if snak_value(qs)] + [snak_value(qs) for qs in s.get("qualifiers", {}).get("P4633", [])
                                            if snak_value(qs)]
            roles = [r for r in dict.fromkeys(roles) if r]
            actors.append(f"{lab(v['id'])} as {' / '.join(roles)}" if roles else lab(v["id"]))
        asrc = "wikidata" if actors else ""
    rating = imdb["ratings"].get(tc, {}) if tc else {}
    plot_full, psrc = plot_from_extract(extracts.get(c["dawiki_title"], "")) if c.get("dawiki_title") else ("", "")
    return {
        "title": c["title"], "year": c["year"], "runtime": c["runtime"], "genres": ", ".join(genres),
        "director": ", ".join(directors), "writers": ", ".join(writers), "actors": "; ".join(actors),
        "rating": rating.get("rating", ""), "votes": rating.get("votes", ""), "plot": cut_at_sentence(plot_full),
        "qid": c["qid"], "original_title": c.get("original_title", ""), "first_date": c.get("first_date", ""),
        "imdb_id": tc, "dawiki_title": c.get("dawiki_title", ""), "countries": c.get("countries", ""),
        "runtime_source": c.get("runtime_source", ""), "director_source": dsrc, "writers_source": wsrc,
        "actors_source": asrc, "plot_source": psrc, "plot_full": plot_full,
    }


def collect_row_from_fixtures(title, fixtures_root):
    slugs = {"Festen": "festen", "Idioterne": "idioterne", "Olsen-banden": "olsen-banden"}
    root = Path(fixtures_root)
    slug = slugs[title]
    ent = json.loads((root / "wikidata" / f"{slug}_entity.json").read_text(encoding="utf-8"))
    qid = next(key for key in ent["entities"] if key != "-")
    film = ent["entities"][qid]
    label_ents = json.loads(
        (root / "wikidata" / f"{slug}_label_entities.json").read_text(encoding="utf-8")
    )["entities"]
    imdb = json.loads((root / "imdb" / f"{slug}_subset.json").read_text(encoding="utf-8"))
    wiki = json.loads((root / "dawiki" / f"{slug}_extract_query.json").read_text(encoding="utf-8"))
    page = next(iter(wiki["query"]["pages"].values()))
    dawiki_title = film.get("sitelinks", {}).get("dawiki", {}).get("title", page.get("title", ""))
    extracts = {dawiki_title: page.get("extract", "")}
    tc = imdb["requested"][0]
    basic = imdb["basics"][tc]
    date = earliest_date(film)
    runtime = runtime_minutes(film)
    if runtime is None:
        runtime = int(basic["runtimeMinutes"]) if str(basic["runtimeMinutes"]).isdigit() else ""
    candidate = {
        "qid": qid,
        "title": label_of(film, ["da"]) or title,
        "year": str(date[0]) if date else str(basic.get("startYear", "")),
        "runtime": str(runtime),
        "imdb_id": tc,
        "dawiki_title": dawiki_title,
        "original_title": label_of(film, ["mul"]) or "",
        "first_date": "",
        "countries": "",
        "runtime_source": "wikidata" if runtime_minutes(film) is not None else "imdb",
    }

    def lab(q):
        return label_of(label_ents.get(q, {}))

    return {k: assemble_app_row(film, candidate, imdb, lab, extracts)[k] for k in APP_COLUMNS}


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", default=dt.date.today().isoformat(), help="retrieval date folder under raw/")
    ap.add_argument("--refresh", action="store_true", help="delete raw/<date>/ first and download again")
    ap.add_argument("--out", default=str(ROOT / "data"))
    args = ap.parse_args()
    t0 = time.time()
    raw = ROOT / "raw" / args.date
    if args.refresh and raw.exists():
        import shutil
        shutil.rmtree(raw)
    raw.mkdir(parents=True, exist_ok=True)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    retrieval_date = dt.date.fromisoformat(args.date)

    # 1. index
    qids = stage_index(raw)
    log("  downloading candidate entities")
    films = fetch_entities(raw, qids, "film_entities", "labels|claims|sitelinks", LABEL_LANGS)

    candidates = []
    for q in qids:
        e = films.get(q, {})
        if "missing" in e or not e.get("claims"):
            candidates.append({"qid": q, "excluded": "entity missing or redirected"})
            continue
        types = item_ids(e, "P31")
        imdb_ids = [v for v in (snak_value(s["mainsnak"]) for s in claims(e, "P345"))
                    if isinstance(v, str) and v.startswith("tt")]
        orig = [snak_value(s["mainsnak"]) for s in claims(e, "P1476")]
        orig = [o["text"] for o in orig if o]
        date = earliest_date(e)
        candidates.append({
            "qid": q,
            "label_da": label_of(e, ["da"]),
            "title": label_of(e, ["da"]) or (orig[0] if orig else "") or label_of(e, ["mul", "en"] + LABEL_LANGS),
            "original_title": orig[0] if orig else "",
            "year": date[0] if date else "",
            "first_date": "%04d-%02d-%02d" % date if date else "",
            "imdb_id": imdb_ids[0] if imdb_ids else "",
            "dawiki_title": e.get("sitelinks", {}).get("dawiki", {}).get("title", ""),
            "types": "|".join(types),
            "countries": "|".join(item_ids(e, "P495")),
            "wd_runtime": runtime_minutes(e),
            "excluded": "",
        })

    # IMDb subset is needed for the index rule (title type, runtime fallback)
    log("Stage 4a: IMDb dataset files")
    tconsts = [c["imdb_id"] for c in candidates if c.get("imdb_id")]
    imdb = imdb_subset(raw, tconsts)

    today = (retrieval_date.year, retrieval_date.month, retrieval_date.day)
    for c in candidates:
        if c["excluded"]:
            continue
        bad = [EXCLUDED_TYPES[t] for t in c["types"].split("|") if t in EXCLUDED_TYPES]
        b = imdb["basics"].get(c["imdb_id"]) if c["imdb_id"] else None
        imdb_rt = b["runtimeMinutes"] if b and b["runtimeMinutes"].isdigit() else ""
        c["imdb_runtime"] = imdb_rt
        c["runtime"] = c["wd_runtime"] if c["wd_runtime"] is not None else (int(imdb_rt) if imdb_rt else "")
        c["runtime_source"] = "wikidata" if c["wd_runtime"] is not None else ("imdb" if imdb_rt else "")
        if DENMARK not in c["countries"].split("|"):
            c["excluded"] = "Denmark not a country of origin"
        elif bad:
            c["excluded"] = "Wikidata type: " + ", ".join(bad)
        elif b and b["titleType"] not in IMDB_KEPT_TYPES:
            c["excluded"] = "IMDb title type: " + b["titleType"]
        elif c["runtime"] != "" and c["runtime"] < MIN_RUNTIME:
            c["excluded"] = f"runtime {c['runtime']} min < {MIN_RUNTIME}"
        elif c["first_date"] and tuple(map(int, c["first_date"].split("-"))) > today:
            c["excluded"] = "not released by retrieval date"

    cand_cols = ["qid", "title", "label_da", "original_title", "year", "first_date", "imdb_id", "dawiki_title",
                 "types", "countries", "wd_runtime", "imdb_runtime", "excluded"]
    with open(out / "index_candidates.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, cand_cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(candidates)
    kept = [c for c in candidates if not c["excluded"]]
    kept.sort(key=lambda c: (c["year"] if c["year"] != "" else 9999, c["title"]))
    with open(out / "index.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, ["qid", "title", "original_title", "year", "imdb_id", "dawiki_title"],
                           extrasaction="ignore")
        w.writeheader()
        w.writerows(kept)
    log(f"  index: {len(kept)} films kept of {len(candidates)} candidates")

    # 2. details: labels for genres, directors, writers, and Wikidata cast (fallback only)
    log("Stage 2: Wikidata details (labels)")
    need = []
    for c in kept:
        e = films[c["qid"]]
        need += item_ids(e, "P136") + item_ids(e, "P57") + item_ids(e, "P58")
        has_imdb_cast = any(p["category"] in ("actor", "actress", "self")
                            for p in imdb["principals"].get(c["imdb_id"], []))
        if not has_imdb_cast:
            for s in claims(e, "P161"):
                v = snak_value(s["mainsnak"])
                if v:
                    need.append(v["id"])
                for qs in s.get("qualifiers", {}).get("P453", []):
                    qv = snak_value(qs)
                    if qv:
                        need.append(qv["id"])
    label_ents = fetch_entities(raw, sorted(set(need), key=lambda q: int(q[1:])), "label_entities", "labels",
                                LABEL_LANGS)
    def lab(q):
        return label_of(label_ents.get(q, {}))

    # 3. plots
    log("Stage 3: Danish Wikipedia plots")
    extracts = fetch_dawiki(raw, [c["dawiki_title"] for c in kept if c["dawiki_title"]])

    # assemble
    log("Assembling danish_movies.csv")
    rows_full = []
    for c in kept:
        rows_full.append(assemble_app_row(films[c["qid"]], c, imdb, lab, extracts))

    with open(out / "danish_movies.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, APP_COLUMNS, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows_full)
    with open(out / "danish_movies_full.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, list(rows_full[0].keys()))
        w.writeheader()
        w.writerows(rows_full)

    # coverage report
    excl = {}
    for c in candidates:
        if c["excluded"]:
            k = c["excluded"].split(":")[0] if c["excluded"].startswith(("Wikidata type", "IMDb title type")) \
                else ("runtime < 40 min" if c["excluded"].startswith("runtime") else c["excluded"])
            excl[k] = excl.get(k, 0) + 1
    n = len(rows_full)
    missing = {col: sum(1 for r in rows_full if str(r[col]).strip() == "") for col in APP_COLUMNS}
    extra = {
        "no IMDb ID in Wikidata": sum(1 for r in rows_full if not r["imdb_id"]),
        "no Danish Wikipedia article": sum(1 for r in rows_full if not r["dawiki_title"]),
        "no Danish label (title from fallback)": sum(1 for c in kept if not c["label_da"]),
        "plot from 'Handling' section": sum(1 for r in rows_full if r["plot_source"] == "handling"),
        "plot from article introduction": sum(1 for r in rows_full if r["plot_source"] == "intro"),
        "runtime from IMDb fallback": sum(1 for r in rows_full if r["runtime_source"] == "imdb"),
        "director from IMDb fallback": sum(1 for r in rows_full if r["director_source"] == "imdb"),
        "writers from IMDb fallback": sum(1 for r in rows_full if r["writers_source"] == "imdb"),
        "actors from Wikidata fallback": sum(1 for r in rows_full if r["actors_source"] == "wikidata"),
    }
    years = [r["year"] for r in rows_full if r["year"] != ""]
    report = {
        "retrieval_date": args.date, "candidates": len(candidates), "films": n,
        "year_range": [min(years), max(years)] if years else None,
        "excluded_by_reason": excl, "missing_per_field": missing, "other_counts": extra,
        "imdb_file_dates": {f: time.strftime("%Y-%m-%d", time.localtime((raw / "imdb" / f).stat().st_mtime))
                            for f in IMDB_FILES if (raw / "imdb" / f).exists()},
        "run_seconds": round(time.time() - t0),
    }
    (out / "coverage_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    lines = [f"# Coverage report ({args.date})", "",
             f"Candidates from the Wikidata index query: {len(candidates)}  ",
             f"Films kept by the index rule: {n} (years {report['year_range'][0]}–{report['year_range'][1]})", "",
             "## Excluded candidates", "", "| Reason | Count |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in sorted(excl.items(), key=lambda kv: -kv[1])]
    lines += ["", "## Missing values in danish_movies.csv", "", "| Field | Missing | Present |", "|---|---|---|"]
    lines += [f"| {k} | {v} | {n - v} ({100 * (n - v) / n:.1f}%) |" for k, v in missing.items()]
    lines += ["", "## Sources and fallbacks", "", "| | Films |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in extra.items()]
    (out / "coverage_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    log(f"Done: {n} films -> {out / 'danish_movies.csv'} in {report['run_seconds']} s")


if __name__ == "__main__":
    main()
