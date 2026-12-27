@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
set "PY=%YSC_PYTHON%"
if "%PY%"=="" if exist "%~dp0.venv\Scripts\python.exe" set "PY=%~dp0.venv\Scripts\python.exe"
if "%PY%"=="" set "PY=python"
netstat -ano | findstr ":8899 " | findstr "LISTENING" >nul 2>nul
if %errorlevel%==0 (
  start "" "http://127.0.0.1:8899/"
  exit /b 0
)
start "YSC Studio (8899)" "%PY%" "%~dp0ysc.py" serve --port 8899 --dir out
timeout /t 1 /nobreak >nul
start "" "http://127.0.0.1:8899/"
