# Linear regression vs. local LLM + RAG

Independent comparison for the LLM for Developers exam. No external Python dependencies.

## Data
The dataset is manually generated for a fictional cinema. Each row represents ticket count and total ticket revenue in DKK, with modest variation in realised ticket prices. The 20 training rows and five held-out test rows are stored separately. No real cinema data is claimed.

## Method
The Python standard library fits an ordinary least-squares line to training data. For RAG, the script retrieves five training examples nearest in ticket count (absolute numerical distance; ties resolved by lower ticket count). Those examples are included in an Ollama prompt. A separate baseline uses the same prompt without reference examples. No actual test target, fitted parameters or regression predictions are sent to the LLM. Ollama runs locally; no tools are supplied. MAE is the mean absolute difference between actual and predicted revenue, in DKK. Lower is better.

## Run
Start an Ollama server with the installed local model available, then run `python compare.py --model qwen3-vl:8b-instruct --base-url http://127.0.0.1:11435`. Use `--regression-only` to check the regression without Ollama. The script writes `results.json` with the full comparison and retrieval evidence, or `regression_only.json` for the regression-only mode. If using Ollama's default port, set `--base-url http://127.0.0.1:11434`.

The numerical retrieval differs from the main movie chatbot's embedding/cosine retrieval; this experiment deliberately uses a more direct metric for a single numeric input. The synthetic dataset and five test cases do not establish performance on real cinema data or general LLM tasks.
