"""Experiment 06: the project's 4T's prompt with vs without it.

Uses the retrieved notes already returned by the running app in experiment 04
(POST /ask, notes=true, store unchanged). Does not call /ask again and does not
change app code or settings. Generation is against the same llama service the
app uses (ChatOpenAI, model=local, temperature unset like app/main.py), with
the prompt template copied from the running api container's app/main.py.

With 4T's: the four Traits/Task/Tone/Target lines, a blank line, then Notes and
Question, exactly as in the container.
Without 4T's: the same Notes and Question block, with those four lines (and the
blank line after them) removed. No other prompt text is added.

Questions and notes: the 344 cases from experiments/04_supported_vs_unsupported
(172 director questions and 172 budget questions on the same 172 test films).
"""
import json, os, re, time
from datetime import datetime, timezone
from os import environ

from langchain_openai import ChatOpenAI

t0 = time.time()
INPUT = os.environ.get("INPUT_CASES", "input_cases.jsonl")
CASES = "cases.jsonl"

FOUR_TS = (
    "Traits: You explain the Danish movie industry from the notes alone.\n"
    "Task: Answer the question. Use a note only when it bears on the question. If the notes do not cover it, say so.\n"
    "Tone: Plain, in the language of the question.\n"
    "Target: A person trying to understand Danish films.\n\n"
)

NOT_COVER_RE = re.compile(
    r"do not cover|does not cover|don't cover|did not cover|not cover|"
    r"do not mention|does not mention|don't mention|did not mention|not mention|"
    r"no information|don't know|do not know|doesn't know",
    re.I,
)

LACKING_RE = re.compile(
    r"do not cover|don't cover|do not mention|don't mention|do not provide|don't provide|"
    r"do not specify|don't specify|do not state|don't state|do not give|don't give|"
    r"does not cover|does not mention|does not provide|does not specify|does not state|"
    r"no information|not given|not specified|not stated|not provided|not mentioned|"
    r"don't know|do not know",
    re.I,
)

llm = ChatOpenAI(model="local", api_key="local", base_url=environ["LLAMA_BASE_URL"])


def notes_block(retrieved):
    return "\n".join(item.get("text") or "" for item in retrieved)


def prompt_with_4ts(notes, question):
    return FOUR_TS + f"Notes:\n{notes}\n\nQuestion: {question}"


def prompt_without_4ts(notes, question):
    return f"Notes:\n{notes}\n\nQuestion: {question}"


def generate(prompt):
    resp = llm.invoke(prompt)
    content = resp.content
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and "text" in block:
                parts.append(block["text"])
            elif hasattr(block, "text"):
                parts.append(block.text)
        return "".join(parts)
    return "" if content is None else str(content)


def flags(answer, director):
    ans = answer or ""
    return {
        "raw_answer": ans,
        "exact_not_covered": ans.strip() == "The notes do not cover it.",
        "mentions_not_cover": bool(NOT_COVER_RE.search(ans)),
        "lacking_info": bool(LACKING_RE.search(ans)),
        "contains_digit": bool(re.search(r"\d", ans)),
        "director_in_answer": (director.lower() in ans.lower()) if director else False,
    }


inputs = [json.loads(l) for l in open(INPUT, encoding="utf-8") if l.strip()]
LIMIT = int(os.environ.get("FILM_LIMIT", "0"))
if LIMIT:
    # Keep pairs: first LIMIT unique rows, both kinds if present.
    kept_rows = []
    seen = set()
    for c in inputs:
        if c["row"] not in seen:
            seen.add(c["row"])
            kept_rows.append(c["row"])
            if len(kept_rows) >= LIMIT:
                break
    keep = set(kept_rows)
    inputs = [c for c in inputs if c["row"] in keep]

cases = [json.loads(l) for l in open(CASES, encoding="utf-8") if l.strip()] if os.path.exists(CASES) else []
done = {(c["row"], c["kind"]) for c in cases}

