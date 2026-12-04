@echo off
setlocal
cd /d "%~dp0"
if not exist node_modules (
  echo Dependencies are missing. Run install-dependencies-windows.bat first.
  pause
  exit /b 1
)
call npm run build
if errorlevel 1 (
  echo Build failed. Review the error messages above.
  pause
  exit /b 1
)
echo Build completed. The production files are in the dist folder.
pause
