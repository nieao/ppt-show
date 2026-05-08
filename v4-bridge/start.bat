@echo off
:: ========== Anti-Crash Guard Shell ==========
if /i not "%~1"=="--guarded" (
    start "v4-bridge Launcher" cmd /k ""%~f0" --guarded"
    exit /b 0
)
:: ========== End Guard ==========
setlocal enabledelayedexpansion
title v4-bridge - Startup

echo.
echo   ============================================================
echo     v4-bridge - Boss to Employee Task Translator
echo   ============================================================
echo.

set "SCRIPT_DIR=%~dp0"

echo [1/4] Checking ports...
call :kill_port 5373
call :kill_port 8298
echo   Port check done
echo.

echo [2/4] Checking Python deps...
cd /d "%SCRIPT_DIR%backend"
python -c "import flask, flask_cors" >nul 2>&1
if errorlevel 1 (
    echo   Installing Python deps (flask + flask-cors)...
    pip install flask flask-cors
    if errorlevel 1 (
        echo   ERROR: pip install failed
        goto :hold
    )
)
echo   Python deps OK
echo.

echo [3/4] Checking frontend deps...
cd /d "%SCRIPT_DIR%frontend"
if not exist "node_modules" (
    echo   Installing npm deps (vite)...
    call npm install
    if errorlevel 1 (
        echo   ERROR: npm install failed
        goto :hold
    )
)
echo   Frontend deps OK
echo.

echo [4/4] Starting services...
cd /d "%SCRIPT_DIR%backend"
start "v4-bridge Backend" cmd /k "python bridge_server.py"
timeout /t 2 /nobreak >nul

cd /d "%SCRIPT_DIR%frontend"
start "v4-bridge Frontend" cmd /k "npx vite --host --port 5373"
timeout /t 5 /nobreak >nul
echo.

echo   ============================================================
echo     Startup complete!
echo     Frontend: http://localhost:5373
echo     Backend:  http://localhost:8298/health
echo   ============================================================
echo.

echo Opening browser...
timeout /t 2 /nobreak >nul
start "" "http://localhost:5373"

:hold
echo.
echo Press any key to close this launcher (services keep running)...
pause >nul

endlocal
exit /b 0

:kill_port
for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":%~1 " ^| findstr "LISTENING"') do (
    echo   Port %~1 in use ^(PID: %%a^), killing...
    taskkill /F /PID %%a >nul 2>&1
)
exit /b 0
