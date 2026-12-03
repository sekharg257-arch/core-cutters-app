$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RootDir "backend"
$PythonExe = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Virtual environment python not found at $PythonExe"
    exit 1
}

if (-not $env:ENV -and -not $env:ENVIRONMENT) {
    $env:ENV = "development"
    $env:ENVIRONMENT = "development"
}

Write-Host "Starting CORE CUTTERS backend (dev reload) on http://localhost:8000 ..."
Push-Location $BackendDir
try {
    & $PythonExe -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
}
finally {
    Pop-Location
}
