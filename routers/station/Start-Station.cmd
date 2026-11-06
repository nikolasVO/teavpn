@echo off
setlocal
where py >nul 2>nul
if %ERRORLEVEL% EQU 0 (
  py -3 "%~dp0station.py" start
) else (
  python "%~dp0station.py" start
)
pause
