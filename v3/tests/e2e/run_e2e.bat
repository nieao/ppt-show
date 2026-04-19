@echo off
setlocal
title V3 E2E Tests

cd /d "%~dp0"

echo.
echo   ============================================================
echo     PPT Show V3 - E2E Tests
echo   ============================================================
echo.

python test_e2e.py %*

set RESULT=%errorlevel%
echo.
if %RESULT% equ 0 (
    echo [result] PASS
) else if %RESULT% equ 2 (
    echo [result] SCORE BELOW THRESHOLD
) else (
    echo [result] FAIL
)
echo.
pause
exit /b %RESULT%
