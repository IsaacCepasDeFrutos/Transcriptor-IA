@echo off
REM ============================================================================
REM TRANSCRIPTOR IA - EJECUTAR APLICACION
REM Ejecuta la aplicacion compilada o desde codigo fuente
REM ============================================================================

title Transcriptor IA

REM Verificar si existe el ejecutable compilado
if exist "dist\TranscriptorIA\TranscriptorIA.exe" (
    echo Ejecutando Transcriptor IA...
    start "" "dist\TranscriptorIA\TranscriptorIA.exe"
    exit
)

REM Si no existe el ejecutable, intentar ejecutar desde codigo fuente
if exist "venv\Scripts\activate.bat" (
    echo No se encontro el ejecutable. Ejecutando desde codigo fuente...
    call venv\Scripts\activate.bat
    python main.py
    exit
)

REM Si no hay nada instalado, mostrar error
echo.
echo ======================================================================
echo   ERROR: APLICACION NO INSTALADA
echo ======================================================================
echo.
echo   La aplicacion no esta instalada. Por favor ejecuta:
echo   - INSTALAR.bat (para instalar y compilar automaticamente)
echo   - O install.ps1 (para instalar manualmente)
echo.
pause
