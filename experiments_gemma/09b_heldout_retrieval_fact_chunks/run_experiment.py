"""Experiment 09b: retrieval on the 12 threshold-tuning queries vs held-out title queries.

Uses the running api container's store (chunks.sqlite, 14,664 fact-level chunks) and
the same retrieval path as the running app: OpenAIEmbeddings with the
search_query: prefix, then the same scoring as app.store.nearest (cosine,
min_score=0.63, at most 10). Does not call /ask or the llama service. Does not
modify the store or app code.

Set T: the 12 search strings from tests/test_film_queries.py.

Set H: one query per unique title in data/danish_movies.csv that is not a title
in tests/fixtures/ten_films.csv. The query is the title string, the same form
as the Jagten test in test_film_queries.py.
"""
import csv
import json
import os
import re
import sqlite3
import time
from collections import Counter
from datetime import datetime, timezone
from os import environ

from langchain_openai import OpenAIEmbeddings

from app.store import cosine

DATA = os.environ.get("DATA", "/app/data/danish_movies.csv")
TEN = os.environ.get("TEN_FILMS", "/tmp/filmexp09/ten_films.csv")
CHUNKS = os.environ.get("CHUNKS", "/app/chunks.sqlite")
CASES = os.environ.get("CASES", "cases.jsonl")
RESULTS = os.environ.get("RESULTS", "results.json")
MIN_SCORE = 0.63
TOP_K = 10

t0 = time.time()

def open_rows(path):
    with open(path, encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))

all_rows = open_rows(DATA)
ten_rows = open_rows(TEN)
assert len(all_rows) == 886, len(all_rows)
assert len(ten_rows) == 10, len(ten_rows)

def year_int(row):
    y = row.get("year")
    if y is None or str(y).strip() == "":
        return None
    return int(float(y))

def film_key(row):
    return (row["title"], year_int(row))

ten_keys = {film_key(r) for r in ten_rows}
ten_titles = {r["title"] for r in ten_rows}

films_by_title = {}
for r in all_rows:
    films_by_title.setdefault(r["title"], []).append({
        "title": r["title"],
        "year": year_int(r),
        "director": (r.get("director") or "").strip(),
        "in_ten_fixture": film_key(r) in ten_keys,
    })

TUNING_QUERIES = [
    {"id": "jagten", "query": "Jagten", "test_name": "test_jagten_comes_back_first",
     "expected_rule": "title equals Jagten"},
    {"id": "mads_mikkelsen", "query": "Mads Mikkelsen", "test_name": "test_mads_mikkelsen_returns_the_films_that_credit_him",
     "expected_rule": "Mads Mikkelsen in actors or plot"},
    {"id": "thomas_vinterberg", "query": "Thomas Vinterberg", "test_name": "test_thomas_vinterberg_returns_the_films_he_directed",
     "expected_rule": "director field equals Thomas Vinterberg"},
    {"id": "tobias_lindholm", "query": "Tobias Lindholm", "test_name": "test_tobias_lindholm_ranks_above_the_other_vinterberg_film",
     "expected_rule": "Tobias Lindholm in writers"},
    {"id": "lucas", "query": "Lucas", "test_name": "test_lucas_puts_the_credited_film_first",
     "expected_rule": "Lucas in actors"},
    {"id": "year_1987", "query": "1987", "test_name": "test_1987_returns_the_films_from_that_year",
     "expected_rule": "year equals 1987"},
    {"id": "oscar", "query": "Oscar", "test_name": "test_oscar_returns_the_films_whose_plot_mentions_it",
     "expected_rule": "Oscar in plot"},
    {"id": "lars_von_trier", "query": "Lars von Trier", "test_name": "test_lars_von_trier_returns_only_rows_that_name_him",
     "expected_rule": "Lars von Trier appears in any CSV field"},
    {"id": "ulrich_thomsen", "query": "Ulrich Thomsen", "test_name": "test_ulrich_thomsen_did_not_participate_in_jagten",
     "expected_rule": "Ulrich Thomsen in actors or plot"},
    {"id": "who_did_not_participate_in_jagten", "query": "which famous actor did not participate in Jagten",
     "test_name": "test_who_did_not_participate_in_jagten",
     "expected_rule": "none; the test only asserts that Jagten is not retrieved"},
    {"id": "mogens_rukov", "query": "Mogens Rukov", "test_name": "test_mogens_rukov_did_not_write_jagten",
     "expected_rule": "Mogens Rukov in writers or plot"},
    {"id": "year_1988", "query": "1988", "test_name": "test_1988_is_not_the_year_of_these_films",
     "expected_rule": "year equals 1988"},
]

