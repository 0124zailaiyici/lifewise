@echo off
setlocal
cd /d "%~dp0.."
if not exist "local\logs" mkdir "local\logs"

echo [1/5] build backend jar...
pushd backend
call mvn -q -Dmaven.test.skip=true package
if errorlevel 1 (
  echo backend build failed. Check Maven output.
  popd
  pause
  exit /b 1
)
popd

echo [2/5] redis...
netstat -ano | findstr ":6379" | findstr "LISTENING" >nul
if errorlevel 1 (
  start "" /b cmd /c "local\start-redis.bat"
) else (
  echo redis already running
)

echo [3/5] python agent...
netstat -ano | findstr ":8000" | findstr "LISTENING" >nul
if errorlevel 1 (
  start "" /b cmd /c "local\start-agent.bat"
) else (
  echo agent already running
)

echo [4/5] java backend...
netstat -ano | findstr ":8080" | findstr "LISTENING" >nul
if errorlevel 1 (
  start "" /b cmd /c "local\start-backend.bat"
) else (
  echo backend already running
)

echo [5/5] web...
netstat -ano | findstr ":5173" | findstr "LISTENING" >nul
if errorlevel 1 (
  start "" /b cmd /c "local\start-web.bat"
) else (
  echo web already running
)

echo.
echo waiting for services...
"%SystemRoot%\System32\timeout.exe" /t 10 /nobreak >nul
echo.
call "%~dp0status.bat"
echo ============================================
echo  LifeWise Agent is starting
echo  Web:    http://localhost:5173/#/login
echo  Demo:   13900000009 / 123456
echo  Logs:   local\logs\
echo ============================================
start "" "http://localhost:5173/#/login"
