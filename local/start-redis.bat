@echo off
setlocal
cd /d "%~dp0.."
if not exist ".redis" mkdir ".redis"
"D:\develop\redis\Redis-x64-5.0.14.1\redis-server.exe" --port 6379 --dir "%CD%\.redis" --save "" --appendonly no > "local\logs\redis.log" 2>&1
