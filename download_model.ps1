$modelDir = Join-Path $PSScriptRoot "models"
$modelName = "vosk-model-small-es-0.42"
$modelUrl = "https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip"
$zipFile = Join-Path $env:TEMP "$modelName.zip"

if (Test-Path (Join-Path $modelDir $modelName)) {
    Write-Host "El modelo Vosk ya existe en: $modelDir\$modelName"
    exit 0
}

if (-not (Test-Path $modelDir)) {
    New-Item -ItemType Directory -Path $modelDir -Force | Out-Null
}

Write-Host "Descargando modelo Vosk es-AR (aprox 50 MB)..."
Write-Host "URL: $modelUrl"

try {
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $modelUrl -OutFile $zipFile -UseBasicParsing
    Write-Host "Descarga completa. Extrayendo..."

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [System.IO.Compression.ZipFile]::ExtractToDirectory($zipFile, $modelDir)

    Remove-Item $zipFile -Force
    Write-Host "Modelo instalado en: $modelDir\$modelName"
    Write-Host "Listo. Ahora el reconocimiento de voz funcionará sin internet."
}
catch {
    Write-Host "Error: $($_.Exception.Message)"
    Write-Host "Descargalo manualmente desde: $modelUrl"
    Write-Host "Extraé el contenido en: $modelDir"
    exit 1
}
