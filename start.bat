@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"

where py >nul 2>&1
if %errorlevel%==0 (
  py -3 sabdavidya.py run --open %*
  goto :done
)

where python >nul 2>&1
if %errorlevel%==0 (
  python sabdavidya.py run --open %*
  goto :done
)

echo [Error] Python 3.10+ not found. Please install Python from https://www.python.org/downloads/
pause
exit /b 1

:done
if %errorlevel% neq 0 (
  echo.
  echo Śabdavidyā exited with an error.
  pause
)
