<#
.SYNOPSIS
    Builds the portable app folder with PyInstaller and adds the third-party tools.

.DESCRIPTION
    Result: dist\YTDownloader\  (YTDownloader.exe, _internal\, bin\, licenses\,
            LICENSE.txt, THIRD_PARTY_NOTICES.md)

    The build stops if THIRD_PARTY_NOTICES.md does not name the exact versions
    being bundled, or if any licence file is missing from the result.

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

# What is about to be bundled, as each part reports it. The notices file that ships with the
# app names these versions, so a build with anything else must not go out under the old notices.
$toolVersion = {
    param([string]$exe, [string[]]$exeArgs, [string]$pattern)
    $line = (& (Join-Path $bin $exe) @exeArgs 2>$null | Select-Object -First 1)
    if ($line -notmatch $pattern) { throw "Could not read the version of $exe from: $line" }
    $Matches[1]
}
$pyVersions = (& $python -c "import platform, PySide6, PyInstaller; print(platform.python_version(), PySide6.__version__, PyInstaller.__version__)").Trim() -split ' '
$bundled = [ordered]@{
    "YT Downloader $version"                  = 'this app'
    "yt-dlp $(& $toolVersion 'yt-dlp.exe' @('--version') '^(\S+)$')" = 'bin\yt-dlp.exe'
    "Deno $(& $toolVersion 'deno.exe' @('--version') '^deno (\S+)')"  = 'bin\deno.exe'
    "ffmpeg version $(& $toolVersion 'ffmpeg.exe' @('-hide_banner', '-version') '^ffmpeg version (\S+)')" = 'bin\ffmpeg.exe'
    "Python $($pyVersions[0])"                = 'the Python in .venv'
    "PySide6-Essentials $($pyVersions[1])"    = 'the PySide6 in .venv'
    "PyInstaller $($pyVersions[2])"           = 'the PyInstaller in .venv'
}
$noticesPath = Join-Path $root 'THIRD_PARTY_NOTICES.md'
if (-not (Test-Path $noticesPath)) { throw 'THIRD_PARTY_NOTICES.md is missing.' }
$notices = Get-Content $noticesPath -Raw -Encoding utf8
$unlisted = $bundled.Keys | Where-Object { $notices.IndexOf($_, [StringComparison]::Ordinal) -lt 0 }
if ($unlisted) {
    throw ("THIRD_PARTY_NOTICES.md does not mention: {0}. Update the notices (and the texts in licenses\) to match what is being bundled." -f ($unlisted -join '; '))
}

# The version shown in Explorer's Properties > Details comes from the same number.
& $python (Join-Path $root 'packaging\make_version_info.py') $version (Join-Path $work 'version_info.txt')
if ($LASTEXITCODE -ne 0) { throw 'Could not write the version resource.' }

& $python -m PyInstaller --noconfirm --clean --log-level WARN `
    --distpath $dist --workpath (Join-Path $work 'pyinstaller') `
    (Join-Path $root 'packaging\ytdownloader.spec')
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }

# Third-party tools sit beside the exe, outside the frozen bundle, so yt-dlp can be updated alone.
$appBin = Join-Path $app 'bin'
New-Item -ItemType Directory -Force $appBin | Out-Null
Get-ChildItem $bin -File | Where-Object { $_.Extension -in '.exe', '.dll' } | Copy-Item -Destination $appBin -Force

# Licence texts and the notices travel with the app. They come from three places:
#   licenses\      texts kept in the repository (yt-dlp, Deno, FFmpeg, Qt)
#   bin\licenses\  texts that came inside the downloaded tool archives
#   the Python and PyInstaller that built this bundle, so the texts match what is inside it
$appLicenses = Join-Path $app 'licenses'
function Copy-Tree([string]$from, [string]$to) {
    Get-ChildItem $from -Recurse -File | ForEach-Object {
        $target = Join-Path $to $_.FullName.Substring($from.Length).TrimStart('\')
        New-Item -ItemType Directory -Force (Split-Path -Parent $target) | Out-Null
        Copy-Item $_.FullName -Destination $target -Force
    }
}
Copy-Tree (Join-Path $root 'licenses') $appLicenses
$binLicenses = Join-Path $bin 'licenses'
if (Test-Path $binLicenses) { Copy-Tree $binLicenses $appLicenses }

$fromBuilder = & $python -c "import sys, importlib.metadata as m; from pathlib import Path; d = m.distribution('pyinstaller'); print(Path(sys.base_prefix) / 'LICENSE.txt'); print([str(d.locate_file(f)) for f in d.files if f.name == 'COPYING.txt'][0])"
if ($LASTEXITCODE -ne 0 -or $fromBuilder.Count -ne 2) { throw 'Could not locate the Python and PyInstaller licence files.' }
foreach ($pair in @(@($fromBuilder[0], 'python\LICENSE.txt'), @($fromBuilder[1], 'pyinstaller\COPYING.txt'))) {
    if (-not (Test-Path $pair[0])) { throw "Licence file not found: $($pair[0])" }
    $target = Join-Path $appLicenses $pair[1]
    New-Item -ItemType Directory -Force (Split-Path -Parent $target) | Out-Null
    Copy-Item $pair[0] -Destination $target -Force
}
Copy-Item $noticesPath -Destination (Join-Path $app 'THIRD_PARTY_NOTICES.md') -Force
Copy-Item (Join-Path $root 'LICENSE') -Destination (Join-Path $app 'LICENSE.txt') -Force

# Things a moved copy cannot work without, and the licence files a published copy must carry.
$required = @(
    'YTDownloader.exe',
    'LICENSE.txt',
    'THIRD_PARTY_NOTICES.md',
    'licenses\yt-dlp\LICENSE',
    'licenses\yt-dlp\THIRD_PARTY_LICENSES.txt',
    'licenses\deno\LICENSE.md',
    'licenses\ffmpeg\COPYING.LGPLv3',
    'licenses\ffmpeg\COPYING.GPLv3',
    'licenses\ffmpeg\LICENSE.md',
    'licenses\ffmpeg\LICENSE.txt',
    'licenses\qt\LGPL-3.0.txt',
    'licenses\qt\GPL-3.0.txt',
    'licenses\python\LICENSE.txt',
    'licenses\pyinstaller\COPYING.txt',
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
    Write-Host ("SHA-256  {0}" -f (Get-FileHash $zipPath -Algorithm SHA256).Hash.ToLower())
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
