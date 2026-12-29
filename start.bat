@echo off
cd /d "%~dp0"
if not exist .venv (
  echo First run: setting things up. This takes a few minutes...
  py -3 -m venv .venv || python -m venv .venv || goto nopython
)
.venv\Scripts\python -m pip install -q -r requirements.txt || goto failed
start "" cmd /c "timeout /t 6 >nul & start http://127.0.0.1:8000"
echo Horror Brain is at http://127.0.0.1:8000  -  close this window to stop it
.venv\Scripts\python -m uvicorn app:app --port 8000
pause
exit /b
:nopython
echo Python is missing. Install it from python.org and tick "Add python.exe to PATH".
pause
exit /b
:failed
echo Setup failed. Check your internet connection and copy the error above to Claude.
pause
