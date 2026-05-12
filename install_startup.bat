@echo off
cd /d "%~dp0"
echo Instalando Voice Launcher en inicio de Windows...
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "VoiceLauncher" /t REG_SZ /d "\"%~dp0python\" \"%~dp0app.py\"" /f
echo Instalacion completa. La app iniciara con Windows.
pause
