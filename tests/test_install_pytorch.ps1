$ErrorActionPreference = "Stop"
# Pruebas aisladas de la deteccion de GPU y la instalacion de PyTorch de install.ps1.
# No usan red, GPU ni el entorno virtual real: nvidia-smi y python son dobles.
$installer = Join-Path (Split-Path $PSScriptRoot -Parent) "install.ps1"
$tokens = $null
$errors = $null
$ast = [System.Management.Automation.Language.Parser]::ParseFile($installer, [ref]$tokens, [ref]$errors)
if ($errors.Count -ne 0) { throw "install.ps1 contiene errores de sintaxis: $errors" }
foreach ($name in @(
    "Get-NvidiaCudaVersionFromText", "Get-NvidiaDriverVersionFromText", "Get-CudaVersionForDriver",
    "Invoke-NvidiaSmi", "Get-NvidiaGPUInfo", "Get-PyTorchWheelUrl", "Remove-ExistingPyTorch",
    "Install-TorchWheel", "Test-Accelerator", "Install-PyTorch"
)) {
    $definition = $ast.Find({
        param($node)
        $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name
    }, $true)
    if (-not $definition) { throw "No se encontro la funcion $name." }
    Invoke-Expression $definition.Extent.Text
}

$script:Logs = New-Object System.Collections.Generic.List[string]
function Write-Log { param($Message, $Level = "INFO") $script:Logs.Add("[$Level] $Message") }
function Write-Section { param($Title) }
function Invoke-WithRetry { param($ScriptBlock, $MaxRetries, $DelaySeconds, $OperationName) & $ScriptBlock }
function Assert-Equal {
    param($Name, $Actual, $Expected)
    if ("$Actual" -ne "$Expected") { throw "${Name}: se esperaba '$Expected' y se obtuvo '$Actual'" }
}
function Assert-Logged {
    param($Name, $Pattern)
    if (-not ($script:Logs | Where-Object { $_ -match $Pattern })) { throw "${Name}: falta un mensaje que coincida con '$Pattern'" }
}

# Cabeceras reales de varias generaciones de nvidia-smi
$header124 = "| NVIDIA-SMI 551.61                 Driver Version: 551.61         CUDA Version: 12.4     |"
$header128 = "| NVIDIA-SMI 572.16                 Driver Version: 572.16         CUDA Version: 12.8     |"
$headerUmd = "| NVIDIA-SMI 620.73                 KMD Version: 620.73        CUDA UMD Version: 13.5     |"
$headerUnknown = "| NVIDIA-SMI 700.10                 KMD Version: 700.10        Runtime: desconocido   |"
$queryUmd = @(
    "Driver Version                                         : 620.73 [Deprecated]",
    "CUDA Version                                           : 13.5 [Deprecated]",
    "KMD Version                                            : 620.73",
    "CUDA UMD Version                                       : 13.5"
) -join "`n"

Assert-Equal "cabecera CUDA 12.4" (Get-NvidiaCudaVersionFromText $header124) "12.4"
Assert-Equal "driver 12.4" (Get-NvidiaDriverVersionFromText $header124) "551.61"
Assert-Equal "cabecera CUDA 12.8" (Get-NvidiaCudaVersionFromText $header128) "12.8"
Assert-Equal "cabecera CUDA UMD 13.5" (Get-NvidiaCudaVersionFromText $headerUmd) "13.5"
Assert-Equal "driver KMD" (Get-NvidiaDriverVersionFromText $headerUmd) "620.73"
Assert-Equal "nvidia-smi -q" (Get-NvidiaCudaVersionFromText $queryUmd) "13.5"
Assert-Equal "cabecera sin CUDA" (Get-NvidiaCudaVersionFromText $headerUnknown) ""
Assert-Equal "driver R620" (Get-CudaVersionForDriver "620.73") "13.5"
Assert-Equal "driver R595" (Get-CudaVersionForDriver "595.12") "13.2"
Assert-Equal "driver 576" (Get-CudaVersionForDriver "576.02") "12.9"
Assert-Equal "driver 572" (Get-CudaVersionForDriver "572.16") "12.8"
Assert-Equal "driver 551" (Get-CudaVersionForDriver "551.61") "12.4"
Assert-Equal "driver R470" (Get-CudaVersionForDriver "472.12") ""

