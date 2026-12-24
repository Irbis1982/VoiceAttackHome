[Setup]
AppName=VoiceControl Home
AppVersion=1.0
AppPublisher=Irbis
DefaultDirName={pf}\VoiceControlHome
DefaultGroupName=VoiceControl Home
OutputDir=installer
OutputBaseFilename=VoiceControlHome_Setup
Compression=lzma2
SolidCompression=yes
SetupIconFile=VCH.ico
UninstallDisplayIcon={app}\VCH.ico

[Files]
Source: "dist\VoiceControlHome\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\VoiceControl Home"; Filename: "{app}\VoiceControlHome.exe"; IconFilename: "{app}\VCH.ico"
Name: "{commondesktop}\VoiceControl Home"; Filename: "{app}\VoiceControlHome.exe"; IconFilename: "{app}\VCH.ico"
Name: "{group}\Uninstall VoiceControl Home"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\VoiceControlHome.exe"; Description: "Запустить VoiceControl Home"; Flags: nowait postinstall skipifsilent

; Иконка для установщика (отдельно)
Source: "VCH.ico"; DestDir: "{app}"; Flags: ignoreversion
; Модель Vosk (важно!)
Source: "vosk-model-small-ru-0.22\*"; DestDir: "{app}\vosk-model-small-ru-0.22"; Flags: ignoreversion recursesubdirs createallsubdirs

; Плагины
Source: "plugins\*"; DestDir: "{app}\plugins"; Flags: ignoreversion recursesubdirs createallsubdirs

; Папки данных (если есть)
Source: "memory\*"; DestDir: "{app}\memory"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "cache\*"; DestDir: "{app}\cache"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\VoiceControl Home"; Filename: "{app}\main.exe"; IconFilename: "{app}\VCH.ico"
Name: "{commondesktop}\VoiceControl Home"; Filename: "{app}\main.exe"; IconFilename: "{app}\VCH.ico"
Name: "{group}\Uninstall VoiceControl Home"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\main.exe"; Description: "Запустить VoiceControl Home"; Flags: nowait postinstall skipifsilent