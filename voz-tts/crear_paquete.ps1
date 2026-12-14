$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'voz_config.ps1')

$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$packagePath = Join-Path $CacheDir "voz-tts-$stamp.zip"
$files = @(
    'app.py', 'audio_output.py', 'narration.py', 'voz_config.py', 'config.json',
    'requirements.txt', 'README.md', 'preferencias.json',
    'GeneradorDeVoz.bat', 'GeneradorDeVoz.ps1', 'iniciar_voz.ps1',
    'diagnosticar.ps1', 'voz_config.ps1', 'instalar.ps1', 'crear_paquete.ps1',
    'GeneradorDeVoz.cs', 'icono_voz.ico', 'icono_voz.png',
    'prueba_minima.py', 'test_narration.py', 'test_render_pipeline.py'
) | Where-Object { Test-Path -LiteralPath (Join-Path $ProjectDir $_) }

New-Item -ItemType Directory -Path $CacheDir -Force | Out-Null
if (Test-Path -LiteralPath $packagePath) { Remove-Item -LiteralPath $packagePath -Force }
Compress-Archive -Path (@($files | ForEach-Object { Join-Path $ProjectDir $_ })) -DestinationPath $packagePath
Write-Host "Paquete creado: $packagePath" -ForegroundColor Green