# Matriz GPU + driver -> rueda de PyTorch
$matrix = @(
    @("12.0", "13.5", "cu132"), @("12.0", "13.2", "cu132"), @("12.0", "13.1", "cu130"),
    @("12.0", "12.9", "cu128"), @("12.0", "12.8", "cu128"), @("12.0", "12.6", "cpu"),
    @("10.0", "12.8", "cu128"), @("8.9", "13.2", "cu132"), @("8.6", "13.0", "cu130"),
    @("8.6", "12.4", "cu126"), @("7.5", "12.0", "cu126"), @("7.0", "13.5", "cu126"),
    @("6.1", "12.6", "cu126"), @("5.0", "13.0", "cu126"), @("3.7", "11.4", "cpu"),
    @("8.6", "11.8", "cpu"), @("", "13.5", "cpu"), @("8.6", "", "cpu")
)
foreach ($case in $matrix) {
    $url = Get-PyTorchWheelUrl -ComputeCap $case[0] -MaxCudaVersion $case[1]
    Assert-Equal "rueda para sm $($case[0]) y CUDA $($case[1])" ($url -replace "^.*/", "") $case[2]
}

# Deteccion con un doble de nvidia-smi
function nvidia-smi {
    $joined = $args -join " "
    $global:LASTEXITCODE = 0
    switch ($script:Scenario) {
        "falla" {
            $global:LASTEXITCODE = 9
            return "NVIDIA-SMI has failed because it couldn't communicate with the NVIDIA driver."
        }
        "antiguo" {
            if ($joined -match "compute_cap") { $global:LASTEXITCODE = 2; return 'Field "compute_cap" is not a valid field to query.' }
            if ($joined -match "--query-gpu") { return "Tesla K80, 11441, 472.12" }
            return "| NVIDIA-SMI 472.12    Driver Version: 472.12    CUDA Version: 11.4     |"
        }
    }
    if ($joined -match "--query-gpu") { return $script:Query }
    if ($joined -eq "-q") { return $script:Details }
    return @("+-------------+", $script:Header, "+-------------+")
}
function Get-Command {
    param($Name, $ErrorAction)
    if ($Name -eq "nvidia-smi" -and $script:Scenario -eq "ninguna") { return $null }
    Microsoft.PowerShell.Core\Get-Command $Name -ErrorAction SilentlyContinue
}
function Invoke-Detection {
    param($Scenario)
    $script:Scenario = $Scenario
    $script:Logs.Clear()
    $info = Get-NvidiaGPUInfo
    $info.Wheel = (Get-PyTorchWheelUrl -ComputeCap $info.ComputeCap -MaxCudaVersion $info.MaxCudaVersion) -replace "^.*/", ""
    return $info
}

$script:Query = "NVIDIA GeForce RTX 3060, 12288, 8.6, 551.61"; $script:Header = $header124; $script:Details = ""
$info = Invoke-Detection "cuda124"
Assert-Equal "GPU con CUDA 12.4" "$($info.HasGPU):$($info.ComputeCap):$($info.MaxCudaVersion):$($info.Wheel)" "True:8.6:12.4:cu126"

$script:Query = "NVIDIA GeForce RTX 5080, 16303, 12.0, 572.16"; $script:Header = $header128
$info = Invoke-Detection "cuda128"
Assert-Equal "Blackwell con CUDA 12.8" "$($info.MaxCudaVersion):$($info.Wheel)" "12.8:cu128"

# Caso real del issue: la cabecera ya no contiene "CUDA Version:"
$script:Query = "NVIDIA GeForce RTX 5070 Laptop GPU, 8151, 12.0, 620.73"; $script:Header = $headerUmd
$info = Invoke-Detection "umd"
Assert-Equal "Blackwell con CUDA UMD 13.5" "$($info.GPUName):$($info.VRAM_MB):$($info.DriverVersion):$($info.MaxCudaVersion):$($info.Wheel)" `
    "NVIDIA GeForce RTX 5070 Laptop GPU:8151:620.73:13.5:cu132"

$script:Header = $headerUnknown; $script:Details = $queryUmd -split "`n"
$info = Invoke-Detection "respaldo-q"
Assert-Equal "respaldo con nvidia-smi -q" "$($info.MaxCudaVersion):$($info.Wheel)" "13.5:cu132"
Assert-Logged "fuente nvidia-smi -q" "segun nvidia-smi -q"

