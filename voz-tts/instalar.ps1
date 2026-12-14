param(
    [switch]$NoDependencies
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'voz_config.ps1')

Write-Host "=== Instalador reproducible de Voz TTS ===" -ForegroundColor Cyan
New-Item -ItemType Directory -Path $VenvDir -Force | Out-Null
if (-not (Test-Path -LiteralPath $PythonExe)) {
    if (-not (Get-Command py -ErrorAction SilentlyContinue)) {
        throw "Instala Python 3.11 y agrega el lanzador `py` al PATH."
    }
    Write-Host "Creando entorno virtual..." -ForegroundColor Yellow
    & py -3.11 -m venv $VenvDir
    if ($LASTEXITCODE -ne 0) { throw "No pude crear el entorno virtual." }
}

$pythonVersion = & $PythonExe -c "import sys; print(sys.version.split()[0])"
if ($LASTEXITCODE -ne 0) { throw "No pude ejecutar el entorno virtual de Voz TTS." }
Write-Host "Python $pythonVersion detectado."

& $PythonExe -m pip install --upgrade pip setuptools wheel
if ($LASTEXITCODE -ne 0) { throw "No pude actualizar las herramientas base de pip." }

if (-not $NoDependencies) {
    Write-Host "Instalando dependencias fijadas..." -ForegroundColor Yellow
    & $PythonExe -m pip install -r (Join-Path $ProjectDir 'requirements.txt')
    if ($LASTEXITCODE -ne 0) { throw "Falló la instalación de requirements.txt." }
}

New-Item -ItemType Directory -Path $CacheDir -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $ProjectDir 'voces') -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $ProjectDir 'salidas') -Force | Out-Null

& $PythonExe -B -c "import gradio, torch, chatterbox, librosa, soundfile, pyloudnorm"
if ($LASTEXITCODE -ne 0) { throw "La comprobación mínima de dependencias falló." }

Write-Host "Entorno listo: $VenvDir" -ForegroundColor Green
Write-Host "Inicia con: .\iniciar_voz.ps1"
