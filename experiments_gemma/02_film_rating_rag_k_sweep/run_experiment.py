"""Experiment 02: k sweep (k = 10, 20, 40) for model B (Gemma + RAG) of experiment 01.
Identical to 01: same data, same dropped films, same split (test_size=0.2, random_state=0), same notes,
same cached embeddings (read from experiment 01), same 4T's prompt, temperature 0, max_tokens 12, same test films.
Only k changes. A, C, D are not rerun.
"""
import json, math, os, re, time
from datetime import datetime, timezone
from os import environ

import pandas as pd
from sklearn.model_selection import train_test_split
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

DATA = "/data/danish_movies.csv"
EMB_CACHE = "/exp01/note_embeddings.json"
FEATURES = ["year", "runtime", "votes"]
TARGET = "rating"
KS = [int(k) for k in environ.get("KS", "10,20,40").split(",")]

df = pd.read_csv(DATA)
for c in FEATURES + [TARGET]:
    df[c] = pd.to_numeric(df[c], errors="coerce")
n0 = len(df)
drops = {}
mask = df[TARGET].isna(); drops["missing_rating"] = int(mask.sum()); df = df[~mask]
for c in FEATURES:
    mask = df[c].isna(); drops[f"missing_{c}"] = int(mask.sum()); df = df[~mask]
df = df.reset_index(drop=True)
X, y = df[FEATURES], df[TARGET]
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=0)
train, test = df.loc[X_train.index], df.loc[X_test.index]
assert len(df) == 858 and len(train) == 686 and len(test) == 172, (len(df), len(train), len(test))

def features_text(r):
    return f"A Danish film from {int(r.year)}, {int(r.runtime)} minutes long, with {int(r.votes)} IMDb votes"

notes = [(int(i), r.title, features_text(r) + f", has rating {r.rating:.1f}.") for i, r in train.iterrows()]
cached = json.load(open(EMB_CACHE))
assert [c["row"] for c in cached] == [n[0] for n in notes]
note_vecs = [c["vec"] for c in cached]

llm = ChatOpenAI(model="local", api_key="local", base_url=environ["LLAMA_BASE_URL"], temperature=0, max_tokens=12)
emb = OpenAIEmbeddings(model="local", api_key="local", base_url=environ["EMBED_BASE_URL"], check_embedding_ctx_length=False)

SYSTEM_RAG = ("Traits: You estimate IMDb ratings of Danish films from the example notes alone. "
              "Task: Predict the rating (0-10) of the described film, using the notes. "
              "Tone: Reply with one number with one decimal, no text. "
              "Target: A developer comparing your estimate with a regression model.")

def cosine(a, b):
    dot = sum(p * q for p, q in zip(a, b))
    return dot / (math.sqrt(sum(p * p for p in a)) * math.sqrt(sum(q * q for q in b)))

def parse_number(text):
    m = re.search(r"\d+(?:[.,]\d+)?", text)
    return float(m.group(0).replace(",", ".")) if m else None

pos_of = {idx: p for p, idx in enumerate(test.index)}
order = test.sample(frac=1, random_state=0).index  # same fixed order as 01

# questions and query embeddings are independent of k: compute once
qvecs = {}
for i in order:
    r = test.loc[i]
    q = f"What is the IMDb rating of {features_text(r)[0].lower() + features_text(r)[1:]}?"
    qvecs[int(i)] = (q, emb.embed_query("search_query: " + q))
print("query embeddings done", flush=True)

summary = {}
for k in KS:
    t0 = time.time()
    path = f"cases_k{k}.jsonl"
    cases = [json.loads(l) for l in open(path, encoding="utf-8")] if os.path.exists(path) else []
    done = {c["row"] for c in cases}
    for i in order:
        if int(i) in done:
            continue
        r = test.loc[i]
        q, qv = qvecs[int(i)]
        scored = sorted(((cosine(qv, v), n) for v, n in zip(note_vecs, notes)), key=lambda s: -s[0])[:k]
        context = "\n".join(n[2] for _, n in scored)
        err, raw, usage = None, None, None
        try:
            resp = llm.invoke([("system", SYSTEM_RAG), ("human", f"Notes:\n{context}\n\nQuestion: {q}")])
            raw = resp.content
            usage = getattr(resp, "usage_metadata", None)
        except Exception as e:  # e.g. context overflow: recorded, settings unchanged
            err = f"{type(e).__name__}: {str(e)[:500]}"
        actual = float(r.rating)
        pred = parse_number(raw) if raw is not None else None
        case = {"row": int(i), "title": r.title, "year": int(r.year), "runtime": int(r.runtime), "votes": int(r.votes),
                "actual": actual, "k": k, "llm_rag_raw": raw, "llm_rag_pred": pred,
                "llm_rag_abs_err": None if pred is None else abs(pred - actual),
                "error": err, "usage": usage, "question": q,
                "retrieved": [{"score": round(s, 4), "row": n[0], "title": n[1], "note": n[2]} for s, n in scored]}
        cases.append(case)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(case, ensure_ascii=False) + "\n")
        print(k, len(cases), r.title, actual, pred, err or "", round(time.time() - t0), flush=True)
    errs = [c["llm_rag_abs_err"] for c in cases if c["llm_rag_abs_err"] is not None]
    summary[k] = {"n_cases": len(cases), "n_scored": len(errs),
                  "mae": sum(errs) / len(errs) if errs else None,
                  "parse_failures": sum(1 for c in cases if c["error"] is None and c["llm_rag_pred"] is None),
                  "call_errors": sum(1 for c in cases if c["error"] is not None),
                  "max_prompt_tokens": max([c["usage"]["input_tokens"] for c in cases if c["usage"]] or [None]),
                  "seconds_this_invocation": round(time.time() - t0, 1)}
    json.dump({"k": k, **summary[k], "cases": cases}, open(f"results_k{k}.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
    print("SUMMARY", k, json.dumps(summary[k]), flush=True)

json.dump({"run_at_utc": datetime.now(timezone.utc).isoformat(), "rows_in_csv": n0, "dropped": drops,
           "rows_used": len(df), "n_train": len(train), "n_test": len(test), "ks": KS, "summary": summary},
          open("results.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
