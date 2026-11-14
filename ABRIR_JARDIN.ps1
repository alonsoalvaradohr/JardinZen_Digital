$ErrorActionPreference = 'Stop'
$port = 8765
$url = "http://127.0.0.1:$port"
$targetUrl = $url
try {
    $hosts = Get-Content -LiteralPath "$env:SystemRoot\System32\drivers\etc\hosts" -Raw -ErrorAction SilentlyContinue
    if ($hosts -and $hosts -match "(?m)^\s*127\.0\.0\.1\s+jardin-zen\.test") {
        $targetUrl = "http://jardin-zen.test:$port"
    }
} catch { }
$script = Join-Path $PSScriptRoot 'visor.py'
$python = $null
$prefix = @()

# Identificar solo procesos que ejecutan este visor, incluso cuando hay varias
# instancias huérfanas. Comparar rutas normalizadas evita duplicados por el
# quoting/escaping de Win32_Process.CommandLine.
$normalizedScript = [IO.Path]::GetFullPath($script).Replace('/', '\').ToLowerInvariant()
$ownedProcesses = @(Get-CimInstance Win32_Process -Filter "Name='python.exe' OR Name='pythonw.exe'" | Where-Object {
    $_.CommandLine -and $_.CommandLine.Replace('/', '\').ToLowerInvariant().Contains($normalizedScript)
})
$connections = @(Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue)
$owners = @($connections | Select-Object -ExpandProperty OwningProcess -Unique)
foreach ($owner in $owners) {
    if (-not ($ownedProcesses | Where-Object { $_.ProcessId -eq $owner })) {
        throw "El puerto $port lo ocupa otro proceso; no se detuvo."
    }
}
$response = $null
try { $response = Invoke-WebRequest -Uri "$url/api/overview" -TimeoutSec 1 -UseBasicParsing } catch { }
$health = $null
try { $health = Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 2 } catch { }
$sourceNewer = $false
foreach ($process in $ownedProcesses) {
    $runtimeProcess = Get-Process -Id $process.ProcessId -ErrorAction SilentlyContinue
    foreach ($sourcePath in @((Join-Path $PSScriptRoot 'propuestas.py'), (Join-Path $PSScriptRoot 'proyectos.py'), (Join-Path $PSScriptRoot 'brain.py'), $script, (Join-Path $PSScriptRoot 'visor.html'))) {
        if ($runtimeProcess -and (Test-Path -LiteralPath $sourcePath) -and (Get-Item -LiteralPath $sourcePath).LastWriteTime -gt $runtimeProcess.StartTime) { $sourceNewer = $true }
    }
}
$expectedBrainBuilds = @('jz026-corpus-coverage-v1', 'jz022-closure-reconciliation-v1')
$expectedVisorBuilds = @('JZ-029-visor-alias-v1', 'JZ-025-daemon-v1', 'JZ-022-closure-api-v1')
if ($ownedProcesses.Count -eq 1 -and $owners.Count -eq 1 -and $response -and $health -and -not $sourceNewer -and $health.proposal_api -and $health.proposal_build -eq 'jz018-paginated-v3' -and ($expectedBrainBuilds -contains $health.brain_build) -and ($expectedVisorBuilds -contains $health.build)) {
    Start-Process $targetUrl
    exit 0
}
foreach ($process in $ownedProcesses) { Stop-Process -Id $process.ProcessId -Force -ErrorAction Stop }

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
if (-not $python) { throw 'No se encontró Python 3.10 o superior. Instala Python o ejecuta INICIAR.cmd primero.' }

$logDir = Join-Path $env:LOCALAPPDATA 'JardinZen\logs'
New-Item -ItemType Directory -Path $logDir -Force | Out-Null
$stdoutLog = Join-Path $logDir 'visor.stdout.log'
$stderrLog = Join-Path $logDir 'visor.stderr.log'
$pythonArgs = @($prefix) + @('-B', '-u', $script)
Start-Process -FilePath $python -ArgumentList $pythonArgs -WorkingDirectory $PSScriptRoot -WindowStyle Hidden `
    -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog | Out-Null
$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 400
    try {
        $health = Invoke-RestMethod -Uri "$url/api/health" -TimeoutSec 1
        if ($health.proposal_api -and $health.proposal_build -eq 'jz018-paginated-v3' -and ($expectedBrainBuilds -contains $health.brain_build) -and ($expectedVisorBuilds -contains $health.build)) { $ready = $true; break }
    } catch { }
}
if (-not $ready) {
    $diagnostic = ''
    if (Test-Path -LiteralPath $stderrLog) { $diagnostic = (Get-Content -LiteralPath $stderrLog -Tail 8 -ErrorAction SilentlyContinue) -join ' ' }
    throw "El visor no respondió con el build esperado en $url. $diagnostic"
}
Start-Process $targetUrl
