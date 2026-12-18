@echo off
setlocal
cd /d "%~dp0..\backend"
java -jar target\life-wise-backend-0.0.1-SNAPSHOT.jar --spring.profiles.active=local --agent.rate-limit-per-minute=20 > "%~dp0logs\backend.log" 2>&1
