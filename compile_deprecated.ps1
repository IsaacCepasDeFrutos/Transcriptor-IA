# ============================================================================
# TRANSCRIPTOR IA - SCRIPT DE COMPILACION
# Compila la aplicacion Python en un ejecutable Windows (.exe)
# ============================================================================

param(
    [switch]$OneFile = $false,  # Crear un solo archivo exe (mas lento al iniciar)
    [switch]$Console = $false,  # Mostrar consola de debug
    [switch]$Clean = $false     # Limpiar compilaciones anteriores
)

$ErrorActionPreference = "Stop"
$LogFile = "compile.log"
$BuildDir = "build"
$DistDir = "dist"

# ============================================================================
# FUNCIONES AUXILIARES
# ============================================================================

function Write-Log {
    param([string]$Message, [string]$Level = "INFO")
    
    $timestamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    $colors = @{
        "INFO" = "Cyan"
        "SUCCESS" = "Green"
        "WARN" = "Yellow"
        "ERROR" = "Red"
    }
    
    $logEntry = "[$timestamp][$Level] $Message"
    Add-Content -Path $LogFile -Value $logEntry
    Write-Host "[$Level] " -ForegroundColor $colors[$Level] -NoNewline
    Write-Host $Message
}

function Test-VirtualEnv {
    if (-not (Test-Path "venv\Scripts\Activate.ps1")) {
        Write-Log "No se encontro el entorno virtual. Ejecuta install.ps1 primero." "ERROR"
        exit 1
    }
    
    # Verificar si ya esta activo o activar
    $pythonExe = ".\venv\Scripts\python.exe"
    if (Test-Path $pythonExe) {
        # Verificar que el python del venv funciona
        $testPython = & $pythonExe --version 2>&1
        if ($LASTEXITCODE -eq 0) {
            Write-Log "Entorno virtual activo" "SUCCESS"
            # Asegurar que usamos el python del venv
            $env:PATH = "$(Resolve-Path '.\venv\Scripts');$env:PATH"
            return
        }
    }
    
    Write-Log "Error: No se puede acceder al entorno virtual" "ERROR"
    exit 1
}

function Install-PyInstaller {
    Write-Log "Verificando PyInstaller..." "INFO"
    
    $pythonExe = ".\venv\Scripts\python.exe"
    
    try {
        $pyInstallerCheck = & $pythonExe -c "import pyinstaller; print(pyinstaller.__version__)" 2>&1 | Out-String
        
        if ($LASTEXITCODE -eq 0 -and $pyInstallerCheck -match "\d+\.\d+") {
            $version = $pyInstallerCheck.Trim()
            Write-Log "PyInstaller ya instalado (version: $version)" "INFO"
            return
        }
    } catch {
        # PyInstaller no esta instalado, continuar con instalacion
    }
    
    Write-Log "Instalando PyInstaller..." "INFO"
    $installOutput = & $pythonExe -m pip install pyinstaller 2>&1 | Out-String
    
    if ($LASTEXITCODE -ne 0) {
        Write-Log "Error al instalar PyInstaller: $installOutput" "ERROR"
        exit 1
    }
    
    Write-Log "PyInstaller instalado correctamente" "SUCCESS"
}

function Remove-OldBuild {
    Write-Log "Limpiando compilaciones anteriores..." "INFO"
    
    $dirsToRemove = @($BuildDir, $DistDir, "*.spec")
    
    foreach ($item in $dirsToRemove) {
        if (Test-Path $item) {
            Remove-Item -Path $item -Recurse -Force -ErrorAction SilentlyContinue
            Write-Log "Eliminado: $item" "INFO"
        }
    }
    
    Write-Log "Limpieza completada" "SUCCESS"
}

function Get-AppVersion {
    # Intentar leer version de README o usar default
    if (Test-Path "README.md") {
        $readme = Get-Content "README.md" -Raw
        if ($readme -match "Version:\s*(\d+\.\d+\.\d+)") {
            return $matches[1]
        }
    }
    return "1.0.0"
}

