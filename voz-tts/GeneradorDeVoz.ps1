# Lanzador del Generador de Voz local
# En modo -Foreground, mantiene app.py en esta consola y abre la interfaz.
# Sin -Foreground, delega el arranque en iniciar_voz.ps1.
# Para detener manualmente: .\GeneradorDeVoz.ps1 -Stop

param(
    [switch]$Stop,
    [switch]$Foreground
)

$ErrorActionPreference = 'Stop'

. (Join-Path $PSScriptRoot 'voz_config.ps1')
$AppPath = Join-Path $ProjectDir 'app.py'
$PidFile = Join-Path $CacheDir 'voz-tts-server.pid'

# Verificar si se debe detener el servidor
if ($Stop) {
    if (-not (Test-Path $PidFile)) {
        Write-Host "No hay una instancia del servidor activa."
        exit 0
    }
    $pid = Get-Content $PidFile -Raw
    if (Get-Process -Id $pid -ErrorAction SilentlyContinue) {
        Stop-Process -Id $pid -Force
        Remove-Item $PidFile -Force
        Write-Host "Servidor detenido (PID: $pid)"
    } else {
        Write-Host "El servidor ya no está activo."
        Remove-Item $PidFile -Force
    }
    exit 0
}

# Iniciar el servidor directamente usando iniciar_voz.ps1
Write-Host "Iniciando el servidor de voz..." -ForegroundColor Cyan

if ($Foreground) {
    if (-not (Test-Path -LiteralPath $PythonExe)) {
        throw "No encuentro el entorno virtual: $PythonExe"
    }
    if (-not (Test-Path -LiteralPath $AppPath)) {
        throw "No encuentro la aplicación: $AppPath"
    }

    & (Join-Path (Split-Path -Parent $PSScriptRoot) 'guard_model.ps1') -Target 'tts' -Python $PythonExe

    $StopScript = Join-Path $ProjectDir 'iniciar_voz.ps1'
    $PowerShellExe = (Get-Process -Id $PID).Path
    $StopArguments = '-NoProfile -ExecutionPolicy Bypass -File "' + $StopScript + '" -Stop'
    $StopProcess = Start-Process -FilePath $PowerShellExe -ArgumentList $StopArguments `
        -Wait -PassThru -NoNewWindow
    if ($StopProcess.ExitCode -ne 0) {
        throw "No pude detener la instancia administrada anterior (código $($StopProcess.ExitCode))."
    }

    $Deadline = (Get-Date).AddSeconds(10)
    do {
        $Listener = Get-NetTCPConnection -LocalPort $ServerPort -State Listen -ErrorAction SilentlyContinue
        if (-not $Listener) { break }
        Start-Sleep -Milliseconds 250
    } while ((Get-Date) -lt $Deadline)
    if ($Listener) {
        throw "El puerto $ServerPort sigue ocupado. No iniciaré un servidor duplicado."
    }

    $env:HF_HOME = $CacheDir
    $env:TORCH_HOME = $CacheDir
    $env:PIP_CACHE_DIR = $CacheDir
    $env:HF_HUB_OFFLINE = '1'
    $env:TRANSFORMERS_OFFLINE = '1'
    $env:VOZ_STOP_ON_BROWSER_CLOSE = '0'
    $env:VOZ_SOLO_UI = ''
    $env:VOZ_OPEN_BROWSER = '1'
    & $PythonExe -u -B $AppPath
    exit $LASTEXITCODE
}

& (Join-Path $ProjectDir 'iniciar_voz.ps1')