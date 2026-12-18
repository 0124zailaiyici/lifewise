@echo off
setlocal
echo LifeWise Agent status
echo ---------------------
for %%P in (5173 8080 8000 6379) do (
  netstat -ano | findstr ":%%P" | findstr "LISTENING" >nul
  if errorlevel 1 (
    echo   %%P DOWN
  ) else (
    echo   %%P UP
  )
)
echo.
curl -s -o nul -w "agent health: %%{http_code}\n" http://127.0.0.1:8000/healthz
curl -s -o nul -w "web:          %%{http_code}\n" http://127.0.0.1:5173/
