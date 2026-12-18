@echo off
setlocal
cd /d "%~dp0..\frontend"
npm run dev > "%~dp0logs\vite.log" 2>&1