def field_join(row):
    return " ".join("" if v is None else str(v) for v in row.values())

def expected_films(rule_id):
    out = []
    for r in all_rows:
        actors = r.get("actors") or ""
        plot = r.get("plot") or ""
        writers = r.get("writers") or ""
        director = (r.get("director") or "").strip()
        ok = False
        if rule_id == "jagten":
            ok = r["title"] == "Jagten"
        elif rule_id == "mads_mikkelsen":
            ok = "Mads Mikkelsen" in actors or "Mads Mikkelsen" in plot
        elif rule_id == "thomas_vinterberg":
            ok = director == "Thomas Vinterberg"
        elif rule_id == "tobias_lindholm":
            ok = "Tobias Lindholm" in writers
        elif rule_id == "lucas":
            ok = "Lucas" in actors
        elif rule_id == "year_1987":
            ok = year_int(r) == 1987
        elif rule_id == "oscar":
            ok = "Oscar" in plot
        elif rule_id == "lars_von_trier":
            ok = "Lars von Trier" in field_join(r)
        elif rule_id == "ulrich_thomsen":
            ok = "Ulrich Thomsen" in actors or "Ulrich Thomsen" in plot
        elif rule_id == "who_did_not_participate_in_jagten":
            ok = False
        elif rule_id == "mogens_rukov":
            ok = "Mogens Rukov" in writers or "Mogens Rukov" in plot
        elif rule_id == "year_1988":
            ok = year_int(r) == 1988
        else:
            raise SystemExit("unknown rule " + rule_id)
        if ok:
            out.append({"title": r["title"], "year": year_int(r), "in_ten_fixture": film_key(r) in ten_keys})
    return out

heldout_titles = sorted(t for t in films_by_title if t not in ten_titles)

db = sqlite3.connect("file:" + CHUNKS + "?mode=ro", uri=True)
chunk_rows = list(db.execute("select text, embedding from chunks"))
n_chunks = len(chunk_rows)
assert n_chunks == 14664, n_chunks
parsed = [(text, json.loads(raw)) for text, raw in chunk_rows]
assert parsed[0][0].startswith("Jagten (2012)"), parsed[0][0][:80]

embeddings = OpenAIEmbeddings(
    model="local",
    api_key="local",
    base_url=environ["EMBED_BASE_URL"],
    check_embedding_ctx_length=False,
)

def retrieve(question):
    vector = embeddings.embed_query("search_query: " + question)
    scored = [{"score": cosine(vector, emb), "text": text} for text, emb in parsed]
    scored = [item for item in scored if item["score"] >= MIN_SCORE]
    scored.sort(key=lambda item: item["score"], reverse=True)
    return scored[:TOP_K]

CHUNK_TY_RE = re.compile(r"^(.*?) \((\d{4})")

def chunk_title_year(text):
    m = CHUNK_TY_RE.match(text or "")
    if not m:
        return None, None
    return m.group(1), int(m.group(2))

def retrieved_films_of(sources):
    films, seen = [], set()
    for s in sources:
        t, y = chunk_title_year(s.get("text") or "")
        k = (t, y)
        if t and k not in seen:
            seen.add(k)
            films.append({"title": t, "year": y})
    return films

questions = []
for item in TUNING_QUERIES:
    questions.append({
        "kind": "tuning",
        "id": item["id"],
        "query": item["query"],
        "test_name": item["test_name"],
        "expected_rule": item["expected_rule"],
        "expected_films": expected_films(item["id"]),
    })
