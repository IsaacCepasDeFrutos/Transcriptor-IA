$ErrorActionPreference = "Stop"
$installer = Join-Path (Split-Path $PSScriptRoot -Parent) "install.ps1"
$tokens = $null
$errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($installer, [ref]$tokens, [ref]$errors)
if ($errors.Count -ne 0) { throw "install.ps1 contiene errores de sintaxis: $errors" }
foreach ($name in @("Test-VirtualEnvironment", "New-VirtualEnvironment")) {
    $definition = $ast.Find({
        param($node)
        $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name
    }, $true)
    if (-not $definition) { throw "No se encontro la funcion $name." }
    Invoke-Expression $definition.Extent.Text
}
function Write-Log { param($Message, $Level) }
function Write-Section { param($Title) }

$tempDir = Join-Path ([System.IO.Path]::GetTempPath()) ("transcriptor-venv-test-" + [guid]::NewGuid().ToString("N"))
try {
    New-Item -ItemType Directory -Path $tempDir | Out-Null
    Push-Location $tempDir
    try {
        $venvPath = New-VirtualEnvironment
        if (-not (Test-VirtualEnvironment $venvPath)) { throw "No se creo un entorno valido." }

        $marker = Join-Path $venvPath "archivo-conservado.txt"
        Set-Content -Path $marker -Value "conservar"
        $activate = Join-Path $venvPath "Scripts\Activate.ps1"
        Remove-Item -LiteralPath $activate
        if (Test-VirtualEnvironment $venvPath) { throw "Se acepto un entorno sin activacion." }
        $venvPath = New-VirtualEnvironment
        if (-not (Test-VirtualEnvironment $venvPath) -or -not (Test-Path $marker)) {
            throw "La reparacion no restauro el entorno o elimino archivos existentes."
        }

        function python { throw "Un entorno valido no debe recrearse." }
        $venvPath = New-VirtualEnvironment
        if (-not (Test-Path $marker)) { throw "Se perdieron archivos al reutilizar el entorno." }
        Remove-Item Function:\python

        Remove-Item -LiteralPath $activate
        function python { $global:LASTEXITCODE = 7 }
        try {
            New-VirtualEnvironment
            throw "No se detecto el fallo de Python."
        } catch {
            if ($_.Exception.Message -notmatch "codigo 7") { throw }
        }
        if (-not (Test-Path $marker)) { throw "Se perdieron archivos tras fallar la reparacion." }
    } finally {
        Pop-Location
    }
} finally {
    if (Test-Path $tempDir) { Remove-Item -LiteralPath $tempDir -Recurse -Force }
}
Write-Host "Pruebas del entorno virtual superadas."
