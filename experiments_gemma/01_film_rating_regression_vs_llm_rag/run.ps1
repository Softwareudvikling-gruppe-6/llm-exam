# Run from this folder (experiments\01_film_rating_regression_vs_llm_rag). Needs the compose stack up.
docker run --rm --network llmexam_default -v "${PWD}:/work" -v "${PWD}\..\..\data:/data:ro" -w /work `
  -e LLAMA_BASE_URL=http://llama:8080/v1 -e EMBED_BASE_URL=http://embed:8080/v1 `
  llmexam-api sh -c "pip install -q scikit-learn pandas && python run_experiment.py" 2>&1 | Tee-Object -FilePath run_output.txt
