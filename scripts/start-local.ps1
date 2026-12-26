$ErrorActionPreference = 'Stop'
$wqxRoot = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
$wqxRuntime = Join-Path $wqxRoot 'runtime'
$wqxStateFile = Join-Path $wqxRuntime 'local-processes.json'
New-Item -ItemType Directory -Force -Path $wqxRuntime | Out-Null
$wqxRecords = @()
if (Test-Path -LiteralPath $wqxStateFile) {
    $wqxPrevious = Get-Content -LiteralPath $wqxStateFile -Raw | ConvertFrom-Json
    foreach ($wqxEntry in $wqxPrevious) {
        $wqxExisting = Get-Process -Id $wqxEntry.Id -ErrorAction SilentlyContinue
        if ($wqxExisting -and $wqxExisting.StartTime.ToUniversalTime().ToString('o') -eq $wqxEntry.Started) {
            if ($wqxExisting.Path -ne $wqxEntry.Path) { throw 'Cannot verify existing service path.' }
            $wqxRecords += $wqxEntry
        }
    }
}
foreach ($wqxPort in @(8000,5173)) {
    $wqxName = if ($wqxPort -eq 8000) { 'api' } else { 'frontend' }
    if ($wqxRecords.Name -contains $wqxName) { continue }
    $wqxClient = [Net.Sockets.TcpClient]::new()
    try {
        $wqxConnect = $wqxClient.ConnectAsync('127.0.0.1', $wqxPort)
        try { [void]$wqxConnect.Wait(500) } catch { }
        if ($wqxClient.Connected) { throw "Port $wqxPort is already used; no process was stopped." }
    } finally { $wqxClient.Dispose() }
}
$wqxPython = Join-Path $wqxRoot '.venv\Scripts\python.exe'
$wqxNode = (Get-Command node.exe).Source
$wqxServices = @(
    @{Name='api'; Exe=$wqxPython; Args=@('-u','backend/manage.py','runserver','127.0.0.1:8000','--noreload'); Dir=$wqxRoot},
    @{Name='worker'; Exe=$wqxPython; Args=@('-u','backend/manage.py','runworker'); Dir=$wqxRoot},
    @{Name='frontend'; Exe=$wqxNode; Args=@('node_modules/vite/bin/vite.js','--host','127.0.0.1','--port','5173','--strictPort'); Dir=(Join-Path $wqxRoot 'frontend')}
)
try {
    foreach ($wqxService in $wqxServices) {
        if ($wqxRecords.Name -contains $wqxService.Name) { continue }
        $wqxProc = Start-Process -FilePath $wqxService.Exe -ArgumentList $wqxService.Args -WorkingDirectory $wqxService.Dir -WindowStyle Hidden -RedirectStandardOutput (Join-Path $wqxRuntime ($wqxService.Name+'.out.log')) -RedirectStandardError (Join-Path $wqxRuntime ($wqxService.Name+'.err.log')) -PassThru
        $wqxRecords += @{Name=$wqxService.Name; Id=$wqxProc.Id; Started=$wqxProc.StartTime.ToUniversalTime().ToString('o'); Path=[IO.Path]::GetFullPath($wqxService.Exe)}
        ConvertTo-Json -InputObject @($wqxRecords) | Set-Content -LiteralPath $wqxStateFile -Encoding UTF8
    }
    $wqxReady = $false
    for ($wqxAttempt = 0; $wqxAttempt -lt 60; $wqxAttempt++) {
        try {
            $wqxHealth = Invoke-RestMethod -Uri 'http://127.0.0.1:5173/api/v1/health/' -TimeoutSec 2
            if ($wqxHealth.status -eq 'ok') { $wqxReady = $true; break }
        } catch { }
        Start-Sleep -Seconds 1
    }
    if (-not $wqxReady) { throw 'Services did not become healthy; check runtime logs.' }
    Write-Host 'Website ready: http://127.0.0.1:5173/ ; scheduled jobs remain controlled by .env (disabled by default).'
} catch { throw "Startup incomplete. Check runtime logs and use stop-local.ps1 to stop recorded services. $($_.Exception.Message)" }
