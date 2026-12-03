param(
  [string]$InputPath = "",
  [switch]$ListLanguages,
  [string]$LanguageTag = ""
)

$ErrorActionPreference = "Stop"
$OutputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = $OutputEncoding
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType = WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Media.Ocr, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType = WindowsRuntime]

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

function Language-Payload($language) {
  return @{
    language_tag = [string]$language.LanguageTag
    display_name = [string]$language.DisplayName
    native_name = [string]$language.NativeName
  }
}

if ($ListLanguages) {
  $languages = @(
    [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages |
      ForEach-Object { Language-Payload $_ }
  )
  @{
    available = $languages.Count -gt 0
    engine = "windows-media-ocr"
    max_image_dimension = [int][Windows.Media.Ocr.OcrEngine]::MaxImageDimension
    languages = $languages
  } | ConvertTo-Json -Depth 8 -Compress
  exit 0
}

if (-not $InputPath -or -not (Test-Path -LiteralPath $InputPath)) {
  throw "OCR input image does not exist"
}

$inputFile = Await-Operation (
  [Windows.Storage.StorageFile]::GetFileFromPathAsync(
    (Resolve-Path -LiteralPath $InputPath).Path
  )
) ([Windows.Storage.StorageFile])
$stream = Await-Operation (
  $inputFile.OpenAsync([Windows.Storage.FileAccessMode]::Read)
) ([Windows.Storage.Streams.IRandomAccessStream])
try {
  $decoder = Await-Operation (
    [Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)
  ) ([Windows.Graphics.Imaging.BitmapDecoder])
  $bitmap = Await-Operation (
    $decoder.GetSoftwareBitmapAsync()
  ) ([Windows.Graphics.Imaging.SoftwareBitmap])
  $engine = $null
  if ($LanguageTag) {
    $language = [Windows.Globalization.Language]::new($LanguageTag)
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
  } else {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
  }
  if ($null -eq $engine) {
    throw "No Windows OCR engine is available for the requested language"
  }
  $result = Await-Operation (
    $engine.RecognizeAsync($bitmap)
  ) ([Windows.Media.Ocr.OcrResult])
  $lines = @(
    $result.Lines | ForEach-Object {
      $line = $_
      $words = @(
        $line.Words | ForEach-Object {
          $word = $_
          @{
            text = [string]$word.Text
            left = [double]$word.BoundingRect.X
            top = [double]$word.BoundingRect.Y
            width = [double]$word.BoundingRect.Width
            height = [double]$word.BoundingRect.Height
          }
        }
      )
      @{
        text = [string]$line.Text
        words = $words
      }
    }
  )
  @{
    engine = "windows-media-ocr"
    language = [string]$engine.RecognizerLanguage.LanguageTag
    text = [string]$result.Text
    image_width = [int]$decoder.PixelWidth
    image_height = [int]$decoder.PixelHeight
    lines = $lines
    confidence = $null
    confidence_available = $false
  } | ConvertTo-Json -Depth 10 -Compress
} finally {
  $stream.Dispose()
}
