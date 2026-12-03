@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  py -3 -m venv .venv
  if errorlevel 1 (
    echo Python could not start. Install Python 3.11 or 3.12 and run this file again.
    pause
    exit /b 1
  )
)
".venv\Scripts\python.exe" -m pip install -r requirements-report.txt
if errorlevel 1 (
  echo Dependency installation failed. Keep this window for the error details.
  pause
  exit /b 1
)
if not exist ".env" copy ".env.example" ".env" >nul
".venv\Scripts\python.exe" -c "import sys; sys.path.insert(0,'src'); import config, os; sys.exit(0 if os.environ.get('GROQ_API_KEY') else 1)"
if errorlevel 1 (
  echo Your local Groq key is needed for the required model evidence.
  echo Create a free key at https://console.groq.com/keys if needed.
  echo Put it after GROQ_API_KEY= in the local .env file. Save and close Notepad.
  echo Do not paste the key in ChatGPT or include .env in your submission.
  start "" /wait notepad.exe ".env"
)
".venv\Scripts\python.exe" src\finish_sarah.py
set "SARAH_FINISH_EXIT=%errorlevel%"
if "%SARAH_FINISH_EXIT%"=="0" (
  echo Sarah's automated evidence checks passed. Complete the manual review items.
) else (
  echo Some required evidence is still missing. The actual results and errors are preserved.
)
echo Upload Sarah-Live-Evidence.zip for review after this finishes.
echo Open the app with START_WINDOWS.cmd for your laptop map check and rehearsal.
pause
exit /b %SARAH_FINISH_EXIT%
