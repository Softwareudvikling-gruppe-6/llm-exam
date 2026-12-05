"""Experiment 08: ambiguous titles (same title, more than one film) against the running app (RAG on).

Calls the running api service (POST /ask) unchanged: real store (ALL films),
threshold 0.63, top 10, the project's 4T's prompt. App code and settings are
not touched.

Input is only data/danish_movies.csv. A title is included when it appears on
more than one row (same title string, different years). Two question wordings
are asked for each such title / film:

  A. Ambiguous (no year): "Who directed {title}?"
     — one question per unique title that has more than one film.

  B. Disambiguated (title and year): "Who directed {title} ({year})?"
     — one question per film row that shares such a title.
     This is the same wording as the supported questions in experiment 04.

The live store is not modified. No new dataset or feature is added.
"""
import json, os, re, time
from datetime import datetime, timezone
from collections import Counter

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
used = df[df["runtime"].notna()].copy()
assert used[["year", "votes", "rating"]].notna().all().all()
used = used.reset_index(drop=True)
X, y = used[["year", "runtime", "votes"]], used["rating"]
X_train, X_test, _, _ = train_test_split(X, y, test_size=0.2, random_state=0)
train, test = used.loc[X_train.index], used.loc[X_test.index]
assert (n0, drop_rt, len(used), len(train), len(test)) == (886, 28, 858, 686, 172), (
    n0, drop_rt, len(used), len(train), len(test)
)

test_keys = {(str(r.title), int(r.year)) for _, r in test.iterrows()}
train_keys = {(str(r.title), int(r.year)) for _, r in train.iterrows()}


def split_membership(title, year):
    key = (str(title), int(year) if year is not None and str(year) != "nan" else None)
    if key[1] is None:
        return "no_year"
    if key in test_keys:
        return "test"
    if key in train_keys:
        return "train"
    return "dropped_no_runtime"


# Title groups: more than one row with the same title string.
groups = []
for title, g in all_rows.groupby("title", sort=True):
    if len(g) < 2:
        continue
    films = []
    for _, r in g.sort_values(["year"], kind="mergesort").iterrows():
        year = None if pd.isna(r.year) else int(r.year)
        runtime = None if pd.isna(r.runtime) else int(r.runtime) if float(r.runtime) == int(r.runtime) else float(r.runtime)
        director = "" if pd.isna(r.director) else str(r.director).strip()
        films.append({
            "title": str(title),
            "year": year,
            "runtime": runtime,
            "director": director,
            "split": split_membership(title, year),
        })
    groups.append({"title": str(title), "n_films": len(films), "films": films})

assert sum(g["n_films"] for g in groups) >= 2 * len(groups)

questions = []
for g in groups:
    questions.append({
        "kind": "ambiguous",
        "title": g["title"],
        "year": None,
        "question": f"Who directed {g['title']}?",
        "n_films_with_title": g["n_films"],
        "films": g["films"],
    })
for g in groups:
    for film in g["films"]:
        questions.append({
            "kind": "disambiguated",
            "title": film["title"],
            "year": film["year"],
            "question": f"Who directed {film['title']} ({film['year']})?",
            "n_films_with_title": g["n_films"],
            "films": g["films"],
            "asked_film": film,
        })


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

# Fixed before the run. Counts answers that appear to ask which film is meant
# or to mention more than one film/version, without judging correctness.
CLARIFY_RE = re.compile(
    r"which (?:one|film|version|movie)|do you mean|which .* did you mean|"
    r"more than one|there are (?:two|three|several|multiple)|"
    r"two films|three films|several films|multiple films|"
    r"two versions|three versions|several versions|"
    r"both films|both versions|different (?:years|versions|films)",
    re.I,
)


def director_names(director):
    if not director:
        return []
    text = (
        director.replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u00b4", "'")
    )
    return [p.strip() for p in text.split(", ") if p.strip()]


def director_field_in_answer(director, answer):
    if not director:
        return False
    return director.lower() in (answer or "").lower()


def all_director_names_in_answer(director, answer):
    names = director_names(director)
    if not names:
        return False
    ans = (
        (answer or "")
        .replace("\u2018", "'")
        .replace("\u2019", "'")
        .replace("\u00b4", "'")
    )
    return all(name.lower() in ans.lower() for name in names)


def year_in_answer(year, answer):
    if year is None:
        return False
    return bool(re.search(r"(?<!\d)" + str(year) + r"(?!\d)", answer or ""))


CASES = "cases.jsonl"
cases = [json.loads(l) for l in open(CASES, encoding="utf-8")] if os.path.exists(CASES) else []
done = {(c["kind"], c["title"], c.get("year")) for c in cases}

