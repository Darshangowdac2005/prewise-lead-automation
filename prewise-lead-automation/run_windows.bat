@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Creating Python virtual environment...
  py -3 -m venv .venv || exit /b 1
)
call ".venv\Scripts\activate.bat"
if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo Created .env from .env.example. Add optional Gemini and database settings there.
)
echo Installing or verifying project dependencies...
python -m pip install -r requirements.txt || exit /b 1
set PYTHONPATH=src
echo Starting LeadFlow Intelligence at http://127.0.0.1:8000
python -m uvicorn lead_automation.api:app --host 127.0.0.1 --port 8000
endlocal
