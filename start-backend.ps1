param([switch]$Production)

$ErrorActionPreference = 'Stop'
$repoRoot = $PSScriptRoot
$backendVenvPython = Join-Path $repoRoot 'backend\.venv\Scripts\python.exe'
$projectVenvPython = Join-Path $repoRoot '.venv\Scripts\python.exe'
$pythonArgs = @()
if (Test-Path $backendVenvPython) {
    $pythonPath = $backendVenvPython
} elseif (Test-Path $projectVenvPython) {
    $pythonPath = $projectVenvPython
} else {
    throw 'Backend virtual environment not found. Create backend\.venv and install backend\requirements.txt before running npm run dev or npm run prod.'
}

Write-Host "Using backend virtual environment: $pythonPath"
try {
    $pythonVersion = (& $pythonPath @pythonArgs --version 2>&1 | Out-String).Trim()
    $pythonExitCode = $LASTEXITCODE
} catch {
    $pythonVersion = $_.Exception.Message
    $pythonExitCode = 1
}
if ($pythonExitCode -ne 0 -or $pythonVersion -notmatch 'Python (\d+)\.(\d+)') {
    throw "The backend virtual environment cannot start its Python interpreter. Run 'py -3.12 -m venv backend\.venv' and 'backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt'. Details: $pythonVersion"
}
$pythonMajor = [int]$Matches[1]
$pythonMinor = [int]$Matches[2]
if ($pythonMajor -lt 3 -or ($pythonMajor -eq 3 -and $pythonMinor -lt 11)) {
    throw "Python 3.11 or newer is required. Found $pythonVersion."
}

Set-Location $repoRoot
$backendDir = Join-Path $repoRoot 'backend'
if ($env:PYTHONPATH) {
    $env:PYTHONPATH = "$backendDir;$env:PYTHONPATH"
} else {
    $env:PYTHONPATH = $backendDir
}
New-Item -ItemType Directory -Force -Path (Join-Path $repoRoot 'data') | Out-Null
& $pythonPath @pythonArgs -m alembic -c (Join-Path $repoRoot 'backend\alembic.ini') upgrade head
if ($LASTEXITCODE -ne 0) {
    throw 'Database migration failed. Check the backend dependencies and database configuration.'
}

$uvicornArgs = @(
    'app.main:app',
    '--app-dir', (Join-Path $repoRoot 'backend'),
    '--host', '127.0.0.1',
    '--port', '8000'
)
if ($Production) {
    $env:SERVE_FRONTEND = 'true'
} else {
    $uvicornArgs += '--reload'
}

& $pythonPath @pythonArgs -m uvicorn @uvicornArgs
if ($LASTEXITCODE -ne 0) {
    throw 'Uvicorn stopped with an error.'
}
