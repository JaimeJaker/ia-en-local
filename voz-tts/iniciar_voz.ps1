[CmdletBinding()]
param(
    [switch]$Stop,
    [switch]$NoBrowser
)

$ErrorActionPreference = 'Stop'

. (Join-Path $PSScriptRoot 'voz_config.ps1')
$AppPath = Join-Path $ProjectDir 'app.py'
$NarrationPath = Join-Path $ProjectDir 'narration.py'
$VoiceDir = Join-Path $ProjectDir 'voces'
$OutputDir = Join-Path $ProjectDir 'salidas'
$PidFile = Join-Path $CacheDir 'voz-tts-server.pid'
$Url = "http://127.0.0.1:$ServerPort/"

# Solo afecta a este proceso de PowerShell y al servidor que se inicia desde él.
$env:HF_HOME = $CacheDir
$env:TORCH_HOME = $CacheDir
$env:PIP_CACHE_DIR = $CacheDir
$env:HF_HUB_OFFLINE = '1'
$env:TRANSFORMERS_OFFLINE = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'

New-Item -ItemType Directory -Path $CacheDir -Force | Out-Null
New-Item -ItemType Directory -Path $VoiceDir -Force | Out-Null
New-Item -ItemType Directory -Path $OutputDir -Force | Out-Null

function Get-ManagedServerProcess {
    if (-not (Test-Path -LiteralPath $PidFile)) {
        return $null
    }

    $savedPid = 0
    $pidText = (Get-Content -LiteralPath $PidFile -Raw).Trim()
    if (-not [int]::TryParse($pidText, [ref]$savedPid)) {
        throw "El archivo PID no es valido: $PidFile"
    }

    $processInfo = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $savedPid" -ErrorAction SilentlyContinue
    if (-not $processInfo) {
        Remove-Item -LiteralPath $PidFile -Force
        return $null
    }

    $expectedApp = [System.IO.Path]::GetFullPath($AppPath)
    $isOurServer = ($processInfo.ExecutablePath -ieq $PythonExe) -and ($processInfo.CommandLine -like "*$expectedApp*")
    if (-not $isOurServer) {
        throw "El PID guardado ($savedPid) ahora corresponde a otro proceso. No lo detendre. Revisa $PidFile."
    }

    return $processInfo
}

function Get-LatestCodeWriteTimeUtc {
    $sources = @($AppPath, $NarrationPath) | Where-Object { Test-Path -LiteralPath $_ }
    if (-not $sources) {
        throw 'No encontré los archivos fuente de la aplicación.'
    }
    return ($sources | ForEach-Object { Get-Item -LiteralPath $_ } |
        Sort-Object LastWriteTimeUtc -Descending |
        Select-Object -First 1).LastWriteTimeUtc
}

function Test-CodeIsNewerThanServer($ProcessInfo) {
    if (-not $ProcessInfo -or -not $ProcessInfo.CreationDate) {
        return $false
    }
    $latestWrite = Get-LatestCodeWriteTimeUtc
    return $latestWrite -gt $ProcessInfo.CreationDate.ToUniversalTime().AddSeconds(2)
}

function Stop-VoiceServerTree([int]$RootProcessId) {
    $allProcesses = @(Get-CimInstance -ClassName Win32_Process)
    $childrenByParent = @{}
    $parentById = @{}
    foreach ($processInfo in $allProcesses) {
        $processId = [int]$processInfo.ProcessId
        $parentId = [int]$processInfo.ParentProcessId
        $parentById[$processId] = $parentId
        if (-not $childrenByParent.ContainsKey($parentId)) {
            $childrenByParent[$parentId] = [System.Collections.Generic.List[int]]::new()
        }
        $childrenByParent[$parentId].Add($processId)
    }

    $pending = [System.Collections.Generic.Queue[int]]::new()
    $descendants = [System.Collections.Generic.List[int]]::new()
    $visited = [System.Collections.Generic.HashSet[int]]::new()
    $pending.Enqueue($RootProcessId)
    [void]$visited.Add($RootProcessId)
    while ($pending.Count -gt 0) {
        $parentId = $pending.Dequeue()
        if (-not $childrenByParent.ContainsKey($parentId)) { continue }
        foreach ($childId in $childrenByParent[$parentId]) {
            if ($visited.Add($childId)) {
                $descendants.Add($childId)
                $pending.Enqueue($childId)
            }
        }
    }

    for ($index = $descendants.Count - 1; $index -ge 0; $index--) {
        $childId = $descendants[$index]
        $child = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $childId" -ErrorAction SilentlyContinue
        if ($child -and $parentById.ContainsKey($childId) -and [int]$child.ParentProcessId -eq [int]$parentById[$childId]) {
            Stop-Process -Id $childId -Force -ErrorAction SilentlyContinue
        }
    }
    Stop-Process -Id $RootProcessId -Force -ErrorAction SilentlyContinue
}

