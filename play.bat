@echo off
rem Runs your saved mapping without the editor window. Close this window (or press Ctrl+C) to stop.
cd /d "%~dp0"
where py >nul 2>nul && (py -3 mapper_run.py %*) || (python mapper_run.py %*)
pause
