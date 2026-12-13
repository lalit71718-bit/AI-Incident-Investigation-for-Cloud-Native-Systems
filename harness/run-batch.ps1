# Usage: powershell -File harness/run-batch.ps1 F01 F02 ...   Runs faults one at a time and checks each run. DEMO_DIR must be set.
param([Parameter(ValueFromRemainingArguments=$true)][string[]]$Faults)
# Refuse to run against a broken demo: a stopped dependency looks exactly like an injected fault and ruins the result.
function Test-DemoHealthy {
  foreach ($c in "astronomy-db","product-catalog","payment","cart","ad","frontend","frontend-proxy","otel-collector","load-generator") {
    $state = docker inspect $c --format "{{.State.Status}}|{{if .State.Health}}{{.State.Health.Status}}{{end}}|{{.RestartCount}}" 2>$null
    if (-not $state -or $state -notmatch "^running\|(healthy)?\|") { "demo not healthy: $c is $state"; return $false }
  }
  $before = docker inspect product-catalog --format "{{.RestartCount}}"
  Start-Sleep 30
  if ((docker inspect product-catalog --format "{{.RestartCount}}") -ne $before) { "demo not healthy: product-catalog is restarting"; return $false }
  return $true
}

foreach ($f in $Faults) {
  $check = @(Test-DemoHealthy)
  if ($check[-1] -ne $true) { $check[0]; "=== batch aborted before $f ==="; exit 1 }
  "=== $f started $(Get-Date -Format s) ==="
  npm run fault:run -- $f --wait 420 --minutes 7 --settle 300 2>&1 | Select-Object -Last 6
  node harness/check-run.mjs | Select-String "^$f "
}
"=== batch done $(Get-Date -Format s) ==="
