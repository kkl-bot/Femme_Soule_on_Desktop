Unicode true
RequestExecutionLevel user
ManifestDPIAware true
SetCompressor /SOLID lzma
!include "MUI2.nsh"
!include "x64.nsh"

!define APP "留一杯"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\FemmeSouleOnDesktop"
!define WEBSITE "https://github.com/kkl-bot/Femme_Soule_on_Desktop"

Name "留一杯 · 桌角小酒馆"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\LiuYiBei"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "留一杯 · 桌角小酒馆"
VIAddVersionKey "CompanyName" "kkl-bot"
VIAddVersionKey "FileDescription" "留一杯 Windows x64 安装程序"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "美术素材归各自权利人所有"

!define MUI_WELCOMEPAGE_TITLE "欢迎安装留一杯"
!define MUI_WELCOMEPAGE_TEXT "把一间小酒馆放在桌面右下角。$\r$\n$\r$\n本程序仅为当前用户安装，并在开始菜单创建快捷方式。$\r$\n$\r$\n如果留一杯正在运行，请先右键托盘里的小酒杯，选择「退出留一杯」。"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\${APP}.exe"
!define MUI_FINISHPAGE_RUN_TEXT "打开留一杯"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_UNPAGE_FINISH
!insertmacro MUI_LANGUAGE "SimpChinese"

!macro CheckRunning
    SetShellVarContext current
    SetRegView 64
    IfFileExists "$INSTDIR\${APP}.exe" 0 ready
    retry:
        ClearErrors
        FileOpen $0 "$INSTDIR\${APP}.exe" a
        IfErrors locked
        FileClose $0
        Goto ready
    locked:
        MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "无法更新文件。请从托盘菜单选择「退出留一杯」，然后重试。" /SD IDCANCEL IDRETRY retry
        SetErrorLevel 1
        Abort
    ready:
!macroend

Function .onInit
    ${IfNot} ${RunningX64}
        MessageBox MB_ICONSTOP "留一杯需要 64 位 Windows。" /SD IDOK
        Abort
    ${EndIf}
FunctionEnd

Section "留一杯"
    !insertmacro CheckRunning
    SetOutPath "$INSTDIR"
    File /r "${APPDIR}\*"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    CreateShortcut "$SMPROGRAMS\${APP}.lnk" "$INSTDIR\${APP}.exe"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "留一杯 · 桌角小酒馆"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayVersion" "${VERSION}"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayIcon" "$INSTDIR\${APP}.exe"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "Publisher" "kkl-bot"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "URLInfoAbout" "${WEBSITE}"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${UNINSTALL_KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "EstimatedSize" ${SIZE_KIB}
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoModify" 1
    WriteRegDWORD HKCU "${UNINSTALL_KEY}" "NoRepair" 1
SectionEnd

Section "Uninstall"
    !insertmacro CheckRunning
    !include "${STAGE}\remove.nsh"
    Delete "$SMPROGRAMS\${APP}.lnk"
    DeleteRegKey HKCU "${UNINSTALL_KEY}"
    Delete "$INSTDIR\Uninstall.exe"
    RMDir "$INSTDIR"
SectionEnd
