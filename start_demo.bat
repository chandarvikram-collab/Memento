@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
call venv\Scripts\activate.bat
pip show fastapi >nul 2>nul || pip install -q fastapi uvicorn httpx
echo Memento demo page: http://localhost:3000  (keep the start_agents.bat window running too)
start "" /min cmd /c "timeout /t 2 >nul & start http://localhost:3000"
python demo\server.py
pause
