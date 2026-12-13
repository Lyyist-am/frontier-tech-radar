@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo.
echo   Frontier Tech Radar - starting local server...
echo.

where py >nul 2>nul
if %errorlevel%==0 (
    py -3 app.py %*
) else (
    python app.py %*
)

if errorlevel 1 (
    echo.
    echo Failed to start. Please install Python 3.9+ and add it to PATH.
    echo Download: https://www.python.org/downloads/
    pause
)

endlocal
