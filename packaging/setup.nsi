; Windows 安装包：makensis /DVERSION=1.0.0 packaging\setup.nsi   （先用 PhoneScan.spec 打好 build\dist\PhoneScan）
Unicode true
ManifestDPIAware true
RequestExecutionLevel admin
SetCompressor /SOLID lzma
!include MUI2.nsh
!include LogicLib.nsh
!include x64.nsh
!include WinVer.nsh

!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\PhoneScan"
!define WV2 "Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
Name "$(APP)"
BrandingText " "
OutFile "..\build\PhoneScan-Setup.exe"
InstallDir "$PROGRAMFILES64\PhoneScan"
ShowInstDetails show
VIProductVersion "${VERSION}.0"
VIAddVersionKey /LANG=0 "ProductName" "PhoneScan"
VIAddVersionKey /LANG=0 "FileDescription" "PhoneScan Setup"
VIAddVersionKey /LANG=0 "FileVersion" "${VERSION}"
VIAddVersionKey /LANG=0 "LegalCopyright" "PhoneScan"

!define MUI_ICON "icons\app.ico"
!define MUI_UNICON "icons\app.ico"
!define MUI_WELCOMEFINISHPAGE_BITMAP "icons\setup.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "icons\setup.bmp"
!define MUI_LANGDLL_ALLLANGUAGES
!define MUI_LANGDLL_WINDOWTITLE "识机 PhoneScan"
!define MUI_LANGDLL_INFO "请选择语言 / Select a language"
!define MUI_WELCOMEPAGE_TITLE "$(HELLO)"
!define MUI_WELCOMEPAGE_TEXT "$(ABOUT)"
!define MUI_FINISHPAGE_NOAUTOCLOSE
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_FUNCTION Launch
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "SimpChinese"
!insertmacro MUI_LANGUAGE "English"
SetFont /LANG=${LANG_SIMPCHINESE} "Microsoft YaHei UI" 9
SetFont /LANG=${LANG_ENGLISH} "Segoe UI" 9

LangString APP ${LANG_SIMPCHINESE} "识机 PhoneScan"
LangString APP ${LANG_ENGLISH} "PhoneScan"
LangString CODE ${LANG_SIMPCHINESE} "zh"
LangString CODE ${LANG_ENGLISH} "en"
LangString LNK ${LANG_SIMPCHINESE} "识机"
LangString LNK ${LANG_ENGLISH} "PhoneScan"
LangString HELLO ${LANG_SIMPCHINESE} "安装识机 PhoneScan"
LangString HELLO ${LANG_ENGLISH} "Install PhoneScan"
LangString ABOUT ${LANG_SIMPCHINESE} "插上 iPhone，自动识别型号、容量、颜色、国家版本、IMEI 和序列号，并整理成表格。$\r$\n$\r$\n需要的组件会一起装好。如果电脑上没有苹果驱动，会从苹果官网下载（约 200 MB），请保持联网。$\r$\n$\r$\n点“安装”开始。"
LangString ABOUT ${LANG_ENGLISH} "Connect an iPhone to identify its model, storage, color, region, IMEI, and serial number, and save them to a spreadsheet.$\r$\n$\r$\nSetup installs everything you need. If Apple's USB driver is missing, Setup downloads it from Apple (about 200 MB), so stay connected to the internet.$\r$\n$\r$\nClick Install to begin."
LangString OLD ${LANG_SIMPCHINESE} "识机需要 64 位的 Windows 10 或 Windows 11。"
LangString OLD ${LANG_ENGLISH} "PhoneScan requires 64-bit Windows 10 or Windows 11."
LangString OPEN ${LANG_SIMPCHINESE} "识机正在运行。请先关闭它，再点“重试”。"
LangString OPEN ${LANG_ENGLISH} "PhoneScan is running. Close it, then click Retry."
LangString WEB ${LANG_SIMPCHINESE} "正在安装微软窗口组件…"
LangString WEB ${LANG_ENGLISH} "Installing Microsoft Edge WebView2..."
LangString DRV ${LANG_SIMPCHINESE} "正在检查苹果驱动…"
LangString DRV ${LANG_ENGLISH} "Checking for Apple's USB driver..."
LangString NODRV ${LANG_SIMPCHINESE} "识机已装好，但苹果驱动没装上，多半是网络问题。$\r$\n$\r$\n联网后打开识机，点上方的“安装苹果驱动”即可。"
LangString NODRV ${LANG_ENGLISH} "PhoneScan is installed, but Apple's USB driver couldn't be installed. This is usually a network problem.$\r$\n$\r$\nConnect to the internet, open PhoneScan, and click Install Apple Driver."

