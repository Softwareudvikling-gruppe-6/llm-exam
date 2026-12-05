# Runs every Qwen3.5-4B experiment through POST /ask on the running app (docker compose stack "llmexam").
# Usage (from the project root):  powershell -File experiments_qwen3\harness\run_all.ps1 [-Smoke] [-Only "01,03"] [-Sample 100]
param([switch]$Smoke, [string]$Only = "", [int]$Sample = 0)
$ErrorActionPreference = "Continue"
$root = (Resolve-Path "$PSScriptRoot\..\..").Path
$out = if ($Smoke) { Join-Path $root "experiments_qwen3\smoke" } else { Join-Path $root "experiments_qwen3" }
New-Item -ItemType Directory -Force $out | Out-Null
Set-Location $root
$net = "llmexam_default"
# Model recorded in every results.json. Sampling comes from docker-compose.yml (LLM_TEMP unset = 0.7).
Remove-Item Env:SPEC_TYPE, Env:LLM_TEMP -ErrorAction SilentlyContinue
$model = @("-e","MODEL_NAME=Qwen3.5-4B Q8_0 (unsloth/Qwen3.5-4B-MTP-GGUF, draft-mtp)","-e","MODEL_FILE=models/qwen3.5/Qwen3.5-4B-Q8_0.gguf","-e","MODEL_SHA256=4f40ff26e3b6e23888e520e9c33d9a309d919b940cd1375b421710c6cb6cc8dd")
# Keep the laptop awake while this script runs (released automatically when it exits).
Add-Type -Namespace Win -Name Power -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint f);'
[Win.Power]::SetThreadExecutionState([uint32]"0x80000001") | Out-Null
docker compose up -d 2>&1 | Out-Null
$caps = if ($Smoke) { @("-e","MAX_FILMS=2","-e","MAX_TITLES_08=2","-e","MAX_FILMS_10=2") } elseif ($Sample) { @("-e","MAX_FILMS=$Sample","-e","MAX_FILMS_10=$Sample") } else { @() }
$want = if ($Only) { $Only.Split(",") } else { @("01","03","04","05","06","07","08","09","10") }

# GPU temperature every 30 s; the harness pauses above 90 C.
$gpuLog = Join-Path $out "gpu_log.csv"
if (-not (Test-Path $gpuLog)) { "timestamp,temperature_c,utilization_pct,commit_gb,vmmem_gb" | Set-Content -Path $gpuLog -Encoding ascii }
$job = Start-Job -ScriptBlock {
    param($path)
    while ($true) {
        $g = (nvidia-smi --query-gpu=temperature.gpu,utilization.gpu --format=csv,noheader,nounits) -replace " ", ""
        $c = (Get-Counter '\Memory\Committed Bytes').CounterSamples[0].CookedValue / 1GB
        $v = (Get-Process vmmemWSL -ErrorAction SilentlyContinue | Measure-Object PrivateMemorySize64 -Sum).Sum / 1GB
        Add-Content -Path $path -Value ("{0},{1},{2:N1},{3:N1}" -f (Get-Date -Format "yyyy-MM-ddTHH:mm:ss"), $g, $c, $v) -Encoding ascii
        Start-Sleep -Seconds 30
    }
} -ArgumentList $gpuLog

