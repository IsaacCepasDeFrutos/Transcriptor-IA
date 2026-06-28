# uninstall.ps1 - Desinstalador completo para Transcriptor IA
# Elimina entorno virtual, dependencias, configuracion y archivos temporales

#Requires -Version 5.1

$ErrorActionPreference = "Continue"  # No detener en errores menores

# Variables globales
$script:LogFile = "$PSScriptRoot\uninstall.log"
$script:UninstallStartTime = Get-Date
$script:ItemsRemoved = @()
$script:ItemsFailed = @()

# --------------------------------------------------
# FUNCIONES DE LOGGING
# --------------------------------------------------

function Write-Log {
    param(
        [string]$Message,
        [ValidateSet('INFO', 'WARN', 'ERROR', 'SUCCESS')]
        [string]$Level = 'INFO'
    )
    
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $color = switch ($Level) {
        'INFO'    { 'Cyan' }
        'WARN'    { 'Yellow' }
        'ERROR'   { 'Red' }
        'SUCCESS' { 'Green' }
    }
    
    $logMessage = "[$timestamp][$Level] $Message"
    Write-Host $logMessage -ForegroundColor $color
    Add-Content -Path $script:LogFile -Value $logMessage -ErrorAction SilentlyContinue
}

function Write-Section {
    param([string]$Title)
    
    Write-Host "`n" -NoNewline
    Write-Host ("=" * 70) -ForegroundColor Magenta
    Write-Host "  $Title" -ForegroundColor Magenta
    Write-Host ("=" * 70) -ForegroundColor Magenta
    Write-Log $Title
}

# --------------------------------------------------
# FUNCIONES DE DESINSTALACION
# --------------------------------------------------

