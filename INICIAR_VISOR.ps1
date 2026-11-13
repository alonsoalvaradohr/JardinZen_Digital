# INICIAR_VISOR.ps1 - Lanzador del visor en segundo plano (daemon, sin UI/navegador)
$ErrorActionPreference = 'Stop'
$port = 8765
$url = "http://127.0.0.1:$port"
$script = Join-Path $PSScriptRoot 'visor.py'
$python = $null
$prefix = @()

# 1. Comprobar si ya existe una instancia activa y saludable
$health = $null
try { $health = Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 1 } catch { }
if ($health -and $health.app -eq 'JardineroVisor') {
    # Ya está corriendo y saludable; salir limpiamente sin re-lanzar
    exit 0
}

# 2. Localizar intérprete de Python compatible
$candidates = @(
    (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python312\python.exe'),
    (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python313\python.exe'),
    (Join-Path $env:LOCALAPPDATA 'Programs\Python\Python314\python.exe')
)
foreach ($candidate in $candidates) {
    if (Test-Path -LiteralPath $candidate) { $python = $candidate; break }
}
if (-not $python) {
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        $resolvedPython = (& $launcher.Source -3 -c 'import sys; print(sys.executable)' 2>$null | Select-Object -Last 1)
        if ($LASTEXITCODE -eq 0 -and $resolvedPython -and (Test-Path -LiteralPath $resolvedPython.Trim())) {
            $python = $resolvedPython.Trim()
            & $python -c 'import sys; raise SystemExit(sys.version_info < (3,10))' 2>$null
            if ($LASTEXITCODE -ne 0) { $python = $null }
        }
    }
}
if (-not $python) {
    $command = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($command) {
        & $command.Source -c 'import sys; raise SystemExit(sys.version_info < (3,10))' 2>$null
        if ($LASTEXITCODE -eq 0) { $python = $command.Source }
    }
}
if (-not $python) {
    throw 'No se encontro Python 3.10 o superior para iniciar el visor daemon.'
}

# 3. Preparar directorio de logs y arrancar en segundo plano oculto
$logDir = Join-Path $env:LOCALAPPDATA 'JardinZen\logs'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$stdoutLog = Join-Path $logDir 'visor.stdout.log'
$stderrLog = Join-Path $logDir 'visor.stderr.log'
$pythonArgs = @($prefix) + @('-B', '-u', $script)

Start-Process -FilePath $python -ArgumentList $pythonArgs -WorkingDirectory $PSScriptRoot -WindowStyle Hidden `
    -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog | Out-Null

# 4. Esperar que el endpoint de salud responda
$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 400
    try {
        $health = Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 1
        if ($health -and $health.app -eq 'JardineroVisor') {
            $ready = $true
            break
        }
    } catch { }
}

if (-not $ready) {
    throw "El visor daemon no respondio en $url tras el arranque."
}
exit 0