Function .onInit
  SetRegView 64
  !insertmacro MUI_LANGDLL_DISPLAY
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
    MessageBox MB_OK|MB_ICONSTOP "$(OLD)" /SD IDOK
    SetErrorLevel 3
    Quit
  ${EndIf}
FunctionEnd

Function Launch  ; 安装包是管理员身份，借资源管理器以普通身份打开程序
  Exec '"$WINDIR\explorer.exe" "$INSTDIR\PhoneScan.exe"'
FunctionEnd

!macro WaitClosed
  ${Do}
    ClearErrors
    ${IfNot} ${FileExists} "$INSTDIR\PhoneScan.exe"
      ${ExitDo}
    ${EndIf}
    Delete "$INSTDIR\PhoneScan.exe"  ; 正在运行时删不掉
    ${IfNot} ${Errors}
      ${ExitDo}
    ${EndIf}
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(OPEN)" /SD IDCANCEL IDRETRY +2
    Abort
  ${Loop}
!macroend

Section
  SetShellVarContext all
  !insertmacro WaitClosed
  RMDir /r "$INSTDIR\_internal"
  SetOutPath "$INSTDIR"
  File /r "..\build\dist\PhoneScan\*.*"
  FileOpen $0 "$INSTDIR\lang" w
  FileWrite $0 "$(CODE)"
  FileClose $0
  Delete "$DESKTOP\识机.lnk"
  Delete "$DESKTOP\PhoneScan.lnk"
  Delete "$SMPROGRAMS\识机.lnk"
  Delete "$SMPROGRAMS\PhoneScan.lnk"
  CreateShortcut "$DESKTOP\$(LNK).lnk" "$INSTDIR\PhoneScan.exe"
  CreateShortcut "$SMPROGRAMS\$(LNK).lnk" "$INSTDIR\PhoneScan.exe"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKLM "${KEY}" "DisplayName" "$(APP)"
  WriteRegStr HKLM "${KEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKLM "${KEY}" "DisplayIcon" "$INSTDIR\PhoneScan.exe"
  WriteRegStr HKLM "${KEY}" "Publisher" "PhoneScan"
  WriteRegStr HKLM "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKLM "${KEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKLM "${KEY}" "NoModify" 1
  WriteRegDWORD HKLM "${KEY}" "NoRepair" 1

  ReadRegStr $0 HKLM "SOFTWARE\WOW6432Node\${WV2}" "pv"
  ${If} $0 == ""
    ReadRegStr $0 HKCU "Software\${WV2}" "pv"
  ${EndIf}
  ${If} $0 == ""
  ${OrIf} $0 == "0.0.0.0"
    DetailPrint "$(WEB)"
    InitPluginsDir
    File "/oname=$PLUGINSDIR\webview2.exe" "..\build\MicrosoftEdgeWebview2Setup.exe"
    ExecWait '"$PLUGINSDIR\webview2.exe" /silent /install'
  ${EndIf}

  DetailPrint "$(DRV)"
  nsExec::ExecToLog /OEM '"$WINDIR\sysnative\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\_internal\driver.ps1" -Lang $(CODE)'
  Pop $0
  ${If} $0 != "0"
    MessageBox MB_OK|MB_ICONINFORMATION "$(NODRV)" /SD IDOK
  ${EndIf}
SectionEnd

Function un.onInit
  SetRegView 64
  FileOpen $0 "$INSTDIR\lang" r
  FileRead $0 $1
  FileClose $0
  ${If} $1 == "en"
    StrCpy $LANGUAGE ${LANG_ENGLISH}
  ${Else}
    StrCpy $LANGUAGE ${LANG_SIMPCHINESE}
  ${EndIf}
FunctionEnd

Section Uninstall  ; 只删程序。“文档”里的表格不动
  SetShellVarContext all
  !insertmacro WaitClosed
  RMDir /r "$INSTDIR\_internal"
  Delete "$INSTDIR\lang"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  Delete "$DESKTOP\识机.lnk"
  Delete "$DESKTOP\PhoneScan.lnk"
  Delete "$SMPROGRAMS\识机.lnk"
  Delete "$SMPROGRAMS\PhoneScan.lnk"
  DeleteRegKey HKLM "${KEY}"
SectionEnd
