# ==============================================================================
# LIMPIEZA DE REPOSITORIO GIT - Transcriptor IA
# ==============================================================================
# Este script elimina del historial de Git los archivos que no deben estar
# versionados según el .gitignore actualizado
# ==============================================================================

Write-Host "`n============================================" -ForegroundColor Cyan
Write-Host "  LIMPIEZA DE REPOSITORIO GIT" -ForegroundColor Cyan
Write-Host "============================================`n" -ForegroundColor Cyan

Write-Host "Los siguientes archivos/carpetas seran removidos del control de versiones:" -ForegroundColor Yellow
Write-Host ""
Write-Host "  [CARPETAS]" -ForegroundColor Green
Write-Host "    - ffmpeg/ (binarios, se descargan automaticamente)" -ForegroundColor White
Write-Host "    - venv/ (entorno virtual, se crea con install.ps1)" -ForegroundColor White
Write-Host "    - dist/ (compilacion, se genera con -Compile)" -ForegroundColor White
Write-Host "    - build/ (temporales de compilacion)" -ForegroundColor White
Write-Host "    - __pycache__/ (cache de Python)" -ForegroundColor White
Write-Host ""
Write-Host "  [ARCHIVOS]" -ForegroundColor Green
Write-Host "    - *.log (logs de instalacion/compilacion)" -ForegroundColor White
Write-Host "    - user_config.json (configuracion del usuario)" -ForegroundColor White
Write-Host "    - Transcriptor IA.lnk (acceso directo generado)" -ForegroundColor White
Write-Host "    - TranscriptorIA.spec (spec de PyInstaller)" -ForegroundColor White
Write-Host "    - compile_deprecated.ps1 (script obsoleto)" -ForegroundColor White
Write-Host "    - README_OLD.md, README_PROYECTO.md, README_COMPILACION.md (docs viejas)" -ForegroundColor White
Write-Host "    - test_paths.py (archivo de test)" -ForegroundColor White
Write-Host "    - .env (variables de entorno)" -ForegroundColor White
Write-Host ""

$confirm = Read-Host "Deseas continuar? (S/N)"
if ($confirm -ne "S" -and $confirm -ne "s") {
    Write-Host "`nOperacion cancelada." -ForegroundColor Yellow
    exit
}

Write-Host "`nRemoviendo archivos del control de versiones...`n" -ForegroundColor Yellow

# Remover carpetas
$folders = @("ffmpeg/", "venv/", "dist/", "build/", "__pycache__/")
foreach ($folder in $folders) {
    if (Test-Path $folder) {
        Write-Host "  Removiendo: $folder" -ForegroundColor Cyan
        git rm --cached -r $folder 2>$null
    }
}

# Remover archivos individuales
$files = @(
    "*.log",
    "user_config.json",
    "Transcriptor IA.lnk",
    "TranscriptorIA.spec",
    "compile_deprecated.ps1",
    "README_OLD.md",
    "README_PROYECTO.md",
    "README_COMPILACION.md",
    "test_paths.py",
    ".env"
)

foreach ($file in $files) {
    if (Test-Path $file) {
        Write-Host "  Removiendo: $file" -ForegroundColor Cyan
        git rm --cached $file 2>$null
    }
}

Write-Host "`n============================================" -ForegroundColor Green
Write-Host "  ARCHIVOS REMOVIDOS EXITOSAMENTE" -ForegroundColor Green
Write-Host "============================================`n" -ForegroundColor Green

Write-Host "Siguiente paso:" -ForegroundColor Yellow
Write-Host "  1. Revisa los cambios: " -ForegroundColor White -NoNewline
Write-Host "git status" -ForegroundColor Cyan
Write-Host "  2. Haz commit: " -ForegroundColor White -NoNewline
Write-Host "git commit -m 'chore: limpiar archivos que no deben estar en git'" -ForegroundColor Cyan
Write-Host "  3. Sube cambios: " -ForegroundColor White -NoNewline
Write-Host "git push" -ForegroundColor Cyan
Write-Host ""
