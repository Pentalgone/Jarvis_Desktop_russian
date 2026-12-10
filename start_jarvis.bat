@echo off
chcp 65001 >nul
cd /d "%~dp0"
if exist "dist\jarvis\jarvis.exe" (
    start "" "dist\jarvis\jarvis.exe"
    exit /b 0
)
if not exist ".venv\Scripts\pythonw.exe" (
    echo Не найден готовый EXE и не найдена среда Python.
    echo Сначала запустите build_exe.bat.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" "tools\install_voice_pack.py" --if-needed
if errorlevel 1 exit /b 1
start "" ".venv\Scripts\pythonw.exe" main.py
