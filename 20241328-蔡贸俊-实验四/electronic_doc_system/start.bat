@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "PY_BIN="

call :try_py python3
if not "%PY_BIN%"=="" goto :found
call :try_py python
if not "%PY_BIN%"=="" goto :found
call :try_py py
if not "%PY_BIN%"=="" goto :found

set "FALLBACK_PY=C:\Users\%USERNAME%\AppData\Roaming\kingsoft\office6\sandbox\.venv\python.exe"
if exist "%FALLBACK_PY%" set "PY_BIN=%FALLBACK_PY%"

:found
if "%PY_BIN%"=="" (
    echo [ERROR] No Python 3.8+ runtime found.
    pause
    exit /b 1
)

echo Using Python: %PY_BIN%
if "%~1"=="" (
    echo Starting server at http://127.0.0.1:8080 ...
    start "" cmd /c "timeout /t 2 /nobreak >nul & start http://127.0.0.1:8080"
)
"%PY_BIN%" run_server.py %*
if errorlevel 1 (
    echo.
    echo [ERROR] Server exited unexpectedly.
    pause
)
goto :eof

:try_py
where %1 >nul 2>nul
if errorlevel 1 goto :eof
%1 -c "import sys; raise SystemExit(0 if sys.version_info[0]==3 and sys.version_info[1]>=8 else 1)" >nul 2>nul
if errorlevel 1 goto :eof
set "PY_BIN=%1"
goto :eof
