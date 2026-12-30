param(
    [switch]$IncludeDocs,
    [switch]$SkipClean
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root

$AppName = 'InstrumentAutomationStudio'
$DistDir = Join-Path $Root "dist\$AppName"

if (-not (python -m PyInstaller --version 2>$null)) {
    throw 'PyInstaller is not installed. Run: pip install pyinstaller'
}

$running = Get-Process -Name $AppName -ErrorAction SilentlyContinue
if ($running) {
    Write-Host "Stopping running $AppName process..."
    $running | Stop-Process -Force
    Start-Sleep -Milliseconds 500
}

$pyiArgs = @(
    '-m', 'PyInstaller',
    '--noconfirm',
    '--onedir',
    '--windowed',
    '--name', $AppName,
    '--add-data', 'app/gui/locales/Languages_List.json;app/gui/locales',
    '--add-data', 'app/gui/locales/languages;app/gui/locales/languages',
    '--hidden-import', 'pyvisa',
    '--hidden-import', 'app.core.visa.instrument_discovery',
    '--collect-submodules', 'pyvisa',
    '--exclude-module', 'pyvisa.testsuite',
    '--exclude-module', 'pytest'
)

if (-not $SkipClean) {
    $pyiArgs += '--clean'
}

python -c "import pyvisa_py" 2>$null
if ($LASTEXITCODE -eq 0) {
    $pyiArgs += @('--hidden-import', 'pyvisa_py')
}

$pyiArgs += 'main.py'

Write-Host "Building $AppName..."
& python @pyiArgs
if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller failed with exit code $LASTEXITCODE"
}

function Copy-FilteredTree {
    param(
        [string]$Source,
        [string]$Destination,
        [string[]]$ExcludeDirs = @(),
        [string[]]$ExcludeFiles = @()
    )
    if (Test-Path $Destination) {
        Remove-Item -Recurse -Force $Destination
    }
    New-Item -ItemType Directory -Force -Path $Destination | Out-Null

    $roboArgs = @($Source, $Destination, '/E', '/NFL', '/NDL', '/NJH', '/NJS', '/NC', '/NS')
    if ($ExcludeDirs.Count -gt 0) {
        $roboArgs += '/XD'
        $roboArgs += $ExcludeDirs
    }
    if ($ExcludeFiles.Count -gt 0) {
        $roboArgs += '/XF'
        $roboArgs += $ExcludeFiles
    }
    & robocopy @roboArgs | Out-Null
    if ($LASTEXITCODE -ge 8) {
        throw "robocopy failed ($LASTEXITCODE) copying $Source -> $Destination"
    }
}

$instExcludeDirs = if ($IncludeDocs) { @() } else { @('doc') }
Copy-FilteredTree `
    -Source (Join-Path $Root 'Instruments') `
    -Destination (Join-Path $DistDir 'Instruments') `
    -ExcludeDirs $instExcludeDirs

Copy-FilteredTree `
    -Source (Join-Path $Root 'Scripts') `
    -Destination (Join-Path $DistDir 'Scripts') `
    -ExcludeDirs @('log', '_manual_log', '__pycache__') `
    -ExcludeFiles @('*.csv', '*.jsonl')

$distLocales = Join-Path $DistDir 'locales'
Copy-FilteredTree `
    -Source (Join-Path $Root 'app\gui\locales\languages') `
    -Destination (Join-Path $distLocales 'languages')
Copy-Item -Force `
    (Join-Path $Root 'app\gui\locales\Languages_List.json') `
    (Join-Path $distLocales 'Languages_List.json')

Write-Host "Build complete: $DistDir\$AppName.exe"