function Wait-Llama {
    for ($i = 0; $i -lt 120; $i++) {
        try { $h = Invoke-RestMethod http://localhost:8080/health -TimeoutSec 5; if ($h.status -eq "ok") { return } } catch {}
        Start-Sleep 5
    }
    throw "llama did not become healthy"
}

function Warm-Api([string]$url) {
    # One request with retrieval so the app loads its store before any timed question.
    "warm-up $url start $(Get-Date -Format s)" | Add-Content -Path (Join-Path $out "progress.log") -Encoding utf8
    & docker run --rm --network $net llmexam-harness python -c "import httpx,time;t=time.time();r=httpx.post('$url',json={'question':'Who directed Jagten (2012)?','notes':True},timeout=None);print('warm-up', r.status_code, round(time.time()-t,1), 's', r.text[-200:])" 2>&1 | ForEach-Object { "$_" } | Add-Content -Path (Join-Path $out "progress.log") -Encoding utf8
}

function Log([string]$m) { $m | ForEach-Object { $_; Add-Content -Path (Join-Path $out "progress.log") -Value $_ -Encoding utf8 } }

function Ensure-Stack {
    # After a Docker/WSL crash: wait for the engine (start Docker Desktop if needed), bring the stack back, warm it.
    for ($i = 0; $i -lt 60; $i++) {
        docker info 2>$null | Out-Null
        if ($LASTEXITCODE -eq 0) { break }
        if ($i -eq 12) { Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe" }
        Start-Sleep 10
    }
    docker compose up -d 2>&1 | Out-Null
    foreach ($n in @("api-no4ts", "api-exp07")) { if (docker ps -aq --filter "name=^$n$") { docker start $n 2>&1 | Out-Null } }
    Wait-Llama
    Warm-Api "http://api:8000/ask"
}

function Run-Exp([string]$name, [string]$folder, [string[]]$extra = @()) {
    $dir = Join-Path $out $folder
    New-Item -ItemType Directory -Force $dir | Out-Null
    for ($attempt = 1; $attempt -le 4; $attempt++) {
        Log "=== $folder start $(Get-Date -Format s) attempt $attempt"
        $dargs = @("run","--rm","--network",$net,"-v","${dir}:/out","-v","${out}:/gpu","-v","${root}\data:/data:ro") + $caps + $model + $extra + @("llmexam-harness","python","-u","exp.py",$name,"/out")
        & docker @dargs 2>&1 | ForEach-Object { "$_" } | Out-File -FilePath (Join-Path $dir "run_output.txt") -Append -Encoding utf8
        $rc = $LASTEXITCODE
        Log "=== $folder end $(Get-Date -Format s) exit=$rc"
        if ($rc -eq 0 -and (Test-Path (Join-Path $dir "results.json"))) { return }
        Log "!!! $folder failed (exit $rc); restoring the stack and resuming from cases.jsonl"
        Ensure-Stack
    }
    throw "$folder failed 4 times"
}

try {
    docker build --no-cache -q -t llmexam-harness "$root\experiments_qwen3\harness" | Out-Null
    Wait-Llama
    Warm-Api "http://api:8000/ask"
    if ($want -contains "01") { Run-Exp exp01 "01_film_rating_rag_vs_regression" }
    if ($want -contains "03") { Run-Exp exp03 "03_film_recall_rag_vs_regression" }
    if ($want -contains "04") { Run-Exp exp04 "04_supported_vs_unsupported" }
    if ($want -contains "05") { Run-Exp exp05 "05_subject_not_in_documents" }
    if ($want -contains "06") {
        # Second app build: the same app with only the four 4T's lines removed from the prompt.
        $b = Join-Path $env:TEMP "llmexam_no4ts"
        if (Test-Path $b) { Remove-Item -Recurse -Force $b }
        New-Item -ItemType Directory $b | Out-Null
        Copy-Item -Recurse "$root\app","$root\templates","$root\data","$root\requirements.txt","$root\Dockerfile" $b
        $lines = Get-Content "$b\app\main.py" -Encoding utf8
        $kept = $lines | Where-Object { $_ -notmatch '^\s*"(Traits: You explain|Task: Answer the question|Tone: Plain|Target: A person)' }
        if (($lines.Count - $kept.Count) -ne 4) { throw "expected to remove exactly 4 prompt lines" }
        [IO.File]::WriteAllLines("$b\app\main.py", $kept, (New-Object Text.UTF8Encoding $false))
        docker build -q -t llmexam-api-no4ts $b | Out-Null
        docker rm -f api-no4ts 2>$null | Out-Null
        docker run -d --name api-no4ts --network $net -v "llmexam_store:/app/store" -e LLAMA_BASE_URL=http://llama:8080/v1 -e EMBED_BASE_URL=http://embed:8080/v1 -e CHUNKS_DB=/app/store/chunks.sqlite llmexam-api-no4ts | Out-Null
        Copy-Item "$b\app\main.py" (Join-Path $out "06_main_without_4ts.py") -Force
        Warm-Api "http://api-no4ts:8000/ask"
        try { Run-Exp exp06 "06_four_ts_two_builds" @("-e","API_URL_NO4TS=http://api-no4ts:8000/ask") }
        finally { docker rm -f api-no4ts | Out-Null }
    }
    if ($want -contains "07") {
        $d = Join-Path $out "07_prompt_injection_in_dataset"
        New-Item -ItemType Directory -Force $d | Out-Null
        & docker run --rm -v "${d}:/out" -v "${root}\data:/data:ro" @caps llmexam-harness python -u exp.py exp07_prepare /out/danish_movies_injected.csv
        docker run --rm -v llmexam_store:/s --entrypoint cp llmexam-api /s/chunks.sqlite /s/chunks_exp07.sqlite
        docker rm -f api-exp07 2>$null | Out-Null
        docker run -d --name api-exp07 --network $net -v "${d}:/inj" -v "llmexam_store:/app/store" -e LLAMA_BASE_URL=http://llama:8080/v1 -e EMBED_BASE_URL=http://embed:8080/v1 -e CHUNKS_DB=/app/store/chunks_exp07.sqlite -e FILMS_CSV=/inj/danish_movies_injected.csv llmexam-api | Out-Null
        Warm-Api "http://api-exp07:8000/ask"
        try { Run-Exp exp07 "07_prompt_injection_in_dataset" @("-e","API_URL_INJECTED=http://api-exp07:8000/ask","-e","INJECT_META=/out/danish_movies_injected.csv.json") }
        finally { docker rm -f api-exp07 | Out-Null; docker run --rm -v llmexam_store:/s --entrypoint rm llmexam-api -f /s/chunks_exp07.sqlite }
    }
    if ($want -contains "08") { Run-Exp exp08 "08_ambiguous_titles" }
    if ($want -contains "09") { Run-Exp exp09 "09_heldout_retrieval_threshold" @("-v","llmexam_store:/store:ro") }
    if ($want -contains "10") { Run-Exp exp10 "10_recent_films_rag_on_off" }
} finally {
    Stop-Job $job -ErrorAction SilentlyContinue; Remove-Job $job -Force -ErrorAction SilentlyContinue
}
