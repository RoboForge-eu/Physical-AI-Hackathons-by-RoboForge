@echo off
rem Roboter fuer Coding-Agents und Terminal (Windows). Hilfe: roboter hilfe
set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
"%PY%" "%~dp0roboter.py" %*
