$Candidates = @(
    $env:IA_LOCAL_ROOT,
    'F:\IA en local',
    $PWD.Path,
    $PSScriptRoot,
    (Split-Path -Parent $PSScriptRoot)
) | Where-Object { $_ }
$RootDir = $null
foreach ($Candidate in $Candidates) {
    if (Test-Path -LiteralPath (Join-Path $Candidate 'paths.example.json')) {
        $RootDir = $Candidate
        break
    }
}
if (-not $RootDir) {
    throw "No encontré la raíz que contiene paths.local.json/paths.example.json."
}
$PathsLocal = Join-Path $RootDir 'paths.local.json'
$PathsExample = Join-Path $RootDir 'paths.example.json'
$PathsFile = if (Test-Path -LiteralPath $PathsLocal) { $PathsLocal } else { $PathsExample }
if (-not (Test-Path -LiteralPath $PathsFile)) {
    throw "No encontré paths.local.json ni paths.example.json en $RootDir"
}
$MachinePaths = Get-Content -LiteralPath $PathsFile -Raw | ConvertFrom-Json
