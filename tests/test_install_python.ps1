$ErrorActionPreference = "Stop"
$installer = Join-Path (Split-Path $PSScriptRoot -Parent) "install.ps1"
$tokens = $null
$errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($installer, [ref]$tokens, [ref]$errors)
if ($errors.Count -ne 0) { throw "install.ps1 contiene errores de sintaxis: $errors" }
foreach ($name in @("Test-PythonRuntime", "Test-PythonCompatibility", "Initialize-PythonEnvironment")) {
    $definition = $ast.Find({
        param($node)
        $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name
    }, $true)
    if (-not $definition) { throw "No se encontro la funcion $name." }
    Invoke-Expression $definition.Extent.Text
}

$pythonExe = (Get-Command python -CommandType Application | Select-Object -First 1).Source
function Write-Log { param($Message, $Level) }
function Write-Section { param($Title) }

$oldHome = $env:PYTHONHOME
try {
    if (-not (Test-PythonRuntime $pythonExe)) { throw "El Python de prueba no funciona." }
    $env:PYTHONHOME = Join-Path $env:TEMP ("python-inexistente-" + [guid]::NewGuid().ToString("N"))
    $version = & $pythonExe --version 2>&1
    if ($LASTEXITCODE -ne 0 -or $version -notmatch "Python 3\.") {
        throw "La prueba necesita un Python que responda a --version incluso con PYTHONHOME incorrecto."
    }
    if (Test-PythonRuntime $pythonExe) { throw "Se acepto un Python que no puede cargar encodings." }
} finally {
    $env:PYTHONHOME = $oldHome
}

$oldPath = $env:Path
try {
    function Get-PythonVersion { return [version]"3.11.9" }
    function Get-Command { param($Name, $ErrorAction) return [pscustomobject]@{ Source = "C:\roto\python.exe" } }
    $script:localCalls = 0
    function Test-PythonRuntime { param($PythonExe) return ($PythonExe -eq "C:\local\python.exe") }
    function Install-LocalPython { $script:localCalls++; return "C:\local\python.exe" }
    function Install-Python { throw "No debe modificarse el Python instalado." }

    Initialize-PythonEnvironment
    if ($script:localCalls -ne 1 -or -not $env:Path.StartsWith("C:\local;")) {
        throw "No se selecciono el Python local para sustituir al Python defectuoso."
    }

    $env:Path = $oldPath
    function Test-PythonRuntime { param($PythonExe) return $true }
    Initialize-PythonEnvironment
    if ($script:localCalls -ne 1 -or $env:Path -ne $oldPath) {
        throw "Se descargo Python local aunque el Python existente funciona."
    }

    function Test-PythonRuntime { param($PythonExe) return $false }
    try {
        Initialize-PythonEnvironment
        throw "Se acepto un Python local que no funciona."
    } catch {
        if ($_.Exception.Message -notmatch "Python local no puede iniciar") { throw }
    }
} finally {
    $env:Path = $oldPath
}
Write-Host "Pruebas de deteccion de Python superadas."
