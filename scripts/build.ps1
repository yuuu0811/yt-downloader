<#
.SYNOPSIS
    Builds the portable app folder with PyInstaller and adds the third-party tools.

.DESCRIPTION
    Result: dist\YTDownloader\  (YTDownloader.exe, _internal\, bin\)

    -OutputDir  also copies the finished folder's contents there. Existing files
                with the same names are overwritten; nothing else is deleted.
    -Zip        also writes dist\YTDownloader-v<version>-win64.zip for a release.
    -SelfTest   runs the built exe's own end-to-end check (needs the network)
                from an empty PATH, and fails the build if it does not pass.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\build.ps1 -SelfTest
#>
[CmdletBinding()]
param(
    [string]$OutputDir,
    [switch]$Zip,
    [switch]$SelfTest
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
$dist = Join-Path $root 'dist'
$work = Join-Path $root 'build'
$app = Join-Path $dist 'YTDownloader'
$bin = Join-Path $root 'bin'

if (-not (Test-Path $python)) { throw "Virtual environment not found. Create .venv and install requirements-dev.txt first." }
$tools = 'yt-dlp.exe', 'deno.exe', 'ffmpeg.exe', 'ffprobe.exe'
$missing = $tools | Where-Object { -not (Test-Path (Join-Path $bin $_)) }
if ($missing) { throw "Missing from .\bin: $($missing -join ', '). Run scripts\fetch_binaries.ps1 first." }

$version = (& $python -c "import sys; sys.path.insert(0, r'$root\src'); import ytdownloader; print(ytdownloader.__version__)").Trim()
Write-Host "Building YT Downloader $version"

New-Item -ItemType Directory -Force $work | Out-Null
if (-not (Test-Path (Join-Path $root 'packaging\YTDownloader.ico'))) { throw 'packaging\YTDownloader.ico is missing.' }

& $python -m PyInstaller --noconfirm --clean --log-level WARN `
    --distpath $dist --workpath (Join-Path $work 'pyinstaller') `
    (Join-Path $root 'packaging\ytdownloader.spec')
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }

# Third-party tools sit beside the exe, outside the frozen bundle, so yt-dlp can be updated alone.
$appBin = Join-Path $app 'bin'
New-Item -ItemType Directory -Force $appBin | Out-Null
Get-ChildItem $bin -File | Where-Object { $_.Extension -in '.exe', '.dll' } | Copy-Item -Destination $appBin -Force

# Licence texts that came with the third-party tools travel with the app.
$binLicenses = Join-Path $bin 'licenses'
if (Test-Path $binLicenses) {
    Copy-Item $binLicenses -Destination (Join-Path $app 'licenses') -Recurse -Force
}

# Things a moved copy cannot work without.
$required = @(
    'YTDownloader.exe',
    '_internal\ytdownloader\assets\chevron-light.svg',
    '_internal\ytdownloader\assets\chevron-dark.svg',
    '_internal\ytdownloader\assets\YTDownloader.ico',
    '_internal\PySide6\plugins\imageformats\qsvg.dll',
    '_internal\PySide6\plugins\imageformats\qico.dll',
    '_internal\PySide6\plugins\platforms\qwindows.dll'
) + ($tools | ForEach-Object { "bin\$_" })
$absent = $required | Where-Object { -not (Test-Path (Join-Path $app $_)) }
if ($absent) { throw "Build is incomplete, missing: $($absent -join ', ')" }

if ($SelfTest) {
    Write-Host 'Running the built exe''s self-test with an empty PATH...'
    $result = Join-Path $work 'selftest.json'
    Remove-Item $result -ErrorAction SilentlyContinue
    $savedPath = $env:PATH
    try {
        $env:PATH = "$env:SystemRoot\System32;$env:SystemRoot"
        $proc = Start-Process -FilePath (Join-Path $app 'YTDownloader.exe') -ArgumentList '--self-test', "`"$result`"" `
            -WorkingDirectory $env:TEMP -PassThru -Wait
    } finally { $env:PATH = $savedPath }
    if (-not (Test-Path $result)) { throw "Self-test wrote no result (exit code $($proc.ExitCode))." }
    $report = Get-Content $result -Raw -Encoding utf8 | ConvertFrom-Json
    $report.checks.PSObject.Properties | ForEach-Object { '  {0,-13} {1}' -f $_.Name, $(if ($_.Value.ok) { 'ok' } else { "FAILED  $($_.Value.detail)" }) }
    if (-not $report.ok -or $proc.ExitCode -ne 0) { throw 'Self-test failed.' }
}

$size = (Get-ChildItem $app -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("Built {0}  ({1:N0} MB)" -f $app, $size)

if ($Zip) {
    $zipPath = Join-Path $dist "YTDownloader-v$version-win64.zip"
    Remove-Item $zipPath -ErrorAction SilentlyContinue
    & tar.exe -a -c -f $zipPath -C $dist 'YTDownloader'
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the zip.' }
    Write-Host ("Zip   {0}  ({1:N0} MB)" -f $zipPath, ((Get-Item $zipPath).Length / 1MB))
}

if ($OutputDir) {
    New-Item -ItemType Directory -Force $OutputDir | Out-Null
    # A copy of the app that is running from the target keeps its files locked. Say so at
    # once instead of letting the copy retry for hours (robocopy's default is a million tries).
    $targetExe = Join-Path (Resolve-Path $OutputDir).Path 'YTDownloader.exe'
    $running = Get-Process -Name 'YTDownloader' -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $targetExe }
    if ($running) {
        throw "YT Downloader is running from $OutputDir. Close it, then run this again. The new build is ready in $app."
    }
    # /E copies subfolders; no /MIR or /PURGE, so nothing already in the target is deleted.
    # /R:2 /W:2: give up on a locked file after a few seconds.
    & robocopy.exe $app $OutputDir /E /R:2 /W:2 /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "Copy to $OutputDir failed (robocopy exit code $LASTEXITCODE). Is a file in use?" }
    Write-Host "Copied to $OutputDir"
}
