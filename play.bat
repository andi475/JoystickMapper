@echo off
rem Runs your saved mapping without the editor window, with a console for troubleshooting.
rem Stop with the tray icon's Quit, Ctrl+C, or by closing this window.
cd /d "%~dp0"
where py >nul 2>nul && (py -3 mapper_run.py %*) || (python mapper_run.py %*)
pause
