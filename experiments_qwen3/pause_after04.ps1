# One-off: Emil is reconsidering 04/05/06 (hold). When 04 finishes, stop the suite before 05 runs.
$e = "C:\Users\emilg\Documents\llm exam\experiments_qwen3"
while (-not (Test-Path "$e\04_supported_vs_unsupported\results.json")) {
    if (-not (Get-Process -Id 23900 -EA SilentlyContinue)) { Add-Content "$e\progress.log" "!!! pause watcher: PID 23900 ended before 04 finished" -Encoding utf8; exit }
    Start-Sleep 2
}
$kids = Get-CimInstance Win32_Process | ? { $_.ParentProcessId -eq 23900 }
Stop-Process -Id 23900 -Force
$kids | % { Stop-Process -Id $_.ProcessId -Force -EA SilentlyContinue }
docker ps --filter ancestor=llmexam-harness -q | % { docker kill $_ | Out-Null }
docker rm -f api-no4ts 2>$null | Out-Null
$n = if (Test-Path "$e\05_subject_not_in_documents\cases.jsonl") { (Get-Content "$e\05_subject_not_in_documents\cases.jsonl").Count } else { 0 }
Add-Content "$e\progress.log" "=== paused $(Get-Date -Format s): 04 finished; suite stopped before 05 (hold: Emil reconsidering 04/05/06). 05 cases saved: $n" -Encoding utf8
