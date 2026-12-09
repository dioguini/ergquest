@echo off
rem ErgQuest - o jogo (abre no browser). Liga os aparelhos em "Aparelhos" no ecra inicial.
cd /d "%~dp0"
set "PY=py"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" -m ergquest.play
pause
