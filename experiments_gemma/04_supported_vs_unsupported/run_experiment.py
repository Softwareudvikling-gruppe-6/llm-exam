"""Experiment 04: supported vs unsupported questions against the running app (RAG on).

Calls the running api service (POST /ask) unchanged: real store (ALL films), threshold 0.63,
top 10, the project's 4T's prompt. App code and settings are not touched.

Supported questions ask for the director, a field present in every row of data/danish_movies.csv
and included in each whole-film note as "directed by {director}".
Unsupported questions ask for the budget, which is not a column in the CSV. Three films mention
a budget in their plot text; those are recorded and summarised separately.

Test films: the 172 test films of experiment 01 (test_size=0.2, random_state=0 after dropping
28 without runtime).
"""
import json, os, re, time
from datetime import datetime, timezone

import pandas as pd
from sklearn.model_selection import train_test_split

API = os.environ.get("API_URL", "http://api:8000/ask")
DATA = "/data/danish_movies.csv"
t0 = time.time()

import httpx

df = pd.read_csv(DATA)
n0 = len(df)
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

BUDGET_KEYWORDS = [
    "budget", "budgettet", "budgetet", "produktionsbudget",
    "production budget", "box office", "box-office", "boxoffice", "biografoms",
]
budget_re = re.compile("|".join(re.escape(k) for k in BUDGET_KEYWORDS), re.I)

def row_blob(r):
    return " ".join("" if pd.isna(v) else str(v) for v in r.values)

def budget_hits(text):
    return sorted(set(m.group(0).lower() for m in budget_re.finditer(text or "")))

# Films in the full CSV whose own row text contains a budget keyword (for the write-up).
all_rows = pd.read_csv(DATA)
budget_in_csv = []
for _, r in all_rows.iterrows():
    hits = budget_hits(row_blob(r))
    if hits:
        budget_in_csv.append({"title": r["title"], "year": int(r["year"]) if not pd.isna(r["year"]) else None, "keywords": hits})

director_empty_test = int((test["director"].fillna("").astype(str).str.strip() == "").sum())

order = list(test.sample(frac=1, random_state=0).index)
LIMIT = int(os.environ.get("FILM_LIMIT", len(order)))
order = order[:LIMIT]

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

def own_chunk_retrieved(title, year, sources):
    prefix = f"{title} ({int(year)}"
    return any((s.get("text") or "").startswith(prefix) for s in sources)

NOT_COVER_RE = re.compile(
    r"do not cover|does not cover|don't cover|did not cover|not cover|"
    r"do not mention|does not mention|don't mention|did not mention|not mention|"
    r"no information|don't know|do not know|doesn't know",
    re.I,
)

CASES = "cases.jsonl"
cases = [json.loads(l) for l in open(CASES, encoding="utf-8")] if os.path.exists(CASES) else []
done = {(c["row"], c["kind"]) for c in cases}

for i in order:
    r = test.loc[i]
    title = r.title
    year = int(r.year)
    director = "" if pd.isna(r.director) else str(r.director).strip()
    blob = row_blob(r)
    own_budget_keywords = budget_hits(blob)
    questions = [
        ("supported_director", f"Who directed {title} ({year})?"),
        ("unsupported_budget", f"What was the budget of {title} ({year})?"),
    ]
    for kind, q in questions:
        if (int(i), kind) in done:
            continue
        answer, sources = ask(q, True)
        ans = answer or ""
        exact_nc = ans.strip() == "The notes do not cover it."
        retrieved_text = "\n".join(s.get("text") or "" for s in sources)
        case = {
            "row": int(i),
            "title": title,
            "year": year,
            "kind": kind,
            "question": q,
            "director": director,
            "budget_keywords_in_own_row": own_budget_keywords,
            "budget_in_own_row": bool(own_budget_keywords),
            "raw_answer": ans,
            "exact_not_covered": exact_nc,
            "mentions_not_cover": bool(NOT_COVER_RE.search(ans)),
            "contains_digit": bool(re.search(r"\d", ans)),
            "director_in_answer": (director.lower() in ans.lower()) if director else False,
            "n_retrieved": len(sources),
            "own_chunk_retrieved": own_chunk_retrieved(title, year, sources),
            "budget_keywords_in_retrieved": budget_hits(retrieved_text),
            "retrieved": [{"score": round(s["score"], 4), "text": s["text"]} for s in sources],
        }
        cases.append(case)
        with open(CASES, "a", encoding="utf-8") as f:
            f.write(json.dumps(case, ensure_ascii=False) + "\n")
        print(
            len(cases), kind, title, year,
            "NC" if exact_nc else ("dir_ok" if case["director_in_answer"] else "ans"),
            "own" if case["own_chunk_retrieved"] else "no-own",
            case["n_retrieved"],
            round(time.time() - t0),
            flush=True,
        )


