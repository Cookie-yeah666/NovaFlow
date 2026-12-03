param(
  [Parameter(Mandatory = $true)][string]$InputPath,
  [Parameter(Mandatory = $true)][string]$OutputPath,
  [Parameter(Mandatory = $true)][int]$PageNumber,
  [int]$Width = 1200
)

$ErrorActionPreference = "Stop"
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFolder, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Data.Pdf.PdfDocument, Windows.Data.Pdf, ContentType = WindowsRuntime]
$null = [Windows.Data.Pdf.PdfPageRenderOptions, Windows.Data.Pdf, ContentType = WindowsRuntime]

function Await-Operation($operation, [Type]$resultType) {
  $method = [System.WindowsRuntimeSystemExtensions].GetMethods() |
    Where-Object {
      $_.Name -eq "AsTask" -and
      $_.IsGenericMethod -and
      $_.GetParameters().Count -eq 1
    } |
    Select-Object -First 1
  $task = $method.MakeGenericMethod($resultType).Invoke($null, @($operation))
  try {
    $task.Wait()
  } catch {
    if ($task.Exception) {
      throw $task.Exception.Flatten().InnerException.Message
    }
    throw
  }
  return $task.Result
}

function Await-Action($operation) {
  $method = [System.WindowsRuntimeSystemExtensions].GetMethods() |
    Where-Object {
      $_.Name -eq "AsTask" -and
      -not $_.IsGenericMethod -and
      $_.GetParameters().Count -eq 1
    } |
    Select-Object -First 1
  $task = $method.Invoke($null, @($operation))
  try {
    $task.Wait()
  } catch {
    if ($task.Exception) {
      throw $task.Exception.Flatten().InnerException.Message
    }
    throw
  }
}

$inputFile = Await-Operation (
  [Windows.Storage.StorageFile]::GetFileFromPathAsync($InputPath)
) ([Windows.Storage.StorageFile])
$document = Await-Operation (
  [Windows.Data.Pdf.PdfDocument]::LoadFromFileAsync($inputFile)
) ([Windows.Data.Pdf.PdfDocument])
if ($PageNumber -lt 1 -or $PageNumber -gt $document.PageCount) {
  throw "Page $PageNumber is outside 1..$($document.PageCount)"
}

$page = $document.GetPage($PageNumber - 1)
$outputDirectory = Split-Path -Parent $OutputPath
$outputName = Split-Path -Leaf $OutputPath
$folder = Await-Operation (
  [Windows.Storage.StorageFolder]::GetFolderFromPathAsync($outputDirectory)
) ([Windows.Storage.StorageFolder])
$outputFile = Await-Operation (
  $folder.CreateFileAsync(
    $outputName,
    [Windows.Storage.CreationCollisionOption]::ReplaceExisting
  )
) ([Windows.Storage.StorageFile])
$stream = Await-Operation (
  $outputFile.OpenAsync([Windows.Storage.FileAccessMode]::ReadWrite)
) ([Windows.Storage.Streams.IRandomAccessStream])
$options = [Windows.Data.Pdf.PdfPageRenderOptions]::new()
$options.DestinationWidth = [uint32]([Math]::Max(480, [Math]::Min($Width, 2000)))
Await-Action ($page.RenderToStreamAsync($stream, $options))
$stream.Dispose()
