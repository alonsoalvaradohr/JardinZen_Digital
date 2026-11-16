<#
.SYNOPSIS
    preflight.ps1 — Inspección pasiva de puertos COM para KinetiX / JardinZen (JZ-041 / Pedido #3).
.DESCRIPTION
    Comprueba que los puertos existen y qué dispositivo USB hay en cada uno.
    Garantía Zero-Movement: NUNCA abre el puerto serie para enviar bytes (evita pulso DTR y auto-reset en Mega).
    No carga firmware ni envía comandos de movimiento.
    Salida máxima: 5 líneas.
#>
[CmdletBinding()]
param(
    [string]$MegaPort,
    [string]$C5Port
)

$allPorts = Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPClass -eq 'Ports' -or $_.Caption -match 'COM\d+' }

$megaMatch = $null
$c5Match = $null

foreach ($p in $allPorts) {
    $caption = $p.Caption
    $devId = $p.DeviceID
    if ($MegaPort -and $caption -match [regex]::Escape($MegaPort)) { $megaMatch = $caption }
    elseif (-not $megaMatch -and ($caption -match "Mega|2560|CH340" -or $devId -match "16U2")) { $megaMatch = $caption }

    if ($C5Port -and $caption -match [regex]::Escape($C5Port)) { $c5Match = $caption }
    elseif (-not $c5Match -and ($caption -match "ESP32|CP210|JTAG|CH9102")) { $c5Match = $caption }
}

$line1 = "Puertos COM detectados: $(@($allPorts).Count)"
$line2 = "Mega: $(if ($megaMatch) { $megaMatch } else { "NO DETECTADO (esperado: $MegaPort)" })"
$line3 = "ESP32-C5: $(if ($c5Match) { $c5Match } else { "NO DETECTADO (esperado: $C5Port)" })"
$line4 = "Modo: Inspección pasiva sin apertura serie (Zero DTR pulse guarantee)"
$line5 = "Estado global: $(if ($megaMatch -or $c5Match) { 'DISPOSITIVOS LISTOS' } else { 'SIN HARDWARE EN MESA' })"

Write-Host $line1
Write-Host $line2
Write-Host $line3
Write-Host $line4
Write-Host $line5
