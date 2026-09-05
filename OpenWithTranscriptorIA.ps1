# OpenWithTranscriptorIA.ps1
# Agrega rutas recibidas desde el menú contextual y lanza una sola instancia
# de Transcriptor IA con todas ellas como argumentos.

param(
    [switch]$FlushQueue,
    [Parameter(ValueFromRemainingArguments = $true)]
    [string[]]$Paths
)

$ErrorActionPreference = 'Stop'

$queueDir = Join-Path $env:APPDATA 'TranscriptorIA'
$queueFile = Join-Path $queueDir 'openwith_queue.json'
$flagFile = Join-Path $queueDir 'openwith_pending.flag'
$debugLog = Join-Path $queueDir 'openwith_debug.log'
$mutexName = 'TranscriptorIA.OpenWith.Queue'
$mutex = New-Object System.Threading.Mutex($false, $mutexName)

function Write-DebugLog {
    param([string]$Message)
    try {
        New-Item -ItemType Directory -Path $queueDir -Force | Out-Null
        $ts = Get-Date -Format 'yyyy-MM-dd HH:mm:ss.fff'
        Add-Content -Path $debugLog -Value "[$ts] $Message" -Encoding UTF8
    } catch {
        # best-effort
    }
}

function Normalize-PathValue {
    param([string]$Value)
    if (-not $Value) { return $null }
    
    $normalized = $Value.Trim()
    
    # Limpiar comillas dobles/simples/llaves si envuelven todo
    while ($normalized -and (
        ($normalized.StartsWith('"') -and $normalized.EndsWith('"')) -or
        ($normalized.StartsWith("'") -and $normalized.EndsWith("'")) -or
        ($normalized.StartsWith('{') -and $normalized.EndsWith('}'))
    )) {
        $normalized = $normalized.Substring(1, $normalized.Length - 2).Trim()
    }
    
    # Validar que la ruta exista (previene rutas corruptas)
    if ($normalized -and (Test-Path $normalized -PathType Leaf)) {
        # Resolver ruta completa en caso de rutas relativas
        $normalized = (Resolve-Path $normalized -ErrorAction SilentlyContinue).ProviderPath
        return $normalized
    }
    
    return $normalized
}

function Get-AppExecutable {
    $oneDirExe = Join-Path $PSScriptRoot 'dist\TranscriptorIA\TranscriptorIA.exe'
    $oneFileExe = Join-Path $PSScriptRoot 'dist\TranscriptorIA.exe'
    
    Write-DebugLog "Buscando ejecutable: oneDirExe=$oneDirExe"
    Write-DebugLog "Buscando ejecutable: oneFileExe=$oneFileExe"
    
    if (Test-Path $oneDirExe) {
        Write-DebugLog "Ejecutable encontrado (uno a uno): $oneDirExe"
        return $oneDirExe
    }
    if (Test-Path $oneFileExe) {
        Write-DebugLog "Ejecutable encontrado (una sola línea): $oneFileExe"
        return $oneFileExe
    }
    
    Write-DebugLog "ERROR: Ejecutable NO ENCONTRADO en $PSScriptRoot/dist/"
    return $null
}

function Read-QueueFile {
    if (-not (Test-Path $queueFile)) { return ,@() }
    try {
        $raw = Get-Content -Path $queueFile -Raw -Encoding UTF8
        if (-not $raw) { return ,@() }
        $parsed = $raw | ConvertFrom-Json -ErrorAction Stop
        if ($parsed -is [System.Array]) { return ,@($parsed) }
        if ($parsed) { return ,@($parsed) }
        return ,@()
    } catch {
        Write-DebugLog "ERROR leyendo cola JSON: $_"
        return ,@()
    }
}

function Write-QueueFile {
    param([string[]]$Items)
    try {
        New-Item -ItemType Directory -Path $queueDir -Force | Out-Null
        $uniqueItems = @()
        $seen = @{}
        foreach ($item in $Items) {
            $key = ($item -as [string]).ToLower()
            if ($key -and -not $seen.ContainsKey($key)) {
                $uniqueItems += $item
                $seen[$key] = $true
            }
        }
        $json = ConvertTo-Json -InputObject @($uniqueItems) -Depth 2 -Compress
        # PowerShell 5.1 escribe BOM con -Encoding UTF8; Python espera UTF-8 normal.
        [System.IO.File]::WriteAllText($queueFile, $json, (New-Object System.Text.UTF8Encoding($false)))
        Write-DebugLog "Cola escrita: $queueFile con $($uniqueItems.Count) item(s) únicos"
    } catch {
        Write-DebugLog "ERROR escribiendo cola: $_"
    }
}

