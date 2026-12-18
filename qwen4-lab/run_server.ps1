param(
  [string]$Server = "",
  [string]$ModelDir = "",
  # Ruta exacta de un GGUF. Alias -Model para uso manual y desde tune.py.
  [Alias("Model")][string]$ModelPath = "",
  [ValidateSet("", "fast", "work", "long")][string]$Profile = "",
  # 128k por defecto para coincidir con OpenCode V2; usa -Profile work para 64k.
  [int]$Ctx = 131072,
  [int]$MoeCache = 1024,
  [double]$MoeShare = 0.99,
  [int]$Ncmoe = 0,
  [int]$Batch = 1024,
  [int]$Ubatch = 512,
  [int]$Threads = 6,
  [int]$Mtp = 2,
  [int]$CacheReuse = 256,
  [double]$Temp = 1.0,
  [string]$Ctk = "q4_0",
  [string]$Ctv = "q4_0",
  [string]$Mmproj = "",
  [switch]$Vision,
  [switch]$NoVision,
  [switch]$MmprojGpu,
  [switch]$Mlock,
  [int]$Port = 8080,
  [switch]$FitOn,
  [switch]$Detach,
  [switch]$WebTools
)

. (Join-Path (Split-Path -Parent $PSScriptRoot) 'paths.ps1')
if (-not $PSBoundParameters.ContainsKey('Server')) {
  $Server = $MachinePaths.llama_server_exe
}
if (-not $PSBoundParameters.ContainsKey('ModelDir')) {
  $ModelDir = $MachinePaths.qwen_model_dir
}
if (-not $PSBoundParameters.ContainsKey('Mmproj')) {
  $Mmproj = $MachinePaths.qwen_mmproj
}

$ErrorActionPreference = "Stop"

if ($Vision -and $NoVision) {
  throw "No se pueden usar -Vision y -NoVision a la vez."
}

# Perfiles: solo rellenan lo que NO pasaste explicitamente en la linea de comandos.
#   fast : 32k, KV q8_0, cache 1536   -> maxima velocidad, 786 MB libres
#   work : 64k, KV q8_0, cache 1536   -> uso diario en proyectos (sin vision)
#   long : 128k, KV q4_0, cache 1024 -> sesiones grandes (configuracion medida)
$prof = switch ($Profile) {
  "fast" { @{ Ctx = 32768;  MoeCache = 1536; Ctk = "q8_0"; Ctv = "q8_0" } }
  "work" { @{ Ctx = 65536;  MoeCache = 1536; Ctk = "q8_0"; Ctv = "q8_0"; NoVision = $true } }
  "long" { @{ Ctx = 131072; MoeCache = 1024; Ctk = "q4_0"; Ctv = "q4_0"; NoVision = $true } }
  default { @{} }
}
foreach ($k in $prof.Keys) {
  if ($k -eq "NoVision" -and $Vision) {
    continue
  }
  if (-not $PSBoundParameters.ContainsKey($k)) {
    Set-Variable -Name $k -Value $prof[$k]
  }
}
if ($Vision) {
  $NoVision = $false
}

if ($Profile -eq "long" -and ($Ctk -ne "q4_0" -or $Ctv -ne "q4_0")) {
  Write-Warning "Perfil long: K $Ctk / V $Ctv. La configuracion medida a 128k usa q4_0/q4_0; el KV q8_0 gasta mas VRAM y pierde ~10-14% de decode."
}

if (-not (Test-Path $Server)) {
  throw "No existe llama-server: $Server"
}

$guardPython = $null
try {
  $guardPython = (Get-Command python.exe -ErrorAction Stop | Select-Object -First 1).Source
} catch {
  $guardPython = $null
}
if ($guardPython) {
  & (Join-Path (Split-Path -Parent $PSScriptRoot) 'guard_model.ps1') -Target 'qwen' -Python $guardPython
} else {
  Write-Warning "No encuentro python.exe para comprobar que Chatterbox no este activo antes de iniciar Qwen."
}

if ($ModelPath -ne "") {
  if (-not (Test-Path -LiteralPath $ModelPath -PathType Leaf)) {
    throw "No existe el modelo: $ModelPath"
  }
  $model = Get-Item -LiteralPath $ModelPath
} else {
  $model = Get-ChildItem -Path $ModelDir -Filter "*-00001-of-00002.gguf" -File |
    Select-Object -First 1
  if (-not $model) {
    $model = Get-ChildItem -Path $ModelDir -Filter "*.gguf" -File |
      Sort-Object Name | Select-Object -First 1
  }
  if (-not $model) {
    throw "No hay ningun GGUF en $ModelDir"
  }
}

$serverArgs = @(
  "-m", $model.FullName,
  "-ngl", "99",
  "-ot", "per_layer_token_embd=CPU",
  "--load-mode", "mmap",
  "--lazy-mode", "auto",
  "-fa", "on",
  "--jinja",
  "-np", "1",
  "-c", "$Ctx",
  "-ctk", $Ctk,
  "-ctv", $Ctv,
  "-b", "$Batch",
  "-ub", "$Ubatch",
  "-t", "$Threads",
  "-tb", "$Threads",
  "--alias", "qwen4",
  "--host", "127.0.0.1",
  "--port", "$Port",
  "--temp", "$Temp",
  "--top-p", "0.95",
  "--top-k", "20",
  "--min-p", "0.0",
  "--reasoning", "on",
  "--reasoning-effort", "high",
  "--reasoning-preserve",
  "--reasoning-budget", "8192",
  "--reasoning-budget-message", "Respuesta final breve: resume el razonamiento y termina."
)

