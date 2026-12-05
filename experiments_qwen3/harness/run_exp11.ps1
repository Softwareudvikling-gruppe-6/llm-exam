# Experiment 11: rating prediction on the 513 test films, with the test films removed from the app's store.
# Usage (from the project root, stack already running):  powershell -File experiments_qwen3\harness\run_exp11.ps1
$ErrorActionPreference = "Continue"
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
$out = Join-Path $root "experiments_qwen3"
$d = Join-Path $out "11_rating_prediction_no_test_films"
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
Log "=== 11_rating_prediction_no_test_films setup start $(Get-Date -Format s)"
docker build --no-cache -q -t llmexam-harness "$root\experiments_qwen3\harness" | Out-Null
Wait-Llama
& docker run --rm -v "${d}:/out" -v "${root}\data:/data:ro" llmexam-harness python -u exp.py exp11_prepare /out/danish_movies_train_only.csv 2>&1 | ForEach-Object { Log "$_" }
# Second app build: the same app with the early "not covered" return removed and the Task line changed (11_main_predict.py).
$b = Join-Path $env:TEMP "llmexam_predict"
if (Test-Path $b) { Remove-Item -Recurse -Force $b }
New-Item -ItemType Directory $b | Out-Null
Copy-Item -Recurse "$root\app","$root\templates","$root\data","$root\requirements.txt","$root\Dockerfile" $b
Copy-Item "$out\11_main_predict.py" "$b\app\main.py" -Force
docker build -q -t llmexam-api-predict $b | Out-Null
docker rm -f api-exp11 2>$null | Out-Null
docker run --rm -v llmexam_store:/s --entrypoint cp llmexam-api /s/chunks.sqlite /s/chunks_exp11.sqlite
docker run -d --name api-exp11 --network $net -v "${d}:/inj" -v "llmexam_store:/app/store" -e LLAMA_BASE_URL=http://llama:8080/v1 -e EMBED_BASE_URL=http://embed:8080/v1 -e CHUNKS_DB=/app/store/chunks_exp11.sqlite -e FILMS_CSV=/inj/danish_movies_train_only.csv llmexam-api-predict | Out-Null
Log "warm-up api-exp11 start $(Get-Date -Format s)"
& docker run --rm --network $net llmexam-harness python -c "import httpx,time;t=time.time();r=httpx.post('http://api-exp11:8000/ask',json={'question':'Who directed Jagten (2012)?','notes':True},timeout=None);print('warm-up', r.status_code, round(time.time()-t,1), 's', r.text[-200:])" 2>&1 | ForEach-Object { Log "$_" }
Log "=== 11_rating_prediction_no_test_films start $(Get-Date -Format s) attempt 1"
$dargs = @("run","--rm","--network",$net,"-v","${d}:/out","-v","${out}:/gpu","-v","${root}\data:/data:ro","-e","API_URL_PREDICT=http://api-exp11:8000/ask") + $model + @("llmexam-harness","python","-u","exp.py","exp11_predict","/out")
& docker @dargs 2>&1 | ForEach-Object { "$_" } | Out-File -FilePath (Join-Path $d "run_output.txt") -Append -Encoding utf8
Log "=== 11_rating_prediction_no_test_films end $(Get-Date -Format s) exit=$LASTEXITCODE"