"""Experiment 01: film rating — linear regression vs. local LLM + RAG (Emil's danish_movies.csv).

Course sources: simple_linear_regression.ipynb (train_test_split test_size=0.2, random_state=0;
LinearRegression), Week3.pdf (train by minimising an error/loss, validate on a test data set),
local_rag.pdf (embed notes, embed query, cosine top-k into the prompt).
Runs in a throwaway container from the llmexam-api image on the compose network, using the
project's own llama (Gemma 3 4B) and embed (nomic-embed-text-v1.5) services.
"""
import json
import math
import re
import time
from datetime import datetime, timezone
from os import environ

import pandas as pd
from sklearn.linear_model import LinearRegression
from sklearn.model_selection import train_test_split
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

DATA = "/data/danish_movies.csv"
FEATURES = ["year", "runtime", "votes"]
TARGET = "rating"
TOP_K = 5
t0 = time.time()

# 1. Data: coerce numerics, drop explicitly, count why
raw = pd.read_csv(DATA)
df = raw.copy()
for c in FEATURES + [TARGET]:
    df[c] = pd.to_numeric(df[c], errors="coerce")
drops = {}
n0 = len(df)
mask = df[TARGET].isna()
drops["missing_rating"] = int(mask.sum())
df = df[~mask]
for c in FEATURES:
    mask = df[c].isna()
    drops[f"missing_{c}"] = int(mask.sum())
    df = df[~mask]
df = df.reset_index(drop=True)
print("rows in csv", n0, "dropped", drops, "used", len(df))

# 2. Split as in the course notebook
X = df[FEATURES]
y = df[TARGET]
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=0)
train = df.loc[X_train.index]
test = df.loc[X_test.index]
assert set(train.index).isdisjoint(test.index)

# 3. Model A: linear regression; trivial baseline: training mean
reg = LinearRegression().fit(X_train, y_train)
reg_pred = reg.predict(X_test)
mean_rating = float(y_train.mean())

# 4. RAG collection: one note per TRAINING film only (title kept out of the text so the
#    LLM gets the same inputs as the regression; title is recorded for reporting)
def features_text(r):
    return f"A Danish film from {int(r.year)}, {int(r.runtime)} minutes long, with {int(r.votes)} IMDb votes"

notes = [(int(i), r.title, features_text(r) + f", has rating {r.rating:.1f}.") for i, r in train.iterrows()]
emb = OpenAIEmbeddings(model="local", api_key="local", base_url=environ["EMBED_BASE_URL"],
                       check_embedding_ctx_length=False)
llm = ChatOpenAI(model="local", api_key="local", base_url=environ["LLAMA_BASE_URL"],
                 temperature=0, max_tokens=12)
import os
CACHE = "note_embeddings.json"
if os.path.exists(CACHE):
    cached = json.load(open(CACHE))
    assert [c["row"] for c in cached] == [n[0] for n in notes]
    note_vecs = [c["vec"] for c in cached]
else:
    note_vecs = emb.embed_documents(["search_document: " + n[2] for n in notes])
    json.dump([{"row": n[0], "vec": v} for n, v in zip(notes, note_vecs)], open(CACHE, "w"))
t_embed = time.time()

def cosine(a, b):
    dot = sum(p * q for p, q in zip(a, b))
    return dot / (math.sqrt(sum(p * p for p in a)) * math.sqrt(sum(q * q for q in b)))

SYSTEM_RAG = ("Traits: You estimate IMDb ratings of Danish films from the example notes alone. "
              "Task: Predict the rating (0-10) of the described film, using the notes. "
              "Tone: Reply with one number with one decimal, no text. "
              "Target: A developer comparing your estimate with a regression model.")
SYSTEM_NORAG = ("Traits: You estimate IMDb ratings of Danish films. "
                "Task: Predict the rating (0-10) of the described film. "
                "Tone: Reply with one number with one decimal, no text. "
                "Target: A developer comparing your estimate with a regression model.")

def parse_number(text):
    m = re.search(r"\d+(?:[.,]\d+)?", text)
    return float(m.group(0).replace(",", ".")) if m else None