function Build-Executable {
    param(
        [bool]$OneFile,
        [bool]$ShowConsole
    )
    
    Write-Log "Iniciando compilacion..." "INFO"
    
    $appName = "TranscriptorIA"
    $version = Get-AppVersion
    
    # Construir comando PyInstaller
    $pyInstallerArgs = @(
        "--name=$appName",
        "--clean",
        "--noconfirm"
    )
    
    # Tipo de compilacion
    if ($OneFile) {
        $pyInstallerArgs += "--onefile"
        Write-Log "Modo: Un solo archivo ejecutable" "INFO"
    } else {
        $pyInstallerArgs += "--onedir"
        Write-Log "Modo: Directorio con ejecutable y dependencias" "INFO"
    }
    
    # Mostrar/Ocultar consola
    if (-not $ShowConsole) {
        $pyInstallerArgs += "--windowed"
        Write-Log "Consola: Oculta (modo GUI)" "INFO"
    } else {
        $pyInstallerArgs += "--console"
        Write-Log "Consola: Visible (modo debug)" "INFO"
    }
    
    # Icono (si existe)
    if (Test-Path "icon.ico") {
        $pyInstallerArgs += "--icon=icon.ico"
        Write-Log "Icono encontrado: icon.ico" "INFO"
    }
    
    # Agregar datos necesarios
    $pyInstallerArgs += "--add-data=ffmpeg;ffmpeg"
    
    if (Test-Path ".env") {
        $pyInstallerArgs += "--add-data=.env;."
    }
    
    # Agregar assets de Whisper (necesarios para funcionamiento)
    try {
        $whisperPath = & ".\venv\Scripts\python.exe" -c "import whisper, os; print(os.path.dirname(whisper.__file__))" 2>$null
        if ($whisperPath -and (Test-Path "$whisperPath\assets")) {
            $pyInstallerArgs += "--add-data=$whisperPath\assets;whisper\assets"
            Write-Log "Assets de Whisper encontrados: $whisperPath\assets" "INFO"
        }
    } catch {
        Write-Log "No se pudieron detectar assets de Whisper" "WARN"
    }
    
    # No incluir user_config.json en el exe - se crea en AppData del usuario
    
    # Modulos ocultos necesarios
    $hiddenImports = @(
        "whisper",
        "torch",
        "torchaudio",
        "torchvision",
        "tkinter",
        "pydub",
        "numpy",
        "tqdm",
        "dotenv",
        "docx",
        "odf",
        "srt",
        "ffmpeg"
    )
    
    foreach ($module in $hiddenImports) {
        $pyInstallerArgs += "--hidden-import=$module"
    }
    
    # Excluir modulos innecesarios para reducir tamanio
    $excludeModules = @(
        "matplotlib",
        "pytest",
        "IPython",
        "jupyter"
    )
    
    foreach ($module in $excludeModules) {
        $pyInstallerArgs += "--exclude-module=$module"
    }
    
    # Archivo principal
    $pyInstallerArgs += "main.py"
    
    Write-Log "Ejecutando PyInstaller..." "INFO"
    Write-Log "Comando: pyinstaller $($pyInstallerArgs -join ' ')" "INFO"
    
    $pythonExe = ".\venv\Scripts\python.exe"
    $pyInstallerExe = ".\venv\Scripts\pyinstaller.exe"
    
    & $pyInstallerExe @pyInstallerArgs
    
    if ($LASTEXITCODE -ne 0) {
        Write-Log "Error durante la compilacion" "ERROR"
        exit 1
    }
    
    Write-Log "Compilacion completada" "SUCCESS"
}