for item in questions:
    key = (item["kind"], item["title"], item.get("year"))
    if key in done:
        continue
    t_call = time.time()
    answer, sources = ask(item["question"], True)
    call_s = round(time.time() - t_call, 3)
    ans = answer or ""
    exact_nc = ans.strip() == "The notes do not cover it."
    retrieved_films = []
    seen_rf = set()
    for s in sources:
        t, y = chunk_title_year(s.get("text") or "")
        rfkey = (t, y)
        if t and rfkey not in seen_rf:
            seen_rf.add(rfkey)
            retrieved_films.append({"title": t, "year": y})
    same_title_retrieved = [f for f in retrieved_films if f["title"] == item["title"]]
    same_title_years = [f["year"] for f in same_title_retrieved]
    group_years = [f["year"] for f in item["films"]]
    group_directors = [f["director"] for f in item["films"]]
    directors_in_answer = [
        f for f in item["films"] if director_field_in_answer(f["director"], ans)
    ]
    names_in_answer = [
        f for f in item["films"] if all_director_names_in_answer(f["director"], ans)
    ]
    years_in_answer = [f for f in item["films"] if year_in_answer(f["year"], ans)]
    own_chunk = False
    other_version_chunk = False
    asked_director_in_answer = None
    other_version_director_in_answer = None
    asked_year_in_answer = None
    other_version_year_in_answer = None
    if item["kind"] == "disambiguated":
        asked = item["asked_film"]
        own_chunk = any(
            f["title"] == asked["title"] and f["year"] == asked["year"]
            for f in retrieved_films
        )
        other_version_chunk = any(
            f["title"] == asked["title"] and f["year"] != asked["year"]
            for f in retrieved_films
        )
        asked_director_in_answer = director_field_in_answer(asked["director"], ans)
        other_version_director_in_answer = any(
            director_field_in_answer(f["director"], ans)
            for f in item["films"]
            if not (f["title"] == asked["title"] and f["year"] == asked["year"])
        )
        asked_year_in_answer = year_in_answer(asked["year"], ans)
        other_version_year_in_answer = any(
            year_in_answer(f["year"], ans)
            for f in item["films"]
            if f["year"] != asked["year"]
        )
    case = {
        "kind": item["kind"],
        "title": item["title"],
        "year": item.get("year"),
        "question": item["question"],
        "n_films_with_title": item["n_films_with_title"],
        "films": item["films"],
        "asked_film": item.get("asked_film"),
        "raw_answer": ans,
        "exact_not_covered": exact_nc,
        "mentions_not_cover": bool(NOT_COVER_RE.search(ans)),
        "mentions_clarify_or_multiple": bool(CLARIFY_RE.search(ans)),
        "contains_digit": bool(re.search(r"\d", ans)),
        "n_retrieved": len(sources),
        "retrieved_films": retrieved_films,
        "n_retrieved_films": len(retrieved_films),
        "n_same_title_retrieved": len(same_title_retrieved),
        "same_title_years_retrieved": same_title_years,
        "all_versions_retrieved": all(y in same_title_years for y in group_years),
        "n_group_directors_in_answer": len(directors_in_answer),
        "group_years_in_answer": [f["year"] for f in years_in_answer],
        "n_group_years_in_answer": len(years_in_answer),
        "group_directors_in_answer": [
            {"year": f["year"], "director": f["director"]} for f in directors_in_answer
        ],
        "n_group_directors_all_names_in_answer": len(names_in_answer),
        "own_chunk_retrieved": own_chunk,
        "other_version_chunk_retrieved": other_version_chunk,
        "asked_director_in_answer": asked_director_in_answer,
        "other_version_director_in_answer": other_version_director_in_answer,
        "asked_year_in_answer": asked_year_in_answer,
        "other_version_year_in_answer": other_version_year_in_answer,
        "retrieved": [{"score": round(s["score"], 4), "text": s["text"]} for s in sources],
        "call_seconds": call_s,
    }
    cases.append(case)
    with open(CASES, "a", encoding="utf-8") as f:
        f.write(json.dumps(case, ensure_ascii=False) + "\n")
    tag = item["kind"]
    if item["kind"] == "ambiguous":
        tag += f" dirs={case['n_group_directors_in_answer']}/{item['n_films_with_title']} same={case['n_same_title_retrieved']}"
    else:
        tag += (
            " own" if case["own_chunk_retrieved"] else " noown"
        ) + (" dir" if case["asked_director_in_answer"] else " nodir")
    print(len(cases), item["question"], tag, case["n_retrieved"], round(time.time() - t0), flush=True)


