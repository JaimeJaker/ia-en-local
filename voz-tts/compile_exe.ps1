$ErrorActionPreference = 'Stop'

$ProjectDir = 'F:\IA en local\voz-tts'
$CsPath = Join-Path $ProjectDir 'GeneradorDeVoz.cs'
$ExePath = Join-Path $ProjectDir 'GeneradorDeVoz.exe'
$CscPath = 'C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe'

# Asegurar que el archivo C# tiene UTF-8 BOM
$csContent = Get-Content -Raw -Path $CsPath -Encoding UTF8
[System.IO.File]::WriteAllText($CsPath, $csContent, [System.Text.Encoding]::UTF8)

Write-Host "Compilando GeneradorDeVoz.exe..." -ForegroundColor Cyan

# Compilar
& $CscPath /nologo /target:winexe `
    /win32icon:"$ProjectDir\icono_voz.ico" `
    /out:$ExePath `
    /r:System.dll /r:System.Windows.Forms.dll `
    $CsPath

if ($LASTEXITCODE -eq 0) {
    Write-Host "Compilacion exitosa: $ExePath" -ForegroundColor Green
} else {
    Write-Host "Error en compilacion. Codigo: $LASTEXITCODE" -ForegroundColor Red
}