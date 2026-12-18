# Arranca el proxy local y la app de escritorio. El proxy carga Qwen con la
# primera peticion y lo apaga tras -IdleSeconds sin actividad.
param(
  [string]$OpenCode = "$env:LOCALAPPDATA\Programs\ai.opencode.desktop\OpenCode.exe",
  [string]$Python = "",
  [int]$IdleSeconds = 300
)

$ErrorActionPreference = "Stop"
if ($IdleSeconds -lt 1) {
  throw "-IdleSeconds debe ser mayor que cero."
}
$root = Split-Path -Parent $PSScriptRoot
. (Join-Path $root "paths.ps1")
$proxyScript = Join-Path $PSScriptRoot "opencode_proxy.py"
$serverScript = Join-Path $PSScriptRoot "run_server.ps1"
$serverExe = $MachinePaths.llama_server_exe
$proxyPort = 8082
$proxy = $null

if (-not (Test-Path $OpenCode)) {
  throw "No se encuentra la aplicacion OpenCode: $OpenCode"
}
if (-not $Python) {
  $pythonCommand = Get-Command python.exe -ErrorAction Stop | Select-Object -First 1
  $Python = $pythonCommand.Source
}
if (-not (Test-Path $proxyScript)) {
  throw "No se encuentra el proxy: $proxyScript"
}

& (Join-Path $root "guard_model.ps1") -Target "qwen" -Python $Python

# Evita arrancar un segundo proxy sobre el mismo puerto con un error confuso.
$existingProxy = $false
try {
  $health = Invoke-RestMethod -Uri "http://127.0.0.1:$proxyPort/health" -TimeoutSec 3 -ErrorAction Stop
  $existingProxy = ($health.proxy -eq "ok")
} catch {
  # No hay proxy (o no responde); se comprueba si el puerto esta ocupado.
}
if ($existingProxy) {
  throw "Ya hay un proxy escuchando en 127.0.0.1:$proxyPort. Cierra la instancia anterior de OpenCode (Qwen automatico) antes de abrir otra."
}
$listener = Get-NetTCPConnection -LocalPort $proxyPort -State Listen -ErrorAction SilentlyContinue |
  Select-Object -First 1
if ($listener) {
  throw "El puerto $proxyPort esta ocupado por el PID $($listener.OwningProcess). Liberalo antes de abrir OpenCode."
}

try {
  $proxyArgs = '"{0}" --listen-port {1} --backend-port 8080 --idle-seconds {2} --startup-timeout 900 --profile long --server-script "{3}" --server-exe "{4}" --owner-pid {5}' -f `
    $proxyScript, $proxyPort, $IdleSeconds, $serverScript, $serverExe, $PID
  $proxy = Start-Process -FilePath $Python -ArgumentList $proxyArgs -PassThru -WindowStyle Hidden

  $deadline = (Get-Date).AddSeconds(15)
  $proxyReady = $false
  while ((Get-Date) -lt $deadline) {
    if ($proxy.HasExited) {
      throw "El proxy terminó al arrancar (código $($proxy.ExitCode)). Revisa qwen4-lab\logs\opencode-proxy.log."
    }
    try {
      $health = Invoke-RestMethod -Uri "http://127.0.0.1:$proxyPort/health" -TimeoutSec 5
      if ($health.proxy -eq "ok") {
        $proxyReady = $true
        break
      }
    } catch {
      Start-Sleep -Milliseconds 300
    }
  }
  if (-not $proxyReady) {
    throw "El proxy no respondió en 15 segundos."
  }

  # El modelo aún no está cargado. Solo la primera petición a local/qwen4 lo inicia.
  Start-Process -FilePath $OpenCode -WorkingDirectory $root
  while (Get-Process -Name "OpenCode" -ErrorAction SilentlyContinue |
      Where-Object { $_.Path -eq $OpenCode }) {
    Start-Sleep -Seconds 2
  }
} finally {
  if ($proxy) {
    $proxy.Refresh()
    if (-not $proxy.HasExited) {
      try {
        Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:$proxyPort/_shutdown" -TimeoutSec 3 | Out-Null
      } catch {
        # El proxy puede haber terminado justo al cerrar OpenCode.
      }
      try {
        Wait-Process -Id $proxy.Id -Timeout 15 -ErrorAction Stop
      } catch {
        # taskkill /T mata tambien el hijo real de PyManager, si lo hay.
        & taskkill.exe /F /T /PID $proxy.Id 2>$null | Out-Null
      }
    }
  }
}
