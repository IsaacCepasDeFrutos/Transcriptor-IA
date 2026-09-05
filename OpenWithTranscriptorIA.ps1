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
    if ($normalized.StartsWith('"') -and $normalized.EndsWith('"')) {
        $normalized = $normalized.Substring(1, $normalized.Length - 2)
    }
    if ($normalized.StartsWith("'") -and $normalized.EndsWith("'")) {
        $normalized = $normalized.Substring(1, $normalized.Length - 2)
    }
    if ($normalized.StartsWith('{') -and $normalized.EndsWith('}')) {
        $normalized = $normalized.Substring(1, $normalized.Length - 2)
    }
    return $normalized
}

function Get-AppExecutable {
    $oneDirExe = Join-Path $PSScriptRoot 'dist\TranscriptorIA\TranscriptorIA.exe'
    $oneFileExe = Join-Path $PSScriptRoot 'dist\TranscriptorIA.exe'
    if (Test-Path $oneDirExe) { return $oneDirExe }
    if (Test-Path $oneFileExe) { return $oneFileExe }
    return $null
}

function Read-QueueFile {
    if (-not (Test-Path $queueFile)) { return @() }
    try {
        $raw = Get-Content -Path $queueFile -Raw -Encoding UTF8
        if (-not $raw) { return @() }
        $parsed = $raw | ConvertFrom-Json
        if ($parsed -is [System.Array]) { return @($parsed) }
        if ($parsed) { return @($parsed) }
        return @()
    } catch {
        return @()
    }
}

function Write-QueueFile {
    param([string[]]$Items)
    New-Item -ItemType Directory -Path $queueDir -Force | Out-Null
    $Items | ConvertTo-Json -Depth 2 | Set-Content -Path $queueFile -Encoding UTF8
}

function Invoke-FlushQueue {
    Start-Sleep -Milliseconds 700
    Write-DebugLog "FlushQueue iniciado"

    $acquired = $false
    try {
        $acquired = $mutex.WaitOne(5000)
        if (-not $acquired) {
            Write-DebugLog "FlushQueue no pudo adquirir mutex"
            return
        }

        $queued = Read-QueueFile
        Write-DebugLog "FlushQueue lee cola con $($queued.Count) item(s): $($queued -join ' | ')"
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
            Write-DebugLog "FlushQueue sin rutas válidas para lanzar"
            return
        }

        $exePath = Get-AppExecutable
        if (-not $exePath) {
            Write-DebugLog "FlushQueue no encuentra ejecutable"
            return
        }

        # Pasar un único archivo JSON evita que rutas con espacios se fragmenten.
        # Usar formato --flag=valor es más robusto con Start-Process + .exe en Windows.
        Write-DebugLog "FlushQueue lanza exe=$exePath con queueFile=$queueFile y rutas=$($launchPaths -join ' | ')"
        Start-Process -FilePath $exePath -ArgumentList @("--startup-paths-file=$queueFile") | Out-Null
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

Write-DebugLog "Invocación OpenWith. Paths raw count=$($Paths.Count): $($Paths -join ' | ')"

$normalizedPaths = @()
foreach ($pathValue in $Paths) {
    $normalized = Normalize-PathValue $pathValue
    if ($normalized) {
        $normalizedPaths += $normalized
    }
}

Write-DebugLog "Paths normalizados count=$($normalizedPaths.Count): $($normalizedPaths -join ' | ')"

if ($normalizedPaths.Count -eq 0) {
    Write-DebugLog "Sin paths normalizados; saliendo"
    exit 0
}

$acquired = $false
$shouldScheduleFlush = $false
try {
    $acquired = $mutex.WaitOne(5000)
    if (-not $acquired) {
        Write-DebugLog "No se pudo adquirir mutex en invocación principal"
        exit 1
    }

    $existing = Read-QueueFile
    Write-DebugLog "Cola existente count=$($existing.Count): $($existing -join ' | ')"
    $combined = @()
    foreach ($item in @($existing + $normalizedPaths)) {
        $normalized = Normalize-PathValue $item
        if ($normalized -and -not ($combined -contains $normalized)) {
            $combined += $normalized
        }
    }
    Write-QueueFile -Items $combined
    Write-DebugLog "Cola combinada count=$($combined.Count): $($combined -join ' | ')"

    if (-not (Test-Path $flagFile)) {
        New-Item -ItemType File -Path $flagFile -Force | Out-Null
        $shouldScheduleFlush = $true
        Write-DebugLog "Se crea flagFile y se programará FlushQueue"
    } else {
        Write-DebugLog "flagFile ya existía; no se programa nuevo FlushQueue"
    }
} finally {
    if ($acquired) {
        try { $mutex.ReleaseMutex() | Out-Null } catch {}
    }
}

if ($shouldScheduleFlush) {
    Write-DebugLog "Lanzando powershell oculto para FlushQueue"
    Start-Process -WindowStyle Hidden -FilePath 'powershell.exe' -ArgumentList @(
        '-NoProfile',
        '-ExecutionPolicy', 'Bypass',
        '-File', $PSCommandPath,
        '-FlushQueue'
    ) | Out-Null
}