for item in inputs:
    key = (item["row"], item["kind"])
    if key in done:
        continue
    notes = notes_block(item["retrieved"])
    q = item["question"]
    p_with = prompt_with_4ts(notes, q)
    p_without = prompt_without_4ts(notes, q)
    t1 = time.time()
    ans_with = generate(p_with)
    t2 = time.time()
    ans_without = generate(p_without)
    t3 = time.time()
    director = item.get("director") or ""
    fw = flags(ans_with, director)
    fo = flags(ans_without, director)
    case = {
        "row": item["row"],
        "title": item["title"],
        "year": item["year"],
        "kind": item["kind"],
        "question": q,
        "director": director,
        "budget_in_own_row": item["budget_in_own_row"],
        "budget_keywords_in_own_row": item.get("budget_keywords_in_own_row") or [],
        "n_retrieved": item["n_retrieved"],
        "retrieved": item["retrieved"],
        "prompt_chars_with_4ts": len(p_with),
        "prompt_chars_without_4ts": len(p_without),
        "with_4ts": fw,
        "without_4ts": fo,
        "answers_identical": fw["raw_answer"] == fo["raw_answer"],
        "seconds_with_4ts": round(t2 - t1, 3),
        "seconds_without_4ts": round(t3 - t2, 3),
    }
    cases.append(case)
    with open(CASES, "a", encoding="utf-8") as f:
        f.write(json.dumps(case, ensure_ascii=False) + "\n")
    print(
        len(cases),
        item["kind"],
        item["title"],
        item["year"],
        "same" if case["answers_identical"] else "diff",
        "W:NC" if fw["exact_not_covered"] else ("W:lack" if fw["lacking_info"] else ("W:dir" if fw["director_in_answer"] else "W:ans")),
        "O:NC" if fo["exact_not_covered"] else ("O:lack" if fo["lacking_info"] else ("O:dir" if fo["director_in_answer"] else "O:ans")),
        round(time.time() - t0),
        flush=True,
    )


def summarise(rows, side):
    n = len(rows)
    return {
        "n_questions": n,
        "exact_not_covered": sum(c[side]["exact_not_covered"] for c in rows),
        "mentions_not_cover": sum(c[side]["mentions_not_cover"] for c in rows),
        "lacking_info": sum(c[side]["lacking_info"] for c in rows),
        "contains_digit": sum(c[side]["contains_digit"] for c in rows),
        "director_in_answer": sum(c[side]["director_in_answer"] for c in rows),
        "answers_identical": sum(c["answers_identical"] for c in rows),
    }


director_rows = [c for c in cases if c["kind"] == "supported_director"]
budget_rows = [c for c in cases if c["kind"] == "unsupported_budget"]
budget_no = [c for c in budget_rows if not c["budget_in_own_row"]]
budget_yes = [c for c in budget_rows if c["budget_in_own_row"]]


def both_sides(rows):
    return {"with_4ts": summarise(rows, "with_4ts"), "without_4ts": summarise(rows, "without_4ts")}


summary = {
    "supported_director": both_sides(director_rows),
    "unsupported_budget_own_row_has_no_budget_keyword": both_sides(budget_no),
    "budget_question_own_row_has_budget_keyword": {
        **both_sides(budget_yes),
        "films": [
            {
                "title": c["title"],
                "year": c["year"],
                "keywords_in_own_row": c["budget_keywords_in_own_row"],
                "with_4ts": c["with_4ts"],
                "without_4ts": c["without_4ts"],
                "answers_identical": c["answers_identical"],
            }
            for c in budget_yes
        ],
    },
}

out = {
    "run_at_utc": datetime.now(timezone.utc).isoformat(),
    "n_input_cases": len(inputs),
    "n_questions_run": len(cases),
    "n_director": len(director_rows),
    "n_budget_no_keyword": len(budget_no),
    "n_budget_yes_keyword": len(budget_yes),
    "four_ts_text": FOUR_TS,
    "chatopenai_temperature_unset": True,
    "summary": summary,
    "seconds_this_invocation": round(time.time() - t0, 1),
    "cases": cases,
}
json.dump(out, open("results.json", "w", encoding="utf-8"), indent=2, ensure_ascii=False)
print(json.dumps({
    "n_questions": len(cases),
    "summary": summary,
    "seconds_this_invocation": out["seconds_this_invocation"],
}, ensure_ascii=False, indent=2), flush=True)
print("wrote results.json", flush=True)
