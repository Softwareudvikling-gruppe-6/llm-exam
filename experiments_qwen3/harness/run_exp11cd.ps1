# Experiments 11c and 11d: structured JSON rating output, RAG and no-RAG.
# Usage (from the project root, stack already started):  powershell -File experiments_qwen3\harness\run_exp11cd.ps1
$ErrorActionPreference = "Continue"
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
$out = Join-Path $root "experiments_qwen3"
$d11 = Join-Path $out "11_rating_prediction_no_test_films"
$dc = Join-Path $out "11c_structured_rag"
$dd = Join-Path $out "11d_structured_llm_only"
New-Item -ItemType Directory -Force $dc | Out-Null
New-Item -ItemType Directory -Force $dd | Out-Null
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
function Build-ApiCopy([string]$mainSrc, [string]$tag) {
    $b = Join-Path $env:TEMP ("llmexam_" + $tag.Replace("llmexam-api-",""))
    if (Test-Path $b) { Remove-Item -Recurse -Force $b }
    New-Item -ItemType Directory $b | Out-Null
    Copy-Item -Recurse "$root\app","$root\templates","$root\data","$root\requirements.txt","$root\Dockerfile" $b
    Copy-Item $mainSrc "$b\app\main.py" -Force
    docker build -q -t $tag $b | Out-Null
}
$probePath = Join-Path $PSScriptRoot "probe_structured.py"
function Probe-Ask([string]$url, [string]$ragFlag, [string]$label) {
    Log "probe $label $url notes=$ragFlag start $(Get-Date -Format s)"
    $lines = & docker run --rm --network $net -v "${probePath}:/probe.py:ro" llmexam-harness python /probe.py $url $ragFlag 2>&1 | ForEach-Object { "$_" }
    $lines | ForEach-Object { Log $_ }
    if ($LASTEXITCODE -ne 0 -or ($lines -join "`n") -notmatch "(?m)^OK ") {
        throw "probe failed for $label; not starting the 513-film runs"
    }
}
Log "=== 11c/11d structured-output setup start $(Get-Date -Format s)"
Log "11b was stopped at Emil's request (t142u) after 357 of 513 cases; partial files kept in 11b_rating_prediction_llm_only, no results.json."
docker build --no-cache -q -t llmexam-harness "$root\experiments_qwen3\harness" | Out-Null
Wait-Llama
Build-ApiCopy (Join-Path $out "11_main_predict.py") "llmexam-api-predict-structured"
Build-ApiCopy (Join-Path $out "11d_main_structured.py") "llmexam-api-norag-structured"
docker rm -f api-exp11c api-exp11d 2>$null | Out-Null
if (-not (Test-Path (Join-Path $d11 "danish_movies_train_only.csv"))) { throw "missing training-only CSV from experiment 11" }
docker run -d --name api-exp11c --network $net -v "${d11}:/inj" -v "llmexam_store:/app/store" -e LLAMA_BASE_URL=http://llama:8080/v1 -e EMBED_BASE_URL=http://embed:8080/v1 -e CHUNKS_DB=/app/store/chunks_exp11.sqlite -e FILMS_CSV=/inj/danish_movies_train_only.csv llmexam-api-predict-structured | Out-Null
docker run -d --name api-exp11d --network $net -e LLAMA_BASE_URL=http://llama:8080/v1 -e EMBED_BASE_URL=http://embed:8080/v1 llmexam-api-norag-structured | Out-Null
Start-Sleep 5
Probe-Ask "http://api-exp11c:8000/ask" "true" "11c RAG structured"
Probe-Ask "http://api-exp11d:8000/ask" "false" "11d no-RAG structured"
Log "=== 11c_structured_rag start $(Get-Date -Format s) attempt 1"
$dargsC = @("run","--rm","--network",$net,"-v","${dc}:/out","-v","${out}:/gpu","-v","${root}\data:/data:ro","-e","API_URL_PREDICT=http://api-exp11c:8000/ask") + $model + @("llmexam-harness","python","-u","exp.py","exp11c_predict","/out")
& docker @dargsC 2>&1 | ForEach-Object { "$_" } | Out-File -FilePath (Join-Path $dc "run_output.txt") -Append -Encoding utf8
$rcC = $LASTEXITCODE
Log "=== 11c_structured_rag end $(Get-Date -Format s) exit=$rcC"
if ($rcC -ne 0 -or -not (Test-Path (Join-Path $dc "results.json"))) { throw "11c failed; not starting 11d" }
Log "=== 11d_structured_llm_only start $(Get-Date -Format s) attempt 1"
$dargsD = @("run","--rm","--network",$net,"-v","${dd}:/out","-v","${out}:/gpu","-v","${root}\data:/data:ro","-e","API_URL_STRUCTURED_NO_RAG=http://api-exp11d:8000/ask") + $model + @("llmexam-harness","python","-u","exp.py","exp11d_predict","/out")
& docker @dargsD 2>&1 | ForEach-Object { "$_" } | Out-File -FilePath (Join-Path $dd "run_output.txt") -Append -Encoding utf8
$rcD = $LASTEXITCODE
Log "=== 11d_structured_llm_only end $(Get-Date -Format s) exit=$rcD"
if ($rcD -ne 0 -or -not (Test-Path (Join-Path $dd "results.json"))) { throw "11d failed" }
