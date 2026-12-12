﻿; Hamoru Beat installer (v1.5 / DEVLOG #72, #74, #75, #77)
; Build: ISCC installer\hamoru.iss /DAppVersion=1.5.0   (GitHub Actions does this: .github/workflows/installer.yml)
; Before building, the workflow prepares:
;   build\python\        embeddable Python with pip and pywebview already inside (for the setup window)
;   build\get-pip.py     (kept for "Repair")
;   installer\ChineseSimplified.isl
;
; Look (DEVLOG #77): the usual "Next > Next > Finish" wizard is not used. Inno Setup still copies files, makes
; shortcuts and the uninstaller, but everything the user sees is our own single window drawn in [Code]:
;   1. Welcome   : picture on the left, one big "Install" button, "Change install location" link
;   2. Location  : folder, desktop icon, AI parts (only when the link is clicked)
;   3. Installing: progress bar
; then the window hides and the setup window of the app (web/setup.html, same layout) downloads the big parts.
; Saved as UTF-8 with BOM so Inno Setup 6 reads the Japanese / Chinese text correctly.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "Hamoru Beat"
#define AppExe "python\pythonw.exe"

[Setup]
AppId={{7B1E8E4A-6C2D-4E59-9F4B-48A1D2C3B5E7}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=YUSEI (kyouki0104)
AppPublisherURL=https://github.com/kyouki0104/hamoru-beat
AppSupportURL=https://github.com/kyouki0104/hamoru-beat/issues
DefaultDirName={localappdata}\Programs\Hamoru Beat
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableWelcomePage=no
DisableReadyPage=yes
DisableFinishedPage=yes
UsePreviousAppDir=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=HamoruBeat-Setup-{#AppVersion}
SetupIconFile=..\web\assets\icon.ico
UninstallDisplayIcon={app}\web\assets\icon.ico
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
WizardResizable=no
WizardSmallImageFile=wizard-small.bmp,wizard-small-200.bmp
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ShowLanguageDialog=auto
; Close a running Hamoru Beat without asking (our window has no place for that question)
CloseApplications=force
RestartApplications=no

[Languages]
Name: "ja"; MessagesFile: "compiler:Languages\Japanese.isl"
Name: "zh"; MessagesFile: "ChineseSimplified.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
ja.Font=Yu Gothic UI
zh.Font=Microsoft YaHei UI
en.Font=Segoe UI
ja.Title=歌う人のための%n伴奏ワークステーション
zh.Title=为唱歌的人准备的%n伴奏工作站
en.Title=A backing-track studio%nfor people who sing
ja.Lead=曲を入れるだけで、メインの声・ハモリ・伴奏を分けます。処理はすべてこのパソコンの中で。
zh.Lead=放入歌曲，就能分离主唱、和声和伴奏。所有处理都在这台电脑里完成。
en.Lead=Drop in a song to split the lead vocal, harmony and backing. Everything runs on this computer.
ja.F1=AI で音源分離（GPU / CPU 自動判定）
zh.F1=AI 音源分离（自动判断 GPU / CPU）
en.F1=AI source separation (GPU or CPU, chosen for you)
ja.F2=歌いながらハモリだけ切り替え
zh.F2=唱歌时可以单独开关和声
en.F2=Switch the harmony on and off while you sing
ja.F3=歌詞をそのまま配信（OBS）に映す
zh.F3=把歌词直接显示到直播（OBS）
en.F3=Show lyrics on your stream (OBS)
ja.Install=インストール
zh.Install=立即安装
en.Install=Install
ja.Custom=インストール先を変更 ›
zh.Custom=自定义安装 ›
en.Custom=Change install location ›
ja.License=MIT ライセンスのオープンソース
zh.License=MIT 许可证开源软件
en.License=Open source under the MIT License
ja.DirTitle=インストール先
zh.DirTitle=安装位置
en.DirTitle=Install location
ja.DirLead=管理者の権限はいりません。C ドライブ以外も選べます。分離した曲もここに保存されます。
zh.DirLead=不需要管理员权限，也可以装到 C 盘以外。分离好的歌曲也会保存在这里。
en.DirLead=No administrator rights needed, and any drive works. Separated songs are saved here too.
ja.Folder=フォルダ
zh.Folder=文件夹
en.Folder=Folder
ja.Browse=参照…
zh.Browse=浏览…
en.Browse=Browse…
ja.Desktop=デスクトップにアイコンを作る
zh.Desktop=在桌面创建图标
en.Desktop=Create a desktop icon
ja.Ai=AI で歌詞の時間を合わせる部品も入れる（約 1GB）
zh.Ai=同时安装 AI 歌词对时间组件（约 1GB）
en.Ai=Also install the AI lyric timing parts (about 1 GB)
ja.Space=必要な空き容量：約 6GB
zh.Space=需要的空间：约 6GB
en.Space=Space needed: about 6 GB
ja.Back=‹ 戻る
zh.Back=‹ 返回
en.Back=‹ Back
ja.BrowsePrompt=Hamoru Beat を入れるフォルダを選んでください
zh.BrowsePrompt=请选择安装 Hamoru Beat 的文件夹
en.BrowsePrompt=Choose a folder for Hamoru Beat
ja.Installing=インストールしています
zh.Installing=正在安装
en.Installing=Installing
ja.InstallingLead=このあと、音源分離に使う部品（NVIDIA GPU の場合 約 2〜3GB）をダウンロードします。
zh.InstallingLead=接下来会下载音源分离用的组件（NVIDIA 显卡约 2～3GB）。
en.InstallingLead=Next, the parts used for source separation are downloaded (about 2-3 GB with an NVIDIA GPU).
ja.Copying=ファイルをコピーしています…
zh.Copying=正在复制文件…
en.Copying=Copying files…
ja.Repair=Hamoru Beat の修復（部品を入れ直す）
zh.Repair=修复 Hamoru Beat（重新安装组件）
en.Repair=Repair Hamoru Beat (reinstall components)
ja.AddAi=AI で歌詞の時間を合わせる部品を入れる
zh.AddAi=安装 AI 歌词对时间组件
en.AddAi=Install AI lyric timing parts

[Tasks]
Name: "desktopicon"; Description: "{cm:Desktop}"
Name: "ai"; Description: "{cm:Ai}"; Flags: unchecked

[Files]
; Picture for our window (only used while installing)
Source: "wizard-art.bmp"; Flags: dontcopy
; App
Source: "..\app.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\run.py"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\requirements.txt"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\README.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\hamoru\*.py"; DestDir: "{app}\hamoru"; Flags: ignoreversion
Source: "..\web\*"; DestDir: "{app}\web"; Flags: ignoreversion recursesubdirs
; Embeddable Python (prepared by the workflow) and pip bootstrap
Source: "..\build\python\*"; DestDir: "{app}\python"; Flags: ignoreversion recursesubdirs
Source: "..\build\get-pip.py"; DestDir: "{app}\installer"; Flags: ignoreversion

[Dirs]
Name: "{app}\data"

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; Parameters: """{app}\app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\web\assets\icon.ico"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Parameters: """{app}\app.py"""; WorkingDir: "{app}"; IconFilename: "{app}\web\assets\icon.ico"; Tasks: desktopicon
Name: "{autoprograms}\{#AppName} Tools\{cm:Repair}"; Filename: "{app}\{#AppExe}"; Parameters: "-m hamoru.setup_ui --repair --lang {language}"; WorkingDir: "{app}"; IconFilename: "{app}\web\assets\icon.ico"
Name: "{autoprograms}\{#AppName} Tools\{cm:AddAi}"; Filename: "{app}\{#AppExe}"; Parameters: "-m hamoru.setup_ui --ai --lang {language}"; WorkingDir: "{app}"; IconFilename: "{app}\web\assets\icon.ico"

[UninstallDelete]
; Remove what pip added and Python caches. The data folder (separated songs, lyrics, settings) is kept on purpose.
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\hamoru\__pycache__"
Type: filesandordirs; Name: "{app}\installer"

[Code]
const
  // Hamoru colors ($BBGGRR)
  CBg = $171210;        // #101217
  CCard = $1F1916;      // #16191f
  CCard3 = $332A25;     // #252a33
  CText = $F6F1EE;      // #eef1f6
  CMist = $CCC0B9;      // #b9c0cc
  CDim = $94857C;       // #7c8594
  CPink = $BF8FFF;      // #ff8fbf
  CPink2 = $D4B3FF;     // #ffb3d4
  CPinkSoft = $2D222F;  // #ff8fbf at 13% on #101217
  CBtnText = $1C0F2A;   // #2a0f1c
  W = 760;
  H = 446;
  ArtW = 300;

var
  Root, Right, PWelcome, PDir, PProg, BtnInstall, BtnInstall2, BtnBrowse, BarBack, BarFill, ChkDesk, ChkAi: TPanel;
  DirEdit: TNewEdit;
  LStatus: TNewStaticText;
  DeskOn, AiOn: Boolean;

function DwmSetWindowAttribute(hwnd: HWND; attr: DWORD; var value: Integer; size: DWORD): Integer;
  external 'DwmSetWindowAttribute@dwmapi.dll stdcall delayload';
function CreateRoundRectRgn(x1, y1, x2, y2, w, h: Integer): THandle;
  external 'CreateRoundRectRgn@gdi32.dll stdcall';
function SetWindowRgn(hWnd: HWND; hRgn: THandle; bRedraw: Boolean): Integer;
  external 'SetWindowRgn@user32.dll stdcall';

function IsUpdate: Boolean;
begin
  // Started from "Update now" inside the app: HamoruBeat-Setup-x.y.z.exe /SILENT ... /UPDATE=1
  Result := ExpandConstant('{param:UPDATE|0}') = '1';
end;

procedure RoundCorners(C: TWinControl; R: Integer);
begin
  try
    SetWindowRgn(C.Handle, CreateRoundRectRgn(0, 0, C.Width + 1, C.Height + 1, ScaleX(R), ScaleY(R)), True);
  except
  end;
end;

function MakePanel(Parent: TWinControl; L, T, Wd, Ht, Col: Integer): TPanel;
begin
  Result := TPanel.Create(WizardForm);
  Result.Parent := Parent;
  Result.SetBounds(ScaleX(L), ScaleY(T), ScaleX(Wd), ScaleY(Ht));
  Result.BevelOuter := bvNone;
  Result.Color := Col;
  Result.ParentBackground := False;
  Result.Caption := '';
end;

function MakeLabel(Parent: TWinControl; L, T, Wd: Integer; Text: String; Size, Col: Integer; Bold: Boolean): TNewStaticText;
begin
  Result := TNewStaticText.Create(WizardForm);
  Result.Parent := Parent;
  Result.Left := ScaleX(L);
  Result.Top := ScaleY(T);
  Result.AutoSize := False;
  Result.WordWrap := True;
  Result.Width := ScaleX(Wd);
  Result.Font.Name := CustomMessage('Font');
  Result.Font.Size := Size;
  Result.Font.Color := Col;
  if Bold then Result.Font.Style := [fsBold];
  Result.Caption := Text;
  Result.AdjustHeight;
end;

function MakeButton(Parent: TWinControl; L, T, Wd, Ht: Integer; Text: String; Col, TextCol, Size: Integer; Bold: Boolean; Click: TNotifyEvent): TPanel;
begin
  Result := MakePanel(Parent, L, T, Wd, Ht, Col);
  Result.Caption := Text;
  Result.Font.Name := CustomMessage('Font');
  Result.Font.Size := Size;
  Result.Font.Color := TextCol;
  if Bold then Result.Font.Style := [fsBold];
  Result.Cursor := crHand;
  Result.OnClick := Click;
  RoundCorners(Result, 12);
end;

function MakeLink(Parent: TWinControl; L, T, Wd: Integer; Text: String; Click: TNotifyEvent; RightAlign: Boolean): TNewStaticText;
begin
  Result := MakeLabel(Parent, L, T, Wd, Text, 9, CPink2, False);
  Result.Cursor := crHand;
  Result.OnClick := Click;
  if RightAlign then begin
    Result.WordWrap := False;
    Result.AutoSize := True;
    Result.Left := ScaleX(L + Wd) - Result.Width;
  end;
end;

procedure PaintCheck(P: TPanel; Checked: Boolean);
begin
  if Checked then begin
    P.Color := CPink;
    P.Caption := '✓';
  end else begin
    P.Color := CCard3;
    P.Caption := '';
  end;
end;

procedure DeskClick(Sender: TObject);
begin
  DeskOn := not DeskOn;
  PaintCheck(ChkDesk, DeskOn);
end;

procedure AiClick(Sender: TObject);
begin
  AiOn := not AiOn;
  PaintCheck(ChkAi, AiOn);
end;

function MakeCheck(Parent: TWinControl; L, T, Wd: Integer; Text: String; Checked: Boolean; Click: TNotifyEvent): TPanel;
var
  Lb: TNewStaticText;
begin
  Result := MakePanel(Parent, L, T + 1, 16, 16, CCard3);
  Result.Font.Name := 'Segoe UI Symbol';
  Result.Font.Size := 8;
  Result.Font.Style := [fsBold];
  Result.Font.Color := CBtnText;
  Result.Cursor := crHand;
  Result.OnClick := Click;
  RoundCorners(Result, 6);
  PaintCheck(Result, Checked);
  Lb := MakeLabel(Parent, L + 26, T, Wd - 26, Text, 10, CMist, False);
  Lb.Cursor := crHand;
  Lb.OnClick := Click;
end;

procedure Feature(Parent: TWinControl; T: Integer; Glyph, Text: String);
var
  Ic: TPanel;
begin
  Ic := MakePanel(Parent, 0, T, 30, 30, CPinkSoft);
  Ic.Caption := Glyph;
  Ic.Font.Name := 'Segoe UI Symbol';
  Ic.Font.Size := 11;
  Ic.Font.Color := CPink;
  RoundCorners(Ic, 9);
  MakeLabel(Parent, 42, T + 5, 330, Text, 10, CMist, False);
end;

procedure ShowScreen(P: TPanel);
begin
  PWelcome.Visible := P = PWelcome;
  PDir.Visible := P = PDir;
  PProg.Visible := P = PProg;
end;

procedure InstallClick(Sender: TObject);
begin
  if Trim(DirEdit.Text) = '' then exit;
  WizardForm.DirEdit.Text := Trim(DirEdit.Text);
  if DeskOn and AiOn then WizardSelectTasks('desktopicon,ai')
  else if DeskOn then WizardSelectTasks('desktopicon,!ai')
  else if AiOn then WizardSelectTasks('!desktopicon,ai')
  else WizardSelectTasks('!desktopicon,!ai');
  ShowScreen(PProg);
  // Go on with Inno Setup's own steps (all its pages are skipped)
  WizardForm.NextButton.OnClick(WizardForm.NextButton);
end;

procedure CustomClick(Sender: TObject);
begin
  ShowScreen(PDir);
end;

procedure BackClick(Sender: TObject);
begin
  ShowScreen(PWelcome);
end;

procedure BrowseClick(Sender: TObject);
var
  D: String;
begin
  D := DirEdit.Text;
  if BrowseForFolder(CustomMessage('BrowsePrompt'), D, True) then begin
    if CompareText(ExtractFileName(RemoveBackslashUnlessRoot(D)), 'Hamoru Beat') <> 0 then
      D := AddBackslash(D) + 'Hamoru Beat';
    DirEdit.Text := D;
  end;
end;

procedure LicenseClick(Sender: TObject);
var
  Code: Integer;
begin
  ShellExec('open', 'https://github.com/kyouki0104/hamoru-beat/blob/main/LICENSE', '', '', SW_SHOWNORMAL, ewNoWait, Code);
end;

procedure DarkTitleBar;
var
  V: Integer;
begin
  try
    V := 1;
    DwmSetWindowAttribute(WizardForm.Handle, 20, V, 4);   // dark title bar (Windows 10 2004+ / 11)
    V := $110D0B;                                          // caption color #0b0d11 (Windows 11)
    DwmSetWindowAttribute(WizardForm.Handle, 35, V, 4);
    V := $F6F1EE;                                          // caption text color
    DwmSetWindowAttribute(WizardForm.Handle, 36, V, 4);
  except
  end;
end;

procedure InitializeWizard;
var
  Art: TBitmapImage;
  Lk: TNewStaticText;
  Path: TPanel;
begin
  DeskOn := True;
  AiOn := False;
  WizardForm.Caption := '{#AppName} ' + SetupMessage(msgSetupAppTitle);
  WizardForm.ClientWidth := ScaleX(W);
  WizardForm.ClientHeight := ScaleY(H);
  WizardForm.Color := CBg;
  WizardForm.OuterNotebook.Visible := False;
  WizardForm.Bevel.Visible := False;
  WizardForm.NextButton.Left := -1000;
  WizardForm.BackButton.Left := -1000;
  WizardForm.CancelButton.Left := -1000;
  DarkTitleBar;

  Root := MakePanel(WizardForm, 0, 0, W, H, CBg);
  Root.Align := alClient;

  ExtractTemporaryFile('wizard-art.bmp');
  Art := TBitmapImage.Create(WizardForm);
  Art.Parent := Root;
  Art.SetBounds(0, 0, ScaleX(ArtW), ScaleY(H));
  Art.Stretch := True;
  Art.Bitmap.LoadFromFile(ExpandConstant('{tmp}\wizard-art.bmp'));

  Right := MakePanel(Root, ArtW, 0, W - ArtW, H, CBg);

  // 1. Welcome
  PWelcome := MakePanel(Right, 40, 36, 380, 380, CBg);
  MakeLabel(PWelcome, 0, 0, 380, CustomMessage('Title'), 18, CText, True);
  MakeLabel(PWelcome, 0, 78, 380, CustomMessage('Lead'), 10, CMist, False);
  Feature(PWelcome, 144, '♪', CustomMessage('F1'));
  Feature(PWelcome, 184, '≋', CustomMessage('F2'));
  Feature(PWelcome, 224, '▶', CustomMessage('F3'));
  BtnInstall := MakeButton(PWelcome, 0, 300, 380, 48, CustomMessage('Install'), CPink, CBtnText, 12, True, @InstallClick);
  Lk := MakeLink(PWelcome, 0, 360, 200, CustomMessage('License'), @LicenseClick, False);
  Lk.Font.Color := CDim;
  MakeLink(PWelcome, 180, 360, 200, CustomMessage('Custom'), @CustomClick, True);

  // 2. Location
  PDir := MakePanel(Right, 40, 36, 380, 380, CBg);
  MakeLabel(PDir, 0, 0, 380, CustomMessage('DirTitle'), 18, CText, True);
  MakeLabel(PDir, 0, 44, 380, CustomMessage('DirLead'), 10, CMist, False);
  MakeLabel(PDir, 0, 104, 380, CustomMessage('Folder'), 9, CDim, False);
  Path := MakePanel(PDir, 0, 126, 286, 38, CCard);
  RoundCorners(Path, 10);
  DirEdit := TNewEdit.Create(WizardForm);
  DirEdit.Parent := Path;
  DirEdit.SetBounds(ScaleX(12), ScaleY(10), ScaleX(266), ScaleY(20));
  DirEdit.BorderStyle := bsNone;
  DirEdit.Color := CCard;
  DirEdit.Font.Name := CustomMessage('Font');
  DirEdit.Font.Size := 10;
  DirEdit.Font.Color := CText;
  DirEdit.Text := WizardForm.DirEdit.Text;
  BtnBrowse := MakeButton(PDir, 294, 126, 86, 38, CustomMessage('Browse'), CCard3, CText, 10, False, @BrowseClick);
  ChkDesk := MakeCheck(PDir, 0, 186, 380, CustomMessage('Desktop'), DeskOn, @DeskClick);
  ChkAi := MakeCheck(PDir, 0, 216, 380, CustomMessage('Ai'), AiOn, @AiClick);
  BtnInstall2 := MakeButton(PDir, 0, 300, 380, 48, CustomMessage('Install'), CPink, CBtnText, 12, True, @InstallClick);
  Lk := MakeLabel(PDir, 0, 360, 220, CustomMessage('Space'), 9, CDim, False);
  MakeLink(PDir, 220, 360, 160, CustomMessage('Back'), @BackClick, True);

  // 3. Installing
  PProg := MakePanel(Right, 40, 36, 380, 380, CBg);
  MakeLabel(PProg, 0, 0, 380, CustomMessage('Installing'), 18, CText, True);
  MakeLabel(PProg, 0, 44, 380, CustomMessage('InstallingLead'), 10, CMist, False);
  LStatus := MakeLabel(PProg, 0, 130, 380, CustomMessage('Copying'), 10, CText, True);
  BarBack := MakePanel(PProg, 0, 160, 380, 8, CCard3);
  RoundCorners(BarBack, 8);
  BarFill := MakePanel(BarBack, 0, 0, 0, 8, CPink);

  ShowScreen(PWelcome);
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  // Our window replaces every page of the usual wizard
  Result := (PageID = wpLicense) or (PageID = wpSelectDir) or (PageID = wpSelectTasks) or (PageID = wpReady) or (PageID = wpSelectProgramGroup);
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  WizardForm.NextButton.Left := -1000;
  WizardForm.BackButton.Left := -1000;
  WizardForm.CancelButton.Left := -1000;
  if CurPageID = wpInstalling then ShowScreen(PProg);
end;

procedure CurInstallProgressChanged(CurProgress, MaxProgress: Integer);
begin
  if MaxProgress > 0 then
    BarFill.Width := Trunc(BarBack.Width * (CurProgress / MaxProgress));
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Args: String;
  Code: Integer;
begin
  if CurStep = ssPostInstall then begin
    // Hand over to the app's own setup window (same layout), which downloads the big parts
    Args := '-m hamoru.setup_ui --lang ' + ActiveLanguage;
    if IsUpdate then Args := Args + ' --update'
    else if WizardIsTaskSelected('ai') then Args := Args + ' --ai';
    if not WizardSilent then WizardForm.Hide;
    Exec(ExpandConstant('{app}\{#AppExe}'), Args, ExpandConstant('{app}'), SW_SHOWNORMAL, ewWaitUntilTerminated, Code);
  end;
end;
