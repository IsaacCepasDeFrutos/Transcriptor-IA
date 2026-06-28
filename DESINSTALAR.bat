@echo off
REM ============================================================================
REM TRANSCRIPTOR IA - DESINSTALADOR AUTOMATICO CON UN CLICK
REM Ejecuta uninstall.ps1 para limpiar entorno, compilados y configuracion
REM ============================================================================

title Transcriptor IA - Desinstalador Automatico

echo.
echo ======================================================================
echo   TRANSCRIPTOR IA - DESINSTALADOR AUTOMATICO
echo   Limpiando instalacion y configuracion...
echo ======================================================================
echo.

REM Verificar que existe uninstall.ps1
if not exist "uninstall.ps1" (
    echo [ERROR] No se encontro uninstall.ps1
    echo.
    pause
    exit /b 1
)

echo [INFO] Iniciando desinstalacion...
echo.

PowerShell -NoProfile -ExecutionPolicy Bypass -Command "& { .\uninstall.ps1; exit $LASTEXITCODE }"

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo ======================================================================
    echo   DESINSTALACION COMPLETADA CON ADVERTENCIAS/ERRORES
    echo ======================================================================
    echo   Revisa uninstall.log para mas detalles
    echo.
    pause
    exit /b 1
)

echo.
echo ======================================================================
echo   DESINSTALACION COMPLETADA CON EXITO
echo ======================================================================
echo.
pause
