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
    Write-Host "[OK] $Name" -ForegroundColor Green
}

function Invoke-CheckedCommand {
    param(
        [string]$Name,
        [scriptblock]$Command
    )
    & $Command
    $CommandExitCode = $LASTEXITCODE
    if ($null -ne $CommandExitCode -and $CommandExitCode -ne 0) {
        throw "Falló el comando '$Name' (código $CommandExitCode)."
    }
}

$Fail = 0
try {
    Invoke-Step 'Preflight qwen4-lab' {
        Invoke-CheckedCommand 'preflight qwen4-lab' {
            & (Join-Path $RootDir 'qwen4-lab\preflight.ps1')
        }
    }

    $VisionPython = Join-Path $MachinePaths.venv_video_vision 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $VisionPython)) {
        $VisionPython = 'python'
    }
    Invoke-Step 'Pruebas video-vision' {
        Set-Location (Join-Path $RootDir 'video-vision')
        Invoke-CheckedCommand 'pruebas video-vision' {
            & $VisionPython -B -m unittest discover -s tests -p 'test_*.py' -v
        }
    }

    $Python311 = Join-Path $MachinePaths.venv_voz_tts 'Scripts\python.exe'
    if (-not (Test-Path -LiteralPath $Python311)) {
        $Python311 = 'python'
    }
    Invoke-Step 'Pruebas proxy qwen4-lab' {
        Set-Location (Join-Path $RootDir 'qwen4-lab')
        Invoke-CheckedCommand 'pruebas proxy qwen4-lab' {
            & $Python311 -B -m unittest discover -s . -p 'test_*.py' -v
        }
    }

    Invoke-Step 'Pruebas voz-tts' {
        Set-Location (Join-Path $RootDir 'voz-tts')
        Invoke-CheckedCommand 'pruebas voz-tts' {
            & $Python311 -B -m unittest -v test_voz_config.py test_narration.py test_render_pipeline.py test_batch_tts.py
        }
    }

    Invoke-Step 'Compilación Python global' {
        Set-Location $RootDir
        $PyFiles = @(
            Get-ChildItem -LiteralPath (Join-Path $RootDir 'estudio-manga') -Filter '*.py' -Recurse -File
            Get-ChildItem -LiteralPath (Join-Path $RootDir 'estudio-video') -Filter '*.py' -Recurse -File
            Get-ChildItem -LiteralPath (Join-Path $RootDir 'compartido') -Filter '*.py' -Recurse -File
        )
        foreach ($File in $PyFiles) {
            Invoke-CheckedCommand "compilación de $($File.FullName)" {
                & $Python311 -m py_compile $File.FullName
            }
        }
    }

    Invoke-Step 'Pruebas utilidades compartidas' {
        Set-Location $RootDir
        Invoke-CheckedCommand 'pruebas utilidades compartidas' {
            & $Python311 -B -m unittest -v test_compartido.py
        }
    }

    $RuffPath = $null
    $RuffCommand = Get-Command 'ruff' -ErrorAction SilentlyContinue
    if ($null -ne $RuffCommand) {
        $RuffPath = $RuffCommand.Source
    }
    if (-not $RuffPath) {
        $RuffCandidate = Join-Path $MachinePaths.venv_voz_tts 'Scripts\ruff.exe'
        if (Test-Path -LiteralPath $RuffCandidate) {
            $RuffPath = $RuffCandidate
        }
    }
    if ($RuffPath) {
        Invoke-Step 'Lint Python (ruff)' {
            Set-Location $RootDir
            Invoke-CheckedCommand 'ruff check' {
                & $RuffPath check .
            }
        }
    } else {
        Write-Host "`n[AVISO] ruff no instalado; omitiendo lint Python. Instala con: python -m pip install -r requirements-dev.txt" -ForegroundColor Yellow
    }

    Invoke-Step 'Smoke estudio-manga' {
        Set-Location $RootDir
        Invoke-CheckedCommand 'pruebas estudio-manga' {
            & $Python311 -B -m unittest -v estudio-manga/test_plan2.py
        }
        Invoke-CheckedCommand 'ayuda fusionar_guion' {
            & $Python311 -B (Join-Path $RootDir 'estudio-manga\herramientas\fusionar_guion.py') --help
        }
        Invoke-CheckedCommand 'ayuda pipeline render' {
            & $Python311 -B (Join-Path $RootDir 'estudio-manga\pipeline\render.py') --help
        }
    }

    Invoke-Step 'Smoke estudio-video' {
        Set-Location $RootDir
        Invoke-CheckedCommand 'pruebas estudio-video' {
            & $Python311 -B -m unittest -v estudio-video/test_plan2.py
        }
        Set-Location (Join-Path $RootDir 'estudio-video\generador')
        Invoke-CheckedCommand 'validación de historia estudio-video' {
            & $Python311 -B generar.py --historia historia.json --validar
        }
        $SmokeOutput = Join-Path $env:TEMP ("estudio-video-smoke-{0}.py" -f [guid]::NewGuid().ToString('N'))
        try {
            Invoke-CheckedCommand 'generación de escena estudio-video' {
                & $Python311 -B generar.py --historia historia.json --salida $SmokeOutput
            }
            if (-not (Test-Path -LiteralPath $SmokeOutput)) {
                throw "No se creó escena.py de smoke"
            }
        } finally {
            if (Test-Path -LiteralPath $SmokeOutput) {
                Remove-Item -LiteralPath $SmokeOutput -Force
            }
        }
    }

    Invoke-Step 'Pruebas estudio-remotion' {
        Set-Location $RootDir
        Invoke-CheckedCommand 'pruebas puente Remotion' {
            & $Python311 -B -m unittest -v estudio-remotion/test_puente.py
        }
    }

    Invoke-Step 'Lint y tipos Remotion' {
        Set-Location (Join-Path $RootDir 'estudio-remotion')
        Invoke-CheckedCommand 'npm run lint' {
            cmd /c "npm run lint 2>&1"
        }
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
