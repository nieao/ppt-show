@echo off
echo Stopping PPT Show v2 services...
echo.

for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":8098 " ^| findstr "LISTENING"') do (
    echo   Stopping LLM Server ^(PID: %%a^)...
    taskkill /F /PID %%a >nul 2>&1
)
for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":8099 " ^| findstr "LISTENING"') do (
    echo   Stopping ASR Server ^(PID: %%a^)...
    taskkill /F /PID %%a >nul 2>&1
)
for /f "tokens=5" %%a in ('netstat -ano 2^>nul ^| findstr ":5173 " ^| findstr "LISTENING"') do (
    echo   Stopping Frontend ^(PID: %%a^)...
    taskkill /F /PID %%a >nul 2>&1
)

echo.
echo All services stopped.
pause
