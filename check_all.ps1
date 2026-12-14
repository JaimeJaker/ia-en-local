$ErrorActionPreference = 'Stop'
$RootDir = $PSScriptRoot

. (Join-Path $RootDir 'paths.ps1')

function Invoke-Step {
    param(
        [string]$Name,
        [scriptblock]$Action
    )
    Write-Host "`n=== $Name ===" -ForegroundColor Cyan
    & $Action
    if ($LASTEXITCODE -ne 0 -and $null -ne $LASTEXITCODE) {
        throw "Falló el paso: $Name"
    }
    Write-Host "[OK] $Name" -ForegroundColor Green
}

$Fail = 0
try {
    Invoke-Step 'Preflight qwen4-lab' {
        & (Join-Path $RootDir 'qwen4-lab\preflight.ps1')
    }

    $VisionPython = Join-Path $MachinePaths.venv_video_vision 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $VisionPython)) {
        $VisionPython = 'python'
    }
    Invoke-Step 'Pruebas video-vision' {
        Set-Location (Join-Path $RootDir 'video-vision')
        & $VisionPython -B -m unittest discover -s tests -p 'test_*.py' -v
    }

    $Python311 = Join-Path $MachinePaths.venv_voz_tts 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $Python311)) {
        $Python311 = 'python'
    }
    Invoke-Step 'Pruebas proxy qwen4-lab' {
        Set-Location (Join-Path $RootDir 'qwen4-lab')
        & $Python311 -B -m unittest discover -s . -p 'test_*.py' -v
    }

    Invoke-Step 'Pruebas voz-tts' {
        Set-Location (Join-Path $RootDir 'voz-tts')
        & $Python311 -B -m unittest -v test_narration.py test_render_pipeline.py test_batch_tts.py
    }

    Invoke-Step 'Compilación Python global' {
        Set-Location $RootDir
        $PyFiles = @(
            Get-ChildItem -LiteralPath (Join-Path $RootDir 'estudio-manga') -Filter '*.py' -Recurse -File
            Get-ChildItem -LiteralPath (Join-Path $RootDir 'estudio-video') -Filter '*.py' -Recurse -File
            Get-ChildItem -LiteralPath (Join-Path $RootDir 'compartido') -Filter '*.py' -Recurse -File
        )
        foreach ($File in $PyFiles) {
            & $Python311 -m py_compile $File.FullName
        }
    }

    Invoke-Step 'Smoke estudio-manga' {
        Set-Location $RootDir
        & $Python311 -B -m unittest -v estudio-manga/test_plan2.py
        & $Python311 -B (Join-Path $RootDir 'estudio-manga\herramientas\fusionar_guion.py') --help
        & $Python311 -B (Join-Path $RootDir 'estudio-manga\pipeline\render.py') --help
    }

    Invoke-Step 'Smoke estudio-video' {
        Set-Location (Join-Path $RootDir 'estudio-video\generador')
        & $Python311 -B generar.py --historia historia.json --validar
        $SmokeOutput = Join-Path $env:TEMP 'estudio-video-plan3-escena.py'
        & $Python311 -B generar.py --historia historia.json --salida $SmokeOutput
        if (-not (Test-Path -LiteralPath $SmokeOutput)) {
            throw "No se creó escena.py de smoke"
        }
        Remove-Item -LiteralPath $SmokeOutput -Force
    }
} catch {
    $Fail = 1
    Write-Host "`n[FAIL] $($_.Exception.Message)" -ForegroundColor Red
}

Set-Location $RootDir
if ($Fail -ne 0) {
    exit 1
}
Write-Host "`n=== Check all OK ===" -ForegroundColor Green
exit 0
