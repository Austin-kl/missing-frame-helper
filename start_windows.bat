@echo off
setlocal EnableExtensions
title Missing Frame Project Bot v6.1 DOCX
cd /d "%~dp0"

if not exist "requirements.txt" (
  echo ERROR: requirements.txt not found. Put this BAT into project root.
  pause
  exit /b 1
)

py -3.12 --version >nul 2>nul
if %errorlevel%==0 (
  set "PY=py -3.12"
) else (
  py -3.11 --version >nul 2>nul
  if %errorlevel%==0 (set "PY=py -3.11") else (set "PY=python")
)

if not exist "venv\Scripts\python.exe" (
  %PY% -m venv venv
)
set "VPY=venv\Scripts\python.exe"
"%VPY%" -m pip install --upgrade pip setuptools wheel
"%VPY%" -m pip install -r requirements.txt
if not exist ".env" (
  if exist ".env.example" copy ".env.example" ".env" >nul
)
"%VPY%" -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
pause
