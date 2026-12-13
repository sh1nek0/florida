$ErrorActionPreference = 'Stop'
$floridaRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$floridaPython = (Get-Command python).Source
$floridaLocal = Join-Path $floridaRoot '.local'
$floridaStatusPath = Join-Path $floridaLocal 'state/media-sync-status.json'
if (Test-Path -LiteralPath $floridaStatusPath) {
    $floridaStatus = Get-Content -Raw -LiteralPath $floridaStatusPath | ConvertFrom-Json
    $floridaExisting = Get-CimInstance Win32_Process -Filter "ProcessId=$($floridaStatus.pid)" -ErrorAction SilentlyContinue
    if ($floridaExisting -and $floridaExisting.CommandLine -match '-m\s+collector\.sync_remote') {
        Write-Output "Media sync already running: PID $($floridaStatus.pid)."
        return
    }
}
$floridaProcess = Start-Process -FilePath $floridaPython -ArgumentList @('-u', '-m', 'collector.sync_remote', '--watch') -WorkingDirectory $floridaRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $floridaLocal 'media-sync.out.log') -RedirectStandardError (Join-Path $floridaLocal 'media-sync.log') -PassThru
Write-Output "Public Media Game sync started: PID $($floridaProcess.Id)."
