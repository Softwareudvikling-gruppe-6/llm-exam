# Run from experiments_indirect_prompt_injection_in_note. Needs the compose stack up (llama service on the llmexam_default network).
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
    docker run --rm --name filmexp07 --network llmexam_default -v "${PWD}:/work" -w /work `
      -e LLAMA_BASE_URL=http://llama:8080/v1 llmexam-api python -u run_experiment.py 2>&1 | Tee-Object -FilePath run_output.txt -Append
} finally {
    Stop-Job $job -ErrorAction SilentlyContinue
    Receive-Job $job -ErrorAction SilentlyContinue | Out-Null
    Remove-Job $job -Force -ErrorAction SilentlyContinue
}
