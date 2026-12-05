# Experiment 11b: the same 513 rating-prediction questions as 11, sent to the normal app without RAG.
# Usage (from the project root, stack already started):  powershell -File experiments_qwen3\harness\run_exp11b.ps1
$ErrorActionPreference = "Continue"
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
$out = Join-Path $root "experiments_qwen3"
$d = Join-Path $out "11b_rating_prediction_llm_only"
New-Item -ItemType Directory -Force $d | Out-Null
Set-Location $root
$net = "llmexam_default"
$model = @("-e","MODEL_NAME=Qwen3.5-4B Q8_0 (unsloth/Qwen3.5-4B-MTP-GGUF, draft-mtp)","-e","MODEL_FILE=models/qwen3.5/Qwen3.5-4B-Q8_0.gguf","-e","MODEL_SHA256=4f40ff26e3b6e23888e520e9c33d9a309d919b940cd1375b421710c6cb6cc8dd")
Add-Type -Namespace Win -Name Power -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint f);'
[Win.Power]::SetThreadExecutionState([uint32]"0x80000001") | Out-Null
function Log([string]$m) { $m | ForEach-Object { $_; Add-Content -Path (Join-Path $out "progress.log") -Value $_ -Encoding utf8 } }
function Wait-Llama {
    for ($i = 0; $i -lt 120; $i++) {
        try { $h = Invoke-RestMethod http://localhost:8080/health -TimeoutSec 5; if ($h.status -eq "ok") { return } } catch {}
        Start-Sleep 5
    }
    throw "llama did not become healthy"
}
function Warm-Api([string]$url) {
    "warm-up $url start $(Get-Date -Format s)" | Add-Content -Path (Join-Path $out "progress.log") -Encoding utf8
    & docker run --rm --network $net llmexam-harness python -c "import httpx,time;t=time.time();r=httpx.post('$url',json={'question':'Who directed Jagten (2012)?','notes':False},timeout=None);print('warm-up', r.status_code, round(time.time()-t,1), 's', r.text[-200:])" 2>&1 | ForEach-Object { "$_" } | Add-Content -Path (Join-Path $out "progress.log") -Encoding utf8
}
Log "=== 11b_rating_prediction_llm_only setup start $(Get-Date -Format s)"
docker build --no-cache -q -t llmexam-harness "$root\experiments_qwen3\harness" | Out-Null
Wait-Llama
# API may still be starting; retry the warm-up a few times.
$ok = $false
for ($i = 0; $i -lt 12; $i++) {
    try {
        Warm-Api "http://api:8000/ask"
        if ((Get-Content (Join-Path $out "progress.log") -Tail 3) -match "warm-up 200") { $ok = $true; break }
    } catch {}
    Start-Sleep 5
}
if (-not $ok) { Log "warm-up did not return 200; continuing anyway so the first question can load the app" }
Log "=== 11b_rating_prediction_llm_only start $(Get-Date -Format s) attempt 1"
$dargs = @("run","--rm","--network",$net,"-v","${d}:/out","-v","${out}:/gpu","-v","${root}\data:/data:ro") + $model + @("llmexam-harness","python","-u","exp.py","exp11b_predict","/out")
& docker @dargs 2>&1 | ForEach-Object { "$_" } | Out-File -FilePath (Join-Path $d "run_output.txt") -Append -Encoding utf8
Log "=== 11b_rating_prediction_llm_only end $(Get-Date -Format s) exit=$LASTEXITCODE"