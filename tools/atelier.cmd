@echo off
rem Atelier NautiX : double-clic pour preparer et verifier un boitier.
set "PY=%USERPROFILE%\.platformio-cli\Scripts\python.exe"
if not exist "%PY%" set "PY=%USERPROFILE%\.platformio\penv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0atelier.py" %*
pause
