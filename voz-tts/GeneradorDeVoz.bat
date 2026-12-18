@echo off
setlocal
title Voz TTS local - Chatterbox LatAm

cd /d "%~dp0"
if errorlevel 1 goto failed

echo.
echo Iniciando Chatterbox en esta ventana.
echo Deja esta consola abierta mientras uses la aplicacion.
echo Cierra esta ventana manualmente para detener el servidor.
echo.

powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0GeneradorDeVoz.ps1" -Foreground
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