CASES = "cases.jsonl"
pos_of = {idx: p for p, idx in enumerate(test.index)}
order = test.sample(frac=1, random_state=0).index  # fixed seed-0 random order of ALL test films
cases = [json.loads(l) for l in open(CASES, encoding="utf-8")] if os.path.exists(CASES) else []
done = {c["row"] for c in cases}
LIMIT = int(environ.get("LLM_LIMIT", len(order)))  # stop after this many LLM cases (prefix of the fixed order)
for n_done, i in enumerate(order):
    if len(cases) >= LIMIT:
        break
    if int(i) in done:
        continue
    r = test.loc[i]
    pos = pos_of[i]
    question = f"What is the IMDb rating of {features_text(r)[0].lower() + features_text(r)[1:]}?"
    qv = emb.embed_query("search_query: " + question)
    scored = sorted(((cosine(qv, v), n) for v, n in zip(note_vecs, notes)), key=lambda s: -s[0])[:TOP_K]
    context = "\n".join(n[2] for _, n in scored)
    rag_raw = llm.invoke([("system", SYSTEM_RAG), ("human", f"Notes:\n{context}\n\nQuestion: {question}")]).content
    norag_raw = llm.invoke([("system", SYSTEM_NORAG), ("human", question)]).content
    actual = float(r.rating)
    rp = float(reg_pred[pos])
    rag_p, norag_p = parse_number(rag_raw), parse_number(norag_raw)
    cases.append({
        "row": int(i), "title": r.title, "year": int(r.year), "runtime": int(r.runtime), "votes": int(r.votes),
        "actual": actual,
        "regression_pred": rp, "regression_abs_err": abs(rp - actual),
        "mean_baseline_pred": mean_rating, "mean_baseline_abs_err": abs(mean_rating - actual),
        "llm_rag_raw": rag_raw, "llm_rag_pred": rag_p,
        "llm_rag_abs_err": None if rag_p is None else abs(rag_p - actual),
        "llm_norag_raw": norag_raw, "llm_norag_pred": norag_p,
        "llm_norag_abs_err": None if norag_p is None else abs(norag_p - actual),
        "question": question,
        "retrieved": [{"score": round(s, 4), "row": n[0], "title": n[1], "note": n[2]} for s, n in scored],
    })
    with open(CASES, "a", encoding="utf-8") as f:
        f.write(json.dumps(cases[-1], ensure_ascii=False) + "\n")
    print(len(cases), r.title, actual, round(rp, 2), rag_p, norag_p, round(time.time() - t0), flush=True)

def mae(key):
    vals = [c[key] for c in cases if c[key] is not None]
    return {"mae": sum(vals) / len(vals) if vals else None, "n_scored": len(vals)}

t1 = time.time()
all_reg_mae = float(sum(abs(p - a) for p, a in zip(reg_pred, y_test)) / len(y_test))
all_mean_mae = float(sum(abs(mean_rating - a) for a in y_test) / len(y_test))
result = {
    "run_at_utc": datetime.now(timezone.utc).isoformat(),
    "rows_in_csv": n0, "dropped": drops, "rows_used": len(df),
    "n_train": len(train), "n_test": len(test), "top_k": TOP_K, "features": FEATURES, "target": TARGET,
    "regression": {"coef": dict(zip(FEATURES, map(float, reg.coef_))), "intercept": float(reg.intercept_)},
    "train_mean_rating": mean_rating,
    "mae": {"regression": mae("regression_abs_err"), "mean_baseline": mae("mean_baseline_abs_err"),
            "llm_rag": mae("llm_rag_abs_err"), "llm_no_rag": mae("llm_norag_abs_err")},
    "n_cases_with_llm": len(cases),
    "subset_note": "LLM cases are the first n_cases_with_llm films of a fixed seed-0 random order of the test set; all four 'mae' entries are on that same subset.",
    "mae_all_test_films": {"regression": all_reg_mae, "mean_baseline": all_mean_mae, "n": len(y_test)},
    "unparsed_replies": {"llm_rag": sum(c["llm_rag_pred"] is None for c in cases),
                         "llm_no_rag": sum(c["llm_norag_pred"] is None for c in cases)},
    "timing_seconds_this_invocation": {"setup_and_embed": round(t_embed - t0, 1), "test_loop": round(t1 - t_embed, 1), "total": round(t1 - t0, 1)},
    "cases": cases,
}
json.dump(result, open("results.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print(json.dumps({k: result[k] for k in ["rows_in_csv", "dropped", "rows_used", "n_train", "n_test",
                  "regression", "train_mean_rating", "n_cases_with_llm", "mae", "mae_all_test_films", "unparsed_replies", "timing_seconds_this_invocation"]}, indent=2))
