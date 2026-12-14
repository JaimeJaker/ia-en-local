@echo off
setlocal
title Voz TTS local - Chatterbox LatAm

cd /d "%~dp0"
if errorlevel 1 goto failed

set "PYTHON=C:\llm\envs\voz-tts\Scripts\python.exe"
set "APP=%~dp0app.py"
set "CACHE=C:\llm\cache"
set "HF_HOME=%CACHE%"
set "TORCH_HOME=%CACHE%"
set "PIP_CACHE_DIR=%CACHE%"
set "HF_HUB_OFFLINE=1"
set "TRANSFORMERS_OFFLINE=1"
set "VOZ_STOP_ON_BROWSER_CLOSE=0"
set "VOZ_SOLO_UI="
set "VOZ_OPEN_BROWSER=1"

if not exist "%PYTHON%" (
    echo No encuentro el entorno de Python:
    echo %PYTHON%
    goto failed
)
if not exist "%APP%" (
    echo No encuentro la aplicacion:
    echo %APP%
    goto failed
)

echo Cerrando una instancia anterior administrada, si existe...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0iniciar_voz.ps1" -Stop
if errorlevel 1 goto failed

powershell -NoProfile -Command "$until=(Get-Date).AddSeconds(10); while ((Get-Date) -lt $until -and (Get-NetTCPConnection -LocalPort 7860 -State Listen -ErrorAction SilentlyContinue)) { Start-Sleep -Milliseconds 250 }; if (Get-NetTCPConnection -LocalPort 7860 -State Listen -ErrorAction SilentlyContinue) { exit 1 }"
if errorlevel 1 (
    echo El puerto 7860 sigue ocupado por otra instancia. No inicie el servidor duplicado.
    goto failed
)

echo.
echo Iniciando Chatterbox en esta ventana.
echo Deja esta consola abierta mientras uses la aplicacion.
echo Cierra esta ventana manualmente para detener el servidor.
echo La interfaz se abrira en http://127.0.0.1:7860
echo.

"%PYTHON%" -u -B "%APP%"
set "APP_EXIT_CODE=%ERRORLEVEL%"

echo.
echo El servidor se ha detenido con codigo %APP_EXIT_CODE%.
pause
exit /b %APP_EXIT_CODE%

:failed
echo.
echo No se pudo iniciar Voz TTS local.
pause
exit /b 1
