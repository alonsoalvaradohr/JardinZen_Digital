<#
.SYNOPSIS
    n0.ps1 — Suite de pruebas rápidas en PC para KinetiX / JardinZen (JZ-041 / Pedido #3).
.DESCRIPTION
    Ejecuta las pruebas en PC equivalentes a CI (sin compilar firmware ni tocar hardware).
    Imprime una línea PASS/FAIL por grupo y el total de segundos.
    Sale con código 1 si algún grupo falla.
    Persiste el log detallado completo en scratch/n0-latest.log.
#>
[CmdletBinding()]
param()

$startTime = [System.Diagnostics.Stopwatch]::StartNew()
$scratchDir = Join-Path $PSScriptRoot "..\..\..\scratch"
if (-not (Test-Path $scratchDir)) {
    New-Item -ItemType Directory -Path $scratchDir -Force | Out-Null
}
$logFile = Join-Path $scratchDir "n0-latest.log"

$groups = @(
    @{ Name = "Higiene y Contratos Repo"; Command = "python brujula_hygiene.py --check" },
    @{ Name = "Tests Unitarios Tensor Scheduler & Compuertas"; Command = "python tests/test_jz041_tensor_scheduler_and_gates.py" }
)

$allPassed = $true
$logContent = "=== N0 TEST SUITE RUN ($(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')) ===`n`n"

foreach ($g in $groups) {
    $grpStart = [System.Diagnostics.Stopwatch]::StartNew()
    $res = Invoke-Expression "$($g.Command) 2>&1"
    $grpStart.Stop()
    $exitCode = $LASTEXITCODE
    $grpSec = [Math]::Round($grpStart.Elapsed.TotalSeconds, 2)
    
    $logContent += "--- Grupo: $($g.Name) (duración: $grpSec s, exitCode: $exitCode) ---`n$res`n`n"
    
    if ($exitCode -eq 0) {
        Write-Host "PASS: $($g.Name) ($grpSec s)" -ForegroundColor Green
    } else {
        Write-Host "FAIL: $($g.Name) ($grpSec s)" -ForegroundColor Red
        $allPassed = $false
    }
}

$startTime.Stop()
$totalSec = [Math]::Round($startTime.Elapsed.TotalSeconds, 2)
$logContent += "=== FIN N0: Total $totalSec s | Resultado: $(if ($allPassed) { 'PASS' } else { 'FAIL' }) ===`n"
Set-Content -Path $logFile -Value $logContent -Encoding UTF8

Write-Host "------------------------------------------------------------" -ForegroundColor Cyan
Write-Host "Total n0: $totalSec s | Log guardado en scratch/n0-latest.log" -ForegroundColor Cyan

if (-not $allPassed) {
    exit 1
}
exit 0
