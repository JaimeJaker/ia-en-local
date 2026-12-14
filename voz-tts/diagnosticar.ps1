# Script de diagnóstico para GeneradorDeVoz

Write-Host "=== Diagnóstico de Generador de Voz ===" -ForegroundColor Cyan
Write-Host ""

$ProjectDir = 'F:\IA en local\voz-tts'
$PythonExe = 'C:\llm\envs\voz-tts\Scripts\python.exe'
$AppPath = Join-Path $ProjectDir 'app.py'
$CacheDir = 'C:\llm\cache'

# Verificar existencia de archivos
Write-Host "Verificando archivos..." -ForegroundColor Yellow
if (Test-Path $PythonExe) { Write-Host "  [OK] Python: $PythonExe" } else { Write-Host "  [ERROR] Python no encontrado: $PythonExe" }
if (Test-Path $AppPath) { Write-Host "  [OK] App: $AppPath" } else { Write-Host "  [ERROR] App no encontrada: $AppPath" }
if (Test-Path "$ProjectDir\GeneradorDeVoz.exe") { Write-Host "  [OK] Ejecutable existe" } else { Write-Host "  [ERROR] Ejecutable no encontrado" }
if (Test-Path "F:\IA en local\voz-tts\icono_voz.ico") { Write-Host "  [OK] Icono existe" } else { Write-Host "  [WARNING] Icono no encontrado (opcional)" }

Write-Host ""
Write-Host "Verificando puertos..." -ForegroundColor Yellow
$portInUse = Get-NetTCPConnection -LocalPort 7860 -ErrorAction SilentlyContinue
if ($portInUse) {
    Write-Host "  [ADVERTENCIA] Puerto 7860 ya está en uso" -ForegroundColor Yellow
    Write-Host "  PID: $($portInUse.OwningProcess)"
} else {
    Write-Host "  [OK] Puerto 7860 libre"
}

Write-Host ""
Write-Host "Verificando procesos Python..." -ForegroundColor Yellow
$pythonProcs = Get-Process -Name "python" -ErrorAction SilentlyContinue
if ($pythonProcs) {
    Write-Host "  [ADVERTENCIA] Hay procesos Python activos:"
    $pythonProcs | ForEach-Object { Write-Host "    - PID $($_.Id): $($_.MainWindowTitle)" }
} else {
    Write-Host "  [OK] No hay procesos Python activos"
}

Write-Host ""
Write-Host "Verificando PID file..." -ForegroundColor Yellow
$pidFile = Join-Path $CacheDir 'voz-tts-server.pid'
if (Test-Path $pidFile) {
    $pid = Get-Content $pidFile -Raw
    Write-Host "  PID guardado: $pid"
    if (Get-Process -Id $pid -ErrorAction SilentlyContinue) {
        Write-Host "  [OK] Proceso $pid está activo"
    } else {
        Write-Host "  [ERROR] Proceso $pid no está activo (PID file huérfano)"
    }
} else {
    Write-Host "  No hay archivo PID"
}

Write-Host ""
Write-Host "=== Fin diagnóstico ===" -ForegroundColor Cyan