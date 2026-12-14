param(
    [Parameter(Mandatory = $true)][string]$Destino,
    [string]$Guion = "",
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$toolkit = Split-Path -Parent $PSScriptRoot
$plantilla = Join-Path $toolkit "plantilla"

if (-not (Test-Path $plantilla)) {
    Write-Error "No se encontro la plantilla: $plantilla"
    exit 1
}

$destinoAbs = [System.IO.Path]::GetFullPath($Destino)
if (Test-Path $destinoAbs) {
    $contenido = Get-ChildItem $destinoAbs -Force | Select-Object -First 1
    if ($contenido -and -not $Force) {
        Write-Error "La carpeta '$destinoAbs' no esta vacia. Usa -Force para sobrescribir."
        exit 1
    }
} else {
    New-Item -ItemType Directory -Force -Path $destinoAbs | Out-Null
}

Copy-Item (Join-Path $plantilla "*") $destinoAbs -Recurse -Force

if ($Guion) {
    if (-not (Test-Path $Guion)) { Write-Error "No existe el audio: $Guion"; exit 1 }
    Copy-Item $Guion (Join-Path $destinoAbs "guion.wav") -Force
    Write-Host "Audio copiado como guion.wav"
}

Write-Host ""
Write-Host "Proyecto creado en: $destinoAbs"
Write-Host "Siguiente paso:"
Write-Host "  1. Copia tu narracion como guion.wav (si no lo hiciste con -Guion)."
Write-Host "  2. Ejecuta transcribir.py para generar audios/alineacion.json."
Write-Host "  3. Ajusta parte4.py/escena.py y renderiza con render.ps1."
