@echo off
rem ErgQuest - modo de teste: todas as zonas e recintos abertos (velodromos, crits, pistas), seja qual for o nivel.
cd /d "%~dp0"
set "PY=py"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" -m ergquest.play --tudo-aberto
pause
