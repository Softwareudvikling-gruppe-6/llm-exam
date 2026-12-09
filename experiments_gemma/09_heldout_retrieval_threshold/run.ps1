# Run from experiments\09_heldout_retrieval_threshold.
# Uses the running api container's store and embed service only (no /ask, no llama).
# GPU temperature/utilisation is logged every 30 s to gpu_log.csv (header: timestamp,temperature_c,utilization_pct).
$ErrorActionPreference = "Continue"
$here = $PWD
$log = Join-Path $here "gpu_log.csv"
"timestamp,temperature_c,utilization_pct" | Set-Content -Path $log -Encoding utf8
$job = Start-Job -ScriptBlock {
    param($path)
    while ($true) {
        $stamp = Get-Date -Format "yyyy-MM-ddTHH:mm:ss"
        $gpu = nvidia-smi --query-gpu=temperature.gpu,utilization.gpu --format=csv,noheader,nounits
        $gpu = ($gpu -replace " ", "")
        Add-Content -Path $path -Value "$stamp,$gpu" -Encoding utf8
        Start-Sleep -Seconds 30
    }
} -ArgumentList $log
try {
    docker exec llmexam-api-1 rm -rf /tmp/filmexp09
    docker exec llmexam-api-1 mkdir -p /tmp/filmexp09
    docker cp (Join-Path $here "run_experiment.py") llmexam-api-1:/tmp/filmexp09/run_experiment.py
    docker cp (Join-Path $here "..\..\tests\fixtures\ten_films.csv") llmexam-api-1:/tmp/filmexp09/ten_films.csv
    docker exec -w /tmp/filmexp09 -e PYTHONPATH=/app -e DATA=/app/data/danish_movies.csv -e TEN_FILMS=/tmp/filmexp09/ten_films.csv -e CHUNKS=/app/chunks.sqlite -e CASES=/tmp/filmexp09/cases.jsonl -e RESULTS=/tmp/filmexp09/results.json llmexam-api-1 python -u /tmp/filmexp09/run_experiment.py 2>&1 | Tee-Object -FilePath (Join-Path $here "run_output.txt") -Append
    docker cp llmexam-api-1:/tmp/filmexp09/cases.jsonl (Join-Path $here "cases.jsonl")
    docker cp llmexam-api-1:/tmp/filmexp09/results.json (Join-Path $here "results.json")
} finally {
    Stop-Job $job -ErrorAction SilentlyContinue
    Receive-Job $job -ErrorAction SilentlyContinue | Out-Null
    Remove-Job $job -Force -ErrorAction SilentlyContinue
    docker exec llmexam-api-1 rm -rf /tmp/filmexp09
}
