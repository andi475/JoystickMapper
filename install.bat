@echo off
rem Double-click to install Joystick Mapper (Python packages + Start Menu shortcuts).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
echo.
pause
