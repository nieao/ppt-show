@echo off
setlocal
title PPT Show V4 - Stop

echo.
echo Stopping PPT Show V4 services...
echo.

call :kill_port 5273 Frontend
call :kill_port 8197 TTS
call :kill_port 8198 LLM
call :kill_port 8199 ASR

echo.
echo All services stopped.
echo.
pause
endlocal
exit /b 0

:kill_port
for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":%~1 " ^| findstr "LISTENING"') do (
    echo   %~2 port %~1 (PID %%a) killed
    taskkill /F /PID %%a >nul 2>&1
)
exit /b 0
