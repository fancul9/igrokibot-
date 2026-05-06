@echo off
cd /d %~dp0

if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  py -m venv .venv
)

".venv\Scripts\python.exe" -c "import telegram, psycopg2" >nul 2>&1
if errorlevel 1 (
  echo Installing dependencies...
  ".venv\Scripts\python.exe" -m pip install --upgrade pip
  ".venv\Scripts\python.exe" -m pip install python-telegram-bot psycopg2-binary
)

echo Starting bot...
".venv\Scripts\python.exe" bot.py
