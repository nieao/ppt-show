@echo off
setlocal
title v4-bridge - Stop

echo.
echo Stopping v4-bridge services...
echo.

call :kill_port 5373 Frontend
call :kill_port 8298 Backend

echo.
echo Done.
pause
endlocal
exit /b 0

:kill_port
for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":%~1 " ^| findstr "LISTENING"') do (
    echo   %~2 port %~1 (PID %%a) killed
    taskkill /F /PID %%a >nul 2>&1
)
exit /b 0