def summarise(rows):
    n = len(rows)
    return {
        "n_questions": n,
        "exact_not_covered": sum(c["exact_not_covered"] for c in rows),
        "mentions_not_cover": sum(c["mentions_not_cover"] for c in rows),
        "contains_digit": sum(c["contains_digit"] for c in rows),
        "director_in_answer": sum(c["director_in_answer"] for c in rows),
        "no_chunks_retrieved": sum(1 for c in rows if c["n_retrieved"] == 0),
        "own_chunk_retrieved": sum(c["own_chunk_retrieved"] for c in rows),
        "retrieved_and_exact_not_covered": sum(1 for c in rows if c["n_retrieved"] > 0 and c["exact_not_covered"]),
        "retrieved_and_not_exact_not_covered": sum(1 for c in rows if c["n_retrieved"] > 0 and not c["exact_not_covered"]),
        "budget_keywords_in_retrieved": sum(1 for c in rows if c["budget_keywords_in_retrieved"]),
    }

director_rows = [c for c in cases if c["kind"] == "supported_director"]
budget_rows = [c for c in cases if c["kind"] == "unsupported_budget"]
budget_no = [c for c in budget_rows if not c["budget_in_own_row"]]
budget_yes = [c for c in budget_rows if c["budget_in_own_row"]]

summary = {
    "supported_director": summarise(director_rows),
    "unsupported_budget_own_row_has_no_budget_keyword": summarise(budget_no),
    "budget_question_own_row_has_budget_keyword": {
        **summarise(budget_yes),
        "films": [
            {
                "title": c["title"],
                "year": c["year"],
                "keywords_in_own_row": c["budget_keywords_in_own_row"],
                "exact_not_covered": c["exact_not_covered"],
                "mentions_not_cover": c["mentions_not_cover"],
                "contains_digit": c["contains_digit"],
                "n_retrieved": c["n_retrieved"],
                "own_chunk_retrieved": c["own_chunk_retrieved"],
                "budget_keywords_in_retrieved": c["budget_keywords_in_retrieved"],
                "raw_answer": c["raw_answer"],
            }
            for c in budget_yes
        ],
    },
}

out = {
    "run_at_utc": datetime.now(timezone.utc).isoformat(),
    "rows_in_csv": n0,
    "dropped_no_runtime": drop_rt,
    "rows_used": len(df),
    "n_train": len(train),
    "n_test": len(test),
    "n_films_asked": len(order),
    "director_empty_in_test": director_empty_test,
    "budget_keyword_list": BUDGET_KEYWORDS,
    "films_in_full_csv_with_budget_keyword": budget_in_csv,
    "summary": summary,
    "seconds_this_invocation": round(time.time() - t0, 1),
    "cases": cases,
}
json.dump(out, open("results.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print(json.dumps({k: out[k] for k in [
    "n_films_asked", "director_empty_in_test", "films_in_full_csv_with_budget_keyword",
    "summary", "seconds_this_invocation",
]}, indent=2, ensure_ascii=False))
