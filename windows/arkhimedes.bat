@echo off
rem Arkhimedes for Windows. Usage: arkhimedes.bat server^|agent CONFIG.json
cd /d "%~dp0.."
set "PYTHONPATH=%CD%;%PYTHONPATH%"
where py >nul 2>nul
if %errorlevel%==0 (py -3 -m arkhimedes %*) else (python -m arkhimedes %*)
