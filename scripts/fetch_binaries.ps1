<#
.SYNOPSIS
    Downloads the pinned third-party executables into .\bin and verifies their SHA-256.

.DESCRIPTION
    These files are never committed to git. Run this once after cloning, and
    again whenever a pinned version below changes.

    ffmpeg comes from BtbN/FFmpeg-Builds. Only the last build of each month is
    kept there (for two years); daily builds are deleted after 14 days. Always
    pin a month-end build, and expect to move the pin before it expires.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File scripts\fetch_binaries.ps1
#>
[CmdletBinding()]
param(
    [switch]$Force   # download even when the file in .\bin already matches
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

# Pinned versions. Update the version, URL and hash together.
$YtDlp = @{
    Version = '2026.11.23'
    Url     = 'https://github.com/yt-dlp/yt-dlp/releases/download/2026.11.23/yt-dlp.exe'
    Sha256  = '622ed48023cac1daa52a3bf3a6ac38f03514de214b5f0fa069389fd0f6d17e5c'
}
$Deno = @{
    Version = '2.9.8'
    Url     = 'https://github.com/denoland/deno/releases/download/v2.9.8/deno-x86_64-pc-windows-msvc.zip'
    Sha256  = 'cba84b26e0df5ae7f74fc66b86a95b866872a86292ebd84fa1e959927edd93bf'   # of the zip
}
# LGPL build (no GPL-only encoders), shared: ffmpeg.exe and ffprobe.exe need the DLLs beside them.
$Ffmpeg = @{
    Version = 'n8.1.3-27-g8dca1586f4-20261031'
    Url     = 'https://github.com/BtbN/FFmpeg-Builds/releases/download/autobuild-2026-10-31-12-59/ffmpeg-n8.1.3-27-g8dca1586f4-win64-lgpl-shared-8.1.zip'
    Sha256  = '5cef7bc48e513f3cee7c881e8b2999d835541edb1846c3e89443a67f8f8556ab'   # of the zip
    Skip    = 'ffplay.exe'              # not used by the app
}

$root = Split-Path -Parent $PSScriptRoot
$bin = Join-Path $root 'bin'
$work = Join-Path ([System.IO.Path]::GetTempPath()) ("ytdl-fetch-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force $bin, $work | Out-Null

function Get-Verified([string]$Url, [string]$Sha256, [string]$Destination) {
    Write-Host "Downloading $Url"
    & curl.exe -sSL --fail -o $Destination $Url
    if ($LASTEXITCODE -ne 0) { throw "Download failed: $Url" }
    $actual = (Get-FileHash $Destination -Algorithm SHA256).Hash.ToLower()
    if ($actual -ne $Sha256.ToLower()) {
        Remove-Item $Destination -Force
        throw "SHA-256 mismatch for $Url`n  expected $Sha256`n  actual   $actual"
    }
}

try {
    # yt-dlp: a single executable
    $target = Join-Path $bin 'yt-dlp.exe'
    $have = (Test-Path $target) -and ((Get-FileHash $target -Algorithm SHA256).Hash.ToLower() -eq $YtDlp.Sha256)
    if ($have -and -not $Force) {
        Write-Host "yt-dlp $($YtDlp.Version) already present"
    } else {
        $tmp = Join-Path $work 'yt-dlp.exe'
        Get-Verified $YtDlp.Url $YtDlp.Sha256 $tmp
        Move-Item $tmp $target -Force
        Write-Host "yt-dlp $($YtDlp.Version) installed"
    }

    # Deno: a zip holding deno.exe
    $target = Join-Path $bin 'deno.exe'
    $current = if (Test-Path $target) { (& $target --version | Select-Object -First 1) } else { '' }
    if ($current -match "^deno $([regex]::Escape($Deno.Version)) " -and -not $Force) {
        Write-Host "Deno $($Deno.Version) already present"
    } else {
        $zip = Join-Path $work 'deno.zip'
        Get-Verified $Deno.Url $Deno.Sha256 $zip
        Expand-Archive $zip -DestinationPath (Join-Path $work 'deno') -Force
        Move-Item (Join-Path $work 'deno\deno.exe') $target -Force
        Write-Host "Deno $($Deno.Version) installed"
    }

    # ffmpeg: a zip holding bin\ (exes + DLLs) and LICENSE.txt
    $target = Join-Path $bin 'ffmpeg.exe'
    $current = ''
    if (Test-Path $target) {
        try { $current = (& $target -hide_banner -version 2>$null | Select-Object -First 1) } catch { $current = '' }
    }
    if ($current -match [regex]::Escape("ffmpeg version $($Ffmpeg.Version) ") -and -not $Force) {
        Write-Host "ffmpeg $($Ffmpeg.Version) already present"
    } else {
        $zip = Join-Path $work 'ffmpeg.zip'
        Get-Verified $Ffmpeg.Url $Ffmpeg.Sha256 $zip
        Expand-Archive $zip -DestinationPath (Join-Path $work 'ffmpeg') -Force
        $top = Get-ChildItem (Join-Path $work 'ffmpeg') -Directory | Select-Object -First 1
        # Remove any earlier ffmpeg first so DLLs from a different version cannot linger.
        Get-ChildItem $bin -File | Where-Object { $_.Name -match '^(ffmpeg|ffprobe)\.exe$|^(av\w+|sw\w+|postproc)-\d+\.dll$' } | Remove-Item -Force
        Get-ChildItem (Join-Path $top.FullName 'bin') -File | Where-Object { $_.Name -ne $Ffmpeg.Skip } | Copy-Item -Destination $bin -Force
        $licenses = Join-Path $bin 'licenses\ffmpeg'
        New-Item -ItemType Directory -Force $licenses | Out-Null
        Copy-Item (Join-Path $top.FullName 'LICENSE.txt') $licenses -Force
        Write-Host "ffmpeg $($Ffmpeg.Version) installed"
    }
}
finally {
    Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Host "`nContents of $bin"
Get-ChildItem $bin -File | ForEach-Object { '  {0,-18} {1,7:N1} MB' -f $_.Name, ($_.Length / 1MB) }
'  {0,-18} {1,7:N1} MB' -f 'total', ((Get-ChildItem $bin -File | Measure-Object Length -Sum).Sum / 1MB)
