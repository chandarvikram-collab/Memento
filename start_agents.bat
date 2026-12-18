@echo off
cd /d "%~dp0"
call venv\Scripts\activate.bat
echo Starting all 5 Memento agents. Keep this window open. Ctrl+C to stop.
python run_all.py
pause
