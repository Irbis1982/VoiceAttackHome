#define MyAppName "VoiceControl Home"
#define MyAppVersion "1.0"
#define MyAppPublisher "Irbis"
#define MyAppExeName "VoiceControlHome.exe"
#define OllamaInstallDir "{localappdata}\Programs\Ollama"
#define OllamaExe "{localappdata}\Programs\Ollama\ollama.exe"

[Setup]
AppId={{A1B2C3D4-E5F6-7890-ABCD-EF1234567890}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\VoiceControlHome
DefaultGroupName=VoiceControl Home
OutputDir=installer
OutputBaseFilename=VoiceControlHome_Setup
Compression=lzma2
SolidCompression=yes
SetupIconFile=VCH.ico
UninstallDisplayIcon={app}\VCH.ico
WizardStyle=modern
PrivilegesRequired=lowest

[Files]
Source: "dist\VoiceControlHome\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "OllamaSetup.exe"; DestDir: "{tmp}"; Flags: dontcopy

[Dirs]
Name: "{userappdata}\VoiceControlHome"; Flags: uninsneveruninstall

[Icons]
Name: "{userprograms}\VoiceControl Home"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\VCH.ico"
Name: "{userdesktop}\VoiceControl Home"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\VCH.ico"
Name: "{userprograms}\Uninstall VoiceControl Home"; Filename: "{uninstallexe}"

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "Запустить VoiceControl Home"; Flags: nowait postinstall skipifsilent
Filename: "{tmp}\OllamaSetup.exe"; Parameters: "/S"; StatusMsg: "Установка Ollama..."; Flags: waituntilterminated skipifdoesntexist; Tasks: install_ollama; Check: not OllamaAlreadyInstalled

[Tasks]
Name: "install_ollama"; Description: "Установить Ollama (нейросеть для работы ассистента)"; GroupDescription: "Дополнительные компоненты:"; Flags: unchecked

[Code]
var
  OllamaUninstallCheckbox: TNewCheckBox;

function OllamaAlreadyInstalled: Boolean;
begin
  Result := FileExists(ExpandConstant('{#OllamaExe}'));
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if IsTaskSelected('install_ollama') and not OllamaAlreadyInstalled then
  begin
    WizardForm.StatusLabel.Caption := 'Подготовка Ollama...';
    ExtractTemporaryFile('OllamaSetup.exe');
  end;
end;

procedure InitializeUninstallProgressForm();
begin
  OllamaUninstallCheckbox := TNewCheckBox.Create(UninstallProgressForm);
  OllamaUninstallCheckbox.Parent := UninstallProgressForm;
  OllamaUninstallCheckbox.Top := UninstallProgressForm.StatusLabel.Top + 40;
  OllamaUninstallCheckbox.Left := UninstallProgressForm.StatusLabel.Left;
  OllamaUninstallCheckbox.Width := UninstallProgressForm.StatusLabel.Width;
  OllamaUninstallCheckbox.Caption := 'Удалить Ollama (нейросеть) с этого компьютера';
  OllamaUninstallCheckbox.Checked := False;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  OllamaUninstallExe: String;
  ResultCode: Integer;
begin
  if CurUninstallStep = usUninstall then
  begin
    if OllamaUninstallCheckbox <> nil then
    begin
      if OllamaUninstallCheckbox.Checked then
      begin
        OllamaUninstallExe := ExpandConstant('{#OllamaInstallDir}\Uninstall.exe');
        if FileExists(OllamaUninstallExe) then
          Exec(OllamaUninstallExe, '/S', '', SW_HIDE, ewWaitUntilTerminated, ResultCode)
        else
          DelTree(ExpandConstant('{#OllamaInstallDir}'), True, True, True);
      end;
    end;
  end;
end;