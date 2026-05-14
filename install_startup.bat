@echo off
cd /d "%~dp0"
echo Instalando Voice Launcher en inicio de Windows...
for /f "delims=" %%i in ('where python') do set PYTHON_PATH=%%i
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "VoiceLauncher" /t REG_SZ /d "\"%PYTHON_PATH%\" \"%~dp0app.py\"" /f
echo Instalacion completa. La app iniciara con Windows.
echo Para desinstalar: reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "VoiceLauncher" /f
pause
