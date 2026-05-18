@echo off
setlocal enabledelayedexpansion
title PPT Show V3 - Startup

echo.
echo   ============================================================
echo     PPT Show V3 - Startup Script
echo   ============================================================
echo.

set "SCRIPT_DIR=%~dp0"
if not defined PPT_SHOW_ENABLE_ASR set "PPT_SHOW_ENABLE_ASR=0"

:: ============================================================
:: [1/9] Check Python
:: ============================================================
echo [1/9] Checking Python...
where python >nul 2>&1
if errorlevel 1 (
    echo   ERROR: Python not found in PATH
    echo   Please install Python 3.10+ from https://www.python.org/
    pause
    exit /b 1
)
for /f "tokens=2" %%v in ('python --version 2^>^&1') do set PYVER=%%v
echo   Python %PYVER% OK
echo.

:: ============================================================
:: [2/9] Check Node.js
:: ============================================================
echo [2/9] Checking Node.js...
where node >nul 2>&1
if errorlevel 1 (
    echo   ERROR: Node.js not found in PATH
    echo   Please install Node.js 18+ from https://nodejs.org/
    pause
    exit /b 1
)
for /f "tokens=*" %%v in ('node --version 2^>^&1') do set NODEVER=%%v
echo   Node.js %NODEVER% OK
echo.

:: ============================================================
:: [3/9] Check config.yaml
:: ============================================================
echo [3/9] Checking config...
if not exist "%SCRIPT_DIR%config\config.yaml" (
    echo   ERROR: config\config.yaml missing
    pause
    exit /b 1
)
echo   config\config.yaml OK
echo.

:: ============================================================
:: [4/9] Check and clean ports
:: ============================================================
echo [4/9] Checking ports...
call :kill_port 5173
call :kill_port 8097
call :kill_port 8098
if /I "%PPT_SHOW_ENABLE_ASR%"=="1" call :kill_port 8099
echo   Port check done
echo.

:: ============================================================
:: [5/9] Install Python dependencies
:: ============================================================
echo [5/9] Checking Python dependencies...
cd /d "%SCRIPT_DIR%backend"
if not exist "requirements.txt" (
    echo   ERROR: backend\requirements.txt missing
    pause
    exit /b 1
)
python -m pip install -r requirements.txt
if errorlevel 1 (
    echo   ERROR: Python dependency install failed. Check your network or Python environment.
    pause
    exit /b 1
)
echo   Python deps OK
echo.

:: ============================================================
:: [6/9] Optional VibeVoice package
:: ============================================================
echo [6/9] Checking optional VibeVoice package...
python -c "from vibevoice.modular.modeling_vibevoice_streaming_inference import VibeVoiceStreamingForConditionalGenerationInference" >nul 2>&1
if errorlevel 1 (
    echo   VibeVoice package not installed. TTS will fallback to edge-tts when unavailable.
    echo   To enable local VibeVoice later, run: pip install git+https://github.com/microsoft/VibeVoice.git
) else (
    echo   VibeVoice package OK
)
echo.

:: ============================================================
:: [7/9] Check frontend dependencies
:: ============================================================
echo [7/9] Checking frontend dependencies...
cd /d "%SCRIPT_DIR%frontend"
if not exist "package.json" (
    echo   ERROR: frontend\package.json missing
    pause
    exit /b 1
)
if not exist "node_modules" (
    echo   Installing npm dependencies ^(first time, please wait^)...
    call npm install
    if errorlevel 1 (
        echo   ERROR: npm install failed
        pause
        exit /b 1
    )
)
echo   Frontend deps OK
echo.

:: ============================================================
:: [8/9] Start backend services
:: ============================================================
echo [8/9] Starting backend services...
cd /d "%SCRIPT_DIR%backend"
start "V3 TTS Server" cmd /k "python tts_server.py"
timeout /t 3 /nobreak >nul
start "V3 LLM Server" cmd /k "python llm_server.py"
timeout /t 2 /nobreak >nul
if /I "%PPT_SHOW_ENABLE_ASR%"=="1" (
    start "V3 ASR Server" cmd /k "python asr_server.py"
    timeout /t 2 /nobreak >nul
    echo   Backend started ^(TTS 8097, LLM 8098, ASR 8099^)
) else (
    echo   Backend started ^(TTS 8097, LLM 8098^)
    echo   ASR skipped by default. To enable it: set PPT_SHOW_ENABLE_ASR=1 then rerun start.bat
)
echo.

:: ============================================================
:: [9/9] Start frontend
:: ============================================================
echo [9/9] Starting frontend...
cd /d "%SCRIPT_DIR%frontend"
start "V3 Frontend" cmd /k "npm run dev"
timeout /t 5 /nobreak >nul
echo.

echo   ============================================================
echo     Startup complete!
echo     Frontend: http://localhost:5173
echo     TTS API:  http://localhost:8097/health
echo     LLM API:  http://localhost:8098
if /I "%PPT_SHOW_ENABLE_ASR%"=="1" echo     ASR API:  http://localhost:8099
echo   ============================================================
echo.

echo Opening browser...
timeout /t 2 /nobreak >nul
start "" "http://localhost:5173"

echo.
echo Press any key to close this launcher ^(services keep running^)...
echo To stop services later, run stop.bat
pause >nul

endlocal
exit /b 0

:kill_port
for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":%~1 " ^| findstr "LISTENING"') do (
    echo   Port %~1 in use ^(PID: %%a^), killing...
    taskkill /F /PID %%a >nul 2>&1
)
exit /b 0