$script:Query = "NVIDIA RTX 4000 Ada Generation, 20475, 8.9, 595.12"; $script:Details = "sin datos"
$info = Invoke-Detection "respaldo-driver"
Assert-Equal "respaldo con la tabla de drivers" "$($info.MaxCudaVersion):$($info.Wheel)" "13.2:cu132"
Assert-Logged "fuente tabla de drivers" "tabla de drivers"

$script:Query = @("NVIDIA T400, 2048, 7.5, 595.12", "NVIDIA GeForce RTX 3090, 24576, 8.6, 595.12"); $script:Header = $headerUmd
$info = Invoke-Detection "varias"
Assert-Equal "se elige la GPU con mas VRAM" "$($info.GPUName):$($info.VRAM_MB)" "NVIDIA GeForce RTX 3090:24576"

$info = Invoke-Detection "antiguo"
Assert-Equal "driver sin compute_cap" "$($info.HasGPU):$($info.ComputeCap):$($info.DriverVersion):$($info.MaxCudaVersion):$($info.Wheel)" "True::472.12:11.4:cpu"

$info = Invoke-Detection "ninguna"
Assert-Equal "sin nvidia-smi" "$($info.HasGPU):$($info.Wheel)" "False:cpu"
Assert-Logged "aviso sin nvidia-smi" "nvidia-smi no encontrado"

$info = Invoke-Detection "falla"
Assert-Equal "nvidia-smi que falla" $info.HasGPU $false
Assert-Logged "aviso accionable de nvidia-smi" "couldn't communicate"
Assert-Logged "accion para el driver" "actualiza su driver"

# Instalacion de PyTorch con pip y transcribe.device simulados
$cu132 = "https://download.pytorch.org/whl/cu132"
$cpuUrl = "https://download.pytorch.org/whl/cpu"
function python {
    $joined = $args -join " "
    $global:LASTEXITCODE = 0
    if ($joined -eq "-m pip uninstall torchvision -y --quiet") {
        if ($script:FailRemoval) { $global:LASTEXITCODE = 1 }
        return
    }
    if ($joined -eq "-c import torch; print('installed')") { $global:LASTEXITCODE = 1; return }
    if ($joined -match "^-m pip uninstall torch( torchaudio)? -y --quiet$") { return }
    if ($joined -like "-m pip install *") {
        if ($joined -match "torchaudio|torchvision") { throw "Se intento instalar torchaudio o torchvision: $joined" }
        $script:Installs.Add($joined)
        if ($script:FailIndex -and $joined -like "*--index-url $($script:FailIndex) *") { $global:LASTEXITCODE = 1 }
        return "Successfully installed torch"
    }
    if ($joined -eq "-c import torch; print(torch.__version__)") { return "2.16.0" }
    if ($joined -like "-m transcribe.device --device * --check") {
        $script:Checks.Add($joined)
        if ($script:CheckOk) { return "DEVICE_OK:cuda:GPU de prueba" }
        $global:LASTEXITCODE = 3
        return @("DEVICE_FAIL:fallo simulado", "AVISO:detalle simulado")
    }
    throw "Comando inesperado: python $joined"
}
function Invoke-Install {
    param($Device, $WheelUrl, [switch]$CheckFails, $FailIndex)
    $script:Installs = New-Object System.Collections.Generic.List[string]
    $script:Checks = New-Object System.Collections.Generic.List[string]
    $script:CheckOk = -not $CheckFails
    $script:FailIndex = $FailIndex
    $script:FailRemoval = $false
    $script:AcceleratorWarning = $null
    $script:Logs.Clear()
    return Install-PyTorch -Device $Device -WheelUrl $WheelUrl
}

$result = Invoke-Install -Device "cpu" -WheelUrl "cpu"
Assert-Equal "CPU: resultado" $result "cpu"
Assert-Equal "CPU: instalaciones" ($script:Installs -join "|") "-m pip install torch --index-url $cpuUrl --no-cache-dir"
Assert-Equal "CPU: sin comprobacion" $script:Checks.Count 0

