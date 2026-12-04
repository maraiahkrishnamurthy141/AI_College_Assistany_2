@echo off
setlocal
cd /d "%~dp0"
where node >nul 2>nul
if errorlevel 1 (
  echo Node.js is not installed. Install it from https://nodejs.org/ first.
  pause
  exit /b 1
)
call npm install
if errorlevel 1 (
  echo npm install failed. Check your internet connection and package errors.
  pause
  exit /b 1
)
echo Dependencies installed successfully.
pause
