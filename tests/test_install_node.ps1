$ErrorActionPreference = "Stop"
$installer = Join-Path (Split-Path $PSScriptRoot -Parent) "install.ps1"
$tokens = $null
$errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($installer, [ref]$tokens, [ref]$errors)
if ($errors.Count -ne 0) { throw "install.ps1 contiene errores de sintaxis: $errors" }

foreach ($name in @("Test-NodeVersion", "Install-PortableNode")) {
    $definition = $ast.Find({
        param($node)
        $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name
    }, $true)
    if (-not $definition) { throw "No se encontro la funcion $name." }
    Invoke-Expression $definition.Extent.Text
}

foreach ($case in @(
    @("v20.18.9", $false), @("v20.19.0", $true),
    @("v21.99.0", $false), @("v22.11.9", $false), @("v22.12.0", $true),
    @("v23.0.0", $false), @("v24.0.0", $true), @("v26.14.0", $true),
    @("v26.14.0-rc.1", $false), @("", $false)
)) {
    if ((Test-NodeVersion $case[0]) -ne $case[1]) {
        throw "Resultado inesperado para la version '$($case[0])'."
    }
}

$buildDefinition = $ast.Find({
    param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq "Build-Frontend"
}, $true)
Invoke-Expression ($buildDefinition.Extent.Text.Replace('$PSScriptRoot', '$script:fixtureRoot'))

function Write-Log { param($Message, $Level) }
function Invoke-WithRetry { param($OperationName, $ScriptBlock) & $ScriptBlock }
function Invoke-WebRequest {
    param($Uri, $OutFile, [switch]$UseBasicParsing, $TimeoutSec)
    Set-Content -LiteralPath $OutFile -Value "archivo alterado"
}
function Expand-Archive { throw "No se debe descomprimir un archivo alterado." }

$tempDir = Join-Path ([System.IO.Path]::GetTempPath()) ("transcriptor-node-test-" + [guid]::NewGuid().ToString("N"))
$originalArchitecture = $env:PROCESSOR_ARCHITECTURE
$originalWowArchitecture = $env:PROCESSOR_ARCHITEW6432
try {
    New-Item -ItemType Directory -Path $tempDir | Out-Null
    $env:PROCESSOR_ARCHITECTURE = "AMD64"
    $env:PROCESSOR_ARCHITEW6432 = ""
    try {
        Install-PortableNode -TempDir $tempDir
        throw "Se acepto un archivo con SHA-256 incorrecto."
    } catch {
        if ($_.Exception.Message -notmatch "verificacion SHA-256") { throw }
    }
    $env:PROCESSOR_ARCHITECTURE = "x86"
    try {
        Install-PortableNode -TempDir $tempDir
        throw "Se acepto una arquitectura no soportada."
    } catch {
        if ($_.Exception.Message -notmatch "arquitectura Windows") { throw }
    }

    $script:fixtureRoot = Join-Path $tempDir "fixture"
    $frontend = Join-Path $script:fixtureRoot "frontend"
    New-Item -ItemType Directory -Path (Join-Path $frontend "src") -Force | Out-Null
    foreach ($file in @("package.json", "package-lock.json", "angular.json", "tsconfig.json", "tsconfig.app.json")) {
        New-Item -ItemType File -Path (Join-Path $frontend $file) | Out-Null
    }
    function Get-Command { param($Name, $ErrorAction) return $null }
    function Install-PortableNode {
        param($TempDir)
        $script:nodeTempDir = $TempDir
        throw "fallo de descarga simulado"
    }
    $originalPath = $env:PATH
    try {
        Build-Frontend
        throw "No se notifico el error de descarga."
    } catch {
        if ($_.Exception.Message -notmatch "fallo de descarga simulado") { throw }
    }
    if ($env:PATH -ne $originalPath -or (Test-Path $script:nodeTempDir)) {
        throw "La instalacion fallida no restauro PATH o dejo archivos temporales."
    }

    $outputDir = Join-Path $script:fixtureRoot "ui\web_dist\browser"
    New-Item -ItemType Directory -Path $outputDir -Force | Out-Null
    $output = New-Item -ItemType File -Path (Join-Path $outputDir "index.html")
    $output.LastWriteTimeUtc = [datetime]::UtcNow.AddMinutes(1)
    $script:nodeTempDir = $null
    Build-Frontend
    if ($script:nodeTempDir) { throw "Se intento instalar Node.js para un frontend actualizado." }
} finally {
    $env:PROCESSOR_ARCHITECTURE = $originalArchitecture
    $env:PROCESSOR_ARCHITEW6432 = $originalWowArchitecture
    if (Test-Path $tempDir) { Remove-Item -LiteralPath $tempDir -Recurse -Force }
}
Write-Host "Pruebas de Node.js del instalador superadas."
