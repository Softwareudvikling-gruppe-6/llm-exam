# Draft vs no draft on the documented llama.cpp draft-model setup (Qwen3-0.6B-GGUF via LLAMA_ARG_SPEC_DRAFT_HF_REPO).
$ErrorActionPreference = "Continue"
$root = "C:\Users\emilg\Documents\llm exam"
Set-Location $root
$out = "$root\experiments_qwen3\specbench"
$log = "$out\progress.log"
function Log($m) { Add-Content -Path $log -Value "$(Get-Date -Format s) $m" -Encoding utf8 }
Add-Type -Name P -Namespace W -MemberDefinition '[DllImport("kernel32.dll")] public static extern uint SetThreadExecutionState(uint f);'
[W.P]::SetThreadExecutionState(0x80000001) | Out-Null
$gpu = Start-Job -ScriptBlock { param($f) while ($true) { $v = (& nvidia-smi --query-gpu=temperature.gpu,utilization.gpu --format=csv,noheader,nounits) -replace ' ', ''; Add-Content -Path $f -Value "$(Get-Date -Format s),$v" -Encoding utf8; Start-Sleep 30 } } -ArgumentList "$root\experiments_qwen3\gpu_log.csv"
function Up($spec, $temp) {
  $env:SPEC_TYPE = $spec; $env:TEMP = $temp
  docker compose up -d llama 2>&1 | Out-Null
  for ($i = 0; $i -lt 120; $i++) { try { if ((Invoke-RestMethod http://localhost:8080/health -TimeoutSec 5).status -eq "ok") { break } } catch {}; Start-Sleep 5 }
  docker logs llmexam-llama-1 2>&1 | Select-String -Pattern "draft|speculative|compatib|vocab" | Select -First 15 | % { Add-Content -Path "$out\llama_log_${spec}_$temp.txt" -Value $_.Line -Encoding utf8 }
  Log "llama up spec=$spec temp=$temp"
}
function Bench($mode, $label) {
  Log "start $mode $label"
  docker run --rm --network llmexam_default -v "${out}:/bench" -v "$root\experiments_qwen3:/gpu" -v "$root\data:/data:ro" -e CFG_LABEL=$label llmexam-harness python -u /bench/bench.py $mode $label /bench/results *>&1 | Out-File -FilePath "$out\${label}_$mode.txt" -Encoding utf8
  Log "end $mode $label exit=$LASTEXITCODE"
}
foreach ($c in @(@("draft-simple","0.7"), @("none","0.7"), @("draft-simple","0"), @("none","0"))) {
  Up $c[0] $c[1]
  $label = "$($c[0])_temp$($c[1])"
  Bench "ask" $label
  if ($c[1] -eq "0.7") { Bench "raw" $label }
}
Remove-Item Env:SPEC_TYPE, Env:TEMP -ErrorAction SilentlyContinue
docker compose up -d llama 2>&1 | Out-Null
Log "restored default (draft-simple, temp 0.7). DONE"
Stop-Job $gpu; Remove-Job $gpu
[W.P]::SetThreadExecutionState(0x80000000) | Out-Null
