@echo off
cd /d "%~dp0"
where claude >nul 2>nul
if errorlevel 1 (
  echo Claude Code is not installed yet. Installing it with the official installer from claude.ai ...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://claude.ai/install.ps1 | iex"
  set "PATH=%USERPROFILE%\.local\bin;%PATH%"
)
where claude >nul 2>nul
if errorlevel 1 (
  echo.
  echo Could not find Claude Code after installing. Close this window, open a new terminal and run: claude
  pause
  exit /b 1
)
claude "Read CLAUDE.md. Then sync this folder with GitHub (git fetch origin, then git reset --hard origin/main; keep .env and venv). Then tell me you're ready and summarize the to-do list."
