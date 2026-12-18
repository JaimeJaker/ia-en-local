$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ConfigPath = Join-Path $ScriptDir 'config.json'
if (-not (Test-Path -LiteralPath $ConfigPath)) {
    throw "No encontré la configuración central: $ConfigPath"
}
$VozConfig = Get-Content -LiteralPath $ConfigPath -Raw | ConvertFrom-Json
if ($null -eq $VozConfig -or $VozConfig -is [array]) {
    throw "La configuración central debe ser un objeto JSON: $ConfigPath"
}
$LocalConfigPath = Join-Path $ScriptDir 'config.local.json'
if (Test-Path -LiteralPath $LocalConfigPath) {
    $LocalConfig = Get-Content -LiteralPath $LocalConfigPath -Raw | ConvertFrom-Json
    if ($null -eq $LocalConfig -or $LocalConfig -is [array]) {
        throw "La configuración local debe ser un objeto JSON: $LocalConfigPath"
    }
    foreach ($Property in $LocalConfig.PSObject.Properties) {
        $VozConfig | Add-Member -MemberType NoteProperty -Name $Property.Name -Value $Property.Value -Force
    }
}

$ProjectDir = if ($env:VOZ_PROJECT_DIR) { $env:VOZ_PROJECT_DIR } else { $VozConfig.project_dir }
$ModelDir = if ($env:VOZ_MODEL_DIR) { $env:VOZ_MODEL_DIR } else { $VozConfig.model_dir }
$CacheDir = if ($env:VOZ_CACHE_DIR) { $env:VOZ_CACHE_DIR } else { $VozConfig.cache_dir }
$VenvDir = if ($env:VOZ_VENV_DIR) { $env:VOZ_VENV_DIR } else { $VozConfig.venv_dir }
foreach ($Name in @('ProjectDir', 'ModelDir', 'CacheDir', 'VenvDir')) {
    $Value = [Environment]::ExpandEnvironmentVariables([string](Get-Variable -Name $Name -ValueOnly))
    if (-not $Value) {
        throw "Falta la ruta $Name en config.json, config.local.json o sus variables VOZ_*."
    }
    if (-not [System.IO.Path]::IsPathRooted($Value)) {
        $Value = Join-Path $ScriptDir $Value
    }
    Set-Variable -Name $Name -Value ([System.IO.Path]::GetFullPath($Value))
}
$PythonExe = Join-Path $VenvDir 'Scripts\python.exe'
$ServerPort = if ($env:VOZ_SERVER_PORT) { [int]$env:VOZ_SERVER_PORT } else { [int]$VozConfig.server_port }
$PreviewPort = if ($env:VOZ_PREVIEW_PORT) { [int]$env:VOZ_PREVIEW_PORT } else { [int]$VozConfig.preview_port }
