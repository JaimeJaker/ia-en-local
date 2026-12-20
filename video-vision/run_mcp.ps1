$ErrorActionPreference = 'Stop'
$RootDir = Split-Path -Parent $PSScriptRoot
. (Join-Path $RootDir 'paths.ps1')

$Python = 'python'
if ($MachinePaths.venv_video_vision) {
    $ConfiguredPython = Join-Path $MachinePaths.venv_video_vision 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $ConfiguredPython)) {
        throw "El Python configurado para video-vision no existe: $ConfiguredPython"
    }
    $Python = $ConfiguredPython
}

if ($MachinePaths.ffmpeg_exe) {
    $env:VIDEO_FFMPEG = $MachinePaths.ffmpeg_exe
}
if ($MachinePaths.ffprobe_exe) {
    $env:VIDEO_FFPROBE = $MachinePaths.ffprobe_exe
}

# Tesseract opcional: si OpenCode no heredó TESSERACT_CMD, usa la instalación habitual.
if (-not $env:TESSERACT_CMD) {
    foreach ($TesseractCandidate in @(
        "$env:ProgramFiles\Tesseract-OCR\tesseract.exe",
        "${env:ProgramFiles(x86)}\Tesseract-OCR\tesseract.exe",
        "$env:LOCALAPPDATA\Programs\Tesseract-OCR\tesseract.exe"
    )) {
        if ($TesseractCandidate -and (Test-Path -LiteralPath $TesseractCandidate -PathType Leaf)) {
            $env:TESSERACT_CMD = $TesseractCandidate
            break
        }
    }
}

& $Python -B (Join-Path $PSScriptRoot 'video_mcp_server.py')
exit $LASTEXITCODE