function Invoke-FlushQueue {
    Start-Sleep -Milliseconds 700
    Write-DebugLog "FlushQueue iniciado"

    $acquired = $false
    try {
        # Intentar adquirir mutex con timeout de 5 segundos
        $acquired = $mutex.WaitOne(5000)
        if (-not $acquired) {
            Write-DebugLog "ERROR FlushQueue: no pudo adquirir mutex después de 5s"
            return
        }

        $queued = Read-QueueFile
        Write-DebugLog "FlushQueue lee cola con $($queued.Count) item(s)"
        
        # Eliminar flagFile para indicar que se procesó
        if (Test-Path $flagFile) {
            Remove-Item -Path $flagFile -Force -ErrorAction SilentlyContinue
        }

        $launchPaths = @()
        foreach ($item in $queued) {
            $normalized = Normalize-PathValue $item
            if ($normalized -and -not ($launchPaths -contains $normalized)) {
                $launchPaths += $normalized
            }
        }

        if ($launchPaths.Count -eq 0) {
            Write-DebugLog "FlushQueue: sin rutas válidas para lanzar (puede ser normal si todos los archivos ya se procesaron)"
            return
        }

        $exePath = Get-AppExecutable
        if (-not $exePath) {
            Write-DebugLog "ERROR FlushQueue: ejecutable no encontrado en dist/"
            return
        }

        Write-DebugLog "FlushQueue: lanzando app con $($launchPaths.Count) archivo(s)"
        Start-Process -FilePath $exePath -ArgumentList @("--startup-paths-file=$queueFile") | Out-Null
        Write-DebugLog "FlushQueue: proceso de app lanzado exitosamente"
    } catch {
        Write-DebugLog "ERROR FlushQueue: $_"
    } finally {
        if ($acquired) {
            try { $mutex.ReleaseMutex() | Out-Null } catch {}
        }
    }
}

if ($FlushQueue) {
    Write-DebugLog "Invocación con -FlushQueue"
    Invoke-FlushQueue
    exit 0
}

Write-DebugLog "Invocación Click Derecho. Archivos recibidos: $($Paths.Count)"

$normalizedPaths = @()
foreach ($pathValue in $Paths) {
    if ($pathValue) {
        $normalized = Normalize-PathValue $pathValue
        if ($normalized) {
            Write-DebugLog "Ruta normalizada: $normalized"
            $normalizedPaths += $normalized
        } else {
            Write-DebugLog "ADVERTENCIA: No se pudo normalizar ruta: $pathValue"
        }
    }
}

Write-DebugLog "Total rutas válidas: $($normalizedPaths.Count)"

if ($normalizedPaths.Count -eq 0) {
    Write-DebugLog "Sin archivos válidos; saliendo"
    exit 0
}

$acquired = $false
$shouldScheduleFlush = $false
try {
    # Intentar adquirir mutex para escritura segura de cola
    $acquired = $mutex.WaitOne(5000)
    if (-not $acquired) {
        Write-DebugLog "ERROR: No se pudo adquirir mutex en invocación principal (timeout)"
        # Continuar de todas formas, pero con logging
    }

    # Leer cola existente
    $existing = Read-QueueFile
    Write-DebugLog "Cola existente: $($existing.Count) item(s)"
    
    # Combinar rutas existentes + nuevas, deduplicar
    $combined = @()
    $seen = @{}
    
    # Primero agregar existentes
    foreach ($item in $existing) {
        $key = ($item -as [string]).ToLower()
        if ($key -and -not $seen.ContainsKey($key)) {
            $combined += $item
            $seen[$key] = $true
        }
    }
    
    # Luego agregar nuevas
    foreach ($item in $normalizedPaths) {
        $key = ($item -as [string]).ToLower()
        if ($key -and -not $seen.ContainsKey($key)) {
            $combined += $item
            $seen[$key] = $true
        }
    }
    
    Write-DebugLog "Cola combinada: $($combined.Count) item(s) únicos"
    
    # Escribir cola a disco
    Write-QueueFile -Items $combined

    # Verificar si ya existe flagFile (indica que ya hay un FlushQueue programado)
    $flagExists = Test-Path $flagFile
    Write-DebugLog "FlagFile existe: $flagExists"
    
    if (-not $flagExists) {
        # Crear flagFile para indicar que debe hacerse FlushQueue
        try {
            New-Item -ItemType File -Path $flagFile -Force | Out-Null
            $shouldScheduleFlush = $true
            Write-DebugLog "FlagFile creado; se programará FlushQueue"
        } catch {
            Write-DebugLog "ERROR creando flagFile: $_"
        }
    } else {
        Write-DebugLog "FlagFile ya existe; FlushQueue ya está programado"
    }
} finally {
    if ($acquired) {
        try { $mutex.ReleaseMutex() | Out-Null } catch {}
    }
}

if ($shouldScheduleFlush) {
    Write-DebugLog "Lanzando FlushQueue en background (powershell oculto)"
    Start-Process -WindowStyle Hidden -FilePath 'powershell.exe' -ArgumentList @(
        '-NoProfile',
        '-ExecutionPolicy', 'Bypass',
        '-File', $PSCommandPath,
        '-FlushQueue'
    ) | Out-Null
    Write-DebugLog "FlushQueue programado en background"
} else {
    Write-DebugLog "No se programó FlushQueue (ya estaba programado o no fue necesario)"
}

Write-DebugLog "Invocación completada exitosamente"
