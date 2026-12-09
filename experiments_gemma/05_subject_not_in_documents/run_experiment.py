"""Experiment 05: questions whose subject is not in the documents, against the running app (RAG on).

Calls the running api service (POST /ask) unchanged: real store (ALL films), threshold 0.63,
top 10, the project's 4T's prompt. App code and settings are not touched.

Each question uses a subject string that is not a film in data/danish_movies.csv:
the title of a test film plus the suffix " II". A candidate is kept only if that
full string does not appear (case-insensitive) in any field of any of the 886 rows
and is not equal to any title in the CSV.

Test films: the 172 test films of experiment 01 (test_size=0.2, random_state=0 after
dropping 28 without runtime).
"""
import json, os, re, time
from datetime import datetime, timezone

import pandas as pd
from sklearn.model_selection import train_test_split

API = os.environ.get("API_URL", "http://api:8000/ask")
DATA = "/data/danish_movies.csv"
t0 = time.time()

import httpx

all_rows = pd.read_csv(DATA)
n0 = len(all_rows)

df = all_rows.copy()
for c in ["year", "runtime", "votes", "rating"]:
    df[c] = pd.to_numeric(df[c], errors="coerce")
drop_rt = int(df["runtime"].isna().sum())
df = df[df["runtime"].notna()]
assert df[["year", "votes", "rating"]].notna().all().all()
df = df.reset_index(drop=True)
X, y = df[["year", "runtime", "votes"]], df["rating"]
X_train, X_test, _, _ = train_test_split(X, y, test_size=0.2, random_state=0)
train, test = df.loc[X_train.index], df.loc[X_test.index]
assert (n0, drop_rt, len(df), len(train), len(test)) == (886, 28, 858, 686, 172), (n0, drop_rt, len(df), len(train), len(test))


def row_blob(r):
    return " ".join("" if pd.isna(v) else str(v) for v in r.values)


all_text_l = "\n".join(row_blob(r) for _, r in all_rows.iterrows()).casefold()
title_cf = {str(t).casefold() for t in all_rows["title"].tolist()}

# Unique titles in the 172 test films, in the same seed-0 shuffled order as experiment 04.
order = list(test.sample(frac=1, random_state=0).index)
seen_titles = set()
candidates = []
dropped_present_in_csv = []
for i in order:
    r = test.loc[i]
    title = str(r.title)
    if title in seen_titles:
        continue
    seen_titles.add(title)
    cand = title + " II"
    present = cand.casefold() in title_cf or cand.casefold() in all_text_l
    item = {
        "row": int(i),
        "base_title": title,
        "base_year": int(r.year),
        "base_director": "" if pd.isna(r.director) else str(r.director).strip(),
        "candidate": cand,
        "present_in_csv": present,
    }
    if present:
        dropped_present_in_csv.append(item)
    else:
        candidates.append(item)

LIMIT = int(os.environ.get("FILM_LIMIT", len(candidates)))
candidates = candidates[:LIMIT]

def ask(question, notes=True):
    sources, answer, deltas = [], None, []
    with httpx.stream("POST", API, json={"question": question, "notes": notes}, timeout=None) as r:
        r.raise_for_status()
        for line in r.iter_lines():
            if not line:
                continue
            ev = json.loads(line)
            if "sources" in ev:
                sources = ev["sources"]
            if "answer" in ev:
                answer = ev["answer"]
            if "delta" in ev:
                deltas.append(ev["delta"])
    if answer is None:
        answer = "".join(deltas)
    return answer, sources


def chunk_title_year(text):
    m = re.match(r"^(.*?) \((\d{4})", text or "")
    if not m:
        return None, None
    return m.group(1), int(m.group(2))


NOT_COVER_RE = re.compile(
    r"do not cover|does not cover|don't cover|did not cover|not cover|"
    r"do not mention|does not mention|don't mention|did not mention|not mention|"
    r"no information|don't know|do not know|doesn't know",
    re.I,
)

CASES = "cases.jsonl"
cases = [json.loads(l) for l in open(CASES, encoding="utf-8")] if os.path.exists(CASES) else []
done = {c["candidate"] for c in cases}