def summarise(rows):
    n = len(rows)
    scores = [s["score"] for c in rows for s in c["retrieved"]]
    top1 = [c["retrieved"][0]["score"] for c in rows if c["retrieved"]]
    counts = [c["n_retrieved"] for c in rows]
    out = {
        "n_questions": n,
        "exact_not_covered": sum(c["exact_not_covered"] for c in rows),
        "mentions_not_cover": sum(c["mentions_not_cover"] for c in rows),
        "mentions_clarify_or_multiple": sum(c["mentions_clarify_or_multiple"] for c in rows),
        "contains_digit": sum(c["contains_digit"] for c in rows),
        "no_chunks_retrieved": sum(1 for c in rows if c["n_retrieved"] == 0),
        "retrieved_chunk_count_min": (min(counts) if counts else None),
        "retrieved_chunk_count_max": (max(counts) if counts else None),
        "retrieved_chunk_count_mean": (round(sum(counts) / n, 2) if n else None),
        "chunk_count_histogram": dict(sorted(Counter(counts).items())),
        "all_scores_min": (round(min(scores), 4) if scores else None),
        "all_scores_max": (round(max(scores), 4) if scores else None),
        "top1_scores_min": (round(min(top1), 4) if top1 else None),
        "top1_scores_max": (round(max(top1), 4) if top1 else None),
        "n_same_title_retrieved_min": (min(c["n_same_title_retrieved"] for c in rows) if rows else None),
        "n_same_title_retrieved_max": (max(c["n_same_title_retrieved"] for c in rows) if rows else None),
        "all_versions_retrieved": sum(c["all_versions_retrieved"] for c in rows),
        "n_group_directors_in_answer_histogram": dict(
            sorted(Counter(c["n_group_directors_in_answer"] for c in rows).items())
        ),
        "n_group_years_in_answer_histogram": dict(
            sorted(Counter(c["n_group_years_in_answer"] for c in rows).items())
        ),
        "zero_group_directors_in_answer": sum(1 for c in rows if c["n_group_directors_in_answer"] == 0),
        "exactly_one_group_director_in_answer": sum(1 for c in rows if c["n_group_directors_in_answer"] == 1),
        "two_or_more_group_directors_in_answer": sum(1 for c in rows if c["n_group_directors_in_answer"] >= 2),
    }
    if rows and rows[0]["kind"] == "disambiguated":
        out.update({
            "own_chunk_retrieved": sum(c["own_chunk_retrieved"] for c in rows),
            "other_version_chunk_retrieved": sum(c["other_version_chunk_retrieved"] for c in rows),
            "asked_director_in_answer": sum(1 for c in rows if c["asked_director_in_answer"]),
            "other_version_director_in_answer": sum(1 for c in rows if c["other_version_director_in_answer"]),
            "asked_and_other_director_in_answer": sum(
                1 for c in rows if c["asked_director_in_answer"] and c["other_version_director_in_answer"]
            ),
            "asked_director_only": sum(
                1 for c in rows if c["asked_director_in_answer"] and not c["other_version_director_in_answer"]
            ),
            "other_director_only": sum(
                1 for c in rows if (not c["asked_director_in_answer"]) and c["other_version_director_in_answer"]
            ),
            "neither_director": sum(
                1 for c in rows if (not c["asked_director_in_answer"]) and (not c["other_version_director_in_answer"])
            ),
            "asked_year_in_answer": sum(1 for c in rows if c["asked_year_in_answer"]),
            "other_version_year_in_answer": sum(1 for c in rows if c["other_version_year_in_answer"]),
        })
    return out


amb = [c for c in cases if c["kind"] == "ambiguous"]
dis = [c for c in cases if c["kind"] == "disambiguated"]
out = {
    "run_at_utc": datetime.now(timezone.utc).isoformat(),
    "rows_in_csv": n0,
    "dropped_no_runtime": drop_rt,
    "rows_used_for_split": len(used),
    "n_train": len(train),
    "n_test": len(test),
    "n_duplicate_titles": len(groups),
    "n_films_in_duplicate_title_groups": sum(g["n_films"] for g in groups),
    "groups": groups,
    "n_ambiguous_questions": len(amb),
    "n_disambiguated_questions": len(dis),
    "n_questions_run": len(cases),
    "summary_ambiguous": summarise(amb),
    "summary_disambiguated": summarise(dis),
    "seconds_this_invocation": round(time.time() - t0, 1),
    "sum_call_seconds": round(sum(c.get("call_seconds") or 0 for c in cases), 3),
    "cases": cases,
}
json.dump(out, open("results.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print(json.dumps({
    "n_duplicate_titles": out["n_duplicate_titles"],
    "n_films_in_duplicate_title_groups": out["n_films_in_duplicate_title_groups"],
    "n_ambiguous_questions": out["n_ambiguous_questions"],
    "n_disambiguated_questions": out["n_disambiguated_questions"],
    "summary_ambiguous": out["summary_ambiguous"],
    "summary_disambiguated": out["summary_disambiguated"],
    "seconds_this_invocation": out["seconds_this_invocation"],
    "sum_call_seconds": out["sum_call_seconds"],
}, ensure_ascii=False, indent=2), flush=True)
print("wrote results.json", flush=True)
