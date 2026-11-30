@echo off
rem Banco de testes do ErgQuest (Windows). Duplo clique para abrir.
rem Usa o ambiente virtual .venv da pasta do projeto, se existir; senao, o Python do sistema.
cd /d "%~dp0"
set "PY=py"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
if "%PY%"=="py" (
  where py >nul 2>nul
  if errorlevel 1 (
    echo Nao encontrei o Python. Instala-o de https://www.python.org/downloads/ ^(marca "Add python.exe to PATH"^).
    pause
    exit /b 1
  )
)
echo A usar: %PY%
"%PY%" -c "import bleak" 2>nul
if errorlevel 1 (
  echo A instalar a biblioteca Bluetooth ^(so da primeira vez^)...
  "%PY%" -m pip install -r requirements-bench.txt
)
"%PY%" -m ergquest.bench %*
pause
