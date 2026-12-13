$ErrorActionPreference = 'Stop'
$floridaRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$floridaState = Join-Path $floridaRoot '.local/state'
New-Item -ItemType Directory -Force -Path $floridaState | Out-Null
Set-Content -LiteralPath (Join-Path $floridaState 'games-stop') -Value 'Stop requested by operator'
Set-Content -LiteralPath (Join-Path $floridaState 'media-sync-stop') -Value 'Stop requested by operator'
Write-Output 'Stop requested. The collector will finish its current page and save the local export.'
