@echo off
setlocal
title Qwen4 local - estado y velocidad
cd /d "%~dp0"
if errorlevel 1 goto failed

set "MONITOR=%~dp0qwen4-lab\estado_modelo.py"
if not exist "%MONITOR%" (
    echo No encuentro el monitor:
    echo %MONITOR%
    goto failed
)

where python >nul 2>nul
if errorlevel 1 (
    echo No encuentro Python en el PATH.
    goto failed
)

echo Abriendo el monitor de Qwen4 en tiempo real.
echo Si el modelo aun no esta cargado, abre OpenCode o "Cargar Qwen4.bat".
echo Pulsa Ctrl+C para cerrar el monitor (no detiene el modelo).
echo.
python -B "%MONITOR%" --seguir %*
set "EXIT_CODE=%ERRORLEVEL%"
echo.
pause
exit /b %EXIT_CODE%

:failed
echo.
pause
exit /b 1