function Wait-ForVoicePortRelease {
    $deadline = (Get-Date).AddSeconds(10)
    while ((Get-Date) -lt $deadline) {
        $listener = Get-NetTCPConnection -LocalPort $ServerPort -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $listener) { return }
        Start-Sleep -Milliseconds 250
    }
    $listener = Get-NetTCPConnection -LocalPort $ServerPort -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($listener) {
        throw "El puerto $ServerPort sigue ocupado por el PID $($listener.OwningProcess); no iniciaré otra instancia."
    }
}

function Open-LocalPage {
    if ($NoBrowser) {
        Write-Host "Inicio en modo de prueba; no abrire el navegador. URL local: $Url"
        return
    }
    try {
        Start-Process $Url
    } catch {
        Write-Warning "No pude abrir el navegador automaticamente. Abre $Url manualmente."
    }
}

if ($Stop) {
    $managed = Get-ManagedServerProcess
    if (-not $managed) {
        Write-Host 'No hay una instancia iniciada por este script.'
        exit 0
    }

    $rootPid = [int]$managed.ProcessId
    Stop-VoiceServerTree -RootProcessId $rootPid
    if (Test-Path -LiteralPath $PidFile) {
        Remove-Item -LiteralPath $PidFile -Force
    }
    Write-Host 'Servidor de voz detenido.'
    exit 0
}

if (-not (Test-Path -LiteralPath $PythonExe)) {
    throw "No encuentro el entorno virtual: $PythonExe"
}
if (-not (Test-Path -LiteralPath $AppPath)) {
    throw "No encuentro la aplicacion: $AppPath"
}

$requiredModelFiles = @(
    've.pt',
    't3_es_mx_latam.safetensors',
    's3gen_v3.pt',
    'grapheme_mtl_merged_expanded_v1.json',
    'conds.pt'
)
foreach ($file in $requiredModelFiles) {
    if (-not (Test-Path -LiteralPath (Join-Path $ModelDir $file))) {
        throw "Falta el archivo local del modelo: $(Join-Path $ModelDir $file)"
    }
}

