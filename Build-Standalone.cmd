@echo off
cd /d "%~dp0"
set "PY=%LocalAppData%\Python\pythoncore-3.15-64\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" -m venv .buildenv || goto failed
".buildenv\Scripts\python.exe" -m pip install pyinstaller || goto failed
".buildenv\Scripts\python.exe" -m PyInstaller --noconfirm --onefile --windowed --name BudsDesk buds.py || goto failed
echo Built dist\BudsDesk.exe
pause
exit /b 0
:failed
echo Build failed. Check Python and PyInstaller compatibility.
pause
exit /b 1
