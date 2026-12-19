@echo off
rem Public HTTPS link to the demo page (for judges), via a free Cloudflare quick tunnel.
rem Needs: start_agents.bat and start_demo.bat running, and cloudflared installed once:
rem     winget install Cloudflare.cloudflared
rem The link (https://....trycloudflare.com) is printed below. Close this window to take the page offline.
cd /d "%~dp0"
where cloudflared >nul 2>nul
if errorlevel 1 (
  if exist "%ProgramFiles(x86)%\cloudflared\cloudflared.exe" (
    set "CF=%ProgramFiles(x86)%\cloudflared\cloudflared.exe"
  ) else if exist "%ProgramFiles%\cloudflared\cloudflared.exe" (
    set "CF=%ProgramFiles%\cloudflared\cloudflared.exe"
  ) else (
    echo cloudflared is not installed. Run:  winget install Cloudflare.cloudflared
    pause
    exit /b 1
  )
) else (
  set "CF=cloudflared"
)
echo Starting the public link... look for the https://....trycloudflare.com address below.
"%CF%" tunnel --url http://localhost:3000
pause