$managed = Get-ManagedServerProcess
if ($managed) {
    $currentBuild = $false
    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
        if ($response.StatusCode -eq 200 -and $response.Content -match 'Voz local') {
            $currentBuild = -not (Test-CodeIsNewerThanServer $managed)
        }
        if ($currentBuild) {
            Write-Host "La interfaz ya esta activa en $Url"
            Open-LocalPage
            exit 0
        }
    } catch {
        Write-Warning 'La instancia registrada no responde; la reiniciare para evitar abrir una version antigua.'
    }

    if (-not $currentBuild) {
        Write-Host 'El codigo de la aplicacion es posterior al servidor activo; reiniciando la interfaz.' -ForegroundColor Yellow
        Stop-VoiceServerTree -RootProcessId ([int]$managed.ProcessId)
        if (Test-Path -LiteralPath $PidFile) {
            Remove-Item -LiteralPath $PidFile -Force
        }
        Wait-ForVoicePortRelease
    }
} else {
    $listener = Get-NetTCPConnection -LocalPort $ServerPort -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($listener) {
        try {
            $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 3
            if ($response.StatusCode -eq 200 -and $response.Content -match 'Voz local') {
                $listenerProcess = Get-CimInstance -ClassName Win32_Process -Filter "ProcessId = $($listener.OwningProcess)" -ErrorAction SilentlyContinue
                if (-not (Test-CodeIsNewerThanServer $listenerProcess)) {
                    Write-Host "La interfaz local ya responde en $Url; no iniciando una segunda instancia."
                    Open-LocalPage
                    exit 0
                }
                if (-not $listenerProcess -or
                    $listenerProcess.ExecutablePath -notmatch '\\python(?:\d+)?\.exe$' -or
                    $listenerProcess.CommandLine -notlike "*$AppPath*") {
                    throw "El puerto $ServerPort sirve contenido antiguo, pero no pude confirmar que pertenezca a esta aplicación. No detendré el proceso PID $($listener.OwningProcess)."
                }

                Write-Host 'La interfaz activa usa código anterior; reiniciando solo el proceso de Voz local.' -ForegroundColor Yellow
                Stop-VoiceServerTree -RootProcessId ([int]$listener.OwningProcess)
                Wait-ForVoicePortRelease
            } else {
                throw "El puerto $ServerPort está ocupado por una aplicación que no parece Voz local. No iniciaré ni detendré procesos."
            }
        } catch {
            if ($_.Exception.Message -like "El puerto $ServerPort*") { throw }
            throw "No pude validar de forma segura la interfaz que ocupa el puerto $ServerPort`: $($_.Exception.Message)"
        }
    }
}

& (Join-Path (Split-Path -Parent $PSScriptRoot) 'guard_model.ps1') -Target 'tts' -Python $PythonExe

$stamp = Get-Date -Format 'yyyyMMdd_HHmmss'
$stdoutLog = Join-Path $CacheDir "voz-tts-$stamp.stdout.log"
$stderrLog = Join-Path $CacheDir "voz-tts-$stamp.stderr.log"
$arguments = @('-B', "`"$AppPath`"")
# Sin navegador no hay latido: el servidor debe quedarse activo hasta -Stop.
if ($NoBrowser) {
    $env:VOZ_STOP_ON_BROWSER_CLOSE = '0'
} else {
    $env:VOZ_STOP_ON_BROWSER_CLOSE = '1'
}
$server = Start-Process `
    -FilePath $PythonExe `
    -ArgumentList $arguments `
    -WorkingDirectory $ProjectDir `
    -PassThru `
    -WindowStyle Hidden `
    -RedirectStandardOutput $stdoutLog `
    -RedirectStandardError $stderrLog

[System.IO.File]::WriteAllText($PidFile, [string]$server.Id, [System.Text.Encoding]::ASCII)

# Abrir el navegador salvo en modo de prueba (-NoBrowser).
Write-Host "Iniciando el servidor de voz..." -ForegroundColor Cyan
Write-Host "PID del servidor: $($server.Id)" -ForegroundColor Yellow
Open-LocalPage

# Esperar a que el servidor esté listo (máximo 45 segundos) y mantener vivito
$ready = $false
$deadline = (Get-Date).AddSeconds(45)
while ((Get-Date) -lt $deadline -and -not $server.HasExited) {
    try {
        $response = Invoke-WebRequest -Uri $Url -UseBasicParsing -TimeoutSec 2
        if ($response.StatusCode -eq 200 -and $response.Content -match 'Voz local') {
            $ready = $true
            break
        }
    } catch {
        # No listo todavía
    }
    Start-Sleep -Milliseconds 500
}

if ($ready) {
    Write-Host "¡Interfaz lista en $Url!" -ForegroundColor Green
    Write-Host "Para detener: .\iniciar_voz.ps1 -Stop" -ForegroundColor Yellow
} else {
    if (-not $server.HasExited) {
        Stop-Process -Id $server.Id -Force
    }
    if (Test-Path -LiteralPath $PidFile) {
        Remove-Item -LiteralPath $PidFile -Force
    }
    Write-Host "Error: El servidor no respondio. Revisa los logs en $CacheDir" -ForegroundColor Red
}