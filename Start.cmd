@echo off
cd /d "%~dp0"
if exist "%LocalAppData%\Python\pythoncore-3.15-64\python.exe" (
  "%LocalAppData%\Python\pythoncore-3.15-64\python.exe" buds.py
) else (
  where py >nul 2>&1
  if errorlevel 1 (python buds.py) else (py -3 buds.py)
)
if errorlevel 1 pause
