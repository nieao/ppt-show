@echo off
setlocal enabledelayedexpansion
title PPT Show V3 - Startup

echo.
echo   ============================================================
echo     PPT Show V3 - Startup Script (VibeVoice Default)
echo   ============================================================
echo.

set "SCRIPT_DIR=%~dp0"
set "ALL_OK=1"

:: ============================================================
:: [1/10] Check Python
:: ============================================================
echo [1/10] Checking Python...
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
:: [2/10] Check Node.js
:: ============================================================
echo [2/10] Checking Node.js...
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
:: [3/10] Check config.yaml
:: ============================================================
echo [3/10] Checking config...
if not exist "%SCRIPT_DIR%config\config.yaml" (
    echo   config.yaml missing, check config/ directory
    pause
    exit /b 1
)
echo   config/config.yaml OK
echo.

:: ============================================================
:: [4/10] Check and clean ports
:: ============================================================
echo [4/10] Checking ports...
call :kill_port 5173
call :kill_port 8097
call :kill_port 8098
call :kill_port 8099
echo   Port check done
echo.

:: ============================================================
:: [5/10] Check Python dependencies
:: ============================================================
echo [5/10] Checking Python dependencies...
cd /d "%SCRIPT_DIR%backend"
python -c "import flask, flask_cors, yaml, soundfile, numpy, torch" >nul 2>&1
if errorlevel 1 (
    echo   Installing Python dependencies...
    pip install flask flask-cors pyyaml soundfile numpy edge-tts
    if errorlevel 1 (
        echo   ERROR: pip install failed. Check your network.
        pause
        exit /b 1
    )
)
echo   Python deps OK
echo.

:: ============================================================
:: [6/10] Check VibeVoice package
:: ============================================================
echo [6/10] Checking VibeVoice package...
python -c "from vibevoice.modular.modeling_vibevoice_streaming_inference import VibeVoiceStreamingForConditionalGenerationInference" >nul 2>&1
if errorlevel 1 (
    echo   VibeVoice package not installed. Installing from GitHub...
    pip install git+https://github.com/microsoft/VibeVoice.git
    if errorlevel 1 (
        echo   WARNING: VibeVoice install failed. Will fallback to edge-tts.
        echo   To retry later: pip install git+https://github.com/microsoft/VibeVoice.git
    )
) else (
    echo   VibeVoice package OK
)
echo.

:: ============================================================
:: [7/10] Check VibeVoice model + voice presets
:: ============================================================
echo [7/10] Checking VibeVoice model files...
if not exist "%SCRIPT_DIR%models\vibevoice-realtime-0.5b\model.safetensors" (
    echo   Model not found. Will download on first TTS call.
    echo   To download now: run download_models.bat
) else (
    echo   Model OK
)
if not exist "%SCRIPT_DIR%models\voices\en-Emma_woman.pt" (
    echo   Voice presets missing. Run download_models.bat to fix.
) else (
    echo   Voice presets OK
)
echo.

:: ============================================================
:: [8/10] Check frontend dependencies
:: ============================================================
echo [8/10] Checking frontend dependencies...
cd /d "%SCRIPT_DIR%frontend"
if not exist "node_modules" (
    echo   Installing npm dependencies (first time, please wait)...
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
:: [9/10] Start backend services
:: ============================================================
echo [9/10] Starting backend services...
cd /d "%SCRIPT_DIR%backend"
start "V3 TTS Server" cmd /k "python tts_server.py"
timeout /t 3 /nobreak >nul
start "V3 LLM Server" cmd /k "python llm_server.py"
timeout /t 2 /nobreak >nul
start "V3 ASR Server" cmd /k "python asr_server.py"
timeout /t 2 /nobreak >nul
echo   Backend started (TTS 8097, LLM 8098, ASR 8099)
echo.

:: ============================================================
:: [10/10] Start frontend
:: ============================================================
echo [10/10] Starting frontend...
cd /d "%SCRIPT_DIR%frontend"
start "V3 Frontend" cmd /k "npx vite --host"
timeout /t 5 /nobreak >nul
echo.

echo   ============================================================
echo     Startup complete!
echo     Frontend: http://localhost:5173
echo     TTS API:  http://localhost:8097/health
echo     LLM API:  http://localhost:8098
echo     ASR API:  http://localhost:8099
echo   ============================================================
echo.

:: Auto open browser
echo Opening browser...
timeout /t 2 /nobreak >nul
start "" "http://localhost:5173"

echo.
echo Press any key to close this launcher (services keep running)...
echo To stop services later, run stop.bat
pause >nul

endlocal
exit /b 0

:: ============================================================
:: Subroutine: kill process on port
:: ============================================================
:kill_port
for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":%~1 " ^| findstr "LISTENING"') do (
    echo   Port %~1 in use ^(PID: %%a^), killing...
    taskkill /F /PID %%a >nul 2>&1
)
exit /b 0
