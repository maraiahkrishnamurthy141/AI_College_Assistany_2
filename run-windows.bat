@echo off
setlocal
cd /d "%~dp0"
echo ================================================
echo Polytechnic College Assistant - Windows Setup
echo ================================================
where node >nul 2>nul
if errorlevel 1 (
  echo Node.js was not found.
  echo Install the current Node.js LTS version from https://nodejs.org/
  echo Then close and reopen this window and run this file again.
  pause
  exit /b 1
)
where npm >nul 2>nul
if errorlevel 1 (
  echo npm was not found. Reinstall Node.js with npm included.
  pause
  exit /b 1
)
if not exist node_modules (
  echo Installing project dependencies. This requires internet access...
  call npm install
  if errorlevel 1 (
    echo Dependency installation failed. Check your internet connection and try again.
    pause
    exit /b 1
  )
)
echo Starting the development server...
echo When Vite starts, open http://localhost:5173 in your browser.
call npm run dev
pause
