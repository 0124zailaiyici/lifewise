@echo off
setlocal
cd /d %~dp0
if not exist .venv\Scripts\python.exe (
  echo [agent] .venv not found. Run setup.bat first.
  exit /b 1
)
.venv\Scripts\python.exe mcp_server.py
