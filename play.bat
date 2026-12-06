@echo off
rem Runs your saved mapping without the editor window, with a console for troubleshooting.
rem Stop with the tray icon's Quit, Ctrl+C, or by closing this window.
cd /d "%~dp0"
rem The Python install.bat picked (it has the packages); otherwise the default one.
set "PY="
if exist python_path.txt set /p PY=<python_path.txt
if defined PY if exist "%PY%" (
    "%PY%" mapper_run.py %*
    goto done
)
where py >nul 2>nul && (py -3 mapper_run.py %*) || (python mapper_run.py %*)
:done
pause
