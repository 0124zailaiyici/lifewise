@echo off
setlocal
cd /d "%~dp0..\agent"
".venv\Scripts\python.exe" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 > "%~dp0logs\agent.log" 2>&1
