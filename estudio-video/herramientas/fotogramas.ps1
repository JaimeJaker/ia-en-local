param(
    [Parameter(Mandatory = $true)][string]$Video,
    [Parameter(Mandatory = $true)][string]$Tiempos,
    [string]$Salida = "fotogramas"
)

$ErrorActionPreference = "Stop"
$py = "C:\Users\JaimeJaker\Documents\videos\.pytools\venv\Scripts\python.exe"
if (-not (Test-Path $py)) { Write-Error "Venv no encontrado: $py"; exit 1 }
if (-not (Test-Path $Video)) { Write-Error "No existe el video: $Video"; exit 1 }

$ff = (& $py -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())").Trim()
if (-not (Test-Path $ff)) { Write-Error "ffmpeg no encontrado: $ff"; exit 1 }

# Acepta "3,9,16" o "3 9 16" sin depender de la cultura regional.
$cultura = [System.Globalization.CultureInfo]::InvariantCulture
$lista = $Tiempos -split '[,;\s]+' | Where-Object { $_ -ne '' } | ForEach-Object {
    [double]::Parse($_, $cultura)
}
if (-not $lista) { Write-Error "No hay tiempos validos en: $Tiempos"; exit 1 }

New-Item -ItemType Directory -Force -Path $Salida | Out-Null

foreach ($t in $lista) {
    $nombre = "f" + $t.ToString("0.0", $cultura) + ".png"
    $ruta = Join-Path $Salida $nombre
    & $ff -y -ss $t -i $Video -frames:v 1 $ruta -loglevel error
    if (Test-Path $ruta) {
        Write-Host "OK  $ruta"
    } else {
        Write-Host "FALLO  t=$t"
    }
}
