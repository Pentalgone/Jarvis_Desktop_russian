@echo off
chcp 65001 >nul
cd /d "%~dp0"
".venv\Scripts\python.exe" "tools\install_voice_pack.py" --if-needed --no-activate --output voice_phrases
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean jarvis.spec
if errorlevel 1 goto failed
echo Done: dist\jarvis
pause
exit /b 0
:failed
echo Build failed. Read the message above.
pause
exit /b 1
