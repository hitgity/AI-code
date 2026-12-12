@echo off
chcp 65001 >nul
cd /d "%~dp0.."
python "%~dp0setup.py" --check
pause
