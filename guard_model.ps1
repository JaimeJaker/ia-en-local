param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('qwen', 'tts', 'whisper')]
    [string]$Target,
    [Parameter(Mandatory = $true)]
    [string]$Python
)

$ErrorActionPreference = 'Stop'
$guardScript = Join-Path $PSScriptRoot 'estudio_local.py'
if (-not (Test-Path -LiteralPath $guardScript)) {
    throw "No encuentro el comprobador de seguridad: $guardScript"
}
if (-not (Test-Path -LiteralPath $Python)) {
    throw "No encuentro Python para comprobar la seguridad de arranque: $Python"
}

$rawOutput = (& $Python -B $guardScript guard $Target 2>&1 | Out-String).Trim()
$exitCode = $LASTEXITCODE
$parsed = $null
if ($rawOutput) {
    try {
        $parsed = $rawOutput | ConvertFrom-Json
    } catch {
        $parsed = $null
    }
}
if ($exitCode -ne 0) {
    $detail = $rawOutput
    if ($parsed -and $parsed.blockers) {
        $detail = (@($parsed.blockers) -join ' ')
    }
    throw "Arranque de $Target bloqueado por seguridad: $detail"
}
if ($parsed -and $parsed.warnings) {
    foreach ($warning in @($parsed.warnings)) {
        Write-Warning $warning
    }
}
