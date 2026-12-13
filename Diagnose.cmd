@echo off
setlocal
cd /d "%~dp0"
echo Checking the BudsDesk folder...
if not exist "buds.py" (
 echo Missing buds.py. Extract all files from the ZIP together.
 pause
 exit /b 1
)
set "PY=%LocalAppData%\Python\pythoncore-3.15-64\python.exe"
set "ARGS="
if exist "%PY%" goto launch
set "PY=py.exe"
set "ARGS=-3"
where py.exe >nul 2>&1
if not errorlevel 1 goto launch
set "PY=python.exe"
set "ARGS="
:launch
echo Python runtime
"%PY%" %ARGS% --version
echo Checking Tk
"%PY%" %ARGS% -c "import tkinter; print(tkinter.TkVersion)"
echo Starting BudsDesk. Close the app to finish the check.
"%PY%" %ARGS% buds.py
echo Python exit code %errorlevel%
pause