if ($Ncmoe -gt 0) {
  $serverArgs += @("--n-cpu-moe", "$Ncmoe")
} elseif ($MoeCache -gt 0) {
  $serverArgs += @("-cmoe", "--moe-cache-mib", "$MoeCache",
                   "--moe-cache-cpu-share", "$MoeShare")
}

if ($Mtp -gt 0) {
  $serverArgs += @("--spec-type", "draft-mtp", "--spec-draft-n-max", "$Mtp")
}

# Reutiliza fragmentos del prompt ya procesado entre turnos (clave en agentes).
# Suele quedar desactivado si el servidor corre con --mmproj (vision).
if ($CacheReuse -gt 0) {
  $serverArgs += @("--cache-reuse", "$CacheReuse")
}

# Opcional: bloquea las paginas en RAM. Usar solo si hay tirones al abrir otras apps.
if ($Mlock) {
  $serverArgs += @("--mlock")
}

if (-not $FitOn) {
  $serverArgs += @("--fit", "off")
}

if ($WebTools) {
  # Herramientas para Llama Chat (la pagina web del servidor): leer/escribir
  # archivos, grep y ejecutar comandos (con eso puede usar curl/Invoke-WebRequest
  # para internet). Solo tiene sentido en un equipo de confianza.
  $serverArgs += @("--tools", "all")
  Write-Host "AVISO: herramientas web activas; Llama Chat podra ejecutar comandos en este PC."
}

if ($NoVision) {
  $Mmproj = ""
}

if ($Mmproj -ne "") {
  if (Test-Path $Mmproj) {
    $serverArgs += @("--mmproj", $Mmproj)
    if (-not $MmprojGpu) {
      # El codificador de vision pesa ~600 MB: en CPU deja intacto el presupuesto de VRAM.
      $serverArgs += @("--no-mmproj-offload")
    }
    if ($CacheReuse -gt 0) {
      Write-Warning "Vision activa: --cache-reuse puede quedar desactivado. Usa -NoVision para sesiones largas de proyecto."
    }
  } else {
    Write-Warning "No existe el mmproj '$Mmproj': arranco SIN vision (las imagenes daran HTTP 500)."
    $Mmproj = ""
  }
}

$logDir = Join-Path $PSScriptRoot "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null
$log = Join-Path $logDir ("server-" + (Get-Date -Format "yyyyMMdd-HHmmss") + ".log")

Write-Host "Perfil : $(if ($Profile -ne '') { $Profile } else { '(manual)' })  ctx=$Ctx  cache=$MoeCache  KV=$Ctk/$Ctv"
Write-Host "Modelo : $($model.FullName)"
Write-Host "Vision : $(if ($Mmproj -ne '') { $Mmproj } else { 'desactivada' })"
Write-Host "Log    : $log"
Write-Host "Puerto : $Port"
Write-Host "Comando:" ($Server + " " + ($serverArgs -join " "))
Write-Host ""

# llama.cpp escribe su log por stderr; con ErrorActionPreference=Stop el primer
# mensaje se convierte en error terminante y mata el proceso. Se cambia a
# Continue solo durante la ejecucion.
$ErrorActionPreference = "SilentlyContinue"

if ($Detach) {
  # Proceso creado por WMI: no cuelga de esta consola, asi que sobrevive aunque
  # se cierre el shell que lo lanzo.
  $errLog = $log
  $outLog = $log + ".stdout"
  $argLine = ($serverArgs | ForEach-Object {
    if ($_ -match '[\s"]') { '"' + ($_ -replace '"', '\"') + '"' } else { "$_" }
  }) -join ' '
  $cmd = 'cmd.exe /c ""{0}" {1} 1>"{2}" 2>"{3}""' -f $Server, $argLine, $outLog, $errLog
  $r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{ CommandLine = $cmd }
  if ($r.ReturnValue -ne 0) {
    Write-Warning "No se pudo lanzar el proceso (WMI $($r.ReturnValue))."
    exit 1
  }
  Start-Sleep -Seconds 2
  $proc = Get-Process -Id $r.ProcessId -ErrorAction SilentlyContinue
  if (-not $proc) {
    Write-Warning "llama-server salio al arrancar. Revisa $errLog"
    Get-Content $errLog -Tail 20 -ErrorAction SilentlyContinue
    exit 1
  }
  # El PID de WMI es el de cmd.exe; se sube la prioridad del llama-server hijo.
  $srv = Get-Process -Name "llama-server" -ErrorAction SilentlyContinue |
    Sort-Object StartTime -Descending | Select-Object -First 1
  if ($srv) {
    try { $srv.PriorityClass = "High" } catch { Write-Warning "No se pudo subir la prioridad: $_" }
  }
  Write-Host "llama-server desacoplado, PID $($r.ProcessId)"
  Write-Host "Estado: http://127.0.0.1:$Port/health"
  exit 0
}

try {
  & $Server @serverArgs 2>&1 | Tee-Object -FilePath $log
} finally {
  $ErrorActionPreference = "Stop"
}
