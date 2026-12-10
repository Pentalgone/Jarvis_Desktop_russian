@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem Переносим локальные ключи в профиль пользователя, не включая их в EXE.
if not defined LOCALAPPDATA set "LOCALAPPDATA=%USERPROFILE%\AppData\Local"
if exist "shared_key\gigachat_key.txt" (
    if not exist "%LOCALAPPDATA%\jarvis\shared_key\gigachat_key.txt" (
        if not exist "%LOCALAPPDATA%\jarvis\shared_key" mkdir "%LOCALAPPDATA%\jarvis\shared_key"
        copy /Y "shared_key\gigachat_key.txt" "%LOCALAPPDATA%\jarvis\shared_key\gigachat_key.txt" >nul
    )
)
if exist "shared_key\fish_keys.txt" (
    if not exist "%LOCALAPPDATA%\jarvis\shared_key\fish_keys.txt" (
        if not exist "%LOCALAPPDATA%\jarvis\shared_key" mkdir "%LOCALAPPDATA%\jarvis\shared_key"
        copy /Y "shared_key\fish_keys.txt" "%LOCALAPPDATA%\jarvis\shared_key\fish_keys.txt" >nul
    )
)
if exist "shared_key\fish_voice.txt" (
    if not exist "%LOCALAPPDATA%\jarvis\shared_key\fish_voice.txt" (
        if not exist "%LOCALAPPDATA%\jarvis\shared_key" mkdir "%LOCALAPPDATA%\jarvis\shared_key"
        copy /Y "shared_key\fish_voice.txt" "%LOCALAPPDATA%\jarvis\shared_key\fish_voice.txt" >nul
    )
)
rem Install every model required by the packaged app before PyInstaller checks them.
".venv\Scripts\python.exe" "tools\install_vosk_model.py"
if errorlevel 1 goto failed
".venv\Scripts\python.exe" "tools\install_required_voices.py"
if errorlevel 1 goto failed
rem The optional recording pack is not required for speech synthesis.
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
