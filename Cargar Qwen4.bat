@echo off
setlocal
title Qwen4 local - llama.cpp

cd /d "%~dp0"
if errorlevel 1 goto failed

set "START_SCRIPT=%~dp0qwen4-lab\start_qwen_console.ps1"
if not exist "%START_SCRIPT%" (
    echo No encuentro el lanzador:
    echo %START_SCRIPT%
    goto failed
)

echo Iniciando el proxy de OpenCode y Qwen4 con el perfil long de 128k.
echo.

powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%START_SCRIPT%"
set "EXIT_CODE=%ERRORLEVEL%"

echo.
echo Qwen4 y su proxy se detuvieron con codigo %EXIT_CODE%.
pause
exit /b %EXIT_CODE%

:failed
echo.
echo No se pudo iniciar Qwen4.
pause
exit /b 1
