$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'voz_config.ps1')

$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$packagePath = Join-Path $CacheDir "voz-tts-$stamp.zip"
$repoRoot = Split-Path -Parent $ProjectDir
$files = @(
    'app.py', 'audio_output.py', 'batch_tts.py', 'tts_engine.py', 'narration.py',
    'voz_config.py', 'voice_store.py', 'ui_styles.py', 'config.json',
    'requirements.txt', 'README.md',
    'GeneradorDeVoz.bat', 'GeneradorDeVoz.ps1', 'GeneradorDeVoz.cs', 'iniciar_voz.ps1',
    'diagnosticar.ps1', 'voz_config.ps1', 'instalar.ps1', 'crear_paquete.ps1',
    'compile_exe.ps1', 'CrearAccesoDirecto.ps1', 'crear_icono.py',
    'icono_voz.ico', 'icono_voz.png',
    'prueba_minima.py', 'test_narration.py', 'test_render_pipeline.py',
    'test_batch_tts.py', 'test_voz_config.py'
) | Where-Object { Test-Path -LiteralPath (Join-Path $ProjectDir $_) }

$supportFiles = @('guard_model.ps1', 'estudio_local.py') | ForEach-Object {
    $candidate = Join-Path $repoRoot $_
    if (-not (Test-Path -LiteralPath $candidate)) {
        throw "Falta el archivo de soporte para el paquete: $candidate"
    }
    $candidate
}
$compartidoDir = Join-Path $repoRoot 'compartido'
if (-not (Test-Path -LiteralPath $compartidoDir)) {
    throw "Falta la carpeta de soporte compartida: $compartidoDir"
}

New-Item -ItemType Directory -Path $CacheDir -Force | Out-Null
$stage = Join-Path $CacheDir "voz-tts-stage-$stamp"
$stageVoz = Join-Path $stage 'voz-tts'
$stageCompartido = Join-Path $stage 'compartido'
New-Item -ItemType Directory -Path $stageVoz -Force | Out-Null
New-Item -ItemType Directory -Path $stageCompartido -Force | Out-Null
try {
    foreach ($file in $files) {
        Copy-Item -LiteralPath (Join-Path $ProjectDir $file) -Destination (Join-Path $stageVoz $file) -Force
    }
    foreach ($file in $supportFiles) {
        Copy-Item -LiteralPath $file -Destination (Join-Path $stage (Split-Path -Leaf $file)) -Force
    }
    Get-ChildItem -LiteralPath $compartidoDir -Filter '*.py' -File | ForEach-Object {
        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $stageCompartido $_.Name) -Force
    }
    if (Test-Path -LiteralPath $packagePath) { Remove-Item -LiteralPath $packagePath -Force }
    Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $packagePath -Force
} finally {
    if (Test-Path -LiteralPath $stage) {
        Remove-Item -LiteralPath $stage -Recurse -Force
    }
}

Write-Host "Paquete creado: $packagePath" -ForegroundColor Green
Write-Host "Estructura: voz-tts\, compartido\, guard_model.ps1 y estudio_local.py" -ForegroundColor DarkGray
Write-Host "No incluye config.local.json, modelos, voces, preferencias ni audios." -ForegroundColor DarkGray
