@echo off
setlocal EnableExtensions

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] Python virtual environment not found at .venv\Scripts\python.exe
    echo Create it first: python -m venv .venv ^&^& .venv\Scripts\python.exe -m pip install -e "./code[dev]"
    pause
    exit /b 1
)

where npm >nul 2>&1
if errorlevel 1 (
    echo [ERROR] npm was not found on PATH. Install Node.js 18+ first.
    pause
    exit /b 1
)

if not exist "code\frontend\node_modules" (
    echo Installing frontend dependencies...
    call npm --prefix "code\frontend" install
    if errorlevel 1 (
        echo [ERROR] Frontend dependency installation failed.
        pause
        exit /b 1
    )
)

for %%F in (".env" "code\.env" "code\backend\.env") do (
    if exist "%%~F" (
        for /f "usebackq eol=# tokens=1,* delims==" %%A in ("%%~F") do (
            if not "%%~A"=="" set "%%~A=%%~B"
        )
    )
)

if "%CDA_PROVIDER%"=="" set "CDA_PROVIDER=local"

echo Starting Campaign Decision Control Center...
echo   Provider: %CDA_PROVIDER%
echo   Backend : http://127.0.0.1:8000  (API docs: http://127.0.0.1:8000/docs)
echo   Frontend: http://127.0.0.1:5173

start "CDA Backend (127.0.0.1:8000)" cmd /k .venv\Scripts\python.exe -m uvicorn backend.api:app --app-dir code --host 127.0.0.1 --port 8000

timeout /t 2 /nobreak >nul

start "CDA Frontend (127.0.0.1:5173)" /D "%~dp0code\frontend" cmd /k npm run dev

timeout /t 3 /nobreak >nul
start "" "http://127.0.0.1:5173"

echo.
echo Both servers were launched in separate windows. Close those windows to stop them.
endlocal
