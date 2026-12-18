# Script para crear el acceso directo en el escritorio
$desktopPath = [Environment]::GetFolderPath('Desktop')
$targetPath = Join-Path $desktopPath 'Generador de Voz.lnk'

$WshShell = New-Object -ComObject WScript.Shell
$shortcut = $WshShell.CreateShortcut($targetPath)

$shortcut.TargetPath = 'cmd.exe'
$shortcut.Arguments = '/c ""' + (Join-Path $PSScriptRoot 'GeneradorDeVoz.bat') + '""'
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.WindowStyle = 1  # Ventana normal
$shortcut.IconLocation = (Join-Path $PSScriptRoot 'icono_voz.ico') + ',0'

$shortcut.Save()
Write-Host 'Acceso directo creado en el escritorio: Generador de Voz.lnk'