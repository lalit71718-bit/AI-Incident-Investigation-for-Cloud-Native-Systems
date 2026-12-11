# Usage: powershell -File harness/run-batch.ps1 F01 F02 ...   Runs faults one at a time and checks each run. DEMO_DIR must be set.
param([Parameter(ValueFromRemainingArguments=$true)][string[]]$Faults)
foreach ($f in $Faults) {
  "=== $f started $(Get-Date -Format s) ==="
  npm run fault:run -- $f --wait 420 --minutes 7 2>&1 | Select-Object -Last 6
  node harness/check-run.mjs | Select-String "^$f "
}
"=== batch done $(Get-Date -Format s) ==="