for title in heldout_titles:
    questions.append({
        "kind": "heldout_title",
        "id": "title:" + title,
        "query": title,
        "title": title,
        "films_with_title": films_by_title[title],
        "n_films_with_title": len(films_by_title[title]),
    })

cases = [json.loads(l) for l in open(CASES, encoding="utf-8")] if os.path.exists(CASES) else []
done = {(c["kind"], c["id"]) for c in cases}
print(
    "n_chunks", n_chunks,
    "n_ten_titles", len(ten_titles),
    "n_unique_titles", len(films_by_title),
    "n_heldout_titles", len(heldout_titles),
    "n_questions", len(questions),
    "already", len(cases),
    flush=True,
)

for item in questions:
    key_q = (item["kind"], item["id"])
    if key_q in done:
        continue
    t_call = time.time()
    sources = retrieve(item["query"])
    call_s = round(time.time() - t_call, 3)
    retrieved_films = retrieved_films_of(sources)
    scores = [round(s["score"], 4) for s in sources]
    top1 = retrieved_films[0] if retrieved_films else None
    case = {
        "kind": item["kind"],
        "id": item["id"],
        "query": item["query"],
        "n_retrieved": len(sources),
        "retrieved": [{"score": round(s["score"], 4), "text": s["text"]} for s in sources],
        "retrieved_films": retrieved_films,
        "top1_title": None if top1 is None else top1["title"],
        "top1_year": None if top1 is None else top1["year"],
        "top1_score": None if not scores else scores[0],
        "all_scores": scores,
        "call_seconds": call_s,
    }
    if item["kind"] == "tuning":
        expected = item["expected_films"]
        expected_keys = {(f["title"], f["year"]) for f in expected}
        retrieved_keys = {(f["title"], f["year"]) for f in retrieved_films}
        case.update({
            "test_name": item["test_name"],
            "expected_rule": item["expected_rule"],
            "expected_films": expected,
            "n_expected_in_full_csv": len(expected),
            "n_expected_retrieved": len(expected_keys & retrieved_keys),
            "n_retrieved_not_expected": len(retrieved_keys - expected_keys),
            "expected_retrieved": [f for f in retrieved_films if (f["title"], f["year"]) in expected_keys],
            "expected_missing": [f for f in expected if (f["title"], f["year"]) not in retrieved_keys],
            "retrieved_not_expected": [f for f in retrieved_films if (f["title"], f["year"]) not in expected_keys],
            "jagten_retrieved": any(f["title"] == "Jagten" for f in retrieved_films),
            "top1_in_expected": (
                False if top1 is None or not expected_keys
                else (top1["title"], top1["year"]) in expected_keys
            ),
        })
    else:
        title = item["title"]
        group = item["films_with_title"]
        group_years = [f["year"] for f in group]
        same = [f for f in retrieved_films if f["title"] == title]
        case.update({
            "title": title,
            "n_films_with_title": item["n_films_with_title"],
            "films_with_title": group,
            "n_same_title_retrieved": len(same),
            "same_title_years_retrieved": [f["year"] for f in same],
            "all_versions_retrieved": all(y in [f["year"] for f in same] for y in group_years),
            "asked_title_retrieved": len(same) > 0,
            "top1_is_asked_title": (top1 is not None and top1["title"] == title),
            "top1_is_asked_title_and_year": (
                top1 is not None
                and top1["title"] == title
                and item["n_films_with_title"] == 1
                and top1["year"] == group[0]["year"]
            ),
        })
    cases.append(case)
    with open(CASES, "a", encoding="utf-8") as f:
        f.write(json.dumps(case, ensure_ascii=False) + "\n")
    print(
        len(cases),
        item["kind"],
        item["query"][:80],
        "n", case["n_retrieved"],
        "top1", case.get("top1_title"),
        case.get("top1_score"),
        round(time.time() - t0),
        flush=True,
    )

