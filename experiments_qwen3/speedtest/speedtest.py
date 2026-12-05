"""Quick speed test through llama's chat endpoint: warm-up, 5 short prompts, 1 long prompt (~6.8k tokens of film text)."""
import csv, json, sys, httpx
L = "http://llama:8080"
def met():
    out = {}
    for line in httpx.get(f"{L}/metrics").text.splitlines():
        if line.startswith("llamacpp:") and "{" not in line:
            k, v = line.split(); out[k[9:]] = float(v)
    return out
def chat(q, n=256):
    b = met()
    r = httpx.post(f"{L}/v1/chat/completions", json={"messages": [{"role": "user", "content": q}], "max_tokens": n}, timeout=None).json()
    a = met(); t = r["timings"]
    d = {k: a.get(k, 0) - b.get(k, 0) for k in ("tokens_predicted_total", "tokens_predicted_seconds_total", "spec_decode_num_draft_tokens_total", "spec_decode_num_accepted_tokens_total")}
    return {"prompt_tokens": t["prompt_n"], "tokens": t["predicted_n"], "tok_s": round(t["predicted_per_second"], 1), **d}
rows = list(csv.DictReader(open("/data/danish_movies.csv", encoding="utf-8")))
text, parts = "", []
tok = lambda s: len(httpx.post(f"{L}/tokenize", json={"content": s}).json()["tokens"])
for r in rows:
    plot = (r.get("plot") or "").strip()
    if len(plot) > 200:
        parts.append(f"{r.get('title')} ({r.get('year')}): {plot}")
        if len(parts) % 10 == 0 and tok("\n\n".join(parts)) > 6700: break
long_q = "\n\n".join(parts) + "\n\nWhich of the films above are comedies? Give a short list with one sentence each."
short = ["Hello!", "Who directed Jagten (2012)?", "What is Dogme 95? Answer in three sentences.",
         "List five well-known Danish film directors.", "Explain in a short paragraph what the Danish film industry is known for."]
label = sys.argv[1]
chat("Hello, warm-up.", 32)
res = {"label": label, "short": [chat(q) for q in short], "long": chat(long_q)}
def agg(rs):
    t = sum(r["tokens_predicted_total"] for r in rs); s = sum(r["tokens_predicted_seconds_total"] for r in rs)
    dr = sum(r["spec_decode_num_draft_tokens_total"] for r in rs); ac = sum(r["spec_decode_num_accepted_tokens_total"] for r in rs)
    return {"tokens": t, "tok_s": round(t / s, 1), "drafted": dr, "accepted": ac, "acceptance": round(ac / dr, 3) if dr else None}
res["short_total"] = agg(res["short"]); res["long_total"] = agg([res["long"]])
json.dump(res, open(f"/out/speed_{label}.json", "w"), indent=1)
print(json.dumps({k: res[k] for k in ("short_total", "long_total")}), "long_prompt_tokens", res["long"]["prompt_tokens"], [r["tok_s"] for r in res["short"]])
