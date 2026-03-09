@echo off
REM ============================================================================
REM TRANSCRIPTOR IA - INSTALADOR AUTOMATICO CON UN CLICK
REM Instala, configura y compila la aplicacion automaticamente
REM ============================================================================

title Transcriptor IA - Instalador Automatico

echo.
echo ======================================================================
echo   TRANSCRIPTOR IA - INSTALADOR AUTOMATICO
echo   Instalando, configurando y compilando...
echo ======================================================================
echo.

echo [PASO 1/2] Cerrando cualquier instancia anterior...
taskkill /F /IM TranscriptorIA.exe >nul 2>&1

echo [PASO 2/2] Instalando y compilando...
echo.

REM Verificar que existe install.ps1
if not exist "install.ps1" (
    echo [ERROR] No se encontro install.ps1
    echo.
    pause
    exit /b 1
)

REM Ejecutar instalacion y compilacion automatica
echo [INFO] Iniciando instalacion automatica...
echo.

PowerShell -NoProfile -ExecutionPolicy Bypass -Command "& {.\install.ps1 -Compile; exit $LASTEXITCODE}"

REM Verificar si la instalacion fue exitosa
if %ERRORLEVEL% NEQ 0 (
    echo.
    echo ======================================================================
    echo   ERROR EN LA INSTALACION
    echo ======================================================================
    echo   Revisa el archivo install.log para mas detalles
    echo.
    pause
    exit /b 1
)

REM Verificar si el ejecutable existe
if not exist "dist\TranscriptorIA\TranscriptorIA.exe" (
    echo.
    echo ======================================================================
    echo   ERROR: EJECUTABLE NO ENCONTRADO
    echo ======================================================================
    echo   La compilacion fallo. Revisa install.log para detalles.
    echo.
    pause
    exit /b 1
)

echo.
echo ======================================================================
echo   INSTALACION COMPLETADA CON EXITO
echo ======================================================================
echo.
echo   Para ejecutar la aplicacion:
echo   - Doble click en "Transcriptor IA.lnk"
echo   - O ejecuta: dist\TranscriptorIA\TranscriptorIA.exe
echo.
echo ======================================================================
echo.

pause
