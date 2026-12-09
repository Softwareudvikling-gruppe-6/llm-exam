"""Experiment 03: numeric recall questions (runtime, year) — app RAG vs app RAG off vs linear regression.
Calls the running api service (POST /ask) unchanged: real store/chunks (ALL films), threshold 0.63, top 10,
the project's 4T's prompt; notes=false is the 'Use RAG' off path. App code and settings are not touched.
Test films: the 172 test films of experiment 01 (test_size=0.2, random_state=0 after dropping 28 without runtime).
"""
import json, os, random, re, time
from datetime import datetime, timezone

import httpx
import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import train_test_split

API = os.environ.get("API_URL", "http://api:8000/ask")
DATA = "/data/danish_movies.csv"
t0 = time.time()

df = pd.read_csv(DATA)
n0 = len(df)
for c in ["year", "runtime", "votes", "rating"]:
    df[c] = pd.to_numeric(df[c], errors="coerce")
drop_rt = int(df["runtime"].isna().sum())
df = df[df["runtime"].notna()]
assert df[["year", "votes", "rating"]].notna().all().all()
df = df.reset_index(drop=True)
X, y = df[["year", "runtime", "votes"]], df["rating"]
X_train, X_test, _, _ = train_test_split(X, y, test_size=0.2, random_state=0)  # same call as experiment 01
train, test = df.loc[X_train.index], df.loc[X_test.index]
assert (n0, drop_rt, len(df), len(train), len(test)) == (886, 28, 858, 686, 172), (n0, drop_rt, len(df), len(train), len(test))

# Regression (C): trained on the 686 training films only
reg_rt = LinearRegression().fit(train[["year", "votes", "rating"]], train["runtime"])
reg_yr = LinearRegression().fit(train[["runtime", "votes", "rating"]], train["year"])
coefs = {"runtime": {"features": ["year", "votes", "rating"], "coef": list(map(float, reg_rt.coef_)), "intercept": float(reg_rt.intercept_)},
         "year": {"features": ["runtime", "votes", "rating"], "coef": list(map(float, reg_yr.coef_)), "intercept": float(reg_yr.intercept_)}}

TEMPLATES = {"runtime": ["How long is {t}?", "How many minutes is {t}?"],
             "year": ["What year is {t} from?", "When was {t} released?"]}
rng = random.Random(0)
order = test.sample(frac=1, random_state=0).index  # same fixed seed-0 order as 01/02
LIMIT = int(os.environ.get("FILM_LIMIT", len(order)))
order = list(order)[:LIMIT]

def ask(question, notes):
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

def parse(target, text):
    if target == "year":
        m = re.search(r"\b(1[89]\d\d|20\d\d)\b", text)
        return float(m.group(1)) if m else None
    m = re.search(r"(\d+)\s*(?:min|minutes|minutter)\b", text, re.I) or re.search(r"\b(\d+)\b", text)
    return float(m.group(1)) if m else None

CASES = "cases.jsonl"
cases = [json.loads(l) for l in open(CASES, encoding="utf-8")] if os.path.exists(CASES) else []
done = {(c["row"], c["target"], c["method"]) for c in cases}
for i in order:
    r = test.loc[i]
    for target in ["runtime", "year"]:
        template = rng.choice(TEMPLATES[target])  # drawn for every film/target even when resuming => deterministic
        q = template.format(t=r.title)
        truth = float(r[target])
        feats = [float(r[f]) for f in coefs[target]["features"]]
        reg_pred = float((reg_rt if target == "runtime" else reg_yr).predict(pd.DataFrame([feats], columns=coefs[target]["features"]))[0])
        for method, notes in [("app_rag", True), ("app_no_rag", False)]:
            if (int(i), target, method) in done:
                continue
            answer, sources = ask(q, notes)
            not_covered = answer.strip() == "The notes do not cover it."
            val = None if not_covered else parse(target, answer)
            case = {"row": int(i), "title": r.title, "year": int(r.year), "target": target, "method": method, "question": q,
                    "true": truth, "raw_answer": answer, "not_covered": not_covered, "parsed": val,
                    "abs_err": None if val is None else abs(val - truth),
                    "regression_pred": reg_pred, "regression_abs_err": abs(reg_pred - truth),
                    "retrieved": [{"score": round(s["score"], 4), "text": s["text"]} for s in sources]}
            cases.append(case)
            with open(CASES, "a", encoding="utf-8") as f:
                f.write(json.dumps(case, ensure_ascii=False) + "\n")
            print(len(cases), method, target, r.title, truth, val, "NC" if not_covered else "", round(time.time() - t0), flush=True)

def stats(rows, key):
    errs = [c[key] for c in rows if c[key] is not None]
    return {"n_questions": len(rows), "answered_numeric": len(errs), "mae": sum(errs) / len(errs) if errs else None}

summary = {}
for target in ["runtime", "year"]:
    for method in ["app_rag", "app_no_rag"]:
        rows = [c for c in cases if c["target"] == target and c["method"] == method]
        s = stats(rows, "abs_err")
        s["not_covered"] = sum(c["not_covered"] for c in rows)
        s["unparsed"] = sum(1 for c in rows if not c["not_covered"] and c["parsed"] is None)
        s["no_chunks_retrieved"] = sum(1 for c in rows if method == "app_rag" and not c["retrieved"])
        # regression on the SAME questions that this method answered, and on all questions
        ans = [c for c in rows if c["abs_err"] is not None]
        s["regression_mae_same_questions"] = sum(c["regression_abs_err"] for c in ans) / len(ans) if ans else None
        summary[f"{target}/{method}"] = s
    rows = [c for c in cases if c["target"] == target and c["method"] == "app_rag"]
    summary[f"{target}/regression_all"] = {"n_questions": len(rows), "mae": sum(c["regression_abs_err"] for c in rows) / len(rows) if rows else None}
out = {"run_at_utc": datetime.now(timezone.utc).isoformat(), "rows_in_csv": n0, "dropped_no_runtime": drop_rt, "rows_used": len(df),
       "n_train": len(train), "n_test": len(test), "n_films_asked": len(order), "regression": coefs, "summary": summary,
       "seconds_this_invocation": round(time.time() - t0, 1), "cases": cases}
json.dump(out, open("results.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print(json.dumps({k: out[k] for k in ["n_films_asked", "regression", "summary", "seconds_this_invocation"]}, indent=2))
