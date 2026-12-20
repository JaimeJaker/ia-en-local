$ErrorActionPreference = 'Stop'
$RootDir = Split-Path -Parent $PSScriptRoot
. (Join-Path $RootDir 'paths.ps1')

$Python = 'python'
if ($MachinePaths.venv_video_vision) {
    $ConfiguredPython = Join-Path $MachinePaths.venv_video_vision 'Scripts\python.exe'
    if (Test-Path -LiteralPath $ConfiguredPython) {
        $Python = $ConfiguredPython
    }
}

if ($MachinePaths.ffmpeg_exe) {
    $env:VIDEO_FFMPEG = $MachinePaths.ffmpeg_exe
}
if ($MachinePaths.ffprobe_exe) {
    $env:VIDEO_FFPROBE = $MachinePaths.ffprobe_exe
}

& $Python -B (Join-Path $PSScriptRoot 'estudio_local_mcp_server.py')
exit $LASTEXITCODE
