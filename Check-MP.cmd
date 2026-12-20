@echo off
setlocal
set "PYTHONPATH=%~dp0src"
"%~dp0.venv\Scripts\python.exe" -B -X utf8 -m civ6_fair_mcp.multiplayer --check
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" echo Enable Civ6 Fair MP Advisor in Additional Content and enter a network game as a player. Check MULTIPLAYER.md for diagnostics.
if not "%CIV6_MP_NO_PAUSE%"=="1" pause
exit /b %RESULT%
