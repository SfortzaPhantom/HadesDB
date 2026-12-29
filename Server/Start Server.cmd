@echo off
setlocal
title Hades Global Server
cd /d "%~dp0.."
if not defined HADES_CDN_ONLY if not exist "client\index.html" (
  echo Extract Hades-Server.zip completely before starting the server.
  goto failed
)
if not exist ".venv\Scripts\python.exe" (
  py -3.12 -m venv .venv || goto failed
)
".venv\Scripts\python.exe" -c "import UnityPy, numpy, PIL, lz4, av" >nul 2>nul
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto failed
)
if not "%~1"=="" set "HADES_GLOBAL=%~1"
if not defined HADES_CORS set "HADES_CORS=*"
set "HADES_CLIENT=--client client"
if defined HADES_CDN_ONLY set "HADES_CLIENT="
if defined HADES_GLOBAL (
  ".venv\Scripts\python.exe" -X utf8 -u cdn_origin.py --region global --cache "%HADES_GLOBAL%" --output dist/global %HADES_CLIENT% --fetch-art --port 48932 --cors "%HADES_CORS%"
) else (
  ".venv\Scripts\python.exe" -X utf8 -u cdn_origin.py --region global --output dist/global %HADES_CLIENT% --fetch-art --port 48932 --cors "%HADES_CORS%"
)
if errorlevel 1 goto failed
exit /b 0
:failed
echo Check Python 3.12 and the Global installation. See docs\SERVER.md.
pause
exit /b 1
