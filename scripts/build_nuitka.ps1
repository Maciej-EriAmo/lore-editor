# Budowa samodzielnej aplikacji Lore Editor (Nuitka standalone)
# Wymaga: Python 3.10+; cynober-db 9.0.0 z GitHuba (DBase), python-docx, spylls
# Wynik: dist\run_lore_editor.dist\  oraz  dist\LoreEditor-<ver>-win64.zip
param(
    [switch]$OneFile,
    [switch]$SkipZip,
    [switch]$Install
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent (Split-Path -Parent $MyInvocation.MyCommand.Path)
$Dist = Join-Path $RepoRoot "dist"
$Entry = Join-Path $RepoRoot "run_lore_editor.py"
$Pyproject = Join-Path $RepoRoot "pyproject.toml"

# Wersja z pyproject.toml
$Version = "0.0.0"
if (Test-Path $Pyproject) {
    $m = Select-String -Path $Pyproject -Pattern 'version\s*=\s*"([^"]+)"' | Select-Object -First 1
    if ($m) { $Version = $m.Matches[0].Groups[1].Value }
}
$FileVersion = if ($Version -match '^\d+\.\d+\.\d+') { "$Version.0" } else { "0.0.0.0" }

Write-Host "=== Lore Editor $Version - Nuitka standalone ===" -ForegroundColor Cyan

# pip pisze ostrzezenia na stderr - nie przerywaj buildu
$prevEap = $ErrorActionPreference
$ErrorActionPreference = "Continue"
# cynober-db wyłącznie z GitHuba (commit jak w pyproject.toml) — NIE z PyPI
python -m pip install --upgrade "nuitka" "ordered-set" "zstandard" "cynober-db @ git+https://github.com/Maciej-EriAmo/DBase.git@87916bd0b9ebd33641a0eb31e3b0fe418733af27" "python-docx>=1.1.0" "spylls>=0.1.7"
if ($LASTEXITCODE -ne 0) {
    $ErrorActionPreference = $prevEap
    throw "pip install failed: $LASTEXITCODE"
}
$ErrorActionPreference = $prevEap

$modules = @(
    "cynober_worlds", "cynober_world_shards", "cynober_auto_flush",
    "cynober_replicate", "cynober_client", "cynober_rpc", "cynober_client_config",
    "cynober_query_engine", "cynober_lambda_bridge", "cynober_ops",
    "cynober_media_rpc",
    # cynober-db 9.0: tożsamość węzła + pinning serwera (Cynober-Secure-1.3)
    "karmazyn_identity",
    "karmazyn_kernel", "karmazyn_substrate", "karmazyn_store", "karmazyn_kafd",
    "karmazyn_atom", "karmazyn_atomstore", "karmazyn_exec", "karmazyn_proca",
    # multimedia (Dołącz plik / podgląd / KAFS) — bez tego standalone nie ładuje grafik
    "karmazyn_media", "karmazyn_media_preview", "karmazyn_media_canvas",
    "karmazyn_media_incremental"
)

$dataDir = Join-Path $RepoRoot "lore\data"
$localesDir = Join-Path $RepoRoot "lore\locales"
$include = @(
    "--include-package=lore",
    "--include-package-data=lore",
    "--include-package=spylls",
    "--include-package=docx",
    "--include-package=lxml",
    # podgląd JPEG/PNG w karmazyn_media_preview
    "--include-package=PIL",
    "--include-data-dir=${dataDir}=lore/data",
    # EN UI + help (PL jest wbudowany w i18n/core.py)
    "--include-data-dir=${localesDir}=lore/locales"
)
$include += $modules | ForEach-Object { "--include-module=$_" }

$Icon = Join-Path $RepoRoot "vendor\Astraedit\astraedit.ico"
$iconArgs = @()
if (Test-Path $Icon) {
    $iconArgs = @("--windows-icon-from-ico=$Icon")
}

$nuitkaArgs = @(
    "-m", "nuitka",
    "--standalone",
    "--assume-yes-for-downloads",
    "--enable-plugin=tk-inter",
    "--output-dir=$Dist",
    "--remove-output",
    "--company-name=EriAmo",
    "--product-name=Lore Editor",
    "--file-description=Lore Editor - edytor lore dla pisarzy",
    "--file-version=$FileVersion",
    "--product-version=$FileVersion",
    "--copyright=MIT",
    "--windows-console-mode=disable"
) + $iconArgs + $include + @($Entry)

if ($OneFile) {
    $nuitkaArgs = @("-m", "nuitka", "--onefile") + $nuitkaArgs[2..($nuitkaArgs.Length - 1)]
}

Write-Host "Nuitka start - moze potrwac 5-20 min..."
Push-Location $RepoRoot
try {
    & python @nuitkaArgs
    if ($LASTEXITCODE -ne 0) { throw "Nuitka exit $LASTEXITCODE" }
} finally {
    Pop-Location
}

$DistFolder = Join-Path $Dist "run_lore_editor.dist"
# Najpierw świeży build (.dist / onefile w dist\), nigdy dist\archive\ ze starą wersją
$exe = Get-ChildItem -Path $DistFolder -Filter "run_lore_editor.exe" -ErrorAction SilentlyContinue | Select-Object -First 1
if (-not $exe) {
    $exe = Get-ChildItem -Path $Dist -Filter "run_lore_editor.exe" -File -ErrorAction SilentlyContinue | Select-Object -First 1
}

if ($exe) {
    $mb = [math]::Round($exe.Length / 1MB, 1)
    Write-Host ("EXE: {0} ({1} MB)" -f $exe.FullName, $mb) -ForegroundColor Green
} elseif (Test-Path $DistFolder) {
    Write-Host "Folder: $DistFolder" -ForegroundColor Green
} else {
    throw "Brak wyniku w $Dist"
}

if (-not $SkipZip -and -not $OneFile -and (Test-Path $DistFolder)) {
    $ZipName = "LoreEditor-$Version-win64.zip"
    $ZipPath = Join-Path $Dist $ZipName
    if (Test-Path $ZipPath) { Remove-Item $ZipPath -Force }
    Write-Host "Pakowanie $ZipName ..."
    Compress-Archive -Path (Join-Path $DistFolder "*") -DestinationPath $ZipPath -CompressionLevel Optimal
    $zmb = [math]::Round((Get-Item $ZipPath).Length / 1MB, 1)
    Write-Host ("ZIP: {0} ({1} MB)" -f $ZipPath, $zmb) -ForegroundColor Green

    # Stare artefakty -> dist/archive (żeby pisarz nie wziął 0.7.5 zamiast bieżącej)
    $Archive = Join-Path $Dist "archive"
    New-Item -ItemType Directory -Force -Path $Archive | Out-Null
    Get-ChildItem -Path $Dist -File -ErrorAction SilentlyContinue |
        Where-Object {
            ($_.Name -like "LoreEditor-*-win64.zip" -or $_.Name -like "LoreEditor-*-win64.exe") -and
            $_.Name -ne $ZipName
        } |
        ForEach-Object {
            $dest = Join-Path $Archive $_.Name
            if (Test-Path $dest) { Remove-Item $dest -Force }
            Move-Item $_.FullName $dest -Force
            Write-Host ("Archiwum: {0}" -f $dest) -ForegroundColor DarkYellow
        }

    Write-Host ""
    Write-Host "Dla pisarza (bez Pythona):" -ForegroundColor Cyan
    Write-Host "  1. Rozpakuj ZIP albo: .\scripts\install_standalone.ps1"
    Write-Host "  2. Skrot pulpitu -> exe (powiesc w %USERPROFILE%\dokumenty\lore)"
}

if ($Install) {
    $installer = Join-Path $RepoRoot "scripts\install_standalone.ps1"
    & $installer
}

Write-Host "Gotowe." -ForegroundColor Green
