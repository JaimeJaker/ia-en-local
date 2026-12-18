$ErrorActionPreference = "Stop"

. (Join-Path (Split-Path -Parent $PSScriptRoot) "paths.ps1")

$proxyScript = Join-Path $PSScriptRoot "opencode_proxy.py"
$serverScript = Join-Path $PSScriptRoot "run_server.ps1"
$serverExe = $MachinePaths.llama_server_exe
$pythonCommand = Get-Command python.exe -ErrorAction Stop | Select-Object -First 1
$python = $pythonCommand.Source
$proxyPort = 8082
$backendPort = 8080

& (Join-Path (Split-Path -Parent $PSScriptRoot) 'guard_model.ps1') -Target 'qwen' -Python $python

foreach ($port in @($proxyPort, $backendPort)) {
  $listener = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -First 1
  if ($listener) {
    throw "El puerto $port ya esta ocupado por el PID $($listener.OwningProcess). Cierra la instancia anterior antes de iniciar Qwen desde este lanzador."
  }
}

$proxyArgs = @(
  "`"$proxyScript`"",
  "--listen-port", "$proxyPort",
  "--backend-port", "$backendPort",
  "--idle-seconds", "86400",
  "--startup-timeout", "900",
  "--profile", "long",
  "--server-script", "`"$serverScript`"",
  "--server-exe", "`"$serverExe`"",
  "--owner-pid", "$PID"
)

$proxy = Start-Process `
  -FilePath $python `
  -ArgumentList $proxyArgs `
  -PassThru `
  -WindowStyle Hidden

try {
  $proxyReady = $false
  $deadline = (Get-Date).AddSeconds(15)
  while ((Get-Date) -lt $deadline) {
    $proxy.Refresh()
    if ($proxy.HasExited) {
      throw "El proxy termino al iniciar (codigo $($proxy.ExitCode)). Revisa qwen4-lab\logs\opencode-proxy.log."
    }
    try {
      $health = Invoke-RestMethod -Uri "http://127.0.0.1:$proxyPort/health" -TimeoutSec 3
      if ($health.proxy -eq "ok") {
        $proxyReady = $true
        break
      }
    } catch {
      Start-Sleep -Milliseconds 300
    }
  }
  if (-not $proxyReady) {
    throw "El proxy no respondio en 15 segundos."
  }

  Write-Host "Proxy OpenCode listo en http://127.0.0.1:$proxyPort."
  Write-Host "Cargando Qwen4 con el perfil long de 128k..."
  Write-Host "Deja esta consola abierta. Al cerrarla se detendra Qwen4 y se liberara la VRAM."

  $response = Invoke-WebRequest `
    -Uri "http://127.0.0.1:$proxyPort/props" `
    -UseBasicParsing `
    -TimeoutSec 1800
  if ($response.StatusCode -ne 200) {
    throw "llama-server no devolvio /props correctamente (HTTP $($response.StatusCode))."
  }

  Write-Host "Qwen4 esta listo. OpenCode puede conectarse a local/qwen4."
  Write-Host "API para OpenCode: http://127.0.0.1:$proxyPort/v1"
  while ($true) {
    $proxy.Refresh()
    if ($proxy.HasExited) {
      throw "El proxy termino (codigo $($proxy.ExitCode))."
    }
    Start-Sleep -Seconds 2
  }
} finally {
  $proxy.Refresh()
  if (-not $proxy.HasExited) {
    try {
      Invoke-RestMethod `
        -Method Post `
        -Uri "http://127.0.0.1:$proxyPort/_shutdown" `
        -TimeoutSec 3 | Out-Null
    } catch {
      # Al cerrar la consola, el proxy detecta que este proceso propietario termino.
    }
    try {
      Wait-Process -Id $proxy.Id -Timeout 15 -ErrorAction Stop
    } catch {
      Write-Warning "El proxy no se detuvo a tiempo; su monitor cerrara llama-server al detectar el cierre de esta consola."
    }
  }
}
