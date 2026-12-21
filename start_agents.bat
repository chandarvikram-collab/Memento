@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
call venv\Scripts\activate.bat
echo Starting the Memento agents (all 5, or only the Router if DEMO_TARGET=hosted). Keep this window open. Ctrl+C to stop.
python run_all.py
pause
