import json, sys, httpx
url, rag = sys.argv[1], sys.argv[2] == "true"
q = "A Danish film from 2020 is 117 minutes long and has 233537 IMDb votes. What IMDb rating would you predict?"
sources, answer, deltas = [], None, []
with httpx.stream("POST", url, json={"question": q, "notes": rag}, timeout=None) as r:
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
print("RAW", answer)
print("N_SOURCES", len(sources))
obj = json.loads(answer)
if not (isinstance(obj, dict) and isinstance(obj.get("rating"), (int, float)) and not isinstance(obj.get("rating"), bool)):
    raise SystemExit("schema not enforced: output was not JSON with a numeric rating field")
print("OK", obj)