$result = Invoke-Install -Device "cuda" -WheelUrl $cu132
if ($result -isnot [string]) { throw "Install-PyTorch debe devolver solo el dispositivo, no la salida de pip: $result" }
Assert-Equal "CUDA: resultado" $result "cuda"
Assert-Equal "CUDA: instalaciones" ($script:Installs -join "|") "-m pip install torch --index-url $cu132 --no-cache-dir"
Assert-Equal "CUDA: comprobacion" ($script:Checks -join "|") "-m transcribe.device --device cuda --check"

$result = Invoke-Install -Device "cuda" -WheelUrl $cu132 -CheckFails
Assert-Equal "CUDA que falla: resultado" $result "cpu"
Assert-Equal "CUDA que falla: instalaciones" ($script:Installs -join "|") `
    "-m pip install torch --index-url $cu132 --no-cache-dir|-m pip install torch --index-url $cpuUrl --no-cache-dir"
Assert-Equal "CUDA que falla: aviso" $script:AcceleratorWarning "fallo simulado"
Assert-Logged "detalle del fallo" "detalle simulado"
Assert-Logged "accion tras fallar CUDA" "actualiza el driver NVIDIA"

$result = Invoke-Install -Device "cuda" -WheelUrl $cu132 -FailIndex $cu132
Assert-Equal "CUDA sin rueda: resultado" $result "cpu"
Assert-Equal "CUDA sin rueda: instalaciones" ($script:Installs -join "|") `
    "-m pip install torch --index-url $cu132 --no-cache-dir|-m pip install torch --index-url $cpuUrl --no-cache-dir"
Assert-Equal "CUDA sin rueda: sin comprobacion" $script:Checks.Count 0
if ($script:AcceleratorWarning -notmatch "No se pudo instalar PyTorch con CUDA") { throw "Falta el aviso de descarga CUDA fallida." }

$script:FailRemoval = $true
try {
    Install-PyTorch -Device "cpu" -WheelUrl "cpu" | Out-Null
    throw "Se ignoro el fallo al retirar torchvision."
} catch {
    if ($_.Exception.Message -notmatch "torchvision del entorno") { throw }
}

# Update-PipTools: pip se reintenta de verdad. Un pip que falla no lanza excepcion,
# asi que sin comprobar $LASTEXITCODE Invoke-WithRetry nunca reintentaba.
foreach ($name in @("Invoke-WithRetry", "Update-PipTools")) {
    $definition = $ast.Find({
        param($node)
        $node -is [System.Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq $name
    }, $true)
    if (-not $definition) { throw "No se encontro la funcion $name." }
    Invoke-Expression $definition.Extent.Text
}
function Start-Sleep { param($Seconds) }
function python {
    $joined = $args -join " "
    $global:LASTEXITCODE = 0
    if ($joined -eq "-m pip --version") { return "pip 99.0" }
    $script:PipCalls.Add($joined)
    if ($script:PipFailures -gt 0) {
        $script:PipFailures--
        $global:LASTEXITCODE = 1
    }
}
$pipArgs = "-m pip install --upgrade pip setuptools<82 wheel --quiet --no-warn-script-location"

$script:PipCalls = New-Object System.Collections.Generic.List[string]
$script:PipFailures = 1
$script:Logs.Clear()
Update-PipTools | Out-Null
Assert-Equal "pip reintentado tras un fallo" ($script:PipCalls -join "|") "$pipArgs|$pipArgs"
Assert-Logged "reintento de pip" "Intento 1/3 fallo"

$script:PipCalls.Clear()
$script:PipFailures = 9
$script:Logs.Clear()
try {
    Update-PipTools | Out-Null
    throw "Update-PipTools no fallo con pip roto."
} catch {
    if ($_.Exception.Message -notmatch "pip install fallo con codigo 1") { throw }
}
Assert-Equal "pip intentado 3 veces" $script:PipCalls.Count 3
Assert-Logged "fallo definitivo de pip" "Actualizacion de pip fallo despues de 3 intentos"

Write-Host "Pruebas de PyTorch del instalador (PowerShell) superadas."
