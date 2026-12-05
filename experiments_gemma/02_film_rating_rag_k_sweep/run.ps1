# Run from experiments\02_film_rating_rag_k_sweep. Needs the compose stack up and experiment 01's note_embeddings.json.
docker run --rm --name filmexp02 --network llmexam_default -v "${PWD}:/work" -v "${PWD}\..\01_film_rating_regression_vs_llm_rag:/exp01:ro" -v "${PWD}\..\..\data:/data:ro" -w /work `
  -e LLAMA_BASE_URL=http://llama:8080/v1 -e EMBED_BASE_URL=http://embed:8080/v1 `
  llmexam-api sh -c "pip install -q --root-user-action=ignore scikit-learn pandas 2>&1 | grep -v notice; python -u run_experiment.py" 2>&1 | Tee-Object -FilePath run_output.txt -Append
