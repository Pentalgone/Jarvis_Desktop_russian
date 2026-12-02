@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" "tools\install_voice_pack.py" %*
pause
