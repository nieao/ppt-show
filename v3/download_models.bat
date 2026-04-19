@echo off
setlocal enabledelayedexpansion
title PPT Show V3 - Download Models

echo.
echo   ============================================================
echo     PPT Show V3 - Model Downloader
echo   ============================================================
echo.
echo   This script downloads:
echo     1. VibeVoice-Realtime-0.5B model (~2 GB)
echo     2. Voice preset files (25 voices, ~50 MB)
echo.
echo   Destination: v3/models/
echo.

set "SCRIPT_DIR=%~dp0"
cd /d "%SCRIPT_DIR%"

:: Check Python
where python >nul 2>&1
if errorlevel 1 (
    echo ERROR: Python not found
    pause
    exit /b 1
)

:: Check huggingface_hub
python -c "import huggingface_hub" >nul 2>&1
if errorlevel 1 (
    echo Installing huggingface_hub...
    pip install huggingface_hub
)

:: Check git
where git >nul 2>&1
if errorlevel 1 (
    echo ERROR: git not found (needed for voice presets)
    echo Install git from https://git-scm.com/
    pause
    exit /b 1
)

:: ============================================================
:: Step 1: Download VibeVoice model
:: ============================================================
echo.
echo [1/2] Downloading VibeVoice-Realtime-0.5B...
echo   (this may take a few minutes on first run)
echo.

if exist "models\vibevoice-realtime-0.5b\model.safetensors" (
    echo   Model already exists, skipping.
) else (
    python -c "from huggingface_hub import snapshot_download; snapshot_download(repo_id='microsoft/VibeVoice-Realtime-0.5B', local_dir='./models/vibevoice-realtime-0.5b', allow_patterns=['*.json', '*.safetensors', '*.md'])"
    if errorlevel 1 (
        echo   ERROR: Model download failed
        pause
        exit /b 1
    )
    echo   Model downloaded
)
echo.

:: ============================================================
:: Step 2: Download voice presets
:: ============================================================
echo [2/2] Downloading voice presets...
if exist "models\voices\en-Emma_woman.pt" (
    echo   Voice presets already exist, skipping.
) else (
    if not exist "models\voices" mkdir "models\voices"
    echo   Sparse cloning VibeVoice repo...
    cd /d "%SCRIPT_DIR%models"
    if exist "_tmp_vv" rmdir /s /q "_tmp_vv"
    git clone --depth 1 --filter=blob:none --sparse https://github.com/microsoft/VibeVoice.git _tmp_vv
    if errorlevel 1 (
        echo   ERROR: git clone failed
        pause
        exit /b 1
    )
    cd _tmp_vv
    git sparse-checkout set demo/voices
    cd ..
    xcopy /E /I /Y _tmp_vv\demo\voices\streaming_model\*.pt voices\
    rmdir /s /q _tmp_vv
    echo   Voice presets downloaded
)
echo.

:: ============================================================
:: Install VibeVoice Python package (needed for inference)
:: ============================================================
echo [extra] Checking VibeVoice Python package...
python -c "from vibevoice.modular.modeling_vibevoice_streaming_inference import VibeVoiceStreamingForConditionalGenerationInference" >nul 2>&1
if errorlevel 1 (
    echo   Installing VibeVoice from GitHub...
    pip install git+https://github.com/microsoft/VibeVoice.git
) else (
    echo   VibeVoice package OK
)
echo.

echo   ============================================================
echo     All downloads complete!
echo     You can now run start.bat
echo   ============================================================
echo.
pause
endlocal
