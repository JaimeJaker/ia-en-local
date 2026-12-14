$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ConfigPath = Join-Path $ScriptDir 'config.json'
if (-not (Test-Path -LiteralPath $ConfigPath)) {
    throw "No encontré la configuración central: $ConfigPath"
}
$VozConfig = Get-Content -LiteralPath $ConfigPath -Raw | ConvertFrom-Json

$ProjectDir = if ($env:VOZ_PROJECT_DIR) { $env:VOZ_PROJECT_DIR } else { $VozConfig.project_dir }
$ModelDir = if ($env:VOZ_MODEL_DIR) { $env:VOZ_MODEL_DIR } else { $VozConfig.model_dir }
$CacheDir = if ($env:VOZ_CACHE_DIR) { $env:VOZ_CACHE_DIR } else { $VozConfig.cache_dir }
$VenvDir = if ($env:VOZ_VENV_DIR) { $env:VOZ_VENV_DIR } else { $VozConfig.venv_dir }
$PythonExe = Join-Path $VenvDir 'Scripts\python.exe'
$ServerPort = if ($env:VOZ_SERVER_PORT) { [int]$env:VOZ_SERVER_PORT } else { [int]$VozConfig.server_port }
$PreviewPort = if ($env:VOZ_PREVIEW_PORT) { [int]$env:VOZ_PREVIEW_PORT } else { [int]$VozConfig.preview_port }
