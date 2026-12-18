param(
  [string]$Server = "",
  [string]$ModelDir = ""
)

. (Join-Path (Split-Path -Parent $PSScriptRoot) 'paths.ps1')
if (-not $PSBoundParameters.ContainsKey('Server')) {
  $Server = $MachinePaths.llama_server_exe
}
if (-not $PSBoundParameters.ContainsKey('ModelDir')) {
  $ModelDir = $MachinePaths.qwen_model_dir
}

$ErrorActionPreference = "Continue"
$fail = 0

function Ok($msg)   { Write-Host ("  [OK]   " + $msg) -ForegroundColor Green }
function Warn($msg) { Write-Host ("  [WARN] " + $msg) -ForegroundColor Yellow }
function Bad($msg)  { Write-Host ("  [FAIL] " + $msg) -ForegroundColor Red; $script:fail++ }

Write-Host "`n== Binarios ==" -ForegroundColor Cyan
if (-not (Test-Path $Server)) {
  Bad "no existe $Server (falta descomprimir llama-b13146-bin-win-cuda-12.4-x64.zip)"
} else {
  Ok ("llama-server.exe " + [math]::Round((Get-Item $Server).Length / 1MB, 1) + " MB")
  $dir = Split-Path $Server -Parent
  $dlls = Get-ChildItem $dir -Filter "*.dll" -File
  Ok ("DLLs junto al exe: " + $dlls.Count)
  foreach ($need in @("ggml-cuda.dll", "ggml-base.dll", "cudart64_12.dll")) {
    if ($dlls.Name -contains $need) { Ok "  $need" }
    elseif ($dlls.Count -eq 0)      { Warn "  $need (sin DLLs todavia: falta cudart.zip)" }
    else                            { Warn "  $need no encontrado" }
  }
}

Write-Host "`n== Modelo ==" -ForegroundColor Cyan
if (-not (Test-Path $ModelDir)) {
  Bad "no existe $ModelDir"
} else {
  $gguf = Get-ChildItem $ModelDir -Filter "*.gguf" -File | Sort-Object Name
  if (-not $gguf) {
    Bad "ningun .gguf en $ModelDir"
  } else {
    $expect = @{
      "*-00001-of-00002.gguf" = 12954108000
      "*-00002-of-00002.gguf" = 11520258240
    }
    foreach ($f in $gguf) {
      $gib = [math]::Round($f.Length / 1GB, 2)
      $label = "$($f.Name)  $gib GiB ($($f.Length) bytes)"
      $want = $null
      foreach ($k in $expect.Keys) { if ($f.Name -like $k) { $want = $expect[$k] } }
      $isIq2 = $f.Name -like "*UD-IQ2_XS*"
      if ($f.Length -lt 1GB) {
        Bad "$label (placeholder de LFS: descarga real incompleta)"
      } elseif ($want -and $isIq2 -and $f.Length -ne $want) {
        Bad "$label (esperado $want bytes; faltan $([math]::Round(($want - $f.Length)/1MB,1)) MB)"
      } elseif ($want -and -not $isIq2) {
        Ok "$label (quant distinto de IQ2_XS: no se compara el tamano exacto)"
      } else {
        Ok $label
      }
    }
    if ($gguf.Count -lt 2) { Warn "solo $($gguf.Count) shard(s); se esperan 2" }
  }
}

Write-Host "`n== Vision ==" -ForegroundColor Cyan
$mmproj = $MachinePaths.qwen_mmproj
if (-not $mmproj) {
  Warn "paths.local.json no define qwen_mmproj"
} elseif (Test-Path -LiteralPath $mmproj) {
  $mmSize = [math]::Round((Get-Item -LiteralPath $mmproj).Length / 1MB, 0)
  Ok "$mmproj ($mmSize MB)"
} else {
  Warn "no existe el mmproj $mmproj (las imagenes daran HTTP 500)"
}

Write-Host "`n== Puertos ==" -ForegroundColor Cyan
foreach ($port in 8080, 8082) {
  $listener = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue |
    Select-Object -First 1
  if ($listener) {
    Warn "puerto $port ocupado por PID $($listener.OwningProcess)"
  } else {
    Ok "puerto $port libre"
  }
}

Write-Host "`n== Disco ==" -ForegroundColor Cyan
$vol = Get-Volume -DriveLetter C
$freeGb = [math]::Round($vol.SizeRemaining / 1GB, 1)
if ($freeGb -lt 5) { Bad "C: solo $freeGb GB libres" } else { Ok "C: $freeGb GB libres" }
$projectRoot = Split-Path -Parent $PSScriptRoot
$lab = (Get-Item $projectRoot -ErrorAction SilentlyContinue)
if ($lab) {
  $drive = Get-Volume -DriveLetter F -ErrorAction SilentlyContinue
  if ($drive -and $drive.DriveType -eq "Fixed" -and (Get-PhysicalDisk | Where-Object { $_.MediaType -eq "HDD" }).Count -gt 0) {
    Warn "F: es HDD: no guardar GGUFs aqui (solo codigo)"
  }
}

Write-Host "`n== GPU ==" -ForegroundColor Cyan
try {
  $gpu = nvidia-smi --query-gpu=name,memory.total,memory.used,driver_version --format=csv,noheader,nounits
  Ok $gpu
  $used = [int](($gpu -split ",")[2].Trim())
  if ($used -gt 1500) { Warn "escritorio usando $used MB de VRAM: cerrar navegador/overlays antes de medir" }
  else { Ok "VRAM ocupada por el escritorio: $used MB" }
} catch {
  Bad "nvidia-smi no disponible"
}

Write-Host "`n== RAM ==" -ForegroundColor Cyan
$ram = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB, 1)
$os = Get-CimInstance Win32_OperatingSystem
$freeRam = [math]::Round($os.FreePhysicalMemory / 1MB, 1)
Ok "$ram GB totales, $freeRam GB libres"

Write-Host "`n== Flags soportados por el build ==" -ForegroundColor Cyan
if (Test-Path $Server) {
  $help = & $Server --help 2>&1 | Out-String
  $want = @(
    "-cmoe", "--cpu-moe", "--n-cpu-moe", "--moe-cache-mib", "--moe-cache-cpu-share",
    "--fit", "--load-mode", "--lazy-mode", "-fa", "--spec-type", "--spec-draft-n-max",
    "-ctk", "-ctv", "-ot"
  )
  foreach ($f in $want) {
    if ($help -match [regex]::Escape($f)) { Ok $f } else { Warn "$f NO aparece en --help" }
  }
  $ver = (& $Server --version 2>&1 | Out-String).Trim()
  if ($ver) { Ok ("version: " + ($ver -split "`n")[0]) }
} else {
  Warn "se omite: el exe no existe todavia"
}

Write-Host ""
if ($fail -eq 0) {
  Write-Host "Preflight OK" -ForegroundColor Green
} else {
  Write-Host "Preflight con $fail fallo(s)" -ForegroundColor Red
  exit 1
}
