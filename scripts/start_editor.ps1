$ErrorActionPreference = 'Stop'
$floridaRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$floridaLocal = Join-Path $floridaRoot '.local'
New-Item -ItemType Directory -Force -Path $floridaLocal | Out-Null
$floridaPidPath = Join-Path $floridaLocal 'editor.pid'
if (Test-Path -LiteralPath $floridaPidPath) {
    $floridaPid = (Get-Content -Raw -LiteralPath $floridaPidPath).Trim()
    $floridaExisting = Get-CimInstance Win32_Process -Filter "ProcessId=$floridaPid" -ErrorAction SilentlyContinue
    if ($floridaExisting -and $floridaExisting.CommandLine -match '-m\s+core\.local_server') {
        Write-Output "Identity editor already running: PID $floridaPid."
        return
    }
}
$floridaPython = (Get-Command python).Source
$floridaEditor = Start-Process -FilePath $floridaPython -ArgumentList @('-u','-m','core.local_server') -WorkingDirectory $floridaRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $floridaLocal 'editor.out.log') -RedirectStandardError (Join-Path $floridaLocal 'editor.err.log') -PassThru
$floridaEditor.Id | Set-Content -LiteralPath $floridaPidPath
Write-Output "Identity editor started: PID $($floridaEditor.Id)."
