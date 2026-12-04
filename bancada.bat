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
"%PY%" --version
if "%PY%"=="py" echo ^(nao encontrei .venv nesta pasta: a usar o Python do sistema^)
rem instala ou atualiza as bibliotecas para as versoes de requirements-bench.txt (rapido se ja estiverem)
"%PY%" -m pip install -q --disable-pip-version-check -r requirements-bench.txt
if errorlevel 1 (
  echo Nao consegui instalar as bibliotecas. Copia as mensagens acima e envia-mas.
  pause
  exit /b 1
)
"%PY%" -m ergquest.bench %*
pause