function Remove-VirtualEnvironment {
    Write-Section "ELIMINANDO ENTORNO VIRTUAL"
    
    $venvPath = "$PSScriptRoot\venv"
    
    if (Test-Path $venvPath) {
        Write-Log "Encontrado entorno virtual: $venvPath"
        
        # Desactivar si esta activo
        if ($env:VIRTUAL_ENV) {
            Write-Log "Desactivando entorno virtual..."
            try {
                deactivate 2>$null
            } catch {
                # Ignorar errores de desactivacion
            }
        }
        
        try {
            Write-Log "Eliminando carpeta venv..."
            Remove-Item -Path $venvPath -Recurse -Force -ErrorAction Stop
            Start-Sleep -Seconds 1
            
            if (-not (Test-Path $venvPath)) {
                Write-Log "Entorno virtual eliminado correctamente" -Level SUCCESS
                $script:ItemsRemoved += "Entorno virtual (venv/)"
            } else {
                throw "La carpeta aun existe"
            }
            
        } catch {
            Write-Log "Error al eliminar con PowerShell. Intentando con CMD..." -Level WARN
            try {
                cmd /c "rmdir /s /q `"$venvPath`"" 2>$null
                Start-Sleep -Seconds 2
                
                if (-not (Test-Path $venvPath)) {
                    Write-Log "Entorno virtual eliminado con CMD" -Level SUCCESS
                    $script:ItemsRemoved += "Entorno virtual (venv/)"
                } else {
                    throw "No se pudo eliminar"
                }
            } catch {
                Write-Log "No se pudo eliminar el entorno virtual: $($_.Exception.Message)" -Level ERROR
                $script:ItemsFailed += "Entorno virtual (venv/)"
            }
        }
    } else {
        Write-Log "No se encontro entorno virtual"
    }
}

function Remove-FFmpeg {
    Write-Section "ELIMINANDO FFMPEG LOCAL"
    
    $ffmpegPath = "$PSScriptRoot\ffmpeg"
    
    if (Test-Path $ffmpegPath) {
        Write-Log "Encontrado FFmpeg local: $ffmpegPath"
        
        try {
            $size = (Get-ChildItem -Path $ffmpegPath -Recurse -File | 
                    Measure-Object -Property Length -Sum).Sum / 1MB
            Write-Log "Tamano: $([math]::Round($size, 2)) MB"
            
            Remove-Item -Path $ffmpegPath -Recurse -Force -ErrorAction Stop
            Start-Sleep -Seconds 1
            
            if (-not (Test-Path $ffmpegPath)) {
                Write-Log "FFmpeg eliminado correctamente" -Level SUCCESS
                $script:ItemsRemoved += "FFmpeg local (ffmpeg/)"
            } else {
                throw "La carpeta aun existe"
            }
            
        } catch {
            Write-Log "Error al eliminar FFmpeg: $($_.Exception.Message)" -Level ERROR
            $script:ItemsFailed += "FFmpeg local (ffmpeg/)"
        }
    } else {
        Write-Log "No se encontro FFmpeg local"
    }
}

function Remove-ConfigurationFiles {
    Write-Section "ELIMINANDO ARCHIVOS DE CONFIGURACION"
    
    $configFiles = @(
        "$PSScriptRoot\.env",
        "$PSScriptRoot\user_config.json"
    )
    
    $removedCount = 0
    
    foreach ($file in $configFiles) {
        if (Test-Path $file) {
            $fileName = Split-Path $file -Leaf
            try {
                Remove-Item -Path $file -Force -ErrorAction Stop
                Write-Log "$fileName eliminado" -Level SUCCESS
                $script:ItemsRemoved += $fileName
                $removedCount++
            } catch {
                Write-Log "Error al eliminar $fileName : $($_.Exception.Message)" -Level ERROR
                $script:ItemsFailed += $fileName
            }
        }
    }
    
    if ($removedCount -eq 0) {
        Write-Log "No se encontraron archivos de configuracion"
    }
}

function Remove-ContextMenuEntries {
    Write-Section "ELIMINANDO MENU CONTEXTUAL DE WINDOWS"

    $extensions = @(
        '.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg', '.opus', '.wma', '.aiff', '.aif',
        '.amr', '.ac3', '.mka', '.mpa', '.mp2', '.caf',
        '.mp4', '.m4v', '.mov', '.mkv', '.avi', '.wmv', '.flv', '.webm', '.mpeg', '.mpg',
        '.3gp', '.3g2', '.ts', '.m2ts', '.mts'
    )

    $removed = 0
    foreach ($ext in $extensions) {
        $menuKey = "HKCU:\Software\Classes\SystemFileAssociations\$ext\shell\TranscriptorIA"
        if (Test-Path $menuKey) {
            try {
                Remove-Item -Path $menuKey -Recurse -Force -ErrorAction Stop
                $removed++
            } catch {
                Write-Log "No se pudo eliminar entrada contextual para $ext : $($_.Exception.Message)" -Level WARN
            }
        }
    }

    if ($removed -gt 0) {
        Write-Log "Entradas de menú contextual eliminadas: $removed" -Level SUCCESS
        $script:ItemsRemoved += "Menú contextual de Windows"
    } else {
        Write-Log "No se encontraron entradas de menú contextual para eliminar"
    }
}

function Remove-BuildArtifacts {
    Write-Section "ELIMINANDO ARTEFACTOS COMPILADOS"

    $paths = @(
        "$PSScriptRoot\dist",
        "$PSScriptRoot\build",
        "$PSScriptRoot\TranscriptorIA.spec",
        "$PSScriptRoot\Transcriptor IA.lnk"
    )

    $removedCount = 0
    foreach ($p in $paths) {
        if (Test-Path $p) {
            try {
                Remove-Item -Path $p -Recurse -Force -ErrorAction Stop
                Write-Log "Eliminado: $p" -Level SUCCESS
                $removedCount++
            } catch {
                Write-Log "No se pudo eliminar $p : $($_.Exception.Message)" -Level WARN
                $script:ItemsFailed += "Artefacto: $p"
            }
        }
    }

    if ($removedCount -gt 0) {
        $script:ItemsRemoved += "Artefactos compilados ($removedCount items)"
    } else {
        Write-Log "No se encontraron artefactos compilados"
    }
}

function Remove-UserAppData {
    Write-Section "ELIMINANDO DATOS DE USUARIO (APPDATA)"

    $appDataDirs = @(
        (Join-Path $env:APPDATA "TranscriptorIA"),
        (Join-Path $env:LOCALAPPDATA "TranscriptorIA")
    )

    $removedCount = 0
    foreach ($dir in $appDataDirs) {
        if (Test-Path $dir) {
            try {
                $size = (Get-ChildItem -Path $dir -Recurse -File -ErrorAction SilentlyContinue |
                    Measure-Object -Property Length -Sum).Sum / 1MB
                Remove-Item -Path $dir -Recurse -Force -ErrorAction Stop
                Write-Log "Eliminado: $dir (~$([math]::Round($size, 2)) MB)" -Level SUCCESS
                $removedCount++
            } catch {
                Write-Log "No se pudo eliminar $dir : $($_.Exception.Message)" -Level WARN
                $script:ItemsFailed += "AppData: $dir"
            }
        }
    }

    if ($removedCount -gt 0) {
        $script:ItemsRemoved += "Datos de usuario AppData ($removedCount carpetas)"
    } else {
        Write-Log "No se encontraron datos de usuario en AppData"
    }
}

function Remove-LogFiles {
    Write-Section "ELIMINANDO LOGS"
    
    $logFiles = @(
        "$PSScriptRoot\install.log"
    )
    
    $removedCount = 0
    
    foreach ($file in $logFiles) {
        if (Test-Path $file) {
            $fileName = Split-Path $file -Leaf
            try {
                Remove-Item -Path $file -Force -ErrorAction Stop
                Write-Log "$fileName eliminado" -Level SUCCESS
                $script:ItemsRemoved += $fileName
                $removedCount++
            } catch {
                Write-Log "Error al eliminar $fileName : $($_.Exception.Message)" -Level ERROR
                $script:ItemsFailed += $fileName
            }
        }
    }
    
    if ($removedCount -eq 0) {
        Write-Log "No se encontraron archivos de log"
    }
}

function Remove-TemporaryFiles {
    Write-Section "ELIMINANDO ARCHIVOS TEMPORALES"
    
    $tempFiles = @(
        "$PSScriptRoot\temp_segment.wav"
    )
    
    $tempFolders = @(
        "$PSScriptRoot\__pycache__",
        "$PSScriptRoot\ui\__pycache__",
        "$PSScriptRoot\transcribe\__pycache__"
    )
    
    $removedCount = 0
    
    # Eliminar archivos temporales
    foreach ($file in $tempFiles) {
        if (Test-Path $file) {
            $fileName = Split-Path $file -Leaf
            try {
                Remove-Item -Path $file -Force -ErrorAction Stop
                Write-Log "$fileName eliminado"
                $removedCount++
            } catch {
                Write-Log "Error al eliminar $fileName : $($_.Exception.Message)" -Level WARN
            }
        }
    }
    
    # Eliminar carpetas __pycache__
    foreach ($folder in $tempFolders) {
        if (Test-Path $folder) {
            try {
                Remove-Item -Path $folder -Recurse -Force -ErrorAction Stop
                Write-Log "Eliminado: $folder"
                $removedCount++
            } catch {
                Write-Log "Error al eliminar $folder : $($_.Exception.Message)" -Level WARN
            }
        }
    }
    
    if ($removedCount -gt 0) {
        Write-Log "$removedCount archivos/carpetas temporales eliminados" -Level SUCCESS
        $script:ItemsRemoved += "Archivos temporales ($removedCount items)"
    } else {
        Write-Log "No se encontraron archivos temporales"
    }
}

function Remove-PipCache {
    Write-Section "LIMPIANDO CACHE DE PIP"
    
    Write-Host "Desea limpiar la cache de pip? Esto liberara espacio pero ralentizara futuras instalaciones." -ForegroundColor Yellow
    $response = Read-Host "Limpiar cache de pip? (S/N)"
    
    if ($response -eq 'S' -or $response -eq 's') {
        try {
            Write-Log "Limpiando cache de pip..."
            
            # Intentar con python del sistema
            $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
            if ($pythonCmd) {
                python -m pip cache purge 2>&1 | Out-Null
                Write-Log "Cache de pip limpiada" -Level SUCCESS
                $script:ItemsRemoved += "Cache de pip"
            } else {
                Write-Log "Python no encontrado en PATH. Omitiendo limpieza de cache" -Level WARN
            }
            
        } catch {
            Write-Log "Error al limpiar cache de pip: $($_.Exception.Message)" -Level WARN
        }
    } else {
        Write-Log "Cache de pip conservada"
    }
}

function Remove-WhisperModels {
    Write-Section "ELIMINANDO MODELOS DE WHISPER"
    
    # Modelos de Whisper se guardan en ~/.cache/whisper
    $whisperCache = Join-Path $env:USERPROFILE ".cache\whisper"
    
    if (Test-Path $whisperCache) {
        try {
            $size = (Get-ChildItem -Path $whisperCache -Recurse -File | 
                    Measure-Object -Property Length -Sum).Sum / 1MB
            Write-Log "Encontrados modelos Whisper: $([math]::Round($size, 2)) MB"
            
            Write-Host "Desea eliminar los modelos de Whisper descargados? Se volveran a descargar si reinstala." -ForegroundColor Yellow
            $response = Read-Host "Eliminar modelos Whisper? (S/N)"
            
            if ($response -eq 'S' -or $response -eq 's') {
                Remove-Item -Path $whisperCache -Recurse -Force -ErrorAction Stop
                Write-Log "Modelos Whisper eliminados (liberados ~$([math]::Round($size, 2)) MB)" -Level SUCCESS
                $script:ItemsRemoved += "Modelos Whisper (~$([math]::Round($size, 2)) MB)"
            } else {
                Write-Log "Modelos Whisper conservados"
            }
            
        } catch {
            Write-Log "Error al eliminar modelos Whisper: $($_.Exception.Message)" -Level ERROR
        }
    } else {
        Write-Log "No se encontraron modelos Whisper descargados"
    }
}

function Show-Summary {
    param([bool]$Success)
    
    $duration = (Get-Date) - $script:UninstallStartTime
    
    Write-Host "`n"
    Write-Host ("=" * 70) -ForegroundColor Cyan
    
    if ($Success) {
        Write-Host "  DESINSTALACION COMPLETADA" -ForegroundColor Green
    } else {
        Write-Host "  DESINSTALACION COMPLETADA CON ERRORES" -ForegroundColor Yellow
    }
    
    Write-Host ("=" * 70) -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  Duracion: $($duration.ToString('mm\:ss'))" -ForegroundColor Cyan
    Write-Host "  Items eliminados: $($script:ItemsRemoved.Count)" -ForegroundColor Cyan
    Write-Host "  Items fallidos: $($script:ItemsFailed.Count)" -ForegroundColor Cyan
    Write-Host ""
    
    if ($script:ItemsRemoved.Count -gt 0) {
        Write-Host "  ELIMINADOS:" -ForegroundColor Green
        foreach ($item in $script:ItemsRemoved) {
            Write-Host "    - $item" -ForegroundColor Gray
        }
        Write-Host ""
    }
    
    if ($script:ItemsFailed.Count -gt 0) {
        Write-Host "  FALLIDOS (eliminar manualmente):" -ForegroundColor Red
        foreach ($item in $script:ItemsFailed) {
            Write-Host "    - $item" -ForegroundColor Gray
        }
        Write-Host ""
    }
    
    Write-Host ("-" * 70) -ForegroundColor Cyan
    Write-Host "  ARCHIVOS DEL PROYECTO CONSERVADOS:" -ForegroundColor Yellow
    Write-Host "    - Codigo fuente (*.py)" -ForegroundColor Gray
    Write-Host "    - Scripts (install.ps1, uninstall.ps1)" -ForegroundColor Gray
    Write-Host "    - README.md" -ForegroundColor Gray
    Write-Host ""
    Write-Host "  Para reinstalar ejecuta: .\install.ps1" -ForegroundColor Cyan
    Write-Host ("=" * 70) -ForegroundColor Cyan
    Write-Host ""
}

# --------------------------------------------------
# SCRIPT PRINCIPAL
# --------------------------------------------------

function Main {
    # Banner
    Write-Host "`n"
    Write-Host ("=" * 70) -ForegroundColor Magenta
    Write-Host "  TRANSCRIPTOR IA - DESINSTALADOR" -ForegroundColor Magenta
    Write-Host "  Elimina dependencias y configuracion" -ForegroundColor Magenta
    Write-Host ("=" * 70) -ForegroundColor Magenta
    Write-Host ""
    
    # Inicializar log
    "=" * 70 | Out-File -FilePath $script:LogFile -Force
    "Transcriptor IA - Log de Desinstalacion" | Out-File -FilePath $script:LogFile -Append
    "Fecha: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -FilePath $script:LogFile -Append
    "=" * 70 | Out-File -FilePath $script:LogFile -Append
    
    # Advertencia
    Write-Host "ADVERTENCIA: Este script eliminara:" -ForegroundColor Yellow
    Write-Host "  - Entorno virtual (venv/)" -ForegroundColor Gray
    Write-Host "  - FFmpeg local (ffmpeg/)" -ForegroundColor Gray
    Write-Host "  - Artefactos compilados (dist/, build/, .spec, .lnk)" -ForegroundColor Gray
    Write-Host "  - Archivos de configuracion (.env, user_config.json)" -ForegroundColor Gray
    Write-Host "  - Datos de usuario en AppData (config, modelos, temp, logs)" -ForegroundColor Gray
    Write-Host "  - Menu contextual de Windows" -ForegroundColor Gray
    Write-Host "  - Logs de instalacion" -ForegroundColor Gray
    Write-Host "  - Archivos temporales y cache" -ForegroundColor Gray
    Write-Host ""
    Write-Host "NO eliminara:" -ForegroundColor Green
    Write-Host "  - Codigo fuente de la aplicacion (*.py)" -ForegroundColor Gray
    Write-Host "  - Este script ni install.ps1" -ForegroundColor Gray
    Write-Host ""
    
    $confirmation = Read-Host "Continuar con la desinstalacion? (S/N)"
    
    if ($confirmation -ne 'S' -and $confirmation -ne 's') {
        Write-Log "Desinstalacion cancelada por el usuario"
        return
    }
    
    try {
        # 1. Entorno virtual
        Remove-VirtualEnvironment
        
        # 2. FFmpeg
        Remove-FFmpeg

        # 2.1 Artefactos compilados
        Remove-BuildArtifacts
        
        # 3. Archivos de configuracion
        Remove-ConfigurationFiles

        # 3.1 Datos AppData
        Remove-UserAppData

        # 3.2 Menu contextual de Windows
        Remove-ContextMenuEntries
        
        # 4. Archivos temporales
        Remove-TemporaryFiles
        
        # 5. Modelos Whisper (opcional)
        Remove-WhisperModels
        
        # 6. Cache de pip (opcional)
        Remove-PipCache
        
        # 7. Logs (al final)
        Remove-LogFiles
        
        # Resumen
        $success = ($script:ItemsFailed.Count -eq 0)
        Show-Summary -Success $success
        
        if (-not $success) {
            exit 1
        }
        
    } catch {
        Write-Log "ERROR CRITICO: $($_.Exception.Message)" -Level ERROR
        Write-Host "`n"
        Write-Host ("=" * 70) -ForegroundColor Red
        Write-Host "  DESINSTALACION FALLIDA" -ForegroundColor Red
        Write-Host ("=" * 70) -ForegroundColor Red
        Write-Host ""
        Write-Host "  Error: $($_.Exception.Message)" -ForegroundColor Red
        Write-Host ""
        exit 1
    }
}

# Ejecutar desinstalacion
Main
