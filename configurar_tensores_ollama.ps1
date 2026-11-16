<#
.SYNOPSIS
    Configura y audita las variables de entorno de tensores de Ollama para optimizar la RTX 4060 Laptop (8 GB VRAM).
.DESCRIPTION
    Alineado con el ticket JZ-041 y el contrato BRÚJULA:
    - OLLAMA_FLASH_ATTENTION=1 (activa Flash Attention nativo en Ampere/Ada Lovelace)
    - OLLAMA_KV_CACHE_TYPE=q8_0 (comprime la memoria de contexto KV a quant 8-bit, liberando ~50% de VRAM en inferencia)
    - OLLAMA_MAX_LOADED_MODELS=2 (permite mantener en VRAM el embedding 0.6B y el LLM 3B sin desalojo constante)
    Soporta los modos -Check (auditoría sin cambios) y -Rollback (restaura o elimina las variables de usuario).
.PARAMETER Check
    Solo verifica el estado actual de las variables sin aplicar cambios.
.PARAMETER Rollback
    Elimina las variables de entorno de usuario configuradas.
#>
[CmdletBinding()]
param(
    [switch]$Check,
    [switch]$Rollback
)

$targetVars = @{
    "OLLAMA_FLASH_ATTENTION"   = "1"
    "OLLAMA_KV_CACHE_TYPE"     = "q8_0"
    "OLLAMA_MAX_LOADED_MODELS" = "2"
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "  JardinZen Digital - Configuración de Tensores Ollama (JZ-041)" -ForegroundColor Cyan
Write-Host "  GPU: NVIDIA GeForce RTX 4060 Laptop (8 GB GDDR6)" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

if ($Check) {
    Write-Host "`n[AUDITORÍA DE TENSORES OLLAMA - MODO SÓLO LECTURA]" -ForegroundColor Yellow
    $allOk = $true
    foreach ($k in $targetVars.Keys) {
        $userVal = [System.Environment]::GetEnvironmentVariable($k, [System.EnvironmentVariableTarget]::User)
        $expected = $targetVars[$k]
        if ($userVal -eq $expected) {
            Write-Host "  [OK] $k = '$userVal'" -ForegroundColor Green
        } else {
            Write-Host "  [FALTA/DIFIERE] $k = '$userVal' (esperado: '$expected')" -ForegroundColor Yellow
            $allOk = $false
        }
    }
    if ($allOk) {
        Write-Host "`nEstado: ÓPTIMO. Todas las variables de tensores están configuradas correctamente." -ForegroundColor Green
    } else {
        Write-Host "`nEstado: SUBÓPTIMO. Ejecuta '.\configurar_tensores_ollama.ps1' para configurarlas." -ForegroundColor Yellow
    }
    return
}

if ($Rollback) {
    Write-Host "`n[ROLLBACK DE VARIABLES DE ENTORNO OLLAMA]" -ForegroundColor Red
    foreach ($k in $targetVars.Keys) {
        [System.Environment]::SetEnvironmentVariable($k, $null, [System.EnvironmentVariableTarget]::User)
        [System.Environment]::SetEnvironmentVariable($k, $null, [System.EnvironmentVariableTarget]::Process)
        Write-Host "  [ELIMINADA] $k" -ForegroundColor Gray
    }
    Write-Host "`nRollback completado. Reinicia el servicio de Ollama para aplicar." -ForegroundColor Yellow
    return
}

Write-Host "`n[APLICANDO OPTIMIZACIONES DE TENSORES EN NIVEL DE USUARIO]" -ForegroundColor Green
foreach ($k in $targetVars.Keys) {
    $expected = $targetVars[$k]
    [System.Environment]::SetEnvironmentVariable($k, $expected, [System.EnvironmentVariableTarget]::User)
    [System.Environment]::SetEnvironmentVariable($k, $expected, [System.EnvironmentVariableTarget]::Process)
    Write-Host "  [CONFIGURADO] $k = '$expected'" -ForegroundColor Green
}

Write-Host "`nOptimizaciones aplicadas exitosamente en el entorno de Usuario." -ForegroundColor Green
Write-Host "Nota: Si el servicio Ollama ya está corriendo en segundo plano, reinícialo para que tome efecto." -ForegroundColor Gray
