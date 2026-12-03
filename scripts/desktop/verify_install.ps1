param(
  [string]$InstallRoot = "$env:LOCALAPPDATA\Programs\NovaFlow",
  [string]$UserDataRoot = "$env:LOCALAPPDATA\StudyForge\UserData"
)

$ErrorActionPreference = "Stop"
$application = Join-Path $InstallRoot "studyforge-desktop.exe"
if (-not (Test-Path $application)) {
  throw "NovaFlow executable not found: $application"
}
Write-Host "Application: $application"
Write-Host "User data (must be retained by uninstall): $UserDataRoot"
Write-Host "Installation layout is present. Launch and clean-machine checks remain manual."
