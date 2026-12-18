@echo off
setlocal
cd /d %~dp0

if not exist .cache\pip mkdir .cache\pip
if not exist .tmp mkdir .tmp
set PIP_CACHE_DIR=%~dp0.cache\pip
set TMP=%~dp0.tmp
set TEMP=%~dp0.tmp

python -m venv .venv
if errorlevel 1 (
  echo [agent] create venv failed
  exit /b 1
)

.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
  echo [agent] install dependencies failed
  exit /b 1
)

echo [agent] ready. copy .env.example to .env and fill LLM_API_KEY, then run run.bat
