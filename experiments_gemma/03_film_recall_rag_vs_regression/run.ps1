# Run from experiments\03_film_recall_rag_vs_regression. Needs the compose stack up (api service on port 8000 inside the network).
docker run --rm --name filmexp03 --network llmexam_default -v "${PWD}:/work" -v "${PWD}\..\..\data:/data:ro" -w /work `
  -e API_URL=http://api:8000/ask llmexam-api sh -c "pip install -q --root-user-action=ignore scikit-learn pandas 2>&1 | grep -v notice; python -u run_experiment.py" 2>&1 | Tee-Object -FilePath run_output.txt -Append
