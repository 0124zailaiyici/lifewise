@echo off
setlocal
echo stopping LifeWise Agent services...
for %%P in (5173 8080 8000 6379) do (
  for /f "tokens=5" %%I in ('netstat -ano ^| findstr ":%%P" ^| findstr "LISTENING"') do (
    taskkill /F /PID %%I >nul 2>&1
  )
)
echo stopped.
