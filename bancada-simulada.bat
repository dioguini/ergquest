@echo off
rem Banco de testes do ErgQuest com aparelhos simulados (sem Bluetooth).
cd /d "%~dp0"
set "PY=py"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" -m ergquest.bench --sim
pause
