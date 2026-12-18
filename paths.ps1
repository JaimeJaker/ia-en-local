$Candidates = @(
    $env:IA_LOCAL_ROOT,
    $PSScriptRoot,
    (Split-Path -Parent $PSScriptRoot),
    $PWD.Path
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
$MachinePaths = Get-Content -LiteralPath $PathsExample -Raw | ConvertFrom-Json
if (Test-Path -LiteralPath $PathsLocal) {
    $LocalPaths = Get-Content -LiteralPath $PathsLocal -Raw | ConvertFrom-Json
    if ($null -eq $LocalPaths -or $LocalPaths -is [array]) {
        throw "La configuración local debe ser un objeto JSON: $PathsLocal"
    }
    foreach ($Property in $LocalPaths.PSObject.Properties) {
        $MachinePaths | Add-Member -MemberType NoteProperty -Name $Property.Name -Value $Property.Value -Force
    }
}
