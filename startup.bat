@echo off
cd /d "%~dp0"
start /min pythonw app.py --startup
exit
