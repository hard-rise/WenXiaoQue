$ErrorActionPreference = 'Stop'
$wqxRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$wqxStateFile = Join-Path $wqxRoot 'runtime\local-processes.json'
if (-not (Test-Path -LiteralPath $wqxStateFile)) { Write-Host 'No managed process record.'; return }
$wqxRecords = Get-Content -LiteralPath $wqxStateFile -Raw | ConvertFrom-Json
foreach ($wqxEntry in $wqxRecords) {
    $wqxProc = Get-Process -Id $wqxEntry.Id -ErrorAction SilentlyContinue
    if ($wqxProc -and (-not $wqxProc.Path -or -not $wqxProc.StartTime)) {
        throw "Cannot verify $($wqxEntry.Name) (PID $($wqxEntry.Id)). Process records were kept; retry with the Windows account that started it."
    }
    if ($wqxProc -and $wqxProc.Path -eq $wqxEntry.Path -and $wqxProc.StartTime.ToUniversalTime().ToString('o') -eq $wqxEntry.Started) {
        & taskkill.exe /PID $wqxProc.Id /T /F | Out-Null
        if ($LASTEXITCODE -ne 0) {
            throw "Could not stop $($wqxEntry.Name) (PID $($wqxProc.Id)). Process records were kept; retry with the same Windows account that started it."
        }
        Write-Host "Stopped $($wqxEntry.Name). Interrupted jobs will be marked on worker restart."
    }
}
Remove-Item -LiteralPath $wqxStateFile
