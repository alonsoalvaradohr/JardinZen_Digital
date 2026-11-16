<#
.SYNOPSIS
    audit_mega_sram.ps1 — Auditor determinista de SRAM para firmware Arduino Mega 2560 (JZ-041 / Pedido #5).
.DESCRIPTION
    Inspecciona las secciones .data y .bss del archivo .elf con avr-nm --size-sort.
    Valida el consumo de memoria RAM contra el tope duro de 4,423 bytes (54.0% de 8,192 B).
    Informa las 10 variables que más memoria ocupan y bloquea la aprobación si se supera el tope.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [string]$ElfPath,
    [string]$AvrNm = "avr-nm"
)

if (-not (Test-Path $ElfPath)) {
    Write-Error "Archivo ELF no encontrado: $ElfPath"
    exit 1
}

$pyScript = @"
import sys, hardware_gates, json
res = hardware_gates.audit_avr_elf_sram(sys.argv[1], avr_nm_bin=sys.argv[2])
for line in res.get('summary', []):
    print(line)
if not res.get('allowed', False):
    sys.exit(2)
"@

$tmpPy = Join-Path $env:TEMP "audit_sram_runner.py"
Set-Content -Path $tmpPy -Value $pyScript -Encoding UTF8

try {
    python $tmpPy $ElfPath $AvrNm
    $code = $LASTEXITCODE
    if ($code -ne 0) {
        Write-Host "`n[COMPUERTA BLOQUEADA] Se superó el límite de 4,423 bytes de SRAM en el Mega." -ForegroundColor Red
        exit 1
    }
} finally {
    if (Test-Path $tmpPy) { Remove-Item $tmpPy -Force }
}
