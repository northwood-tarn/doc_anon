param(
    [string]$PythonExe = "python",
    [switch]$Clean
)

$ErrorActionPreference = "Stop"

Write-Host "=== Echo Anonymiser – Windows Build ===" -ForegroundColor Cyan

# Move to repo root
$scriptDir   = Split-Path -Parent $MyInvocation.MyCommand.Path
$projectRoot = Split-Path -Parent $scriptDir
Set-Location $projectRoot

Write-Host "Project root: $projectRoot"

if ($Clean) {
    Write-Host "Cleaning previous build artefacts..." -ForegroundColor Yellow
    if (Test-Path "build") { Remove-Item -Recurse -Force "build" }
    if (Test-Path "dist")  { Remove-Item -Recurse -Force "dist" }
}

# ----------------------------------------------------------------------
# Check Python
# ----------------------------------------------------------------------
Write-Host "Using Python executable: $PythonExe"

$pyVersion = & $PythonExe - << 'EOF'
import sys
print(".".join(map(str, sys.version_info[:3])))
EOF

Write-Host "Python version: $pyVersion"

# ----------------------------------------------------------------------
# Install dependencies
# ----------------------------------------------------------------------
if (Test-Path "requirements.txt") {
    Write-Host "Installing requirements from requirements.txt..." -ForegroundColor Green
    & $PythonExe -m pip install --upgrade pip
    & $PythonExe -m pip install -r requirements.txt
} else {
    Write-Host "WARNING: requirements.txt not found – skipping pip install." -ForegroundColor Yellow
}

# Ensure PyInstaller is available
Write-Host "Ensuring PyInstaller is installed..." -ForegroundColor Green
& $PythonExe -m pip install pyinstaller

# ----------------------------------------------------------------------
# Run PyInstaller with the spec
# ----------------------------------------------------------------------
$specPath = "src/build/doc_anonymiser.spec"

if (-not (Test-Path $specPath)) {
    Write-Error "Spec file not found at '$specPath'. Check the path."
    exit 1
}

Write-Host "Running PyInstaller with spec: $specPath" -ForegroundColor Cyan

& $PythonExe -m PyInstaller $specPath --noconfirm --clean

Write-Host ""
Write-Host "=== Build complete ===" -ForegroundColor Cyan
Write-Host "Output folder: dist\doc_anonymiser" -ForegroundColor Cyan
Write-Host "Executable:    dist\doc_anonymiser\Echo_Anonymiser.exe" -ForegroundColor Cyan