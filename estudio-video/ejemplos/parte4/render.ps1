$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

# ============================================================================
#  Entorno local COMPARTIDO con los proyectos videos\ y videos 2\
#  (Python 3.13 + Manim 0.22 + ffmpeg). No instala nada.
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
Write-Host "ffmpeg -> $ffmpeg"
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

# --- Audio: recorta el silencio inicial y genera alineacion si falta ---
if (-not (Test-Path "audios\04_conclusiones.wav")) {
    Write-Host "Preparando audio..."
    & $py "transcribir.py"
    if ($LASTEXITCODE -ne 0) { Write-Error "Fallo transcribir.py"; exit $LASTEXITCODE }
}

# --- Calidad: por defecto 1080p30. Argumentos: l (480p15) / m (720p30) / h (1080p30) ---
$calidad = if ($args.Count -ge 1) { $args[0] } else { "h" }
if ($calidad -eq "h") {
    $opciones = @("-r", "1920,1080", "--fps", "30")
    Write-Host "Calidad: 1920x1080 @ 30 fps"
} else {
    $opciones = @("-q", $calidad)
    Write-Host "Calidad: -q $calidad"
}

& $py -m manim render @opciones "$PSScriptRoot\parte4.py" Parte4_Conclusiones
if ($LASTEXITCODE -ne 0) { Write-Error "manim render fallo (exit $LASTEXITCODE)"; exit $LASTEXITCODE }

# --- Copiar el MP4 resultante a la raiz ---
$destino = Join-Path $PSScriptRoot "Parte 4.mp4"
$mp4 = Get-ChildItem (Join-Path $PSScriptRoot "media\videos\parte4") -Recurse -Filter *.mp4 -ErrorAction SilentlyContinue |
       Sort-Object LastWriteTime -Descending | Select-Object -First 1
if ($mp4) {
    Copy-Item $mp4.FullName $destino -Force
    Write-Host "LISTO: $destino ($([math]::Round($mp4.Length/1MB,1)) MB)"
} else {
    Write-Host "Aviso: no se genero MP4."
}
