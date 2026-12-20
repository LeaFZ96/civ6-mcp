@echo off
setlocal
set "TARGET=%USERPROFILE%\Documents\Skydive\civ6-mcp-main"
if exist "%~dp0.venv\Scripts\python.exe" set "TARGET=%~dp0."
if not "%~1"=="" set "TARGET=%~f1"
if not exist "%TARGET%\.venv\Scripts\python.exe" (
  echo Could not find the original project's .venv at "%TARGET%".
  echo Drag the civ6-mcp-main folder onto Install-MP.cmd to retry.
  pause
  exit /b 1
)
"%TARGET%\.venv\Scripts\python.exe" -B -X utf8 "%~dp0multiplayer\install_mp.py" --project "%TARGET%"
set "RESULT=%ERRORLEVEL%"
if not "%RESULT%"=="0" echo Installation did not finish. See the message above.
if not "%CIV6_MP_NO_PAUSE%"=="1" pause
exit /b %RESULT%
