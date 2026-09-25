; Instalador do PRECIFY By Allan Gustavo.
; Mantém a base SQLite separada do programa para preservar os dados do usuário.

#define AppName "PRECIFY By Allan Gustavo"
#define AppVersion "2.0"
#define AppPublisher "Allan Gustavo"

[Setup]
AppId={{6E60C0BE-5A77-4D3E-9CF4-6E8B656A41B0}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\PRECIFY
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=instalador
OutputBaseFilename=Instalar PRECIFY
SetupIconFile=controle_precificacao\assets\logo_precify.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\controle_precificacao\assets\logo_precify.ico

[Languages]
Name: "portuguese"; MessagesFile: "compiler:Languages\Portuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na Área de Trabalho"; GroupDescription: "Atalhos adicionais:"

[Dirs]
Name: "{localappdata}\PRECIFY\dados"

[Files]
Source: "controle_precificacao\*"; DestDir: "{app}\controle_precificacao"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "PRECIFY.pyw"; DestDir: "{app}"; Flags: ignoreversion
Source: "C:\CPQt218\*"; DestDir: "{app}\runtime"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "precificacoes.db"; DestDir: "{localappdata}\PRECIFY\dados"; Flags: ignoreversion onlyifdoesntexist

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\runtime\Scripts\pythonw.exe"; Parameters: """{app}\PRECIFY.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\controle_precificacao\assets\logo_precify.ico"
Name: "{autoprograms}\{#AppName}\Dados do PRECIFY"; Filename: "{localappdata}\PRECIFY\dados"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\runtime\Scripts\pythonw.exe"; Parameters: """{app}\PRECIFY.pyw"""; WorkingDir: "{app}"; IconFilename: "{app}\controle_precificacao\assets\logo_precify.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\runtime\Scripts\pythonw.exe"; Parameters: """{app}\PRECIFY.pyw"""; WorkingDir: "{app}"; Description: "Abrir o PRECIFY"; Flags: nowait postinstall skipifsilent
