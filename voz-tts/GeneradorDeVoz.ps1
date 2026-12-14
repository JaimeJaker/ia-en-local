# Lanzador del Generador de Voz local
# Este script inicia app.py en segundo plano y abre la interfaz en el navegador.
# El servidor se detiene automáticamente cuando no quedan pestañas activas.
# Para detener manualmente: .\GeneradorDeVoz.ps1 -Stop

param(
    [switch]$Stop
)

$ErrorActionPreference = 'Stop'

$ProjectDir = 'F:\IA en local\voz-tts'
$PythonExe = 'C:\llm\envs\voz-tts\Scripts\python.exe'
$CacheDir = 'C:\llm\cache'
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

# Ejecutar iniciar_voz.ps1 que ya maneja todo el proceso
& "$ProjectDir\iniciar_voz.ps1"