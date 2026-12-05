"""Speculative decoding check. mode raw: AngelSlim benchmark prompts as plain text to llama /completion at
temperature 0 (as AngelSlim tools/vllm_spec_benchmark.py: no chat template, temp 0). mode ask: 20 fixed app
questions (first 20 of the 2024-2026 set) through POST /ask with and without RAG at the server's sampling."""
import json, os, sys, time
import httpx
sys.path.insert(0, "/harness")
import exp

LLAMA = os.environ.get("LLAMA_URL", "http://llama:8080")
KEYS = ("tokens_predicted_total", "tokens_predicted_seconds_total", "spec_decode_num_draft_tokens_total",
        "spec_decode_num_accepted_tokens_total", "spec_decode_num_drafts_total")

def summ(rows):
    tok = sum(r["llm"]["tokens_predicted_total"] for r in rows)
    sec = sum(r["llm"]["tokens_predicted_seconds_total"] for r in rows)
    dr = sum(r["llm"]["spec_decode_num_draft_tokens_total"] for r in rows)
    ac = sum(r["llm"]["spec_decode_num_accepted_tokens_total"] for r in rows)
    nd = sum(r["llm"]["spec_decode_num_drafts_total"] for r in rows)
    return {"calls": len(rows), "tokens_generated": tok, "eval_seconds": round(sec, 3),
            "tokens_per_second": round(tok / sec, 2) if sec else None, "draft_tokens": dr, "accepted_tokens": ac,
            "drafts": nd, "acceptance": round(ac / dr, 4) if dr else None,
            "mean_accept_length": round(1 + ac / nd, 3) if nd else None,
            "mean_seconds_per_call": round(sum(r["seconds"] for r in rows) / len(rows), 3) if rows else None}

def raw(out):
    ps = json.load(open("/bench/angelslim_prompts.json"))["prompts"]
    rows = []
    for p in ps:
        exp.gpu_wait()
        b = exp.metrics(); t = time.time()
        r = httpx.post(f"{LLAMA}/completion", json={"prompt": p["prompt"], "n_predict": int(os.environ.get("N_PREDICT", "512")),
                       "temperature": 0, "cache_prompt": False}, timeout=None).json()
        a = exp.metrics()
        rows.append({"dataset": p["dataset"], "question_id": p["question_id"], "seconds": round(time.time() - t, 3),
                     "llm": {k: round(a.get(k, 0) - b.get(k, 0), 6) for k in KEYS}, "text_head": r.get("content", "")[:200]})
        print(p["dataset"], rows[-1]["llm"], flush=True)
    res = {"all": summ(rows)}
    for d in sorted({r["dataset"] for r in rows}):
        res[d] = summ([r for r in rows if r["dataset"] == d])
    return rows, res

def ask(out):
    _, _, qs = exp.recent_questions()
    rows = []
    for f, target, q, true in qs[:20]:
        for method, rag in (("rag", True), ("no_rag", False)):
            c = exp.ask(q, rag)
            rows.append({"question": q, "method": method, "seconds": c["seconds"], "llm_called": c["llm_called"],
                         "llm": c["llm"], "answer": c["answer"]})
            print(method, c["seconds"], c["llm"], flush=True)
    res = {m: summ([r for r in rows if r["method"] == m and r["llm_called"]]) for m in ("rag", "no_rag")}
    res["all"] = summ([r for r in rows if r["llm_called"]])
    return rows, res

if __name__ == "__main__":
    mode, label, outdir = sys.argv[1], sys.argv[2], sys.argv[3]
    slots = httpx.get(f"{LLAMA}/slots").json()
    props = httpx.get(f"{LLAMA}/props").json()
    rows, res = {"raw": raw, "ask": ask}[mode](outdir)
    os.makedirs(outdir, exist_ok=True)
    json.dump({"label": label, "mode": mode, "env": {k: v for k, v in os.environ.items() if k.startswith("CFG_")},
               "slot_params": slots[0].get("params") if slots else None, "summary": res, "rows": rows},
              open(f"{outdir}/{label}_{mode}.json", "w"), ensure_ascii=False, indent=1)
    print(json.dumps(res, indent=1))
