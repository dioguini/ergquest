@echo off
rem ErgQuest - o jogo com aparelhos simulados (sem Bluetooth nem ANT+).
cd /d "%~dp0"
set "PY=py"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" -m ergquest.play --sim
pause
