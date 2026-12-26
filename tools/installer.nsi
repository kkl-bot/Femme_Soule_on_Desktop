Unicode true
RequestExecutionLevel user
ManifestDPIAware true
SetCompressor /SOLID lzma
!include "MUI2.nsh"
!include "x64.nsh"
!include "Win\COM.nsh"

!define APP "万魔殿"
!define LEGACY_APP "留一杯"
!define UNINSTALL_KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\FemmeSouleOnDesktop"
!define WEBSITE "https://github.com/kkl-bot/Femme_Soule_on_Desktop"

Name "万魔殿 · 桌角小酒馆"
OutFile "${OUTFILE}"
InstallDir "$LOCALAPPDATA\Programs\LiuYiBei"
VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "万魔殿 · 桌角小酒馆"
VIAddVersionKey "CompanyName" "kkl-bot"
VIAddVersionKey "FileDescription" "万魔殿 Windows x64 安装程序"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "美术素材归各自权利人所有"

!define MUI_WELCOMEPAGE_TITLE "欢迎安装万魔殿"
!define MUI_WELCOMEPAGE_TEXT "把一间小酒馆放在桌面右下角。$\r$\n$\r$\n仅为当前用户安装。开始菜单提供「万魔殿」和「万魔殿 - Codex 联动」两个入口。普通启动默认关闭联动，联动时会读取本机 Codex 会话状态。$\r$\n$\r$\n如果万魔殿正在运行，请先右键托盘里的小酒杯，选择「离开万魔殿」。"
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\${APP}.exe"
!define MUI_FINISHPAGE_RUN_TEXT "打开万魔殿"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_UNPAGE_FINISH
!insertmacro MUI_LANGUAGE "SimpChinese"

!macro CheckRunning app id
    SetShellVarContext current
    SetRegView 64
    IfFileExists "$INSTDIR\${app}.exe" 0 ready_${id}
    retry_${id}:
        ClearErrors
        FileOpen $0 "$INSTDIR\${app}.exe" a
        IfErrors locked_${id}
        FileClose $0
        Goto ready_${id}
    locked_${id}:
        !if "${id}" == "legacy"
        MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "无法更新文件。请先右键托盘里的小酒杯，退出正在运行的旧版程序，然后重试。" /SD IDCANCEL IDRETRY retry_${id}
        !else
        MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "无法更新文件。请从托盘菜单选择「离开万魔殿」，然后重试。" /SD IDCANCEL IDRETRY retry_${id}
        !endif
        SetErrorLevel 1
        Abort
    ready_${id}:
!macroend

; Leave any shortcut with the same name that points to another application.
Function RemoveLegacyShortcut
    IfFileExists "$SMPROGRAMS\${LEGACY_APP}.lnk" 0 done
    !insertmacro ComHlpr_CreateInProcInstance ${CLSID_ShellLink} ${IID_IShellLink} r0 ""
    ${If} $0 P<> 0
        ${IUnknown::QueryInterface} $0 '("${IID_IPersistFile}",.r1)'
        ${If} $1 P<> 0
            ${IPersistFile::Load} $1 '("$SMPROGRAMS\${LEGACY_APP}.lnk",0).r2'
            ${If} $2 = 0
                ${IShellLink::GetPath} $0 '(.r3,${NSIS_MAX_STRLEN},0,0).r2'
                ${If} $2 = 0
                ${AndIf} $3 == "$INSTDIR\${LEGACY_APP}.exe"
                    Delete "$SMPROGRAMS\${LEGACY_APP}.lnk"
                ${EndIf}
            ${EndIf}
            ${IUnknown::Release} $1 ""
        ${EndIf}
        ${IUnknown::Release} $0 ""
    ${EndIf}
    done:
FunctionEnd

Function .onInit
    ${IfNot} ${RunningX64}
        MessageBox MB_ICONSTOP "万魔殿需要 64 位 Windows。" /SD IDOK
        Abort
    ${EndIf}
FunctionEnd

Section "万魔殿"
    !insertmacro CheckRunning "${APP}" current
    ; A previous installation registered its executable as the display icon.
    ReadRegStr $4 HKCU "${UNINSTALL_KEY}" "DisplayIcon"
    ${If} $4 == "$INSTDIR\${LEGACY_APP}.exe"
        !insertmacro CheckRunning "${LEGACY_APP}" legacy
    ${EndIf}
    SetOutPath "$INSTDIR"
    File /r "${APPDIR}\*"
    WriteUninstaller "$INSTDIR\Uninstall.exe"
    CreateShortcut "$SMPROGRAMS\${APP}.lnk" "$INSTDIR\${APP}.exe"
    CreateShortcut "$SMPROGRAMS\${APP} - Codex 联动.lnk" "$INSTDIR\${APP}.exe" "--codex"
    ${If} $4 == "$INSTDIR\${LEGACY_APP}.exe"
        Call RemoveLegacyShortcut
        Delete "$INSTDIR\${LEGACY_APP}.exe"
    ${EndIf}
    WriteRegStr HKCU "${UNINSTALL_KEY}" "DisplayName" "万魔殿 · 桌角小酒馆"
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
    !insertmacro CheckRunning "${APP}" current
    !include "${STAGE}\remove.nsh"
    Delete "$SMPROGRAMS\${APP}.lnk"
    Delete "$SMPROGRAMS\${APP} - Codex 联动.lnk"
    DeleteRegKey HKCU "${UNINSTALL_KEY}"
    Delete "$INSTDIR\Uninstall.exe"
    RMDir "$INSTDIR"
SectionEnd
