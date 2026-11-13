# Configuración y reversión de dominio local seguro (RFC 2606)
param(
    [switch]$Install,
    [switch]$Uninstall,
    [switch]$Check
)

$ErrorActionPreference = 'Stop'
$hostsPath = "$env:SystemRoot\System32\drivers\etc\hosts"
$domain = "jardin-zen.test"
$entry = "127.0.0.1`t$domain"
$tag = "# JardinZen Local Domain (JZ-025)"

function Test-Admin {
    $currentPrincipal = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    return $currentPrincipal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Check-Entry {
    if (-not (Test-Path -LiteralPath $hostsPath)) {
        Write-Host "Archivo hosts no encontrado en $hostsPath"
        return $false
    }
    $content = Get-Content -LiteralPath $hostsPath -Raw -ErrorAction SilentlyContinue
    $exists = $content -match "(?m)^\s*127\.0\.0\.1\s+$domain"
    if ($exists) {
        Write-Host "[OK] Dominio '$domain' configurado correctamente en hosts hacia 127.0.0.1."
    } else {
        Write-Host "[INFO] Dominio '$domain' no esta en hosts. El visor esta disponible en http://localhost:8765"
    }
    return $exists
}

if ($Check -or (-not $Install -and -not $Uninstall)) {
    Check-Entry | Out-Null
    exit 0
}

if (-not (Test-Admin)) {
    Write-Warning "Modificar $hostsPath requiere privilegios de Administrador de Windows."
    Write-Host "Re-lanzando con solicitud de elevacion UAC..."
    $action = if ($Install) { "-Install" } else { "-Uninstall" }
    Start-Process -FilePath "powershell.exe" -ArgumentList "-NoProfile -ExecutionPolicy Bypass -File `"$PSCommandPath`" $action" -Verb RunAs
    exit 0
}

$raw = Get-Content -LiteralPath $hostsPath -Raw -Encoding UTF8

if ($Install) {
    if ($raw -match "(?m)^\s*127\.0\.0\.1\s+$domain") {
        Write-Host "El dominio '$domain' ya esta configurado en $hostsPath."
        exit 0
    }
    $backupPath = "$hostsPath.bak_jardinzen"
    if (-not (Test-Path -LiteralPath $backupPath)) {
        Copy-Item -LiteralPath $hostsPath -Destination $backupPath -Force
        Write-Host "Backup de hosts guardado en $backupPath."
    }
    $newEntry = "`r`n$tag`r`n$entry`r`n"
    Add-Content -LiteralPath $hostsPath -Value $newEntry -Encoding UTF8
    Write-Host "Dominio local '$domain' anadido exitosamente a $hostsPath."
    & ipconfig /flushdns | Out-Null
    Write-Host "Cache DNS limpiada. URL disponible: http://$domain:8765"
}

if ($Uninstall) {
    if (-not ($raw -match "(?m)^\s*127\.0\.0\.1\s+$domain")) {
        Write-Host "El dominio '$domain' no existe en $hostsPath. Nada que remover."
        exit 0
    }
    $lines = Get-Content -LiteralPath $hostsPath -Encoding UTF8
    $filtered = @()
    foreach ($line in $lines) {
        if ($line.Trim() -eq $tag -or $line -match "(?m)^\s*127\.0\.0\.1\s+$domain") {
            continue
        }
        $filtered += $line
    }
    $filtered | Set-Content -LiteralPath $hostsPath -Encoding UTF8
    Write-Host "Dominio local '$domain' removido exitosamente de $hostsPath (rollback completo)."
    & ipconfig /flushdns | Out-Null
    Write-Host "Cache DNS limpiada."
}
