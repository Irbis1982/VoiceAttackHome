#define MyAppName "VoiceControl Home"
#define MyAppVersion "0.3beta"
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
Filename: "{tmp}\OllamaSetup.exe"; Parameters: "/S"; StatusMsg: "Установка Ollama..."; Flags: waituntilterminated skipifdoesntexist; Tasks: install_ollama; Check: OllamaTaskShouldRun

[Tasks]
Name: "install_ollama"; Description: "Установить Ollama (локальная нейросеть, режим без облака)"; GroupDescription: "Дополнительные компоненты:"

[Code]
var
  OllamaUninstallCheckbox: TNewCheckBox;
  EnginePage: TInputOptionWizardPage;
  KeyPage: TInputQueryWizardPage;

procedure InitializeWizard;
begin
  EnginePage := CreateInputOptionPage(wpSelectDir,
    'Выбор движка LLM', 'Как ассистент будет вести диалог?',
    'Локальная модель работает без интернета, облачная быстрее, но нужен интернет и API-ключ:',
    True, False);
  EnginePage.Add('Локально: Ollama на этом компьютере (без интернета)');
  EnginePage.Add('Облако: Groq (нужен интернет и API-ключ)');
  EnginePage.SelectedValueIndex := 0;

  KeyPage := CreateInputQueryPage(EnginePage.ID,
    'Облако Groq', 'API-ключ Groq',
    'Введите ключ API Groq. Он сохранится только в settings.json на этом компьютере. Пустой ключ можно будет позже указать в настройках приложения.');
  KeyPage.Add('API-ключ Groq:', True);
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  { Страница ключа нужна только в облачном режиме }
  Result := (PageID = KeyPage.ID) and (EnginePage.SelectedValueIndex <> 1);
end;

function IsCloudSelected: Boolean;
begin
  Result := EnginePage.SelectedValueIndex = 1;
end;

function OllamaAlreadyInstalled: Boolean;
begin
  Result := FileExists(ExpandConstant('{#OllamaExe}'));
end;

function OllamaTaskShouldRun: Boolean;
begin
  { В облачном режиме Ollama не устанавливаем, даже если задача отмечена }
  Result := (not OllamaAlreadyInstalled) and (not IsCloudSelected);
end;

function JsonEscape(S: String): String;
var
  I: Integer;
  Ch: String;
begin
  Result := '';
  for I := 1 to Length(S) do
  begin
    Ch := Copy(S, I, 1);
    if Ch = '\' then
      Result := Result + '\\'
    else if Ch = '"' then
      Result := Result + '\"'
    else
      Result := Result + Ch;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if IsTaskSelected('install_ollama') and OllamaTaskShouldRun then
  begin
    WizardForm.StatusLabel.Caption := 'Подготовка Ollama...';
    ExtractTemporaryFile('OllamaSetup.exe');
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  SettingsPath, Content, ApiKey, Backend, Model: String;
begin
  if CurStep = ssPostInstall then
  begin
    SettingsPath := ExpandConstant('{userappdata}\VoiceControlHome\settings.json');
    { Существующие настройки пользователя не затираем (обновление программы) }
    if not FileExists(SettingsPath) then
    begin
      if IsCloudSelected then
      begin
        Backend := 'groq';
        Model := 'openai/gpt-oss-20b';
        ApiKey := JsonEscape(Trim(KeyPage.Values[0]));
      end
      else
      begin
        Backend := 'ollama';
        Model := 'qwen2.5:7b';
        ApiKey := '';
      end;
      Content :=
        '{' +
        '"autostart": false, "start_minimized": false, "close_to_tray": true, ' +
        '"tts_voice": "kseniya", "assistant_name": "Синтетика", "name_variants": "", ' +
        '"llm_enabled": true, "llm_backend": "' + Backend + '", "llm_url": "", ' +
        '"llm_api_key": "' + ApiKey + '", "llm_model": "' + Model + '", ' +
        '"llm_confidence": 0.6, "llm_timeout": 30, ' +
        '"llm_auto_fallback": true, "llm_fallback_backend": "opencode,ollama", ' +
        '"llm_fallback_model": "qwen2.5:7b", "llm_fallback_api_key": "", ' +
        '"ollama_autostart": true, ' +
        '"dialog_mode_enabled": true, "dialog_timeout": 30' +
        '}';
      SaveStringToFile(SettingsPath, Content, False);
    end;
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