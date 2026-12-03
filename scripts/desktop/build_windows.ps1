param(
  [string]$SigningKey = "",
  [string]$DesktopUrl = "https://downloads.example.invalid/NovaFlow-Setup.exe",
  [string]$RuntimeUrl = "https://downloads.example.invalid/NovaFlow-runtime.zip",
  [string]$RuntimeArchive = "",
  [string]$Candidate = "0.1.0-beta.1"
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$release = Join-Path $root "release"
New-Item -ItemType Directory -Force -Path $release | Out-Null

python (Join-Path $PSScriptRoot "build_secure_candidate.py") `
  --label $Candidate `
  --output-root $release
if ($LASTEXITCODE -ne 0) {
  throw "Secure Desktop candidate build failed"
}

$candidateRoot = Get-ChildItem -LiteralPath $release -Directory |
  Where-Object { $_.Name -like "novaflow-$Candidate-*" } |
  Sort-Object LastWriteTime -Descending |
  Select-Object -First 1
if (-not $candidateRoot) {
  throw "Secure candidate output directory was not produced"
}
$installer = Get-ChildItem -LiteralPath $candidateRoot.FullName -Filter "*-setup.exe" |
  Select-Object -First 1
if (-not $installer) { throw "Secure installer was not produced" }

if (-not $SigningKey) {
  Write-Warning "No signing key supplied. Build artifacts are unsigned and must not be published as an official release."
  exit 0
}

if (-not $RuntimeArchive) {
  throw "RuntimeArchive is required to build a signed release manifest"
}

python (Join-Path $root "scripts\release\build_manifest.py") `
  --desktop $installer.FullName `
  --runtime $RuntimeArchive `
  --desktop-url $DesktopUrl `
  --runtime-url $RuntimeUrl `
  --private-key $SigningKey `
  --output (Join-Path $release "manifest.json")
