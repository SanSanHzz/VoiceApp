@echo off
cd /d "%~dp0"
echo Instalando Voice Launcher en inicio de Windows...
for /f "delims=" %%i in ('where python') do set PYTHON_DIR=%%~dpi
if defined PYTHON_DIR set PYTHONW_PATH=%PYTHON_DIR%pythonw.exe
if not defined PYTHONW_PATH set PYTHONW_PATH=pythonw.exe
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "VoiceLauncher" /t REG_SZ /d "\"%PYTHONW_PATH%\" \"%~dp0app.py\"" /f
echo Instalacion completa. La app iniciara con Windows (sin ventana de cmd).
echo Para desinstalar: reg delete "HKCU\Software\Microsoft\Windows\CurrentVersion\Run" /v "VoiceLauncher" /f
pause
