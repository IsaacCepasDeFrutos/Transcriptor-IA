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

PowerShell -NoProfile -ExecutionPolicy Bypass -Command "& {.\install.ps1 -Compile}"

REM Verificar si la compilacion fue exitosa
if %ERRORLEVEL% EQU 0 (
    echo.
    echo ======================================================================
    echo   CREANDO ACCESO DIRECTO...
    echo ======================================================================
    echo.
    
    REM Crear acceso directo en la raiz del proyecto
    PowerShell -NoProfile -ExecutionPolicy Bypass -Command "& { $WshShell = New-Object -comObject WScript.Shell; $Shortcut = $WshShell.CreateShortcut('%CD%\Transcriptor IA.lnk'); $Shortcut.TargetPath = '%CD%\dist\TranscriptorIA\TranscriptorIA.exe'; $Shortcut.WorkingDirectory = '%CD%\dist\TranscriptorIA'; $Shortcut.Description = 'Transcriptor IA - Transcripcion de Audio y Video'; $Shortcut.Save() }"
    
    if exist "Transcriptor IA.lnk" (
        echo [SUCCESS] Acceso directo creado: Transcriptor IA.lnk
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
) else (
    echo.
    echo ======================================================================
    echo   ERROR EN LA INSTALACION
    echo ======================================================================
    echo   Revisa el archivo install.log para mas detalles
    echo.
)

pause
