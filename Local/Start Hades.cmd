@echo off
title Hades
setlocal
cd /d "%~dp0.."
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || goto failed
)
".venv\Scripts\python.exe" -c "import UnityPy, numpy, PIL, lz4, av" >nul 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
)
if not exist "public\app.js" (
  if not exist "node_modules\.bin\esbuild.cmd" call npm.cmd ci --no-fund --no-audit
  call npm.cmd run build || goto failed
)
".venv\Scripts\python.exe" -X utf8 -u server.py --open
if errorlevel 1 goto failed
exit /b 0
:failed
echo Hades could not start. See the error above and README.md.
pause
exit /b 1
