@echo off
REM Aplicación local con interfaz gráfica (Windows / dispositivo)
cd /d "%~dp0"
set "PY=python"
python --version >nul 2>&1
if errorlevel 1 (
    if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
        set "PY=%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    )
)
%PY% -m app.interfaz
pause
