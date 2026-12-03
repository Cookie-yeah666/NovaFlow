Unicode true
Name "NovaFlow"
OutFile "NovaFlow-Setup.exe"
InstallDir "$PROGRAMFILES64\NovaFlow"
RequestExecutionLevel user

Section "NovaFlow" SEC_MAIN
  SetOutPath "$INSTDIR"
  File /r "..\..\..\desktop\src-tauri\target\release\studyforge-desktop.exe"
  WriteUninstaller "$INSTDIR\uninstall.exe"
SectionEnd

Section "Uninstall"
  ; UserData and Runtime are intentionally outside $INSTDIR and are not removed.
  RMDir /r "$INSTDIR"
SectionEnd
