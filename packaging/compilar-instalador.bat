@echo off
rem Compila o instalador no teu PC (precisa do Python e do Inno Setup 6). Normalmente nao e preciso:
rem a GitHub compila-o sozinha a cada versao (ver docs\INSTALAR.md).
cd /d "%~dp0\.."
set "PY=py"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" -m pip install -r requirements-bench.txt pyinstaller==6.11.1 || goto :erro
"%PY%" -m PyInstaller --noconfirm packaging\ergquest.spec || goto :erro
dist\ErgQuest\ErgQuest.exe --diagnostico
"%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" packaging\ergquest.iss || goto :erro
echo.
echo Pronto: dist\ErgQuest-Setup.exe
pause
exit /b 0
:erro
echo Falhou. Ve a mensagem acima.
pause
exit /b 1
