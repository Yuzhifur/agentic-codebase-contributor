Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Get-Python311Command {
    $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
    if ($pyLauncher) {
        & py -3.11 -c "import sys; print(sys.executable)" *> $null
        if ($LASTEXITCODE -eq 0) {
            return @{
                Executable = "py"
                Prefix = @("-3.11")
            }
        }
    }

    $candidates = @(
        (Join-Path $env:LOCALAPPDATA "Programs\\Python\\Python311\\python.exe"),
        (Join-Path $env:LOCALAPPDATA "Python\\pythoncore-3.11-64\\python.exe")
    )
    foreach ($candidate in $candidates) {
        if (Test-Path $candidate) {
            return @{
                Executable = $candidate
                Prefix = @()
            }
        }
    }

    throw 'Python 3.11 was not found. Install it or make `py -3.11` available first.'
}

function Invoke-Python311 {
    param(
        [Parameter(Mandatory = $true)]
        [string[]]$Arguments
    )

    & $script:Python311.Executable @($script:Python311.Prefix + $Arguments)
    if ($LASTEXITCODE -ne 0) {
        throw "Python 3.11 command failed: $($script:Python311.Executable)"
    }
}

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Set-Location $repoRoot

$script:Python311 = Get-Python311Command
$resolvedPython = & $script:Python311.Executable @($script:Python311.Prefix + @("-c", "import sys; print(sys.executable)"))
if ($LASTEXITCODE -ne 0) {
    throw "Unable to resolve the Python 3.11 executable."
}

Write-Host "Using Python 3.11: $resolvedPython"

$venvConfigPath = Join-Path $repoRoot ".venv\\pyvenv.cfg"
if (Test-Path $venvConfigPath) {
    $venvVersionLine = Get-Content $venvConfigPath | Where-Object { $_ -like "version = *" } | Select-Object -First 1
    if (-not $venvVersionLine -or $venvVersionLine -notlike "version = 3.11*") {
        throw ".venv already exists but is not using Python 3.11. Remove .venv and rerun this script."
    }
    Write-Host "Reusing existing Python 3.11 virtual environment."
} else {
    Write-Host "Creating .venv with Python 3.11..."
    Invoke-Python311 -Arguments @("-m", "venv", ".venv")
}

$venvPython = Join-Path $repoRoot ".venv\\Scripts\\python.exe"
if (-not (Test-Path $venvPython)) {
    throw "Expected virtualenv interpreter was not created at .venv\\Scripts\\python.exe."
}

Write-Host "Installing the package into .venv..."
& $venvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) {
    throw "Failed to upgrade pip in .venv."
}

& $venvPython -m pip install -e .
if ($LASTEXITCODE -ne 0) {
    throw "Failed to install the project in editable mode."
}

$ghCommand = Get-Command gh -ErrorAction SilentlyContinue
if (-not $ghCommand) {
    Write-Warning 'GitHub CLI (`gh`) was not found on PATH. Install it from https://cli.github.com/.'
} else {
    & gh auth status
    if ($LASTEXITCODE -ne 0) {
        Write-Warning 'GitHub CLI is installed but not authenticated. Run `gh auth login`.'
    }
}

$gitUserName = git config --global user.name
$gitUserEmail = git config --global user.email
if (-not $gitUserName -or -not $gitUserEmail) {
    Write-Warning 'Git identity is incomplete. Set `git config --global user.name` and `git config --global user.email`.'
}

Write-Host ""
Write-Host "Bootstrap complete."
Write-Host "Next steps:"
Write-Host "  .\\.venv\\Scripts\\contributor.exe doctor --profile profiles\\example.toml"
