param(
    [string]$Escena = "MiVideo",
    [string]$Salida = "video.mp4",
    [string]$Calidad = "h"
)

$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# ============================================================================
#  Entorno local compartido (Python 3.13 + Manim 0.22 + ffmpeg).
#  No instala nada.
# ============================================================================
$toolsRoot = $env:IA_MANIM_TOOLS_ROOT
$manimVenv = $env:IA_MANIM_VENV
if (-not $manimVenv -and $toolsRoot) {
    $manimVenv = Join-Path $toolsRoot 'venv'
}
if (-not $manimVenv) {
    $candidate = $PSScriptRoot
    while ($candidate) {
        if ((Test-Path (Join-Path $candidate 'paths.ps1')) -and
            (Test-Path (Join-Path $candidate 'paths.example.json'))) {
            . (Join-Path $candidate 'paths.ps1')
            $manimVenv = $MachinePaths.venv_manim
            break
        }
        $parent = Split-Path -Parent $candidate
        if (-not $parent -or $parent -eq $candidate) { break }
        $candidate = $parent
    }
}
if (-not $manimVenv) {
    throw "Configura venv_manim en paths.local.json, IA_MANIM_VENV o IA_MANIM_TOOLS_ROOT."
}
if (-not $toolsRoot) { $toolsRoot = Split-Path -Parent $manimVenv }

$texbin = Join-Path $toolsRoot "TinyTeX\TinyTeX\bin\windows"
if (Test-Path $texbin) { $env:PATH = "$texbin;$env:PATH" }
$env:PYTHONUTF8 = "1"

$py = Join-Path $manimVenv "Scripts\python.exe"
if (-not (Test-Path $py)) { Write-Error "Venv no encontrado: $py"; exit 1 }

# --- ffmpeg portable ---
$ffmpeg = (& $py -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())").Trim()
if (-not (Test-Path $ffmpeg)) { Write-Error "ffmpeg no encontrado: $ffmpeg"; exit 1 }
$cfg = Get-Content "manim.cfg"
if ($cfg -match '^ffmpeg_binary = ') {
    $cfg = $cfg | ForEach-Object {
        if ($_ -match '^ffmpeg_binary = ') { "ffmpeg_binary = $ffmpeg" } else { $_ }
    }
} else {
    $cfg = @($cfg) + "ffmpeg_binary = $ffmpeg"
}
[System.IO.File]::WriteAllLines((Join-Path $PSScriptRoot "manim.cfg"), $cfg,
    (New-Object System.Text.UTF8Encoding($false)))

# --- Audio: si no existe, intenta transcribir guion.wav ---
if (-not (Test-Path "audios\narracion.wav")) {
    if (Test-Path "guion.wav") {
        Write-Host "Preparando audio y alineacion..."
        & $py "transcribir.py"
        if (-not (Test-Path "audios\narracion.wav")) {
            Write-Error "No se pudo preparar audios\narracion.wav"
            exit 1
        }
    } else {
        Write-Host "Aviso: no hay audios\narracion.wav ni guion.wav; la escena usara un temporizador."
    }
}

# --- Calidad: h = 1920x1080@30, m = 720p30, l = 480p15 ---
if ($Calidad -eq "h") {
    $opciones = @("-r", "1920,1080", "--fps", "30")
    Write-Host "Calidad: 1920x1080 @ 30 fps"
} else {
    $opciones = @("-q", $Calidad)
    Write-Host "Calidad: -q $Calidad"
}

& $py -m manim render @opciones "$PSScriptRoot\escena.py" $Escena

# --- Copiar el MP4 mas reciente a la raiz del proyecto ---
$mp4 = Get-ChildItem (Join-Path $PSScriptRoot "media\videos") -Recurse -Filter *.mp4 -ErrorAction SilentlyContinue |
       Where-Object { $_.Name -ne $Salida } |
       Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (-not $mp4) {
    Write-Error "Manim no genero ningun MP4. Revisa el log de arriba."
    exit 1
}

$destino = Join-Path $PSScriptRoot $Salida
Copy-Item $mp4.FullName $destino -Force
Write-Host "LISTO: $destino ($([math]::Round($mp4.Length / 1MB, 1)) MB)"
