param(
  [string]$PythonVersion = "3.12.10",
  [string]$NodeVersion = "24.18.0",
  [string]$PythonRuntimeSource = "",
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

function Install-BundledNode {
  $nodeCommand = Get-Command node.exe -ErrorAction SilentlyContinue
  if (-not $nodeCommand) {
    throw "Node.js is required to build the Desktop runtime"
  }
  $nodeExe = $nodeCommand.Source
  $installedVersion = (& $nodeExe --version).Trim().TrimStart("v")
  if ($installedVersion -ne $NodeVersion) {
    throw "Node.js $NodeVersion is required; found $installedVersion"
  }
  Copy-Item -LiteralPath $nodeExe -Destination (Join-Path $resources "node.exe")
  $nodeLicense = Join-Path $resources "NODE_LICENSE.txt"
  $localLicense = Join-Path (Split-Path $nodeExe) "LICENSE"
  $seededLicense = if ($PythonRuntimeSource) {
    Join-Path $PythonRuntimeSource "NODE_LICENSE.txt"
  } else {
    ""
  }
  if ($seededLicense -and (Test-Path -LiteralPath $seededLicense)) {
    Copy-Item -LiteralPath $seededLicense -Destination $nodeLicense
  } elseif (Test-Path -LiteralPath $localLicense) {
    Copy-Item -LiteralPath $localLicense -Destination $nodeLicense
  } else {
    $licenseUrl = "https://raw.githubusercontent.com/nodejs/node/v$NodeVersion/LICENSE"
    & curl.exe -L --fail --silent --show-error --output $nodeLicense $licenseUrl
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $nodeLicense)) {
      throw "Unable to obtain the Node.js license text"
    }
  }
}

function Install-LibreTVSidecar {
  $source = Join-Path $root "integrations\libretv"
  $target = Join-Path $resources "integrations\libretv"
  if (-not (Test-Path -LiteralPath (Join-Path $source "package.json"))) {
    throw "LibreTV source package is missing: $source"
  }
  python (Join-Path $root "scripts\desktop\package_libretv.py") `
    --source-root $source `
    --target-root $target
  if ($LASTEXITCODE -ne 0) {
    throw "LibreTV standalone packaging failed"
  }
}

if (Test-Path -LiteralPath $resources -PathType Container) {
  if (-not $Force) {
    Write-Host "Embedded runtime already exists: $resources"
    if (
      -not (Test-Path (Join-Path $resources "python.exe")) -or
      -not (Test-Path (Join-Path $resources "node.exe")) -or
      -not (Test-Path (Join-Path $resources "integrations\libretv\server.js"))
    ) {
      throw "Existing runtime is incomplete; rerun with -Force"
    }
    Copy-ApplicationAssets
    Write-Host "Application and static assets refreshed"
    exit 0
  }
  Remove-Item -LiteralPath $resources -Recurse -Force
}
New-Item -ItemType Directory -Force -Path $resources | Out-Null

if ($PythonRuntimeSource) {
  $pythonSource = [System.IO.Path]::GetFullPath($PythonRuntimeSource)
  foreach ($required in @("python.exe", "Lib\site-packages")) {
    if (-not (Test-Path -LiteralPath (Join-Path $pythonSource $required))) {
      throw "Python runtime seed is incomplete: $(Join-Path $pythonSource $required)"
    }
  }
  Copy-Item -LiteralPath (Join-Path $pythonSource "python.exe") -Destination $resources
  Copy-Item -LiteralPath (Join-Path $pythonSource "pythonw.exe") -Destination $resources
  foreach ($pattern in @("*.dll", "*.pyd", "*.zip", "*.cat", "*.txt", "*._pth")) {
    Get-ChildItem -LiteralPath $pythonSource -Filter $pattern -File |
      Copy-Item -Destination $resources
  }
  Copy-Item -LiteralPath (Join-Path $pythonSource "Lib") -Destination $resources -Recurse
  python -m pip install `
    --target (Join-Path $resources "Lib\site-packages") `
    --upgrade `
    --no-deps `
    -r (Join-Path $root "desktop\runtime\constraints.txt")
  if ($LASTEXITCODE -ne 0) {
    throw "Desktop Python constraint installation failed"
  }
} else {
  $archive = Join-Path $env:TEMP "studyforge-python-$PythonVersion-embed-amd64.zip"
  $url = "https://www.python.org/ftp/python/$PythonVersion/python-$PythonVersion-embed-amd64.zip"
  & curl.exe -L --fail --silent --show-error --output $archive $url
  if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $archive)) {
    throw "Unable to download the embedded Python archive"
  }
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
    --constraint (Join-Path $root "desktop\runtime\constraints.txt") `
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
}

Install-BundledNode
Install-LibreTVSidecar
Copy-ApplicationAssets
Copy-Item -LiteralPath (Join-Path $root "THIRD_PARTY_NOTICES.md") -Destination $resources
Copy-Item -LiteralPath (Join-Path $root "VERSION") -Destination $resources
Copy-Item -LiteralPath (Join-Path $root "desktop\runtime\constraints.txt") `
  -Destination (Join-Path $resources "runtime-constraints.txt")
$libreTVPackage = Get-Content (Join-Path $root "integrations\libretv\package.json") -Raw |
  ConvertFrom-Json
$manifest = @{
  schema = 1
  components = @{
    python = @{ version = $PythonVersion }
    node = @{ version = $NodeVersion; license = "MIT and bundled third-party licenses" }
    libretv = @{
      version = [string]$libreTVPackage.version
      commit = "ddb96fda25c3d671b9277fe2c23ec698176edc55"
      license = "AGPL-3.0-or-later"
    }
  }
  built_at = (Get-Date).ToUniversalTime().ToString("o")
  platform = "windows-x64"
} | ConvertTo-Json -Depth 6
$manifestPath = Join-Path $resources "runtime-manifest.json"
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($manifestPath, $manifest, $utf8NoBom)

Write-Host "Embedded Python, Node and LibreTV runtime ready: $resources"
