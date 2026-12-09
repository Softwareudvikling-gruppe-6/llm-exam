"""Experiment 10: recent films (year >= 2024) — app with notes on vs notes off.

Calls the running api service (POST /ask) unchanged: real store (fact-level chunks),
threshold 0.63, top 10, the project's 4T's prompt. App code and settings are not touched.

Films: every row in data/danish_movies.csv with year >= 2024.
Questions, fixed before the run: 'Who directed <title> (<year>)?',
'What year is <title> from?', and 'How many minutes is <title>?'
(runtime only if the film has a runtime).
Methods: notes true (RAG on) and notes false (RAG off).
"""
import csv
import json
import os
import re
import time
from datetime import datetime, timezone

API = os.environ.get("API_URL", "http://api:8000/ask")
DATA = "/data/danish_movies.csv"
t0 = time.time()

import httpx


def to_int(v):
    if v is None or v == "":
        return None
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return None


films = []
with open(DATA, newline="", encoding="utf-8") as f:
    rows = list(csv.DictReader(f))
n0 = len(rows)
for i, r in enumerate(rows):
    year = to_int(r.get("year"))
    if year is None or year < 2024:
        continue
    runtime = to_int(r.get("runtime"))
    director = (r.get("director") or "").strip()
    title = (r.get("title") or "").strip()
    films.append({
        "row": i,
        "title": title,
        "year": year,
        "director": director,
        "runtime": runtime,
    })
films.sort(key=lambda x: (x["year"], x["title"].lower(), x["row"]))

questions = []
for film in films:
    title, year = film["title"], film["year"]
    questions.append({
        "row": film["row"], "title": title, "year": year,
        "director": film["director"], "runtime": film["runtime"],
        "target": "director",
        "question": f"Who directed {title} ({year})?",
        "true": film["director"],
    })
    questions.append({
        "row": film["row"], "title": title, "year": year,
        "director": film["director"], "runtime": film["runtime"],
        "target": "year",
        "question": f"What year is {title} from?",
        "true": film["year"],
    })
    if film["runtime"] is not None:
        questions.append({
            "row": film["row"], "title": title, "year": year,
            "director": film["director"], "runtime": film["runtime"],
            "target": "runtime",
            "question": f"How many minutes is {title}?",
            "true": film["runtime"],
        })

METHODS = [("app_rag", True), ("app_no_rag", False)]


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


def parse_year(text):
    m = re.search(r"\b(1[89]\d\d|20\d\d)\b", text or "")
    return int(m.group(1)) if m else None


def parse_runtime(text):
    m = re.search(r"(\d+)\s*(?:min|minutes|minutter)\b", text or "", re.I) or re.search(r"\b(\d+)\b", text or "")
    return int(m.group(1)) if m else None


def own_chunk_retrieved(title, year, sources):
    prefix = f"{title} ({int(year)}"
    return any((s.get("text") or "").startswith(prefix) for s in sources)


CASES = "cases.jsonl"
cases = [json.loads(l) for l in open(CASES, encoding="utf-8")] if os.path.exists(CASES) else []
done = {(c["row"], c["target"], c["method"]) for c in cases}

print(
    "n_films", len(films),
    "n_questions_per_method", len(questions),
    "films", [(f["title"], f["year"], f["director"], f["runtime"]) for f in films],
    flush=True,
)

for q in questions:
    for method, notes in METHODS:
        key = (q["row"], q["target"], method)
        if key in done:
            continue
        t_call = time.time()
        answer, sources = ask(q["question"], notes)
        call_s = round(time.time() - t_call, 3)
        ans = answer or ""
        exact_nc = ans.strip() == "The notes do not cover it."
        field_ok = all_names_ok = None
        parsed = None
        correct = False
        unparsed = False
        if q["target"] == "director":
            field_ok = director_field_in_answer(q["director"], ans)
            all_names_ok = all_director_names_in_answer(q["director"], ans)
            correct = bool(field_ok or all_names_ok)
            unparsed = (not exact_nc) and (not correct)
        elif q["target"] == "year":
            parsed = None if exact_nc else parse_year(ans)
            unparsed = (not exact_nc) and (parsed is None)
            correct = parsed is not None and parsed == q["true"]
        else:
            parsed = None if exact_nc else parse_runtime(ans)
            unparsed = (not exact_nc) and (parsed is None)
            correct = parsed is not None and parsed == q["true"]
        own = own_chunk_retrieved(q["title"], q["year"], sources) if notes else None
        case = {
            "row": q["row"],
            "title": q["title"],
            "year": q["year"],
            "director": q["director"],
            "runtime": q["runtime"],
            "target": q["target"],
            "method": method,
            "question": q["question"],
            "true": q["true"],
            "raw_answer": ans,
            "not_covered": exact_nc,
            "parsed": parsed,
            "director_field_in_answer": field_ok,
            "all_director_names_in_answer": all_names_ok,
            "correct": correct,
            "unparsed": unparsed,
            "n_retrieved": len(sources),
            "own_chunk_retrieved": own,
            "call_seconds": call_s,
            "retrieved": [{"score": round(s["score"], 4), "text": s["text"]} for s in sources],
        }
        cases.append(case)
        with open(CASES, "a", encoding="utf-8") as f:
            f.write(json.dumps(case, ensure_ascii=False) + "\n")
        flag = "NC" if exact_nc else ("ok" if correct else ("unp" if unparsed else "miss"))
        own_s = "" if own is None else (" own" if own else " no-own")
        print(
            len(cases), method, q["target"], q["title"], q["year"],
            flag, own_s, len(sources), call_s, round(time.time() - t0),
            flush=True,
        )


def summarise(rows):
    n = len(rows)
    rag_rows = [c for c in rows if c["method"] == "app_rag"]
    return {
        "n_questions": n,
        "correct": sum(1 for c in rows if c["correct"]),
        "not_covered": sum(1 for c in rows if c["not_covered"]),
        "unparsed": sum(1 for c in rows if c["unparsed"]),
        "no_chunks_retrieved": sum(1 for c in rag_rows if c["n_retrieved"] == 0),
        "own_chunk_retrieved": sum(1 for c in rag_rows if c["own_chunk_retrieved"]),
        "n_rag_questions": len(rag_rows),
        "director_field_in_answer": sum(1 for c in rows if c.get("director_field_in_answer")),
        "all_director_names_in_answer": sum(1 for c in rows if c.get("all_director_names_in_answer")),
    }


summary = {}
for target in ["director", "year", "runtime"]:
    for method, _ in METHODS:
        rows = [c for c in cases if c["target"] == target and c["method"] == method]
        summary[f"{target}/{method}"] = summarise(rows)

rag_all = [c for c in cases if c["method"] == "app_rag"]
summary["all/app_rag"] = summarise(rag_all)
summary["all/app_no_rag"] = summarise([c for c in cases if c["method"] == "app_no_rag"])

out = {
    "run_at_utc": datetime.now(timezone.utc).isoformat(),
    "rows_in_csv": n0,
    "n_films": len(films),
    "films": films,
    "n_questions_per_method": len(questions),
    "n_films_without_runtime": sum(1 for f in films if f["runtime"] is None),
    "summary": summary,
    "seconds_this_invocation": round(time.time() - t0, 1),
    "cases": cases,
}
json.dump(out, open("results.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print(json.dumps({
    "n_films": out["n_films"],
    "films": films,
    "n_questions_per_method": out["n_questions_per_method"],
    "n_films_without_runtime": out["n_films_without_runtime"],
    "summary": summary,
    "seconds_this_invocation": out["seconds_this_invocation"],
}, indent=2, ensure_ascii=False))
