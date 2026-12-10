@echo off
setlocal
cd /d "%~dp0"
echo Checking Python...
py -3 --version
if errorlevel 1 goto no_python
if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment...
    py -3 -m venv .venv
    if errorlevel 1 goto failed
)
echo Installing dependencies...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
echo Starting VK AI Bot...
".venv\Scripts\python.exe" bot.py
if errorlevel 1 goto failed
echo Bot stopped.
pause
exit /b 0
:no_python
echo ERROR: Python 3 launcher not found. Install Python 3 from python.org.
pause
exit /b 1
:failed
echo ERROR: Installation or bot execution failed.
pause
exit /b 1
