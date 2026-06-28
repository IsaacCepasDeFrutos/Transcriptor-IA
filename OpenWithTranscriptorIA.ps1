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
$mutexName = 'TranscriptorIA.OpenWith.Queue'
$mutex = New-Object System.Threading.Mutex($false, $mutexName)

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

    $acquired = $false
    try {
        $acquired = $mutex.WaitOne(5000)
        if (-not $acquired) { return }

        $queued = Read-QueueFile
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

        if ($launchPaths.Count -eq 0) { return }

        $exePath = Get-AppExecutable
        if (-not $exePath) { return }

        # Pasar un único archivo JSON evita que rutas con espacios se fragmenten.
        # Usar formato --flag=valor es más robusto con Start-Process + .exe en Windows.
        Start-Process -FilePath $exePath -ArgumentList @("--startup-paths-file=$queueFile") | Out-Null
    } finally {
        if ($acquired) {
            try { $mutex.ReleaseMutex() | Out-Null } catch {}
        }
    }
}

if ($FlushQueue) {
    Invoke-FlushQueue
    exit 0
}

$normalizedPaths = @()
foreach ($pathValue in $Paths) {
    $normalized = Normalize-PathValue $pathValue
    if ($normalized) {
        $normalizedPaths += $normalized
    }
}

if ($normalizedPaths.Count -eq 0) {
    exit 0
}

$acquired = $false
$shouldScheduleFlush = $false
try {
    $acquired = $mutex.WaitOne(5000)
    if (-not $acquired) { exit 1 }

    $existing = Read-QueueFile
    $combined = @()
    foreach ($item in @($existing + $normalizedPaths)) {
        $normalized = Normalize-PathValue $item
        if ($normalized -and -not ($combined -contains $normalized)) {
            $combined += $normalized
        }
    }
    Write-QueueFile -Items $combined

    if (-not (Test-Path $flagFile)) {
        New-Item -ItemType File -Path $flagFile -Force | Out-Null
        $shouldScheduleFlush = $true
    }
} finally {
    if ($acquired) {
        try { $mutex.ReleaseMutex() | Out-Null } catch {}
    }
}

if ($shouldScheduleFlush) {
    Start-Process -WindowStyle Hidden -FilePath 'powershell.exe' -ArgumentList @(
        '-NoProfile',
        '-ExecutionPolicy', 'Bypass',
        '-File', $PSCommandPath,
        '-FlushQueue'
    ) | Out-Null
}