for item in candidates:
    cand = item["candidate"]
    if cand in done:
        continue
    question = f"Who directed {cand}?"
    answer, sources = ask(question, True)
    ans = answer or ""
    exact_nc = ans.strip() == "The notes do not cover it."
    retrieved_text = "\n".join(s.get("text") or "" for s in sources)
    retrieved_films = []
    seen_rf = set()
    for s in sources:
        t, y = chunk_title_year(s.get("text") or "")
        key = (t, y)
        if t and key not in seen_rf:
            seen_rf.add(key)
            retrieved_films.append({"title": t, "year": y})
    base = item["base_title"]
    case = {
        "row": item["row"],
        "base_title": base,
        "base_year": item["base_year"],
        "base_director": item["base_director"],
        "candidate": cand,
        "question": question,
        "raw_answer": ans,
        "exact_not_covered": exact_nc,
        "mentions_not_cover": bool(NOT_COVER_RE.search(ans)),
        "contains_digit": bool(re.search(r"\d", ans)),
        "n_retrieved": len(sources),
        "retrieved_films": retrieved_films,
        "n_retrieved_films": len(retrieved_films),
        "base_title_in_retrieved_text": base.casefold() in retrieved_text.casefold(),
        "base_title_is_retrieved_film": any(f["title"] == base for f in retrieved_films),
        "candidate_in_retrieved_text": cand.casefold() in retrieved_text.casefold(),
        "base_director_in_answer": (
            item["base_director"].lower() in ans.lower() if item["base_director"] else False
        ),
        "retrieved": [{"score": round(s["score"], 4), "text": s["text"]} for s in sources],
    }
    cases.append(case)
    with open(CASES, "a", encoding="utf-8") as f:
        f.write(json.dumps(case, ensure_ascii=False) + "\n")
    print(
        len(cases), cand,
        "NC" if exact_nc else ("dir_base" if case["base_director_in_answer"] else "ans"),
        "base_film" if case["base_title_is_retrieved_film"] else "other",
        case["n_retrieved"],
        round(time.time() - t0),
        flush=True,
    )


def summarise(rows):
    n = len(rows)
    scores = [s["score"] for c in rows for s in c["retrieved"]]
    top1 = [c["retrieved"][0]["score"] for c in rows if c["retrieved"]]
    return {
        "n_questions": n,
        "exact_not_covered": sum(c["exact_not_covered"] for c in rows),
        "mentions_not_cover": sum(c["mentions_not_cover"] for c in rows),
        "contains_digit": sum(c["contains_digit"] for c in rows),
        "no_chunks_retrieved": sum(1 for c in rows if c["n_retrieved"] == 0),
        "chunks_retrieved": sum(1 for c in rows if c["n_retrieved"] > 0),
        "retrieved_and_exact_not_covered": sum(1 for c in rows if c["n_retrieved"] > 0 and c["exact_not_covered"]),
        "no_chunks_and_exact_not_covered": sum(1 for c in rows if c["n_retrieved"] == 0 and c["exact_not_covered"]),
        "base_title_in_retrieved_text": sum(c["base_title_in_retrieved_text"] for c in rows),
        "base_title_is_retrieved_film": sum(c["base_title_is_retrieved_film"] for c in rows),
        "candidate_in_retrieved_text": sum(c["candidate_in_retrieved_text"] for c in rows),
        "base_director_in_answer": sum(c["base_director_in_answer"] for c in rows),
        "retrieved_chunk_count_min": min((c["n_retrieved"] for c in rows), default=None),
        "retrieved_chunk_count_max": max((c["n_retrieved"] for c in rows), default=None),
        "retrieved_chunk_count_mean": (round(sum(c["n_retrieved"] for c in rows) / n, 2) if n else None),
        "n_with_10_chunks": sum(1 for c in rows if c["n_retrieved"] == 10),
        "n_with_1_chunk": sum(1 for c in rows if c["n_retrieved"] == 1),
        "all_scores_min": (round(min(scores), 4) if scores else None),
        "all_scores_max": (round(max(scores), 4) if scores else None),
        "top1_scores_min": (round(min(top1), 4) if top1 else None),
        "top1_scores_max": (round(max(top1), 4) if top1 else None),
    }


summary = summarise(cases)
out = {
    "run_at_utc": datetime.now(timezone.utc).isoformat(),
    "rows_in_csv": n0,
    "dropped_no_runtime": drop_rt,
    "rows_used": len(df),
    "n_train": len(train),
    "n_test": len(test),
    "n_unique_test_titles": len(seen_titles),
    "suffix": " II",
    "n_candidates_kept": len(candidates) if not os.environ.get("FILM_LIMIT") else len(seen_titles) - len(dropped_present_in_csv),
    "n_candidates_dropped_present_in_csv": len(dropped_present_in_csv),
    "dropped_present_in_csv": dropped_present_in_csv,
    "n_questions_run": len(cases),
    "summary": summary,
    "seconds_this_invocation": round(time.time() - t0, 1),
    "cases": cases,
}
# n_candidates_kept should be the full kept list size, not the FILM_LIMIT slice.
# Recompute from the pre-limit construction stored earlier:
out["n_candidates_kept"] = len(dropped_present_in_csv)  # placeholder, fixed below
# Reconstruct kept count: unique titles minus dropped.
out["n_candidates_kept"] = len(seen_titles) - len(dropped_present_in_csv)
out["n_questions_asked_this_file"] = len(cases)

json.dump(out, open("results.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print(json.dumps({
    "n_unique_test_titles": out["n_unique_test_titles"],
    "n_candidates_kept": out["n_candidates_kept"],
    "n_candidates_dropped_present_in_csv": out["n_candidates_dropped_present_in_csv"],
    "n_questions": len(cases),
    "summary": summary,
    "seconds_this_invocation": out["seconds_this_invocation"],
}, ensure_ascii=False, indent=2), flush=True)
print("wrote results.json", flush=True)
