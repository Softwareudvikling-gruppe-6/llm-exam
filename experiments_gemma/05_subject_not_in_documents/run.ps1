# Run from experiments\05_subject_not_in_documents. Needs the compose stack up (api service on port 8000 inside the network).
# GPU temperature/utilisation is logged every 30 s to gpu_log.csv (header: timestamp,temperature_c,utilization_pct).
$log = Join-Path $PWD "gpu_log.csv"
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
    docker run --rm --name filmexp05 --network llmexam_default -v "${PWD}:/work" -v "${PWD}\..\..\data:/data:ro" -w /work `
      -e API_URL=http://api:8000/ask llmexam-api sh -c "pip install -q --root-user-action=ignore scikit-learn pandas 2>&1 | grep -v notice; python -u run_experiment.py" 2>&1 | Tee-Object -FilePath run_output.txt -Append
} finally {
    Stop-Job $job -ErrorAction SilentlyContinue
    Receive-Job $job -ErrorAction SilentlyContinue | Out-Null
    Remove-Job $job -Force -ErrorAction SilentlyContinue
}
