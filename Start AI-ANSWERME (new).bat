@echo off
rem Double-click to start the new student app (trial) and open it in the browser.
rem To stop it: Settings, then "Close app" on the page, or close this window.
title AI-ANSWERME (new)
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo The project environment is missing. See docs\operations\setup-and-deployment.md
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -m ai_answerme.api --open
if errorlevel 1 pause
