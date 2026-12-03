param(
  [string]$PythonVersion = "3.12.10",
  [string]$OutputRoot = "",
  [switch]$Force
)

$ErrorActionPreference = "Stop"
$root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$resources = if ($OutputRoot) {
  [System.IO.Path]::GetFullPath($OutputRoot)
} else {
  Join-Path $root "desktop\src-tauri\resources\runtime"
}
$resourcesResolved = [System.IO.Path]::GetFullPath($resources)
if (-not $resourcesResolved.StartsWith($root + [System.IO.Path]::DirectorySeparatorChar)) {
  throw "Runtime output escaped the project root"
}

if ($OutputRoot) {
  $allowedBuildRoot = [System.IO.Path]::GetFullPath((Join-Path $root "artifacts"))
  $allowedPrefix = $allowedBuildRoot + [System.IO.Path]::DirectorySeparatorChar
  if ($resourcesResolved -ne $allowedBuildRoot) {
    if (-not $resourcesResolved.StartsWith($allowedPrefix)) {
      throw "OutputRoot must be a new directory under the project artifacts directory"
    }
  }
}

function Copy-ApplicationAssets {
  $appTarget = Join-Path $resources "app"
  $staticTarget = Join-Path $resources "static"
  if (Test-Path -LiteralPath $appTarget) { Remove-Item -LiteralPath $appTarget -Recurse -Force }
  if (Test-Path -LiteralPath $staticTarget) { Remove-Item -LiteralPath $staticTarget -Recurse -Force }
  Copy-Item -LiteralPath (Join-Path $root "app") -Destination $appTarget -Recurse
  Copy-Item -LiteralPath (Join-Path $root "static") -Destination $staticTarget -Recurse
  $generatedData = Join-Path $resources "studyforge_data"
  if (Test-Path -LiteralPath $generatedData) { Remove-Item -LiteralPath $generatedData -Recurse -Force }
  $generatedSecrets = Join-Path $resources "secrets"
  if (Test-Path -LiteralPath $generatedSecrets) { Remove-Item -LiteralPath $generatedSecrets -Recurse -Force }
}

if (Test-Path -LiteralPath $resources -PathType Container) {
  if (-not $Force) {
    Write-Host "Embedded runtime already exists: $resources"
    if (-not (Test-Path (Join-Path $resources "python.exe"))) {
      throw "Existing runtime is incomplete; rerun with -Force"
    }
    Copy-ApplicationAssets
    Write-Host "Application and static assets refreshed"
    exit 0
  }
  Remove-Item -LiteralPath $resources -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $resources | Out-Null

$archive = Join-Path $env:TEMP "studyforge-python-$PythonVersion-embed-amd64.zip"
$url = "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip"
Invoke-WebRequest -Uri $url -OutFile $archive
Expand-Archive -LiteralPath $archive -DestinationPath $resources -Force

$shortVersion = ($PythonVersion -split '\.')[0..1] -join ''
$pth = Join-Path $resources "python$shortVersion._pth"
if (-not (Test-Path $pth)) {
  throw "Embedded Python path file not found: $pth"
}
$sitePackages = Join-Path $resources "Lib\site-packages"
New-Item -ItemType Directory -Force -Path $sitePackages | Out-Null
$pthLines = @(
  "python$shortVersion.zip",
  ".",
  "Lib\site-packages",
  "import site"
)
Set-Content -LiteralPath $pth -Value $pthLines -Encoding ascii

$filteredRequirements = Join-Path $env:TEMP "studyforge-runtime-requirements.txt"
Get-Content (Join-Path $root "requirements.txt") |
  Where-Object { $_ -notmatch '^\s*jieba\s*[<>=]' } |
  Set-Content -LiteralPath $filteredRequirements -Encoding utf8

python -m pip install `
  --target $sitePackages `
  --upgrade `
  --only-binary=:all: `
  --platform win_amd64 `
  --python-version 3.12 `
  --implementation cp `
  --abi cp312 `
  -r $filteredRequirements
if ($LASTEXITCODE -ne 0) {
  throw "Runtime dependency installation failed"
}

python -m pip install --target $sitePackages --upgrade "jieba>=0.42.1,<0.43.0"
if ($LASTEXITCODE -ne 0) {
  throw "Pure-Python jieba installation failed"
}

Copy-ApplicationAssets
@{
  python_version = $PythonVersion
  built_at = (Get-Date).ToUniversalTime().ToString("o")
  platform = "windows-x64"
} | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $resources "runtime-manifest.json") -Encoding utf8

Write-Host "Embedded Python runtime ready: $resources"
