@echo off
setlocal enabledelayedexpansion
title PPT Show - Startup

echo.
echo   ========================================
echo     PPT Show - Startup Script
echo   ========================================
echo.

set "SCRIPT_DIR=%~dp0"

:: 1. Check and clean ports
echo [1/3] Checking ports...
for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":8098 " ^| findstr "LISTENING"') do (
    echo   Port 8098 in use ^(PID: %%a^), killing...
    taskkill /F /PID %%a >nul 2>&1
)
for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":8099 " ^| findstr "LISTENING"') do (
    echo   Port 8099 in use ^(PID: %%a^), killing...
    taskkill /F /PID %%a >nul 2>&1
)
echo   Port check done
echo.

:: 2. Start LLM server (port 8098)
echo [2/3] Starting LLM server (port 8098)...
cd /d "%SCRIPT_DIR%"
start "LLM Server" cmd /k "python llm_server.py"
timeout /t 3 /nobreak >nul
echo   LLM server started
echo.

:: 3. Start ASR server (port 8099)
echo [3/3] Starting ASR server (port 8099)...
cd /d "%SCRIPT_DIR%"
start "ASR Server" cmd /k "python asr_server.py"
timeout /t 5 /nobreak >nul
echo   ASR server started
echo.

:: Done + auto open UI
echo   ========================================
echo     Startup complete!
echo     ASR Server:  http://localhost:8099
echo     LLM Server:  http://localhost:8098
echo     Main UI:     http://localhost:8099/test_full.html
echo   ========================================
echo.

:: Auto open browser
echo Opening browser...
timeout /t 2 /nobreak >nul
start "" "http://localhost:8099/test_full.html"

echo Press any key to close this window...
pause >nul

endlocal
