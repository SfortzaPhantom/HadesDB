@echo off
call "%~dp0Server\Start Server.cmd" %*
exit /b %errorlevel%
