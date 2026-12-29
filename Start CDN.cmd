@echo off
call "%~dp0Server\Start CDN.cmd" %*
exit /b %errorlevel%
