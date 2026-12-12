# install.ps1 - Instalador y Compilador Transcriptor IA
# Detecta hardware, valida dependencias, maneja errores, configura el entorno y compila a .exe

#Requires -Version 5.1

param(
    [switch]$Compile = $false,      # Compilar a .exe despues de instalar
    [switch]$CompileOnly = $false,  # Solo compilar (sin reinstalar)
    [switch]$OneFile = $false,      # Compilar en un solo archivo
    [switch]$Console = $false,      # Mostrar consola en el ejecutable
    [switch]$Clean = $false         # Limpiar compilaciones anteriores
)

# Configuracion de manejo de errores
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"  # Acelera descargas

# Variables globales
$script:LogFile = "$PSScriptRoot\install.log"
$script:HasErrors = $false
$script:InstallStartTime = Get-Date

# --------------------------------------------------
# FUNCIONES DE LOGGING Y UTILIDADES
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

function Test-Administrator {
    $currentUser = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($currentUser)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Invoke-WithRetry {
    param(
        [ScriptBlock]$ScriptBlock,
        [int]$MaxRetries = 3,
        [int]$DelaySeconds = 5,
        [string]$OperationName = "Operation"
    )
    
    for ($i = 1; $i -le $MaxRetries; $i++) {
        try {
            return & $ScriptBlock
        } catch {
            if ($i -eq $MaxRetries) {
                Write-Log "ERROR: $OperationName fallo despues de $MaxRetries intentos: $($_.Exception.Message)" -Level ERROR
                throw
            }
            Write-Log "Intento $i/$MaxRetries fallo. Reintentando en $DelaySeconds segundos..." -Level WARN
            Start-Sleep -Seconds $DelaySeconds
        }
    }
}

function Test-InternetConnection {
    Write-Log "Verificando conexion a Internet..."
    try {
        $null = Test-Connection -ComputerName "8.8.8.8" -Count 1 -Quiet -ErrorAction Stop
        Write-Log "Conexion a Internet OK" -Level SUCCESS
        return $true
    } catch {
        Write-Log "Sin conexion a Internet. Algunas operaciones pueden fallar." -Level WARN
        return $false
    }
}

# --------------------------------------------------
# FUNCIONES DE PYTHON
# --------------------------------------------------

function Get-PythonVersion {
    param([string]$PythonExe = "python")
    try {
        $versionOutput = & $PythonExe --version 2>&1
        if ($versionOutput -match "Python (\d+\.\d+\.\d+)") {
            return [version]$matches[1]
        }
    } catch {
        return $null
    }
    return $null
}

function Test-PythonRuntime {
    param([string]$PythonExe)

    try {
        $output = & {
            $ErrorActionPreference = "Continue"
            $PSNativeCommandUseErrorActionPreference = $false
            & $PythonExe -c "import encodings, venv, ensurepip" 2>&1
        }
        $exitCode = $LASTEXITCODE
        if ($exitCode -ne 0) {
            foreach ($line in $output) { Write-Log "Diagnostico Python: $line" -Level WARN }
            return $false
        }
        return $true
    } catch {
        Write-Log "No se pudo iniciar Python: $($_.Exception.Message)" -Level WARN
        return $false
    }
}

function Install-LocalPython {
    $version = "3.11.9"
    $localDir = Join-Path $PSScriptRoot "pythonenv-$version"
    $pythonExe = Join-Path $localDir "tools\python.exe"

    if (Test-Path $localDir) {
        if ((Test-Path $pythonExe -PathType Leaf) -and (Test-PythonRuntime $pythonExe)) {
            return $pythonExe
        }
        throw "El Python local en $localDir no funciona. Revisa esa carpeta antes de volver a instalar; no se ha borrado."
    }

    $tempDir = Join-Path $PSScriptRoot ("pythonenv-download-" + [guid]::NewGuid().ToString("N"))
    $archive = Join-Path $tempDir "python.zip"
    $extracted = Join-Path $tempDir "package"
    $createdTemp = $false
    try {
        New-Item -ItemType Directory -Path $tempDir -ErrorAction Stop | Out-Null
        $createdTemp = $true
        Write-Log "Descargando Python $version local desde NuGet..."
        Invoke-WithRetry -OperationName "Descarga de Python local" -ScriptBlock {
            Invoke-WebRequest -Uri "https://www.nuget.org/api/v2/package/python/$version" -OutFile $archive -UseBasicParsing -TimeoutSec 300
        }
        Expand-Archive -LiteralPath $archive -DestinationPath $extracted -ErrorAction Stop
        $downloadedPython = Join-Path $extracted "tools\python.exe"
        if (-not (Test-Path $downloadedPython -PathType Leaf) -or -not (Test-PythonRuntime $downloadedPython)) {
            throw "El Python local descargado no puede iniciar. Revisa el diagnostico en install.log y las variables PYTHONHOME y PYTHONPATH."
        }
        Move-Item -LiteralPath $extracted -Destination $localDir -ErrorAction Stop
        return $pythonExe
    } finally {
        if ($createdTemp -and (Test-Path $tempDir)) { Remove-Item -LiteralPath $tempDir -Recurse -Force }
    }
}

function Test-PythonCompatibility {
    param([version]$Version)
    
    # Python 3.8 - 3.12 recomendado para Whisper
    if ($Version.Major -eq 3 -and $Version.Minor -ge 8 -and $Version.Minor -le 12) {
        return $true
    }
    return $false
}

function Install-Python {
    Write-Section "INSTALANDO PYTHON 3.11.9"
    
    $pythonVersion = "3.11.9"
    $pythonUrl = "https://www.python.org/ftp/python/$pythonVersion/python-$pythonVersion-amd64.exe"
    $installerPath = "$env:TEMP\python-installer-$pythonVersion.exe"
    
    try {
        Write-Log "Descargando Python $pythonVersion desde python.org..."
        Invoke-WithRetry -OperationName "Descarga de Python" -ScriptBlock {
            Invoke-WebRequest -Uri $pythonUrl -OutFile $installerPath -UseBasicParsing -TimeoutSec 300
        }
        
        if (-not (Test-Path $installerPath)) {
            throw "El instalador de Python no se descargo correctamente"
        }
        
        Write-Log "Instalando Python $pythonVersion (esto puede tomar varios minutos)..."
        $installArgs = @(
            "/quiet",
            "InstallAllUsers=1",
            "PrependPath=1",
            "Include_test=0",
            "Include_pip=1",
            "Include_doc=0"
        )
        
        $process = Start-Process -FilePath $installerPath -ArgumentList $installArgs -Wait -PassThru
        
        if ($process.ExitCode -ne 0) {
            throw "La instalacion de Python fallo con codigo de salida: $($process.ExitCode)"
        }
        
        Write-Log "Python instalado correctamente" -Level SUCCESS
        
        # Actualizar PATH en la sesion actual
        $env:Path = [System.Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + 
                    [System.Environment]::GetEnvironmentVariable("Path", "User")
        
        Start-Sleep -Seconds 3
        
    } catch {
        Write-Log "Error al instalar Python: $($_.Exception.Message)" -Level ERROR
        throw
    } finally {
        if (Test-Path $installerPath) {
            Remove-Item $installerPath -Force -ErrorAction SilentlyContinue
        }
    }
}

function Initialize-PythonEnvironment {
    Write-Section "CONFIGURANDO ENTORNO PYTHON"
    
    # Verificar Python existente
    $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
    $pythonVersion = Get-PythonVersion
    
    if ($pythonCmd -and $pythonVersion) {
        Write-Log "Python detectado: $pythonVersion en $($pythonCmd.Source)"
        
        if (-not (Test-PythonCompatibility -Version $pythonVersion)) {
            Write-Log "Version de Python incompatible. Se requiere Python 3.8-3.12" -Level WARN
            $response = Read-Host "Desea instalar Python 3.11.9? (S/N)"
            if ($response -eq 'S' -or $response -eq 's') {
                Install-Python
            } else {
                Write-Log "Continuando con la version actual. Pueden ocurrir errores." -Level WARN
            }
        } else {
            Write-Log "Version de Python compatible" -Level SUCCESS
        }
    } else {
        Write-Log "Python no detectado en el sistema"
        Install-Python
    }
    
    # Verificar nuevamente despues de instalacion
    $pythonVersion = Get-PythonVersion
    if (-not $pythonVersion) {
        throw "Python no se pudo instalar o no esta en PATH"
    }
    
    $pythonCmd = Get-Command python -ErrorAction Stop
    if (-not (Test-PythonRuntime $pythonCmd.Source)) {
        Write-Log "Python $($pythonCmd.Source) no puede cargar su biblioteca estandar o venv. Se usara una copia local sin modificar la instalacion existente." -Level WARN
        $localPython = Install-LocalPython
        $env:Path = (Split-Path $localPython -Parent) + ";" + $env:Path
        if (-not (Test-PythonRuntime $localPython)) {
            throw "El Python local no puede iniciar. Revisa el diagnostico en install.log y las variables PYTHONHOME y PYTHONPATH."
        }
        $script:BootstrapPython = $localPython
        $pythonVersion = Get-PythonVersion -PythonExe $localPython
        if (-not $pythonVersion) {
            throw "No se pudo obtener la version del Python local."
        }
        Write-Log "Usando Python local: $localPython" -Level INFO
    }
    Write-Log "Python configurado: $pythonVersion" -Level SUCCESS
}

# --------------------------------------------------
# FUNCIONES DE ENTORNO VIRTUAL
# --------------------------------------------------

function Test-VirtualEnvironment {
    param([string]$VenvPath)

    $pythonExe = Join-Path $VenvPath "Scripts\python.exe"
    if (-not (Test-Path $pythonExe -PathType Leaf) -or
        -not (Test-Path (Join-Path $VenvPath "Scripts\Activate.ps1") -PathType Leaf) -or
        -not (Test-Path (Join-Path $VenvPath "pyvenv.cfg") -PathType Leaf)) {
        return $false
    }

    try {
        $resolvedPath = (Resolve-Path $VenvPath).Path
        & $pythonExe -c "import os, sys; sys.exit(0 if os.path.normcase(os.path.realpath(sys.prefix)) == os.path.normcase(os.path.realpath(sys.argv[1])) and sys.prefix != sys.base_prefix else 1)" $resolvedPath 2>$null
        if ($LASTEXITCODE -ne 0) { return $false }
        & $pythonExe -m pip --version 2>$null | Out-Null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

function New-VirtualEnvironment {
    Write-Section "CREANDO ENTORNO VIRTUAL"

    $venvPath = ".\venv"
    if (Test-Path $venvPath) {
        if (-not (Test-Path $venvPath -PathType Container)) {
            throw "No se puede crear el entorno virtual: $venvPath no es una carpeta."
        }
        if (Test-VirtualEnvironment -VenvPath $venvPath) {
            Write-Log "Reutilizando entorno virtual existente"
            return $venvPath
        }
        Write-Log "Entorno virtual incompleto o no funcional. Reparando sin borrar su contenido..." -Level WARN
    } else {
        Write-Log "Creando nuevo entorno virtual..."
    }

    try {
        $pythonCommand = if ($script:BootstrapPython) { $script:BootstrapPython } else { "python" }
        $output = & {
            $ErrorActionPreference = "Continue"
            $PSNativeCommandUseErrorActionPreference = $false
            & $pythonCommand -m venv $venvPath 2>&1
        }
        $exitCode = $LASTEXITCODE
        foreach ($line in $output) {
            Write-Log "Python venv: $line"
        }
        if ($exitCode -ne 0) {
            throw "La creacion o reparacion del entorno virtual fallo con codigo $exitCode. Consulta la salida de Python venv en install.log."
        }
        if (-not (Test-VirtualEnvironment -VenvPath $venvPath)) {
            throw "El entorno virtual sigue incompleto o no funciona despues de su creacion o reparacion."
        }
        Write-Log "Entorno virtual configurado correctamente" -Level SUCCESS
        return $venvPath
    } catch {
        Write-Log "Error al configurar entorno virtual: $($_.Exception.Message)" -Level ERROR
        throw
    }
}

function Enable-VirtualEnvironment {
    param([string]$VenvPath = ".\venv")
    
    Write-Log "Activando entorno virtual..."
    
    $activateScript = Join-Path $VenvPath "Scripts\Activate.ps1"
    
    if (-not (Test-Path $activateScript)) {
        throw "Script de activacion no encontrado: $activateScript"
    }
    
    try {
        # Permitir ejecucion de scripts temporalmente
        $currentPolicy = Get-ExecutionPolicy -Scope Process
        Set-ExecutionPolicy -ExecutionPolicy Bypass -Scope Process -Force
        
        & $activateScript
        
        if (-not $env:VIRTUAL_ENV) {
            throw "El entorno virtual no se activo correctamente"
        }
        
        Write-Log "Entorno virtual activo: $env:VIRTUAL_ENV" -Level SUCCESS
        
    } catch {
        Write-Log "Error al activar entorno virtual: $($_.Exception.Message)" -Level ERROR
        throw
    }
}

# --------------------------------------------------
# FUNCIONES DE DEPENDENCIAS PYTHON
# --------------------------------------------------

function Update-PipTools {
    Write-Section "ACTUALIZANDO HERRAMIENTAS PIP"
    
    Write-Log "Actualizando pip, setuptools y wheel..."
    
    try {
        Invoke-WithRetry -OperationName "Actualizacion de pip" -ScriptBlock {
            # torch 2.12.1 requiere setuptools<82; evitar conflictos de dependencias.
            python -m pip install --upgrade pip "setuptools<82" wheel --quiet --no-warn-script-location
        }
        
        $pipVersion = python -m pip --version
        Write-Log "pip actualizado: $pipVersion" -Level SUCCESS
        
    } catch {
        Write-Log "Error al actualizar pip: $($_.Exception.Message)" -Level ERROR
        throw
    }
}

function Install-PythonPackage {
    param(
        [string]$PackageName,
        [string]$ImportName = $PackageName,
        [string]$Version = $null,
        [int]$TimeoutSeconds = 300
    )
    
    try {
        # Verificar si ya esta instalado
        $installed = python -c "import $ImportName; print($ImportName.__version__)" 2>$null
        if ($LASTEXITCODE -eq 0 -and $installed) {
            Write-Log "$PackageName ya instalado (version: $installed)"
            return $true
        }
    } catch {
        # No esta instalado, continuar
    }
    
    Write-Log "Instalando $PackageName..."
    
    try {
        $packageSpec = if ($Version) { "$PackageName==$Version" } else { $PackageName }
        
        Invoke-WithRetry -OperationName "Instalacion de $PackageName" -MaxRetries 2 -ScriptBlock {
            $process = Start-Process -FilePath "python" `
                -ArgumentList "-m", "pip", "install", "--upgrade", $packageSpec, "--quiet" `
                -NoNewWindow -Wait -PassThru
            
            if ($process.ExitCode -ne 0) {
                throw "pip install fallo con codigo $($process.ExitCode)"
            }
        }
        
        # Verificar instalacion (ignorar warnings en stderr)
        $null = python -c "import $ImportName" 2>$null
        if ($LASTEXITCODE -ne 0) {
            # Intentar verificacion con supresion de warnings
            $verifyResult = python -c "import warnings; warnings.filterwarnings('ignore'); import $ImportName; print('OK')" 2>$null
            if ($LASTEXITCODE -ne 0 -or $verifyResult -notmatch "OK") {
                throw "Verificacion de importacion fallo"
            }
        }
        
        Write-Log "$PackageName instalado correctamente" -Level SUCCESS
        return $true
        
    } catch {
        Write-Log "Error al instalar $PackageName : $($_.Exception.Message)" -Level ERROR
        return $false
    }
}

function Install-CoreDependencies {
    Write-Section "INSTALANDO DEPENDENCIAS PYTHON"
    
    $dependencies = @(
        @{Package = "numpy"; Import = "numpy"; Critical = $true},
        @{Package = "tqdm"; Import = "tqdm"; Critical = $true},
        @{Package = "python-dotenv"; Import = "dotenv"; Critical = $true},
        @{Package = "ffmpeg-python"; Import = "ffmpeg"; Critical = $true},
        @{Package = "pydub"; Import = "pydub"; Critical = $false},  # Warning esperado sobre FFmpeg
        @{Package = "python-docx"; Import = "docx"; Critical = $true},
        @{Package = "odfpy"; Import = "odf"; Critical = $true},
        @{Package = "srt"; Import = "srt"; Critical = $true}
    )
    
    $failedPackages = @()
    $failedCritical = @()
    
    foreach ($dep in $dependencies) {
        # Para pydub, usar verificacion especial
        if ($dep.Package -eq "pydub") {
            Write-Log "Instalando $($dep.Package)..."
            try {
                $process = Start-Process -FilePath "python" `
                    -ArgumentList "-m", "pip", "install", "--upgrade", $dep.Package, "--quiet" `
                    -NoNewWindow -Wait -PassThru
                
                if ($process.ExitCode -eq 0) {
                    # Verificar que se puede importar (ignorando warnings)
                    $importTest = python -c "import warnings; warnings.filterwarnings('ignore'); import pydub; print('OK')" 2>$null
                    if ($importTest -match "OK") {
                        Write-Log "$($dep.Package) instalado correctamente (warnings sobre FFmpeg son normales)" -Level SUCCESS
                        continue
                    }
                }
                throw "Instalacion fallo"
            } catch {
                Write-Log "Error al instalar $($dep.Package)" -Level WARN
                $failedPackages += $dep.Package
            }
        } else {
            $success = Install-PythonPackage -PackageName $dep.Package -ImportName $dep.Import
            if (-not $success) {
                $failedPackages += $dep.Package
                if ($dep.Critical) {
                    $failedCritical += $dep.Package
                }
            }
        }
    }
    
    if ($failedCritical.Count -gt 0) {
        Write-Log "Dependencias criticas fallaron: $($failedCritical -join ', ')" -Level ERROR
        throw "Error al instalar dependencias criticas"
    }
    
    if ($failedPackages.Count -gt 0) {
        Write-Log "Algunas dependencias opcionales fallaron: $($failedPackages -join ', ')" -Level WARN
    }
    
    Write-Log "Dependencias core instaladas correctamente" -Level SUCCESS
}

# --------------------------------------------------
# FUNCIONES DE PYTORCH
# --------------------------------------------------

function Remove-ExistingPyTorch {
    Write-Log "Verificando instalaciones previas de PyTorch..."
    
    try {
        $null = python -c "import torch; print('installed')" 2>$null
        $torchInstalled = $LASTEXITCODE -eq 0
    } catch {
        $torchInstalled = $false
    }
    
    if ($torchInstalled) {
        Write-Log "Detectado PyTorch existente. Eliminando para reinstalacion limpia..." -Level WARN
        
        try {
            python -m pip uninstall torch torchvision torchaudio -y --quiet 2>$null
            Write-Log "PyTorch desinstalado" -Level SUCCESS
        } catch {
            Write-Log "Error al desinstalar PyTorch: $($_.Exception.Message)" -Level WARN
        }
    } else {
        Write-Log "No se encontro PyTorch previo. Instalacion limpia."
    }
}

function Install-PyTorch {
    param(
        [string]$Device = "cpu",
        [string]$WheelUrl = "https://download.pytorch.org/whl/cpu"
    )
    
    Write-Section "INSTALANDO PYTORCH ($Device)"
    
    Write-Log "Retirando torchvision: no es necesario para Whisper ni para el corrector de texto..."
    python -m pip uninstall torchvision -y --quiet
    if ($LASTEXITCODE -ne 0) { throw "No se pudo retirar torchvision del entorno virtual." }

    Remove-ExistingPyTorch
    
    # Determinar URL del wheel
    $indexUrl = if ($Device -eq "cuda") { $WheelUrl } else { "https://download.pytorch.org/whl/cpu" }
    $cudaLabel = if ($indexUrl -match "cu(\d+)$") { "CUDA $($matches[1])" } else { "CPU-only" }
    
    try {
        Write-Log "Instalando PyTorch [$cudaLabel] desde: $indexUrl"
        Write-Log "Esta operacion puede tardar varios minutos..."

        Invoke-WithRetry -OperationName "Instalacion de PyTorch" -MaxRetries 2 -ScriptBlock {
            $process = Start-Process -FilePath "python" -ArgumentList `
                "-m", "pip", "install", "torch", "torchaudio", `
                "--index-url", $indexUrl, `
                "--no-cache-dir" `
                -NoNewWindow -Wait -PassThru
            
            if ($process.ExitCode -ne 0) {
                throw "Instalacion de PyTorch fallo (exit $($process.ExitCode))"
            }
        }

        # Verificar que PyTorch importa
        $torchVersion = python -c "import torch; print(torch.__version__)" 2>&1
        if ($LASTEXITCODE -ne 0) {
            throw "PyTorch no se pudo importar tras la instalacion"
        }
        Write-Log "PyTorch $torchVersion instalado" -Level SUCCESS

        # Verificacion REAL de CUDA: crear tensor y ejecutar operacion
        if ($Device -eq "cuda") {
            Write-Log "Verificando compatibilidad REAL de CUDA (prueba de tensor)..."
            $cudaTest = python -c @"
import sys, warnings, traceback
warnings.filterwarnings('ignore')
try:
    import torch
    if not torch.cuda.is_available():
        print('CUDA_NOT_AVAILABLE')
        sys.exit(1)
    device_name = torch.cuda.get_device_name(0)
    t = torch.zeros(4, device='cuda')
    r = (t + 1).sum().item()
    print(f'CUDA_OK:{device_name}')
except Exception as e:
    print(f'CUDA_FAIL:{e}')
    sys.exit(2)
"@ 2>&1

            if ($cudaTest -match "CUDA_OK:(.+)") {
                Write-Log "CUDA funcional en: $($matches[1])" -Level SUCCESS
            } elseif ($cudaTest -match "CUDA_FAIL:(.+)") {
                Write-Log "CUDA no es compatible con este PyTorch: $($matches[1])" -Level WARN
                Write-Log "La aplicacion usara CPU automaticamente." -Level WARN

                # Reinstalar version CPU para no desperdiciar espacio con CUDA inutilizable
                Write-Log "Reinstalando PyTorch CPU-only para ahorrar espacio..."
                python -m pip uninstall torch torchvision torchaudio -y --quiet 2>$null
                $process = Start-Process -FilePath "python" -ArgumentList `
                    "-m", "pip", "install", "torch", "torchaudio", `
                    "--index-url", "https://download.pytorch.org/whl/cpu", `
                    "--no-cache-dir" `
                    -NoNewWindow -Wait -PassThru
                if ($process.ExitCode -eq 0) {
                    Write-Log "PyTorch CPU-only instalado como fallback" -Level SUCCESS
                    # Avisar al caller que debemos cambiar a cpu
                    return "cpu"
                }
            } else {
                Write-Log "CUDA no disponible: $cudaTest" -Level WARN
            }
        }

        return $Device
        
    } catch {
        Write-Log "Error al instalar PyTorch: $($_.Exception.Message)" -Level ERROR
        throw
    }
}

function Install-Whisper {
    Write-Section "INSTALANDO OPENAI WHISPER"
    
    try {
        Write-Log "Instalando openai-whisper..."
        
        Invoke-WithRetry -OperationName "Instalacion de Whisper" -MaxRetries 2 -ScriptBlock {
            $process = Start-Process -FilePath "python" -ArgumentList `
                "-m", "pip", "install", "-U", "openai-whisper", "--quiet" `
                -NoNewWindow -Wait -PassThru
            
            if ($process.ExitCode -ne 0) {
                throw "Instalacion de Whisper fallo"
            }
        }
        
        # Verificar instalacion
        $whisperVersion = python -c "import whisper; print(whisper.__version__)" 2>&1
        
        if ($LASTEXITCODE -eq 0) {
            Write-Log "Whisper instalado correctamente (version: $whisperVersion)" -Level SUCCESS
        } else {
            throw "No se pudo verificar la instalacion de Whisper"
        }
        
    } catch {
        Write-Log "Error al instalar Whisper: $($_.Exception.Message)" -Level ERROR
        throw
    }
}

# --------------------------------------------------
# FUNCIONES DE FFMPEG
# --------------------------------------------------

function Get-FFmpegPath {
    # Buscar FFmpeg en PATH
    $ffmpegCmd = Get-Command ffmpeg -ErrorAction SilentlyContinue
    if ($ffmpegCmd) {
        return $ffmpegCmd.Source
    }
    
    # Buscar en carpeta local
    $localFFmpeg = Get-ChildItem -Path "$PSScriptRoot\ffmpeg" -Recurse -Filter "ffmpeg.exe" -ErrorAction SilentlyContinue |
                   Select-Object -First 1
    
    if ($localFFmpeg) {
        return $localFFmpeg.FullName
    }
    
    return $null
}

function Install-FFmpeg {
    Write-Section "INSTALANDO FFMPEG"
    
    $ffmpegPath = Get-FFmpegPath
    
    if ($ffmpegPath) {
        Write-Log "FFmpeg ya instalado: $ffmpegPath"
        
        # Verificar que funciona
        try {
            $ffmpegVersion = & $ffmpegPath -version 2>&1 | Select-Object -First 1
            Write-Log "FFmpeg funcional: $ffmpegVersion" -Level SUCCESS
            return
        } catch {
            Write-Log "FFmpeg existente no funciona. Reinstalando..." -Level WARN
        }
    }
    
    Write-Log "Descargando FFmpeg portable..."
    
    $ffmpegUrl = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
    $zipPath = "$env:TEMP\ffmpeg-essentials.zip"
    $installPath = "$PSScriptRoot\ffmpeg"
    
    try {
        # Limpiar instalacion previa
        if (Test-Path $installPath) {
            Remove-Item -Path $installPath -Recurse -Force -ErrorAction SilentlyContinue
        }
        
        # Descargar
        Invoke-WithRetry -OperationName "Descarga de FFmpeg" -ScriptBlock {
            Invoke-WebRequest -Uri $ffmpegUrl -OutFile $zipPath -UseBasicParsing -TimeoutSec 600
        }
        
        if (-not (Test-Path $zipPath)) {
            throw "No se pudo descargar FFmpeg"
        }
        
        # Extraer
        Write-Log "Extrayendo FFmpeg..."
        Expand-Archive -Path $zipPath -DestinationPath $installPath -Force
        
        # Buscar binario
        $ffmpegExe = Get-ChildItem -Path $installPath -Recurse -Filter "ffmpeg.exe" | Select-Object -First 1
        
        if (-not $ffmpegExe) {
            throw "FFmpeg.exe no encontrado despues de la extraccion"
        }
        
        $binDir = $ffmpegExe.Directory.FullName
        
        # Agregar al PATH de la sesion
        $env:PATH = "$binDir;$env:PATH"
        
        Write-Log "FFmpeg instalado en: $binDir" -Level SUCCESS
        
        # Verificar
        $version = & $ffmpegExe.FullName -version 2>&1 | Select-Object -First 1
        Write-Log "FFmpeg funcional: $version" -Level SUCCESS
        
    } catch {
        Write-Log "Error al instalar FFmpeg: $($_.Exception.Message)" -Level ERROR
        throw
    } finally {
        if (Test-Path $zipPath) {
            Remove-Item $zipPath -Force -ErrorAction SilentlyContinue
        }
    }
}

# --------------------------------------------------
# FUNCIONES DE DETECCION DE HARDWARE
# --------------------------------------------------

function Get-NvidiaGPUInfo {
    Write-Section "DETECTANDO HARDWARE"
    
    Write-Log "Buscando GPUs NVIDIA..."
    
    $gpuInfo = @{
        HasGPU = $false
        GPUName = $null
        VRAM_MB = 0
        DriverVersion = $null
        ComputeCap = $null      # e.g. "12.0" para sm_120
        MaxCudaVersion = $null  # CUDA max soportada por el driver
    }
    
    try {
        # Intentar ejecutar nvidia-smi
        $nvidiaSmi = Get-Command nvidia-smi -ErrorAction SilentlyContinue
        
        if (-not $nvidiaSmi) {
            Write-Log "nvidia-smi no encontrado. No hay GPU NVIDIA o drivers no instalados"
            return $gpuInfo
        }

        # Obtener nombre, VRAM y compute capability
        $gpuList = & nvidia-smi --query-gpu=name,memory.total,compute_cap --format=csv,noheader,nounits 2>$null
        
        if ($LASTEXITCODE -eq 0 -and $gpuList) {
            foreach ($line in $gpuList) {
                $parts = $line -split ","
                if ($parts.Count -ge 2) {
                    $name    = $parts[0].Trim()
                    $vram    = [int]$parts[1].Trim()
                    $cap     = if ($parts.Count -ge 3) { $parts[2].Trim() } else { $null }
                    
                    Write-Log "GPU detectada: $name ($vram MB VRAM, compute $cap)" -Level SUCCESS
                    
                    if ($vram -gt $gpuInfo.VRAM_MB) {
                        $gpuInfo.HasGPU       = $true
                        $gpuInfo.GPUName      = $name
                        $gpuInfo.VRAM_MB      = $vram
                        $gpuInfo.ComputeCap   = $cap
                    }
                }
            }

            # Obtener version de driver y CUDA maxima soportada desde la primera linea de nvidia-smi
            $smiHeader = & nvidia-smi 2>$null | Select-Object -First 4
            foreach ($h in $smiHeader) {
                if ($h -match "Driver Version:\s*([\d\.]+)") {
                    $gpuInfo.DriverVersion = $matches[1]
                }
                if ($h -match "CUDA Version:\s*([\d\.]+)") {
                    $gpuInfo.MaxCudaVersion = $matches[1]
                }
            }

            if ($gpuInfo.DriverVersion)  { Write-Log "Driver NVIDIA : $($gpuInfo.DriverVersion)" }
            if ($gpuInfo.MaxCudaVersion) { Write-Log "CUDA max (driver): $($gpuInfo.MaxCudaVersion)" }
        } else {
            Write-Log "No se detectaron GPUs NVIDIA"
        }
        
    } catch {
        Write-Log "Error al detectar GPU: $($_.Exception.Message)" -Level WARN
    }
    
    return $gpuInfo
}

function Get-PyTorchWheelUrl {
    <#
    .SYNOPSIS
        Devuelve la URL del index de PyTorch adecuada segun la compute capability de la GPU
        y la version de CUDA maxima que soporta el driver instalado.

    Mapa de compatibilidad (marzo 2026):
      sm_120+  (Blackwell, RTX 5xxx)  -> cu128
      sm_89-sm_90 (Ada/Hopper, RTX 4xxx, H100) -> cu124
      sm_70-sm_86 (Turing/Ampere, RTX 2xxx-3xxx) -> cu121
      sm <= sm_61 o sin GPU           -> cpu
    #>
    param(
        [string]$ComputeCap,      # e.g. "12.0"  (sm_120)
        [string]$MaxCudaVersion   # e.g. "12.8"
    )

    # Normalizar: "12.0" -> 1200, "8.6" -> 860
    $smInt = 0
    if ($ComputeCap -match "^(\d+)\.(\d+)$") {
        $smInt = [int]$matches[1] * 100 + [int]$matches[2] * 10
    }

    # Normalizar version CUDA del driver: "12.8" -> 128, "11.8" -> 118
    $cudaDriverInt = 0
    if ($MaxCudaVersion -match "^(\d+)\.(\d+)$") {
        $cudaDriverInt = [int]$matches[1] * 10 + [int]$matches[2]
    }

    # Blackwell (sm_120+) -> necesita cu128
    if ($smInt -ge 1200) {
        if ($cudaDriverInt -ge 128) {
            Write-Log "GPU Blackwell (sm_$($smInt/10)) detectada -> intentando PyTorch cu128" -Level SUCCESS
            return "https://download.pytorch.org/whl/cu128"
        } else {
            Write-Log "GPU Blackwell (sm_$($smInt/10)) pero driver CUDA $MaxCudaVersion < 12.8 -> CPU" -Level WARN
            return "cpu"
        }
    }

    # Ada Lovelace / Hopper (sm_89-sm_90)
    if ($smInt -ge 890) {
        Write-Log "GPU Ada/Hopper (sm_$($smInt/10)) -> PyTorch cu124" -Level SUCCESS
        return "https://download.pytorch.org/whl/cu124"
    }

    # Turing / Ampere (sm_70-sm_86)
    if ($smInt -ge 700) {
        Write-Log "GPU Turing/Ampere (sm_$($smInt/10)) -> PyTorch cu121" -Level SUCCESS
        return "https://download.pytorch.org/whl/cu121"
    }

    # GPUs antiguas o sin info
    if ($smInt -gt 0) {
        Write-Log "GPU antigua (sm_$($smInt/10)) -> PyTorch CPU" -Level WARN
        return "cpu"
    }

    return "cpu"
}

function Get-CPUInfo {
    Write-Log "Detectando CPU..."
    
    try {
        $cpu = Get-CimInstance Win32_Processor | Select-Object -First 1
        Write-Log "CPU: $($cpu.Name)" -Level SUCCESS
        Write-Log "Cores fisicos: $($cpu.NumberOfCores), Cores logicos: $($cpu.NumberOfLogicalProcessors)"
        
        return @{
            Name = $cpu.Name
            Cores = $cpu.NumberOfCores
            LogicalProcessors = $cpu.NumberOfLogicalProcessors
        }
        
    } catch {
        Write-Log "Error al detectar CPU: $($_.Exception.Message)" -Level WARN
        return @{
            Name = "Unknown"
            Cores = 4
            LogicalProcessors = 4
        }
    }
}

function Select-OptimalConfiguration {
    param(
        [hashtable]$GPUInfo,
        [hashtable]$CPUInfo
    )
    
    Write-Section "SELECCIONANDO CONFIGURACION OPTIMA"
    
    $config = @{
        Device         = "cpu"
        Model          = "base"
        PyTorchWheelUrl = "cpu"
    }
    
    if ($GPUInfo.HasGPU) {
        $wheelUrl = Get-PyTorchWheelUrl -ComputeCap $GPUInfo.ComputeCap -MaxCudaVersion $GPUInfo.MaxCudaVersion

        if ($wheelUrl -eq "cpu") {
            # GPU detectada pero no compatible con ningun wheel CUDA disponible
            Write-Log "GPU '${$GPUInfo.GPUName}' NO es compatible con PyTorch CUDA disponible -> CPU" -Level WARN
            Write-Log "  Compute capability : $($GPUInfo.ComputeCap)" -Level WARN
            Write-Log "  CUDA driver max    : $($GPUInfo.MaxCudaVersion)" -Level WARN
        } else {
            $config.Device          = "cuda"
            $config.PyTorchWheelUrl = $wheelUrl
            $vram = $GPUInfo.VRAM_MB

            if ($vram -ge 16000)     { $config.Model = "large";  Write-Log "GPU ${vram}MB VRAM -> Modelo: large"  -Level SUCCESS }
            elseif ($vram -ge 10000) { $config.Model = "medium"; Write-Log "GPU ${vram}MB VRAM -> Modelo: medium" -Level SUCCESS }
            elseif ($vram -ge 6000)  { $config.Model = "small";  Write-Log "GPU ${vram}MB VRAM -> Modelo: small"  -Level SUCCESS }
            elseif ($vram -ge 4000)  { $config.Model = "base";   Write-Log "GPU ${vram}MB VRAM -> Modelo: base"   -Level SUCCESS }
            else                     { $config.Model = "tiny";   Write-Log "GPU ${vram}MB VRAM (baja) -> Modelo: tiny" -Level WARN }
        }
    }

    if ($config.Device -eq "cpu") {
        Write-Log "Sin GPU CUDA valida -> Usando CPU"
        $cores = $CPUInfo.Cores
        if ($cores -ge 16)    { $config.Model = "medium"; Write-Log "CPU potente ($cores cores) -> Modelo: medium" -Level SUCCESS }
        elseif ($cores -ge 8) { $config.Model = "small";  Write-Log "CPU estandar ($cores cores) -> Modelo: small"  -Level SUCCESS }
        else                  { $config.Model = "base";   Write-Log "CPU basica ($cores cores) -> Modelo: base"    -Level SUCCESS }
    }
    
    Write-Host "`n+-------------------------------------+" -ForegroundColor Green
    Write-Host "|  CONFIGURACION SELECCIONADA:        |" -ForegroundColor Green
    Write-Host "|  - Dispositivo: $($config.Device.PadRight(20))|" -ForegroundColor Green
    Write-Host "|  - Modelo Whisper: $($config.Model.PadRight(15))|" -ForegroundColor Green
    Write-Host "+-------------------------------------+" -ForegroundColor Green
    
    return $config
}

# --------------------------------------------------
# FUNCIONES DE CONFIGURACION
# --------------------------------------------------

function Save-Configuration {
    param(
        [hashtable]$Config
    )
    
    Write-Section "GUARDANDO CONFIGURACION"
    
    $envPath = "$PSScriptRoot\.env"
    
    try {
        $envContent = @"
# Configuracion generada automaticamente por install.ps1
# Fecha: $(Get-Date -Format "yyyy-MM-dd HH:mm:ss")

WHISPER_DEVICE=$($Config.Device)
WHISPER_MODEL=$($Config.Model)
"@
        
        $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
        [System.IO.File]::WriteAllText($envPath, $envContent, $utf8NoBom)
        
        Write-Log "Configuracion guardada en: $envPath" -Level SUCCESS
        
    } catch {
        Write-Log "Error al guardar configuracion: $($_.Exception.Message)" -Level ERROR
        throw
    }
}

# --------------------------------------------------
# FUNCIONES DE VERIFICACION
# --------------------------------------------------

function Test-Installation {
    Write-Section "VERIFICANDO INSTALACION COMPLETA"
    
    $checks = @(
        @{Name = "whisper"; Test = "import whisper; whisper.__version__"},
        @{Name = "torch"; Test = "import torch; torch.__version__"},
        @{Name = "ffmpeg"; Test = "import ffmpeg"},
        @{Name = "pydub"; Test = "import warnings; warnings.filterwarnings('ignore'); import pydub"},
        @{Name = "tqdm"; Test = "import tqdm"},
        @{Name = "docx"; Test = "import docx"},
        @{Name = "odf"; Test = "import odf"},
        @{Name = "dotenv"; Test = "import dotenv"},
        @{Name = "numpy"; Test = "import numpy"}
    )
    
    $allPassed = $true
    
    foreach ($check in $checks) {
        Write-Host "  Verificando $($check.Name)... " -NoNewline
        
        $result = python -c $check.Test 2>$null
        
        if ($LASTEXITCODE -eq 0) {
            Write-Host "OK" -ForegroundColor Green
        } else {
            Write-Host "FAIL" -ForegroundColor Red
            Write-Log "ERROR: $($check.Name) fallo la verificacion: $result" -Level ERROR
            $allPassed = $false
        }
    }
    
    # Verificar FFmpeg
    Write-Host "  Verificando ffmpeg... " -NoNewline
    $ffmpegPath = Get-FFmpegPath
    if ($ffmpegPath) {
        Write-Host "OK" -ForegroundColor Green
    } else {
        Write-Host "FAIL" -ForegroundColor Red
        $allPassed = $false
    }
    
    # Verificar archivos del proyecto
    Write-Host "  Verificando estructura del proyecto... " -NoNewline
    $requiredFiles = @(
        "main.py",
        "app_config.py",
        "ui\web.py",
        "ui\web_dist\browser\index.html",
        "transcribe\worker.py"
    )
    $missingFiles = @()
    
    foreach ($file in $requiredFiles) {
        if (-not (Test-Path "$PSScriptRoot\$file")) {
            $missingFiles += $file
        }
    }
    
    if ($missingFiles.Count -eq 0) {
        Write-Host "OK" -ForegroundColor Green
    } else {
        Write-Host "FAIL" -ForegroundColor Red
        Write-Log "Archivos faltantes: $($missingFiles -join ', ')" -Level ERROR
        $allPassed = $false
    }
    
    if ($allPassed) {
        Write-Log "Todas las verificaciones pasaron correctamente" -Level SUCCESS
        return $true
    } else {
        Write-Log "Algunas verificaciones fallaron" -Level ERROR
        return $false
    }
}

function Show-Summary {
    param(
        [hashtable]$Config,
        [bool]$Success
    )
    
    $duration = (Get-Date) - $script:InstallStartTime
    
    Write-Host "`n"
    Write-Host ("=" * 70) -ForegroundColor Cyan
    
    if ($Success) {
        Write-Host "  INSTALACION COMPLETADA CON EXITO" -ForegroundColor Green
    } else {
        Write-Host "  INSTALACION COMPLETADA CON ERRORES" -ForegroundColor Red
    }
    
    Write-Host ("=" * 70) -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  Duracion: $($duration.ToString('mm\:ss'))" -ForegroundColor Cyan
    Write-Host "  Dispositivo: $($Config.Device)" -ForegroundColor Cyan
    Write-Host "  Modelo Whisper: $($Config.Model)" -ForegroundColor Cyan
    Write-Host "  Log: $script:LogFile" -ForegroundColor Cyan
    Write-Host ""
    Write-Host ("-" * 70) -ForegroundColor Cyan
    Write-Host "  PARA EJECUTAR LA APLICACION:" -ForegroundColor Yellow
    Write-Host ""
    Write-Host "    1. Activar entorno:" -ForegroundColor White
    Write-Host "       .\venv\Scripts\Activate.ps1" -ForegroundColor Gray
    Write-Host ""
    Write-Host "    2. Ejecutar aplicacion:" -ForegroundColor White
    Write-Host "       python main.py" -ForegroundColor Gray
    Write-Host ""
    Write-Host ("=" * 70) -ForegroundColor Cyan
    Write-Host ""
}

function Test-NodeVersion {
    param([string]$Version)

    if ($Version -notmatch '^v(\d+)\.(\d+)\.(\d+)$') {
        return $false
    }
    $major = [int]$matches[1]
    $minor = [int]$matches[2]
    return ($major -eq 20 -and $minor -ge 19) -or
           ($major -eq 22 -and $minor -ge 12) -or
           ($major -ge 24)
}

function Install-PortableNode {
    param([string]$TempDir)

    $architecture = $env:PROCESSOR_ARCHITECTURE
    if ($env:PROCESSOR_ARCHITEW6432) {
        $architecture = $env:PROCESSOR_ARCHITEW6432
    }
    switch ($architecture) {
        "AMD64" {
            $platform = "x64"
            $expectedHash = "3a86e25cddbf8d669289f91130c59ba6b0d4a0f4726a5a1d85f26ea50806920c"
        }
        "ARM64" {
            $platform = "arm64"
            $expectedHash = "0ac064b041fe012ca8f95ee97f021f1d9538bb01b891d069a26a1874d1a17c20"
        }
        default { throw "Node.js 26.14.0 no esta disponible para la arquitectura Windows $architecture." }
    }

    $archiveName = "node-v26.14.0-win-$platform.zip"
    $archivePath = Join-Path $TempDir $archiveName
    $nodeDir = Join-Path $TempDir "node-v26.14.0-win-$platform"
    $url = "https://nodejs.org/dist/v26.14.0/$archiveName"

    Write-Log "Descargando Node.js 26.14.0 para uso temporal desde nodejs.org..." -Level INFO
    Write-Log "Node.js 26 no esta oficialmente soportado por Angular 20." -Level WARN
    [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    Invoke-WithRetry -OperationName "Descarga de Node.js" -ScriptBlock {
        Invoke-WebRequest -Uri $url -OutFile $archivePath -UseBasicParsing -TimeoutSec 300
    }
    if ((Get-FileHash -Path $archivePath -Algorithm SHA256).Hash -ne $expectedHash) {
        throw "La verificacion SHA-256 de Node.js 26.14.0 fallo; no se usara el archivo descargado."
    }
    Expand-Archive -Path $archivePath -DestinationPath $TempDir
    if (-not (Test-Path (Join-Path $nodeDir "node.exe")) -or
        -not (Test-Path (Join-Path $nodeDir "npm.cmd"))) {
        throw "La distribucion descargada de Node.js no contiene node.exe y npm.cmd."
    }
    return $nodeDir
}

function Build-Frontend {
    $frontendDir = Join-Path $PSScriptRoot "frontend"
    $outputIndex = Join-Path $PSScriptRoot "ui\web_dist\browser\index.html"
    $inputFiles = @(
        "package.json",
        "package-lock.json",
        "angular.json",
        "tsconfig.json",
        "tsconfig.app.json"
    ) | ForEach-Object { Get-Item (Join-Path $frontendDir $_) }
    $inputFiles += @(Get-ChildItem -Path (Join-Path $frontendDir "src") -File -Recurse)
    $needsBuild = -not (Test-Path $outputIndex)
    if (-not $needsBuild) {
        $outputTime = (Get-Item $outputIndex).LastWriteTimeUtc
        $needsBuild = [bool]($inputFiles | Where-Object { $_.LastWriteTimeUtc -gt $outputTime } | Select-Object -First 1)
    }
    if (-not $needsBuild) {
        Write-Log "Frontend Angular compilado y actualizado" -Level INFO
        return
    }
    $originalPath = $env:PATH
    $tempDir = $null
    try {
        $node = Get-Command node.exe -ErrorAction SilentlyContinue
        $npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
        $nodeVersion = $null
        if ($node -and $npm) {
            $nodeVersion = & $node.Source --version
            if ($LASTEXITCODE -ne 0) {
                Write-Log "No se pudo determinar la version de Node.js existente." -Level WARN
                $nodeVersion = $null
            }
        }
        if (-not (Test-NodeVersion -Version $nodeVersion)) {
            Write-Log "Node.js o npm no estan disponibles en una version compatible; se usara Node.js 26.14.0." -Level WARN
            $tempDir = Join-Path ([System.IO.Path]::GetTempPath()) ("transcriptor-node-" + [guid]::NewGuid().ToString("N"))
            New-Item -ItemType Directory -Path $tempDir -ErrorAction Stop | Out-Null
            $nodeDir = Install-PortableNode -TempDir $tempDir
            $env:PATH = "$nodeDir;$originalPath"
        } elseif ($nodeVersion -match '^v(2[5-9]|[3-9]\d|\d{3,})\.') {
            Write-Log "Node.js $nodeVersion no esta oficialmente soportado por Angular 20." -Level WARN
        }

        Write-Log "Instalando dependencias y compilando el frontend Angular..." -Level INFO
        Push-Location $frontendDir
        try {
            npm.cmd ci --no-audit --no-fund
            if ($LASTEXITCODE -ne 0) { throw "npm ci falló con código $LASTEXITCODE." }
            npm.cmd run build
            if ($LASTEXITCODE -ne 0) { throw "El build Angular falló con código $LASTEXITCODE." }
        } finally {
            Pop-Location
        }
    } finally {
        $env:PATH = $originalPath
        if ($tempDir -and (Test-Path $tempDir)) {
            Remove-Item -LiteralPath $tempDir -Recurse -Force -ErrorAction Stop
        }
    }
    if (-not (Test-Path $outputIndex)) {
        throw "El build Angular no generó $outputIndex."
    }
    Write-Log "Frontend Angular compilado en ui\web_dist\browser" -Level SUCCESS
}

# --------------------------------------------------
# SCRIPT PRINCIPAL
# --------------------------------------------------

function Main {
    # Banner
    Write-Host "`n"
    Write-Host ("=" * 70) -ForegroundColor Magenta
    Write-Host "  TRANSCRIPTOR IA - INSTALADOR AUTOMATICO" -ForegroundColor Magenta
    Write-Host "  Version 2.0 - Instalacion Robusta y Automatizada" -ForegroundColor Magenta
    Write-Host ("=" * 70) -ForegroundColor Magenta
    Write-Host ""
    
    # Inicializar log
    "=" * 70 | Out-File -FilePath $script:LogFile -Force
    "Transcriptor IA - Log de Instalacion" | Out-File -FilePath $script:LogFile -Append
    "Fecha: $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')" | Out-File -FilePath $script:LogFile -Append
    "=" * 70 | Out-File -FilePath $script:LogFile -Append
    
    try {
        Build-Frontend

        # Verificar permisos (informativo)
        if (-not (Test-Administrator)) {
            Write-Log "Ejecutando sin privilegios de administrador. Algunas operaciones pueden requerir permisos." -Level WARN
        }
        
        # Verificar conexion
        $hasInternet = Test-InternetConnection
        if (-not $hasInternet) {
            Write-Log "Sin conexion a Internet. La instalacion puede fallar." -Level ERROR
            $response = Read-Host "Desea continuar de todas formas? (S/N)"
            if ($response -ne 'S' -and $response -ne 's') {
                Write-Log "Instalacion cancelada por el usuario"
                return
            }
        }
        
        # 1. Python
        Initialize-PythonEnvironment
        
        # 2. Entorno virtual
        $venvPath = New-VirtualEnvironment
        Enable-VirtualEnvironment -VenvPath $venvPath
        
        # 3. Actualizar pip
        Update-PipTools
        
        # 4. Detectar hardware
        $gpuInfo = Get-NvidiaGPUInfo
        $cpuInfo = Get-CPUInfo
        $config = Select-OptimalConfiguration -GPUInfo $gpuInfo -CPUInfo $cpuInfo
        
        # 5. Instalar dependencias core
        Install-CoreDependencies
        
        # 6. Instalar PyTorch con el wheel correcto para la GPU detectada
        $actualDevice = Install-PyTorch -Device $config.Device -WheelUrl $config.PyTorchWheelUrl

        # Si Install-PyTorch hizo fallback a CPU (GPU incompatible), actualizar config
        if ($actualDevice -eq "cpu" -and $config.Device -eq "cuda") {
            Write-Log "PyTorch no pudo usar CUDA -> ajustando configuracion a CPU" -Level WARN
            $config.Device = "cpu"
            # Recalcular modelo segun CPU
            $cores = $cpuInfo.Cores
            if ($cores -ge 16)    { $config.Model = "medium" }
            elseif ($cores -ge 8) { $config.Model = "small" }
            else                  { $config.Model = "base" }
            Write-Log "Configuracion ajustada: Device=cpu, Modelo=$($config.Model)" -Level WARN
        }
        
        # 7. Instalar Whisper
        Install-Whisper

        # Motor y modelo local para la correccion de texto
        Write-Section "INSTALANDO CORRECTOR LOCAL"
        python -m pip install -r (Join-Path $PSScriptRoot "packaging\requirements-correction.txt") --quiet
        if ($LASTEXITCODE -ne 0) { throw "No se pudo instalar el motor de correccion." }
        python -c "from transformers import Qwen2ForCausalLM; print('Qwen OK')"
        if ($LASTEXITCODE -ne 0) { throw "No se pudo cargar Qwen. Revise las dependencias del entorno virtual." }
        Push-Location $PSScriptRoot
        try {
            python -m transcribe.text_correction --install --data-dir (Join-Path $env:APPDATA "TranscriptorIA")
            if ($LASTEXITCODE -ne 0) { throw "No se pudo descargar el modelo de correccion." }
        } finally {
            Pop-Location
        }
        
        # 8. Instalar FFmpeg
        Install-FFmpeg
        
        # 9. Guardar configuracion
        Save-Configuration -Config $config
        
        # 10. Verificacion final
        $allTestsPassed = Test-Installation
        
        # 11. Resumen
        Show-Summary -Config $config -Success $allTestsPassed
        
        if (-not $allTestsPassed) {
            Write-Log "La instalacion completo pero con algunos errores. Revise el log." -Level WARN
            exit 1
        }
        
        # Si se solicito compilacion, ejecutarla
        if ($Compile -and -not $CompileOnly) {
            Write-Host "`n"
            Write-Host ("=" * 70) -ForegroundColor Cyan
            Write-Host "  INICIANDO COMPILACION A EJECUTABLE" -ForegroundColor Cyan
            Write-Host ("=" * 70) -ForegroundColor Cyan
            Write-Host ""
            
            $compileSuccess = Start-Compilation -OneFile $OneFile -ShowConsole $Console -Clean $Clean
            
            if (-not $compileSuccess) {
                Write-Log "La compilacion fallo. La instalacion esta completa pero no hay ejecutable." -Level WARN
                Write-Host "`nNOTA: Puedes ejecutar la app con: python main.py" -ForegroundColor Yellow
                exit 1
            }
        }
        
    } catch {
        Write-Log "ERROR CRITICO: $($_.Exception.Message)" -Level ERROR
        Write-Log "Stack Trace: $($_.ScriptStackTrace)" -Level ERROR
        
        Write-Host "`n"
        Write-Host ("=" * 70) -ForegroundColor Red
        Write-Host "  INSTALACION FALLIDA" -ForegroundColor Red
        Write-Host ("=" * 70) -ForegroundColor Red
        Write-Host ""
        Write-Host "  Error: $($_.Exception.Message)" -ForegroundColor Red
        Write-Host "  Consulte el log para mas detalles: $script:LogFile" -ForegroundColor Yellow
        Write-Host ""
        
        exit 1
    }
}

# ============================================================================
# FUNCIONES DE COMPILACION
# ============================================================================

function Install-PyInstaller {
    Write-Log "Verificando PyInstaller..." -Level INFO
    
    try {
        $pyInstallerCheck = & ".\venv\Scripts\python.exe" -c "import pyinstaller; print(pyinstaller.__version__)" 2>&1 | Out-String
        
        if ($LASTEXITCODE -eq 0 -and $pyInstallerCheck -match "\d+\.\d+") {
            $version = $pyInstallerCheck.Trim()
            Write-Log "PyInstaller ya instalado (version: $version)" -Level INFO
            return
        }
    } catch {
        # PyInstaller no esta instalado, continuar con instalacion
    }
    
    Write-Log "Instalando PyInstaller..." -Level INFO
    $installOutput = & ".\venv\Scripts\python.exe" -m pip install pyinstaller 2>&1 | Out-String
    
    if ($LASTEXITCODE -ne 0) {
        Write-Log "Error al instalar PyInstaller: $installOutput" -Level ERROR
        throw "Fallo instalacion de PyInstaller"
    }
    
    Write-Log "PyInstaller instalado correctamente" -Level SUCCESS
}

function Remove-OldBuild {
    Write-Log "Limpiando compilaciones anteriores..." -Level INFO
    
    # Cerrar cualquier proceso que pueda estar usando los archivos
    Get-Process -Name "TranscriptorIA" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    
    # Esperar a que se liberen los procesos
    Start-Sleep -Seconds 2
    
    # Intentar eliminar carpetas con reintentos
    $folders = @("dist", "build")
    foreach ($folder in $folders) {
        if (Test-Path $folder) {
            $retries = 3
            $deleted = $false
            
            for ($i = 0; $i -lt $retries; $i++) {
                try {
                    Remove-Item -Path $folder -Recurse -Force -ErrorAction Stop
                    Write-Log "Eliminado: $folder" -Level INFO
                    $deleted = $true
                    break
                } catch {
                    if ($i -lt ($retries - 1)) {
                        Write-Log "Reintentando eliminar $folder (intento $($i+1)/$retries)..." -Level WARN
                        Start-Sleep -Seconds 2
                    } else {
                        Write-Log "No se pudo eliminar $folder completamente. Algunos archivos pueden estar en uso." -Level WARN
                    }
                }
            }
        }
    }
    
    # Eliminar archivos __pycache__ y temporales de compilacion (NO los .spec)
    Get-ChildItem -Filter "*.spec" -File | ForEach-Object {
        Write-Log "Conservando spec existente: $($_.Name)" -Level INFO
    }
    
    Write-Log "Limpieza completada" -Level SUCCESS
}

function Build-Executable {
    param(
        [bool]$OneFile,
        [bool]$ShowConsole
    )
    
    Build-Frontend
    Write-Log "Iniciando compilacion..." -Level INFO
    
    $appName = "TranscriptorIA"
    
    # Construir comando PyInstaller
    $pyInstallerArgs = @(
        "--name=$appName",
        "--noconfirm"
    )
    
    # NO usar --clean aqui, ya limpiamos manualmente antes
    Write-Log "Nota: Se omite --clean de PyInstaller para evitar problemas de permisos" -Level INFO
    
    # Tipo de compilacion
    if ($OneFile) {
        $pyInstallerArgs += "--onefile"
        Write-Log "Modo: Un solo archivo ejecutable" -Level INFO
    } else {
        $pyInstallerArgs += "--onedir"
        Write-Log "Modo: Directorio con ejecutable y dependencias" -Level INFO
    }
    
    # Mostrar/Ocultar consola
    if (-not $ShowConsole) {
        $pyInstallerArgs += "--windowed"
        Write-Log "Consola: Oculta (modo GUI)" -Level INFO
    } else {
        $pyInstallerArgs += "--console"
        Write-Log "Consola: Visible (modo debug)" -Level INFO
    }
    
    # Icono (si existe)
    if (Test-Path "icon.ico") {
        $pyInstallerArgs += "--icon=icon.ico"
        Write-Log "Icono encontrado: icon.ico" -Level INFO
    }
    
    # Agregar datos necesarios
    $pyInstallerArgs += "--add-data=ffmpeg;ffmpeg"
    $pyInstallerArgs += "--add-data=$PSScriptRoot\ui\web_dist\browser;web"
    $pyInstallerArgs += "--collect-all=transformers"
    $pyInstallerArgs += "--collect-all=tokenizers"
    $pyInstallerArgs += "--collect-all=safetensors"
    
    if (Test-Path ".env") {
        $pyInstallerArgs += "--add-data=.env;."
    }
    
    # Agregar assets de Whisper
    try {
        $whisperPath = & ".\venv\Scripts\python.exe" -c "import whisper, os; print(os.path.dirname(whisper.__file__))" 2>$null
        if ($whisperPath -and (Test-Path "$whisperPath\assets")) {
            $pyInstallerArgs += "--add-data=$whisperPath\assets;whisper\assets"
            Write-Log "Assets de Whisper encontrados" -Level INFO
        }
    } catch {
        Write-Log "No se pudieron detectar assets de Whisper" -Level WARN
    }
    
    # Modulos ocultos (incluir todas las dependencias criticas)
    $hiddenImports = @(
        "whisper", 
        "torch", 
        "torchaudio", 
        "pydub", 
        "numpy", 
        "tqdm", 
        "dotenv", 
        "docx", 
        "odf", 
        "srt", 
        "ffmpeg",
        "numba",
        "llvmlite",
        "numba.core",
        "numba.core.typing",
        "numba.core.typing.typeof"
    )
    foreach ($module in $hiddenImports) {
        $pyInstallerArgs += "--hidden-import=$module"
    }
    
    # Excluir modulos innecesarios
    $excludeModules = @("matplotlib", "pytest", "IPython", "jupyter")
    foreach ($module in $excludeModules) {
        $pyInstallerArgs += "--exclude-module=$module"
    }
    
    # Archivo principal
    $pyInstallerArgs += "main.py"
    
    Write-Log "Ejecutando PyInstaller..." -Level INFO
    Write-Host "  Compilando (esto puede tardar varios minutos)..." -ForegroundColor Yellow
    
    $pyInstallerExe = ".\venv\Scripts\pyinstaller.exe"
    
    # Ejecutar PyInstaller de manera simple y directa
    try {
        $pyInstallerProcess = Start-Process -FilePath $pyInstallerExe -ArgumentList $pyInstallerArgs -Wait -PassThru -NoNewWindow
        $exitCode = $pyInstallerProcess.ExitCode
    } catch {
        Write-Log "Error al ejecutar PyInstaller: $_" -Level ERROR
        throw "Fallo al iniciar PyInstaller"
    }
    
    if ($exitCode -ne 0) {
        Write-Log "PyInstaller termino con codigo de error: $exitCode" -Level ERROR
        throw "PyInstaller fallo con codigo $exitCode"
    }
    
    # Esperar un momento para que el sistema operativo libere los archivos
    Start-Sleep -Seconds 2
    
    Write-Log "PyInstaller completado exitosamente" -Level SUCCESS
}

function Test-CompiledExecutable {
    param([bool]$OneFile)
    
    Write-Log "Verificando ejecutable..." -Level INFO
    
    $exePath = if ($OneFile) { "dist\TranscriptorIA.exe" } else { "dist\TranscriptorIA\TranscriptorIA.exe" }
    
    # Esperar hasta 10 segundos para que aparezca el archivo
    $maxWait = 10
    $waited = 0
    while (-not (Test-Path $exePath) -and $waited -lt $maxWait) {
        Start-Sleep -Seconds 1
        $waited++
    }
    
    if (-not (Test-Path $exePath)) {
        Write-Log "No se encontro el ejecutable en: $exePath" -Level ERROR
        Write-Log "Contenido de dist/:" -Level INFO
        if (Test-Path "dist") {
            Get-ChildItem "dist" -Recurse | Select-Object -First 10 | ForEach-Object {
                Write-Log "  $($_.FullName)" -Level INFO
            }
        }
        return $false
    }
    
    $exeSize = (Get-Item $exePath).Length / 1MB
    Write-Log "Ejecutable creado: $exePath ($([math]::Round($exeSize, 2)) MB)" -Level SUCCESS
    
    return $true
}

function Show-CompilationSummary {
    param([string]$Duration, [bool]$OneFile)
    
    Write-Host "`n"
    Write-Host ("=" * 70) -ForegroundColor Green
    Write-Host "  COMPILACION COMPLETADA CON EXITO" -ForegroundColor Green
    Write-Host ("=" * 70) -ForegroundColor Green
    Write-Host ""
    Write-Host "  Duracion: $Duration" -ForegroundColor Cyan
    Write-Host ""
    Write-Host "  EJECUTAR:" -ForegroundColor Yellow
    if ($OneFile) {
        Write-Host "    .\dist\TranscriptorIA.exe" -ForegroundColor White
    } else {
        Write-Host "    .\dist\TranscriptorIA\TranscriptorIA.exe" -ForegroundColor White
    }
    Write-Host ""
    Write-Host ("=" * 70) -ForegroundColor Green
    Write-Host ""
}

function Start-Compilation {
    param([bool]$OneFile, [bool]$ShowConsole, [bool]$Clean)
    
    $compileStartTime = Get-Date
    
    try {
        Install-PyInstaller
        if ($Clean) { Remove-OldBuild }
        Build-Executable -OneFile $OneFile -ShowConsole $ShowConsole
        $success = Test-CompiledExecutable -OneFile $OneFile
        
        if ($success) {
            $duration = (Get-Date) - $compileStartTime
            $durationStr = "{0:mm}:{0:ss}" -f $duration
            Show-CompilationSummary -Duration $durationStr -OneFile $OneFile
            
            # Crear acceso directo en la raiz del proyecto
            Create-Shortcut -OneFile $OneFile
            Register-ContextMenu -OneFile $OneFile
            
            return $true
        } else {
            Write-Log "La compilacion no produjo un ejecutable valido" -Level ERROR
            throw "Fallo verificacion de ejecutable"
        }
    } catch {
        Write-Log "Error durante el proceso de compilacion: $_" -Level ERROR
        return $false
    }
}

function Create-Shortcut {
    param([bool]$OneFile)
    
    try {
        $WshShell = New-Object -comObject WScript.Shell
        $ShortcutPath = "$PSScriptRoot\Transcriptor IA.lnk"
        $Shortcut = $WshShell.CreateShortcut($ShortcutPath)
        
        if ($OneFile) {
            $Shortcut.TargetPath = "$PSScriptRoot\dist\TranscriptorIA.exe"
            $Shortcut.WorkingDirectory = "$PSScriptRoot\dist"
        } else {
            $Shortcut.TargetPath = "$PSScriptRoot\dist\TranscriptorIA\TranscriptorIA.exe"
            $Shortcut.WorkingDirectory = "$PSScriptRoot\dist\TranscriptorIA"
        }
        
        $Shortcut.Description = "Transcriptor IA - Transcripcion de Audio y Video con OpenAI Whisper"
        $Shortcut.Save()
        
        Write-Log "Acceso directo creado: Transcriptor IA.lnk" -Level SUCCESS
        
        Write-Host ""
        Write-Host ("=" * 70) -ForegroundColor Green
        Write-Host "  ACCESO DIRECTO CREADO" -ForegroundColor Green
        Write-Host ("=" * 70) -ForegroundColor Green
        Write-Host ""
        Write-Host "  Ubicacion: Transcriptor IA.lnk" -ForegroundColor Cyan
        Write-Host "  Haz doble click para ejecutar la aplicacion" -ForegroundColor Yellow
        Write-Host ""
        
    } catch {
        Write-Log "No se pudo crear el acceso directo: $_" -Level WARN
    }
}

function Register-ContextMenu {
    param([bool]$OneFile)

    try {
        $exePath = if ($OneFile) {
            "$PSScriptRoot\dist\TranscriptorIA.exe"
        } else {
            "$PSScriptRoot\dist\TranscriptorIA\TranscriptorIA.exe"
        }

        if (-not (Test-Path $exePath)) {
            Write-Log "No se registró menú contextual: ejecutable no encontrado en $exePath" -Level WARN
            return
        }

        # Mismos formatos soportados por la app
        $extensions = @(
            '.wav', '.mp3', '.m4a', '.aac', '.flac', '.ogg', '.opus', '.wma', '.aiff', '.aif',
            '.amr', '.ac3', '.mka', '.mpa', '.mp2', '.caf',
            '.mp4', '.m4v', '.mov', '.mkv', '.avi', '.wmv', '.flv', '.webm', '.mpeg', '.mpg',
            '.3gp', '.3g2', '.ts', '.m2ts', '.mts'
        )

        $launcherScript = "$PSScriptRoot\OpenWithTranscriptorIA.ps1"
        if (-not (Test-Path $launcherScript)) {
            Write-Log "No se registró menú contextual: faltó el lanzador $launcherScript" -Level WARN
            return
        }

        foreach ($ext in $extensions) {
            $menuKey = "HKCU:\Software\Classes\SystemFileAssociations\$ext\shell\TranscriptorIA"
            $cmdKey = "$menuKey\command"

            New-Item -Path $menuKey -Force | Out-Null
            New-Item -Path $cmdKey -Force | Out-Null

            Set-ItemProperty -Path $menuKey -Name 'MUIVerb' -Value 'Abrir con Transcriptor IA' -Type String
            Set-ItemProperty -Path $menuKey -Name 'Icon' -Value $exePath -Type String
            Set-ItemProperty -Path $menuKey -Name 'MultiSelectModel' -Value 'Player' -Type String
            # Explorer puede lanzar una vez por archivo; el lanzador agrega rutas y abre una sola app.
            Set-Item -Path $cmdKey -Value "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$launcherScript`" `"%1`""
        }

        Write-Log "Menú contextual registrado para formatos multimedia soportados (usuario actual)" -Level SUCCESS
    } catch {
        Write-Log "No se pudo registrar el menú contextual: $_" -Level WARN
    }
}

# ============================================================================
# PUNTO DE ENTRADA
# ============================================================================

if ($CompileOnly) {
    Write-Host ""
    Write-Host ("=" * 70) -ForegroundColor Cyan
    Write-Host "  TRANSCRIPTOR IA - COMPILADOR" -ForegroundColor Cyan
    Write-Host ("=" * 70) -ForegroundColor Cyan
    Write-Host ""
    
    try {
        $compileSuccess = Start-Compilation -OneFile $OneFile -ShowConsole $Console -Clean $Clean
        
        if ($compileSuccess) {
            Write-Host "`nCOMPILACION EXITOSA" -ForegroundColor Green
            exit 0
        } else {
            Write-Host "`nCOMPILACION FALLIDA" -ForegroundColor Red
            exit 1
        }
    } catch {
        Write-Host "`nERROR: $($_.Exception.Message)" -ForegroundColor Red
        exit 1
    }
}

# Ejecutar instalacion
Main
