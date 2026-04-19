@echo off
setlocal enabledelayedexpansion
title PPT Show v2 - Startup

echo.
echo   ========================================
echo     PPT Show v2 - Startup Script
echo   ========================================
echo.

set "SCRIPT_DIR=%~dp0"

:: 1. Check and clean ports
echo [1/5] Checking ports...
for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":8098 " ^| findstr "LISTENING"') do (
    echo   Port 8098 in use ^(PID: %%a^), killing...
    taskkill /F /PID %%a >nul 2>&1
)
for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":8099 " ^| findstr "LISTENING"') do (
    echo   Port 8099 in use ^(PID: %%a^), killing...
    taskkill /F /PID %%a >nul 2>&1
)
for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":5173 " ^| findstr "LISTENING"') do (
    echo   Port 5173 in use ^(PID: %%a^), killing...
    taskkill /F /PID %%a >nul 2>&1
)
echo   Port check done
echo.

:: 2. Check backend files
echo [2/5] Checking backend...
if not exist "%SCRIPT_DIR%backend\llm_server.py" (
    echo   ERROR: backend\llm_server.py not found
    pause
    exit /b 1
)
if not exist "%SCRIPT_DIR%backend\asr_server.py" (
    echo   ERROR: backend\asr_server.py not found
    pause
    exit /b 1
)
echo   Backend files OK
echo.

:: 3. Check frontend dependencies
echo [3/5] Checking frontend dependencies...
cd /d "%SCRIPT_DIR%frontend"
if not exist "node_modules" (
    echo   Installing dependencies...
    call npm install
    if errorlevel 1 (
        echo   npm install failed
        pause
        exit /b 1
    )
)
echo   Frontend dependencies ready
echo.

:: 4. Start backend services
echo [4/5] Starting backend...
cd /d "%SCRIPT_DIR%backend"
start "ASR Server" cmd /k "python asr_server.py"
timeout /t 3 /nobreak >nul
start "LLM Server" cmd /k "python llm_server.py"
timeout /t 3 /nobreak >nul
echo   Backend started
echo.

:: 5. Start frontend
echo [5/5] Starting frontend...
cd /d "%SCRIPT_DIR%frontend"
start "Frontend Dev" cmd /k "npx vite --host"
timeout /t 5 /nobreak >nul
echo.

:: Done
echo   ========================================
echo     Startup complete!
echo     ASR:      http://localhost:8099
echo     LLM API:  http://localhost:8098
echo     Frontend: http://localhost:5173
echo   ========================================
echo.

:: Auto open browser
echo Opening browser...
timeout /t 2 /nobreak >nul
start "" "http://localhost:5173"

echo Press any key to close this window...
pause >nul

endlocal
