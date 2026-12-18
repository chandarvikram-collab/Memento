@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
python -m venv venv || goto :err
call venv\Scripts\activate.bat
python -m pip install -q --upgrade pip
pip install -r requirements.txt || goto :err
python setup_env.py
echo.
echo ===== Offline demo =====
python demo_local.py
echo.
echo ===== Your agent addresses =====
python print_addresses.py
echo.
echo Setup done. Next: double-click start_agents.bat
pause
exit /b 0
:err
echo Setup failed - copy the error above and send it to Claude.
pause
