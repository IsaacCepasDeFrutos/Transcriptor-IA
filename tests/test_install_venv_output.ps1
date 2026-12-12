$ErrorActionPreference = "Stop"
$installer = Join-Path (Split-Path $PSScriptRoot -Parent) "install.ps1"
$tokens = $null
$errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($installer, [ref]$tokens, [ref]$errors)
if ($errors.Count -ne 0) { throw "install.ps1 contiene errores de sintaxis: $errors" }
$definition = $ast.Find({
    param($node)
    $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq "New-VirtualEnvironment"
}, $true)
if (-not $definition) { throw "No se encontro New-VirtualEnvironment." }
Invoke-Expression $definition.Extent.Text

$pythonExe = (Get-Command python -CommandType Application | Select-Object -First 1).Source
$script:logs = @()
$script:valid = $false
function Write-Log { param($Message, $Level) $script:logs += $Message }
function Write-Section { param($Title) }
function Test-VirtualEnvironment { param($VenvPath) return $script:valid }
function python {
    & $pythonExe -c "import sys; print('salida de prueba'); print('error de prueba', file=sys.stderr); sys.exit($script:exitCode)"
}

$tempDir = Join-Path ([System.IO.Path]::GetTempPath()) ("transcriptor-venv-output-" + [guid]::NewGuid().ToString("N"))
try {
    New-Item -ItemType Directory -Path $tempDir | Out-Null
    Push-Location $tempDir
    try {
        New-Item -ItemType Directory -Path "venv" | Out-Null
        $marker = Join-Path "venv" "archivo-conservado.txt"
        Set-Content -Path $marker -Value "conservar"
        $script:exitCode = 7
        try {
            New-VirtualEnvironment
            throw "No se detecto el fallo de Python."
        } catch {
            if ($_.Exception.Message -notmatch "codigo 7") { throw }
        }
        if (-not ($script:logs -match "salida de prueba") -or -not ($script:logs -match "error de prueba")) {
            throw "No se registraron stdout y stderr de Python."
        }
        if (-not (Test-Path $marker)) { throw "Se perdieron archivos tras fallar la reparacion." }
        if ($ErrorActionPreference -ne "Stop") { throw "Se modifico la preferencia de errores del llamador." }

        $script:logs = @()
        $script:exitCode = 0
        $script:valid = $true
        Remove-Item -LiteralPath "venv" -Recurse -Force
        $result = New-VirtualEnvironment
        if ($result -ne ".\venv" -or $result -is [array]) { throw "La salida de Python contamino la ruta devuelta." }
        if (-not ($script:logs -match "error de prueba")) { throw "No se registro stderr en caso de exito." }

        $script:usedBootstrap = $false
        $script:BootstrapPython = "localPython"
        function localPython { $script:usedBootstrap = $true; python }
        $result = New-VirtualEnvironment
        if (-not $script:usedBootstrap) { throw "No se uso el Python local para crear el entorno virtual." }
    } finally {
        $script:BootstrapPython = $null
        Pop-Location
    }
} finally {
    if (Test-Path $tempDir) { Remove-Item -LiteralPath $tempDir -Recurse -Force }
}
Write-Host "Pruebas de salida del entorno virtual superadas."
