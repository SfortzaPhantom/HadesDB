@echo off
setlocal
set "HADES_CDN_ONLY=1"
call "%~dp0Start Server.cmd" "%~1"
exit /b %errorlevel%
