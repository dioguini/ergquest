; Instalador do ErgQuest (Inno Setup 6): iscc packaging\ergquest.iss /DAppVersion=0.1.0
; Antes: pyinstaller packaging\ergquest.spec  (gera dist\ErgQuest\)
; Instala só para o utilizador (sem pedir administrador). Os dados do jogador ficam em
; %USERPROFILE%\ErgQuest e NÃO são apagados ao desinstalar.

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif

[Setup]
AppId={{6C1E0F7B-4E1D-4B8A-9C55-0E7A3D2F9B11}
AppName=ErgQuest
AppVersion={#AppVersion}
AppPublisher=ErgQuest
DefaultDirName={localappdata}\Programs\ErgQuest
DefaultGroupName=ErgQuest
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=ErgQuest-Setup
SetupIconFile=ergquest.ico
UninstallDisplayIcon={app}\ErgQuest.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\Portuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar um atalho no ambiente de trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "..\dist\ErgQuest\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\ErgQuest"; Filename: "{app}\ErgQuest.exe"; Comment: "O jogo, com os teus aparelhos"
Name: "{group}\ErgQuest (sem aparelhos, simulado)"; Filename: "{app}\ErgQuest.exe"; Parameters: "--sim"; Comment: "Aparelhos simulados, para experimentar"
Name: "{group}\ErgQuest (tudo aberto, modo de teste)"; Filename: "{app}\ErgQuest.exe"; Parameters: "--tudo-aberto"; Comment: "Todas as zonas e recintos abertos"
Name: "{group}\Desinstalar o ErgQuest"; Filename: "{uninstallexe}"
Name: "{autodesktop}\ErgQuest"; Filename: "{app}\ErgQuest.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\ErgQuest.exe"; Description: "Abrir o ErgQuest agora"; Flags: nowait postinstall skipifsilent
