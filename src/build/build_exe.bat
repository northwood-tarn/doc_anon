@echo off
setlocal

REM Build script for Echo anonymiser on Windows
REM Assumes Python 3.9 and pip are installed.

REM 1. Create venv (skip if you already have one)
IF NOT EXIST venv (
    py -3.9 -m venv venv
)

CALL venv\Scripts\activate

REM 2. Install deps
pip install --upgrade pip
pip install -r requirements_windows.txt
pip install pyinstaller

REM 3. Run PyInstaller with our spec
pyinstaller build\doc_anonymiser.spec

echo.
echo Build complete. Check the dist\EchoAnonymiser folder.
echo.

endlocal
pause