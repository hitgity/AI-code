@echo off
rem Register the AI office mail watcher to run every 10 minutes (only while you are logged in).
rem To stop it later: schtasks /Delete /TN "AI_office_mail_watch" /F
set ENTRY=%~dp0.claude\hooks\mail_watch_entry.py
schtasks /Create /SC MINUTE /MO 10 /TN "AI_office_mail_watch" /TR "pythonw \"%ENTRY%\"" /F
if errorlevel 1 (
  echo Failed. Check that Python is installed and try again.
) else (
  echo Done. The mail watcher now runs every 10 minutes.
)
pause
