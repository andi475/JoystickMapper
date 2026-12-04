@echo off
rem Starts the editor without a console window. Errors are shown in a message box
rem and written to mapper_error.log. (To see all output, run "python mapper_ui.py" in a terminal.)
rem python.exe is used on purpose, not pythonw.exe: HidHide treats pythonw.exe as a different program.
cd /d "%~dp0"
where py >nul 2>nul && (
    start "" "%SystemRoot%\System32\conhost.exe" --headless py -3 mapper_ui.py %*
) || (
    start "" "%SystemRoot%\System32\conhost.exe" --headless python mapper_ui.py %*
)
