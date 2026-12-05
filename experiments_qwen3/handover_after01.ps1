# One-off: when 01 finishes, stop the old suite process (it still has 09 and 11 queued in memory)
# and relaunch the edited run_all.ps1 for 03-08 only, so the suite pauses before 09.
$e = "C:\Users\emilg\Documents\llm exam\experiments_qwen3"
while (-not (Test-Path "$e\01_film_rating_rag_vs_regression\results.json")) {
    if (-not (Get-Process -Id 47732 -EA SilentlyContinue)) { Add-Content "$e\progress.log" "!!! handover: PID 47732 ended before 01 finished; not relaunching" -Encoding utf8; exit }
    Start-Sleep 5
}
$kids = Get-CimInstance Win32_Process | ? { $_.ParentProcessId -eq 47732 }
Stop-Process -Id 47732 -Force
$kids | % { Stop-Process -Id $_.ProcessId -Force -EA SilentlyContinue }
docker ps --filter ancestor=llmexam-harness -q | % { docker kill $_ | Out-Null }
Add-Content "$e\progress.log" "=== handover $(Get-Date -Format s): 01 finished; old process stopped (11 removed; 09 replaced by the retrieval-only design); relaunching for 03,04,05,06,07,08,09,10" -Encoding utf8
Rename-Item "$e\full_run.log" "full_run_attempt3.log"; Rename-Item "$e\full_run.err" "full_run_attempt3.err"
$p = Start-Process powershell -ArgumentList '-NoProfile','-ExecutionPolicy','Bypass','-File','"C:\Users\emilg\Documents\llm exam\experiments_qwen3\harness\run_all.ps1"','-Only','03,04,05,06,07,08,09,10' -WorkingDirectory "C:\Users\emilg\Documents\llm exam" -WindowStyle Hidden -RedirectStandardOutput "$e\full_run.log" -RedirectStandardError "$e\full_run.err" -PassThru
Add-Content "$e\progress.log" "=== relaunched PID $($p.Id) $(Get-Date -Format s)" -Encoding utf8

