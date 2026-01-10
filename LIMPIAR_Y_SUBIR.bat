@echo off
REM ============================================================================
REM LIMPIEZA Y SUBIDA FORZADA AL REPOSITORIO
REM ============================================================================

echo.
echo ======================================================================
echo   LIMPIEZA Y SUBIDA DE REPOSITORIO
echo ======================================================================
echo.

echo [1/5] Agregando .gitignore actualizado...
git add .gitignore

echo [2/5] Agregando archivos del proyecto...
git add *.md *.bat *.ps1 *.py *.json *.sh
git add app_config.py main.py
git add ui/ transcribe/

echo [3/5] Creando commit...
git commit -m "chore: limpieza del repositorio - remover archivos generados"

echo [4/5] Forzando push (sobreescribir historial remoto)...
git push --force

echo.
echo ======================================================================
echo   REPOSITORIO LIMPIO Y ACTUALIZADO
echo ======================================================================
echo.
pause
