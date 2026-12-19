@echo off
rem ErgQuest - o servidor online (quem esta perto, conversas e desafios). Os jogos ligam-se a este PC na porta 8790.
cd /d "%~dp0"
set "PY=py"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" -m ergquest.server
pause
