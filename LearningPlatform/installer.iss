[Setup]
AppName=Membean Bot
AppVersion=1.0
DefaultDirName={localappdata}\MembeanBot
DefaultGroupName=Membean Bot
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\Membean Bot.exe
SetupIconFile=icon.ico
Compression=lzma2/ultra64
SolidCompression=yes
OutputDir=Output
OutputBaseFilename=MembeanBot_Setup

[Files]
; Pulls the entire PyInstaller onedir folder contents
Source: "dist\Membean Bot\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Membean Bot"; Filename: "{app}\Membean Bot.exe"; IconFilename: "{app}\icon.ico"
Name: "{autodesktop}\Membean Bot"; Filename: "{app}\Membean Bot.exe"; IconFilename: "{app}\icon.ico"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional icons:"; Flags: unchecked

[Run]
Filename: "{app}\Membean Bot.exe"; Description: "Launch Membean Bot now"; Flags: postinstall nowait skipifsilent