def score_stats(rows):
    all_s = [s for c in rows for s in c["all_scores"]]
    top1 = [c["top1_score"] for c in rows if c["top1_score"] is not None]
    counts = [c["n_retrieved"] for c in rows]
    n = len(rows)
    return {
        "n_questions": n,
        "no_chunks_retrieved": sum(1 for c in rows if c["n_retrieved"] == 0),
        "retrieved_chunk_count_min": (min(counts) if counts else None),
        "retrieved_chunk_count_max": (max(counts) if counts else None),
        "retrieved_chunk_count_mean": (round(sum(counts) / n, 2) if n else None),
        "chunk_count_histogram": dict(sorted(Counter(counts).items())),
        "top1_score_min": (min(top1) if top1 else None),
        "top1_score_max": (max(top1) if top1 else None),
        "all_scores_min": (min(all_s) if all_s else None),
        "all_scores_max": (max(all_s) if all_s else None),
    }

tuning = [c for c in cases if c["kind"] == "tuning"]
held = [c for c in cases if c["kind"] == "heldout_title"]
held_unique = [c for c in held if c["n_films_with_title"] == 1]
held_multi = [c for c in held if c["n_films_with_title"] > 1]

def held_summary(rows):
    base = score_stats(rows)
    n = len(rows)
    if n == 0:
        return base
    base.update({
        "asked_title_retrieved": sum(1 for c in rows if c["asked_title_retrieved"]),
        "all_versions_retrieved": sum(1 for c in rows if c["all_versions_retrieved"]),
        "top1_is_asked_title": sum(1 for c in rows if c["top1_is_asked_title"]),
        "top1_is_asked_title_and_year": sum(1 for c in rows if c["top1_is_asked_title_and_year"]),
    })
    return base

tuning_out = []
for c in tuning:
    tuning_out.append({
        "id": c["id"],
        "query": c["query"],
        "test_name": c["test_name"],
        "n_retrieved": c["n_retrieved"],
        "n_expected_in_full_csv": c["n_expected_in_full_csv"],
        "n_expected_retrieved": c["n_expected_retrieved"],
        "n_retrieved_not_expected": c["n_retrieved_not_expected"],
        "top1_title": c["top1_title"],
        "top1_year": c["top1_year"],
        "top1_score": c["top1_score"],
        "top1_in_expected": c["top1_in_expected"],
        "jagten_retrieved": c["jagten_retrieved"],
        "retrieved_films": c["retrieved_films"],
        "expected_missing": c["expected_missing"],
        "retrieved_not_expected": c["retrieved_not_expected"],
    })

out = {
    "run_at_utc": datetime.now(timezone.utc).isoformat(),
    "n_chunks_in_store": n_chunks,
    "min_score": MIN_SCORE,
    "top_k": TOP_K,
    "n_csv_films": len(all_rows),
    "n_ten_fixture_films": len(ten_rows),
    "ten_fixture_titles": sorted(ten_titles),
    "n_unique_titles_in_csv": len(films_by_title),
    "n_heldout_titles": len(heldout_titles),
    "n_questions": len(cases),
    "embeddings_parsed_once": True,
    "used_app_store_cosine_and_nearest_rule": True,
    "called_ask": False,
    "called_llama": False,
    "store_modified": False,
    "tuning_queries": tuning_out,
    "summary_tuning": score_stats(tuning),
    "summary_heldout_all": held_summary(held),
    "summary_heldout_unique_title": held_summary(held_unique),
    "summary_heldout_multi_title": held_summary(held_multi),
    "seconds_this_invocation": round(time.time() - t0, 1),
}
json.dump(out, open(RESULTS, "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print(json.dumps({
    "n_questions": len(cases),
    "summary_tuning": out["summary_tuning"],
    "summary_heldout_all": out["summary_heldout_all"],
    "summary_heldout_unique_title": out["summary_heldout_unique_title"],
    "summary_heldout_multi_title": out["summary_heldout_multi_title"],
    "seconds_this_invocation": out["seconds_this_invocation"],
}, ensure_ascii=False, indent=2), flush=True)
print("wrote", RESULTS, flush=True)
