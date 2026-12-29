@echo off
setlocal
cd /d "%~dp0"
set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python.exe"
"%PY%" -X utf8 -B "mcp_server.py" --launch
if errorlevel 1 pause
