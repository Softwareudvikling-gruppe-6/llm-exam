import argparse
import csv
import json
import math
from pathlib import Path
from statistics import linear_regression, mean
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent


def load_data(filename):
    with (ROOT / filename).open(encoding="utf-8", newline="") as file:
        return [(int(row["tickets_sold"]), float(row["revenue_dkk"])) for row in csv.DictReader(file)]


def retrieve(training_data, tickets_sold, count=5):
    # For one numeric feature, absolute distance directly measures relevance.
    return sorted(training_data, key=lambda row: (abs(row[0] - tickets_sold), row[0]))[:count]


def make_prompt(tickets_sold, references):
    # Only the input and retrieved training rows are given to the LLM.
    context = "\n".join(f"{tickets} tickets sold: {revenue:.2f} DKK revenue" for tickets, revenue in references)
    if not context:
        context = "No reference examples provided. Use your best estimate."
    return (
        "Predict total cinema ticket revenue in DKK for a fictional cinema. "
        "Revenue includes ticket sales only. Average realised ticket prices can vary between screenings. "
        "Use the reference examples when available. Do not look up data or execute code. "
        "Return only a JSON object with a numeric prediction_dkk field.\n\n"
        f"Reference examples:\n{context}\n\n"
        f"Tickets sold: {tickets_sold}\nPredict total revenue in DKK."
    )


def predict_llm(model, base_url, prompt):
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0, "seed": 42},
    }
    request = Request(f"{base_url.rstrip('/')}/api/generate", data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=300) as response:
        result = json.load(response)
    raw_response = result["response"]
    prediction = json.loads(raw_response)["prediction_dkk"]
    if isinstance(prediction, bool) or not isinstance(prediction, (int, float)) or not math.isfinite(prediction) or prediction < 0:
        raise ValueError(f"Invalid prediction: {raw_response}")
    return float(prediction), raw_response


def main():
    parser = argparse.ArgumentParser(description="Compare OLS regression with local LLM predictions.")
    parser.add_argument("--model", default="qwen3-vl:8b-instruct")
    parser.add_argument("--base-url", default="http://127.0.0.1:11435")
    parser.add_argument("--regression-only", action="store_true", help="Check the regression without calling Ollama.")
    args = parser.parse_args()

    training_data = load_data("training.csv")
    test_data = load_data("test.csv")
    if {row[0] for row in training_data} & {row[0] for row in test_data}:
        raise ValueError("Training and test inputs must be disjoint.")

    # Fit the ordinary least-squares model exclusively on the training data.
    fit = linear_regression([row[0] for row in training_data], [row[1] for row in training_data])
    print(f"Training examples: {len(training_data)}; test examples: {len(test_data)}")
    print(f"Regression: revenue = {fit.intercept:.6f} + {fit.slope:.6f} * tickets")

    rows = []
    for tickets_sold, actual_revenue in test_data:
        regression_prediction = fit.intercept + fit.slope * tickets_sold
        row = {"tickets_sold": tickets_sold, "actual_dkk": actual_revenue, "regression_dkk": regression_prediction, "regression_error_dkk": abs(regression_prediction - actual_revenue)}
        if not args.regression_only:
            # The baseline isolates the effect of retrieved examples.
            print(f"Querying local LLM for {tickets_sold} tickets (without and with RAG)...", flush=True)
            references = retrieve(training_data, tickets_sold)
            baseline_prompt = make_prompt(tickets_sold, [])
            rag_prompt = make_prompt(tickets_sold, references)
            baseline_prediction, baseline_raw = predict_llm(args.model, args.base_url, baseline_prompt)
            rag_prediction, rag_raw = predict_llm(args.model, args.base_url, rag_prompt)
            row.update({"llm_without_rag_dkk": baseline_prediction, "llm_without_rag_error_dkk": abs(baseline_prediction - actual_revenue), "llm_rag_dkk": rag_prediction, "llm_rag_error_dkk": abs(rag_prediction - actual_revenue), "retrieved": [{"tickets_sold": tickets, "revenue_dkk": revenue} for tickets, revenue in references], "baseline_prompt": baseline_prompt, "rag_prompt": rag_prompt, "baseline_raw_response": baseline_raw, "rag_raw_response": rag_raw})
        rows.append(row)

    error_fields = ["regression_error_dkk"]
    if not args.regression_only:
        error_fields.extend(["llm_without_rag_error_dkk", "llm_rag_error_dkk"])
    metrics = {field.replace("_error_dkk", "_mae_dkk"): mean(row[field] for row in rows) for field in error_fields}
    print("\nTickets | Actual DKK | Regression DKK" + (" | LLM only DKK | LLM + RAG DKK" if not args.regression_only else ""))
    for row in rows:
        print(f"{row['tickets_sold']:7} | {row['actual_dkk']:10.2f} | {row['regression_dkk']:14.2f}" + (f" | {row['llm_without_rag_dkk']:12.2f} | {row['llm_rag_dkk']:13.2f}" if not args.regression_only else ""))
    print("\nMean absolute error (DKK):")
    for name, value in metrics.items():
        print(f"{name}: {value:.2f}")

    # Save the exact retrieved examples, prompts, responses and unrounded results.
    output = ROOT / ("regression_only.json" if args.regression_only else "results.json")
    output.write_text(json.dumps({"model": None if args.regression_only else args.model, "temperature": 0, "seed": 42, "training_count": len(training_data), "retrieval_count": 5, "intercept": fit.intercept, "slope": fit.slope, "metrics": metrics, "cases": rows}, indent=2), encoding="utf-8")
    print(f"\nSaved: {output}")


if __name__ == "__main__":
    main()
