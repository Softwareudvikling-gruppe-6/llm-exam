# Experiment 01 — film rating: linear regression vs. local Gemma + RAG (Emil's danish_movies.csv)

Run: 2 Dec 2026 23:50 – 3 Dec 2026 00:08 CET. Status: results NOT yet shown to Emil; not in the Google Doc.

## Hypothesis
Rating is only weakly predictable from year, runtime and votes, so (1) linear regression will beat the trivial
mean baseline only slightly, and (2) Gemma + RAG over training films will not beat the regression
(exam brief: an LLM is not expected to beat linear regression at linear regression).

## Course sources
- simple_linear_regression.ipynb: `train_test_split(test_size=0.2, random_state=0)`, scikit-learn `LinearRegression`.
- Week3.pdf: a model is trained by minimising an error function, then validated on a test data set.
- local_rag.pdf: embed notes and query, rank by cosine similarity, put top notes in the prompt.
- AI_Machine_Learning_week2_EK.pdf: 4T's system prompt.
- Exam brief, "Comparison Exercise".

## Setup
- Data: data/danish_movies.csv, 886 films. Target `rating`; features `year`, `runtime`, `votes`.
- Dropped: 28 films with no runtime (0 missing rating, year or votes). 858 films used.
- Split: 686 training / 172 test (notebook split). Test ratings never given to any model.
- A: LinearRegression on the 686 training films.
- B: Gemma 3 4B (project llama service, temperature 0, 4T's prompt, "one number") + RAG: one note per TRAINING film
  ("A Danish film from Y, R minutes long, with V IMDb votes, has rating X."), embedded with nomic-embed-text-v1.5
  (`search_document:` / `search_query:`). Per test film, query = its year/runtime/votes without rating; top k=5 by
  cosine similarity go into the prompt. No tools; Gemma never sees or calls the regression. Titles are not in the notes
  or query, only recorded for reporting.
- C: same prompt, no notes. D: mean training rating (6.068) for every film.
- All 172 test films were run for every model (no subset). Order: fixed seed-0 shuffle, saved after each film.
- Run: `run.ps1` (throwaway container from llmexam-api on the compose network). Files: run_experiment.py, results.json
  (retrieved films per case), cases.jsonl, run_output.txt, note_embeddings.json (cache).

## Results (measured, 172 test films)
Regression: rating = -0.7556 + 0.003222·year + 0.004323·runtime + 0.00000902·votes.

| Model | MAE |
|---|---|
| Linear regression | 0.8237 |
| Mean baseline (6.068) | 0.8454 |
| Gemma + RAG (k=5) | 0.8581 |
| Gemma, no notes | 0.9058 |

All replies parsed (0 unparsed).

## Observations (from results.json)
- Order: regression < mean baseline < Gemma+RAG < Gemma no notes. Differences are small (0.82–0.91 on a 0–10 scale).
- RAG lowered Gemma's MAE from 0.906 to 0.858: better on 78 films, worse on 59, equal on 35.
- Regression beat Gemma+RAG on 86 of 172 films; Gemma+RAG was closer on 86 (hence close MAEs, but regression is better on average).
- Gemma without notes answered almost only 6.8 (91 films) or 6.2 (79 films): it ignores the numbers.
- Retrieval matched mostly on year: 83.8 % of retrieved notes were from the same year; scores 0.825–0.902. Runtime and votes
  barely steer embedding similarity. The mean of the 5 retrieved ratings alone would give MAE 0.9044 (computed after the fact).
- Rating is hard to predict from these features: worst cases are very low-rated old/obscure films, e.g. Madsalune (1923,
  19 votes, actual 2.0): regression 5.89, Gemma+RAG 7.2 (neighbours rated 6.2, 8.3, 6.6, 6.8, 6.0).
- High-votes cases: Druk (233,451 votes, actual 7.7): regression 8.36, Gemma+RAG 6.9, no notes 6.8 (neighbours were
  other 2020 films, ratings 4.6–7.5). Adams æbler (actual 7.7): regression 6.66, Gemma+RAG 7.2.
- Limits: one run, temperature 0, features explain little rating variance; no significance test.

## Time
Final run: 1057 s in the script (20 s setup + 1037 s test loop), 1086 s wall. An earlier attempt (23:23, aborted after ~46 films
because the GPU was at 100 % and 86 °C and single calls took up to 77 s) is in run_output_aborted_attempt1.txt and was discarded.
