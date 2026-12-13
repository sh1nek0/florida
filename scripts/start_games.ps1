$ErrorActionPreference = 'Stop'
$floridaRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
& (Join-Path $PSScriptRoot 'start_editor.ps1')
$floridaLocal = Join-Path $floridaRoot '.local'
New-Item -ItemType Directory -Force -Path $floridaLocal | Out-Null
$floridaStatusPath = Join-Path $floridaLocal 'state/games-status.json'
if (Test-Path -LiteralPath $floridaStatusPath) {
    $floridaStatus = Get-Content -Raw -LiteralPath $floridaStatusPath | ConvertFrom-Json
    $floridaExisting = Get-CimInstance Win32_Process -Filter "ProcessId=$($floridaStatus.pid)" -ErrorAction SilentlyContinue
    if ($floridaExisting -and $floridaExisting.CommandLine -match '-m\s+collector\.games') {
        Write-Output "Collector already running: PID $($floridaStatus.pid)."
        return
    }
}
$floridaPython = (Get-Command python).Source
$floridaProcess = Start-Process -FilePath $floridaPython -ArgumentList @('-u', '-m', 'collector.games', '--watch', '--transport', 'curl') -WorkingDirectory $floridaRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $floridaLocal 'games-worker.out.log') -RedirectStandardError (Join-Path $floridaLocal 'games-worker.log') -PassThru
$floridaProcess.Id | Set-Content -LiteralPath (Join-Path $floridaLocal 'games-worker.pid')
Write-Output "Collector started: PID $($floridaProcess.Id). Status: .local/state/games-status.json"
