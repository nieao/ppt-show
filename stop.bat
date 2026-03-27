@echo off
setlocal enabledelayedexpansion
title PPT Show - Stop

echo.
echo   ========================================
echo     PPT Show - Stopping Services
echo   ========================================
echo.

echo Stopping LLM server (port 8098)...
for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":8098 " ^| findstr "LISTENING"') do (
    taskkill /F /PID %%a >nul 2>&1
    echo   Killed PID %%a
)

echo Stopping ASR server (port 8099)...
for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":8099 " ^| findstr "LISTENING"') do (
    taskkill /F /PID %%a >nul 2>&1
    echo   Killed PID %%a
)

echo.
echo   All services stopped.
echo.
pause

endlocal
