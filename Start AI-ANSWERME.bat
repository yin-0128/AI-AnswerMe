@echo off
rem Double-click to start the student app and open it in the browser.
rem To stop it: press "Close app" on the page, or close this window.
title AI-ANSWERME
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo The project environment is missing. See docs\operations\setup-and-deployment.md
  pause
  exit /b 1
)
curl -s -o nul -m 2 http://127.0.0.1:8501/_stcore/health && (
  echo The app is already running.
  start "" http://127.0.0.1:8501
  exit /b 0
)
curl -s -o nul -m 3 http://127.0.0.1:11434/api/version || (
  echo Ollama is not running. Open the Ollama app, then start this again.
  pause
  exit /b 1
)
echo Starting AI-ANSWERME. Keep this window open while you use the app.
echo To stop it: press "Close app" on the page, or close this window with X.
start "" /b cmd /c "for /l %%i in (1,1,60) do @(curl -s -o nul -m 1 http://127.0.0.1:8501/_stcore/health && start "" http://127.0.0.1:8501 && exit || ping -n 2 127.0.0.1 >nul)"
".venv\Scripts\python.exe" -m streamlit run src/ai_answerme/ui/streamlit_app.py
if errorlevel 1 pause
