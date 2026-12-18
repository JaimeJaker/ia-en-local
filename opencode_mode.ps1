# Conmuta la config de OpenCode entre V2 (app de escritorio) y V1 (CLI opencode-ai).
# Solo uno puede estar activo a la vez: opencode.jsonc es el que se lee.
#
#   .\opencode_mode.ps1 v2     # app de escritorio / opencode2
#   .\opencode_mode.ps1 v1     # CLI `opencode` (V1)
#   .\opencode_mode.ps1        # muestra el modo actual
param(
  [ValidateSet("v1", "v2")]
  [string]$Target
)

$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$active = Join-Path $root "opencode.jsonc"

function Get-Mode {
  if (-not (Test-Path $active)) { return "ninguno" }
  $txt = Get-Content $active -Raw
  if ($txt -match '"permissions"') { return "v2" }
  if ($txt -match '"permission"') { return "v1" }
  return "desconocido"
}

if (-not $Target) {
  "Modo actual: $(Get-Mode)"
  exit 0
}

$src = Join-Path $root "opencode.$Target.jsonc"
if (-not (Test-Path $src)) {
  "Falta $src"
  exit 1
}

# Guarda la config activa antes de reemplazarla: puede tener ajustes propios.
if (Test-Path $active) {
  $backup = Join-Path $root ("opencode.jsonc.bak-" + (Get-Date -Format "yyyyMMdd-HHmmss"))
  Copy-Item $active $backup -Force
  "Backup: $backup"

  # Aviso: copiar la plantilla borra los bloques que solo esten en la config activa
  # (tipicamente "mcp" o "providers"). El backup permite recuperarlos.
  $activeTxt = Get-Content $active -Raw
  $srcTxt = Get-Content $src -Raw
  $keys = @("mcp")
  if ($Target -eq "v2") {
    $keys += @("providers", "permissions")
  }
  foreach ($key in $keys) {
    if ($activeTxt -match ('"' + $key + '"') -and $srcTxt -notmatch ('"' + $key + '"')) {
      Write-Warning "La config activa tiene '$key' y la plantilla no: se perdera al cambiar de modo (backup: $backup)."
    }
  }
}

Copy-Item $src $active -Force
"Modo cambiado a $Target  ->  $active"
if ($Target -eq "v1") {
  "Recuerda: el CLI V1 no entiende la config V2. Reinicia la app de escritorio"
  "cuando vuelvas a V2 (.\opencode_mode.ps1 v2)."
}