function Test-Executable {
    Write-Log "Verificando ejecutable..." "INFO"
    
    $exePath = if ($OneFile) {
        "dist\TranscriptorIA.exe"
    } else {
        "dist\TranscriptorIA\TranscriptorIA.exe"
    }
    
    if (-not (Test-Path $exePath)) {
        Write-Log "No se encontro el ejecutable en $exePath" "ERROR"
        return $false
    }
    
    $exeSize = (Get-Item $exePath).Length / 1MB
    Write-Log "Ejecutable creado: $exePath" "SUCCESS"
    Write-Log "Tamanio: $([math]::Round($exeSize, 2)) MB" "INFO"
    
    # Verificar FFmpeg
    $ffmpegPath = if ($OneFile) {
        "dist\_internal\ffmpeg"
    } else {
        "dist\TranscriptorIA\_internal\ffmpeg"
    }
    
    if (Test-Path $ffmpegPath) {
        Write-Log "FFmpeg incluido correctamente" "SUCCESS"
    } else {
        Write-Log "Copiando FFmpeg al ejecutable..." "INFO"
        $ffmpegSource = "ffmpeg"
        if (Test-Path $ffmpegSource) {
            Copy-Item -Path $ffmpegSource -Destination $ffmpegPath -Recurse -Force
            Write-Log "FFmpeg copiado correctamente" "SUCCESS"
        } else {
            Write-Log "Advertencia: FFmpeg no se copio. La app puede necesitar FFmpeg instalado." "WARN"
        }
    }
    
    # Verificar assets de Whisper
    $whisperAssetsPath = if ($OneFile) {
        "dist\_internal\whisper\assets"
    } else {
        "dist\TranscriptorIA\_internal\whisper\assets"
    }
    
    if (Test-Path $whisperAssetsPath) {
        $assetFiles = Get-ChildItem $whisperAssetsPath -File
        Write-Log "Assets de Whisper incluidos: $($assetFiles.Count) archivos" "SUCCESS"
    } else {
        Write-Log "Advertencia: Assets de Whisper no encontrados" "WARN"
    }
    
    return $true
}

function Show-Summary {
    param([string]$Duration)
    
    Write-Host "`n"
    Write-Host "======================================================================" -ForegroundColor Green
    Write-Host "  COMPILACION COMPLETADA CON EXITO" -ForegroundColor Green
    Write-Host "======================================================================" -ForegroundColor Green
    Write-Host ""
    Write-Host "  Duracion: $Duration" -ForegroundColor Cyan
    Write-Host "  Ejecutable: dist\TranscriptorIA\" -ForegroundColor Cyan
    Write-Host "  Log: $LogFile" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "----------------------------------------------------------------------"
    Write-Host "  PARA EJECUTAR LA APLICACION:" -ForegroundColor Yellow
    Write-Host ""
    
    if ($OneFile) {
        Write-Host "    .\dist\TranscriptorIA.exe" -ForegroundColor White
    } else {
        Write-Host "    .\dist\TranscriptorIA\TranscriptorIA.exe" -ForegroundColor White
    }
    
    Write-Host ""
    Write-Host "  O simplemente haz doble click en el ejecutable" -ForegroundColor Gray
    Write-Host ""
    Write-Host "======================================================================" -ForegroundColor Green
    Write-Host ""
}

# ============================================================================
# SCRIPT PRINCIPAL
# ============================================================================

# Limpiar log anterior
if (Test-Path $LogFile) {
    Remove-Item $LogFile -Force
}

Write-Host ""
Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host "  TRANSCRIPTOR IA - COMPILADOR" -ForegroundColor Cyan
Write-Host "  Generando ejecutable Windows" -ForegroundColor Cyan
Write-Host "======================================================================" -ForegroundColor Cyan
Write-Host ""

$startTime = Get-Date

try {
    # Verificar entorno
    Test-VirtualEnv
    
    # Instalar PyInstaller
    Install-PyInstaller
    
    # Limpiar si se solicito
    if ($Clean) {
        Remove-OldBuild
    }
    
    # Compilar
    Build-Executable -OneFile $OneFile -ShowConsole $Console
    
    # Verificar resultado
    $success = Test-Executable
    
    if ($success) {
        $duration = (Get-Date) - $startTime
        $durationStr = "{0:mm}:{0:ss}" -f $duration
        Show-Summary -Duration $durationStr
    } else {
        Write-Log "La compilacion fallo" "ERROR"
        exit 1
    }
    
} catch {
    Write-Log "Error inesperado: $_" "ERROR"
    Write-Log $_.ScriptStackTrace "ERROR"
    exit 1
}
