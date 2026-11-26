@echo off
title Robot Factory Bridge - Demo
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" launch_demo.py %*
) else (
    echo The .venv folder was not found next to this file.
    echo Create it once:  python -m venv .venv  then  .venv\Scripts\python -m pip install -r requirements.txt
    echo Trying the system Python instead...
    python launch_demo.py %*
)
echo.
pause
