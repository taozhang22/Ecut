#requires -Version 5.1
<#
  Install the local Windows x64 build from an extracted Ecut source tree.
  Only -ConnectCodex registers the MCP server. No administrator rights required.
#>
[CmdletBinding()]
param(
    [string]$Destination = (Join-Path $env:LOCALAPPDATA 'Ecut'),
    [switch]$ConnectCodex,
    [string]$PackageCache
)
$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT' -or -not [Environment]::Is64BitOperatingSystem) {
    throw 'Ecut requires 64-bit Windows with x64 support.'
}
$Destination = [IO.Path]::GetFullPath($Destination)
$parent = Split-Path -Path $Destination -Parent
$python = Join-Path $Destination 'runtime\python.exe'
$server = Join-Path $Destination 'mcp_server.py'
$marker = Join-Path $Destination '.ecut-portable'
$launcher = Join-Path $Destination 'Ecut.cmd'

function Get-EcutPackage([string]$Url, [string]$Sha256, [string]$File, [string]$Mirror = '') {
    $name = [IO.Path]::GetFileName($File)
    if ($PackageCache -and (Test-Path -LiteralPath (Join-Path $PackageCache $name) -PathType Leaf)) {
        Copy-Item -LiteralPath (Join-Path $PackageCache $name) -Destination $File
    } else {
        Write-Host "Downloading $name ..."
        $downloaded = $false
        foreach ($source in @($Url, $Mirror, $Url)) {
            if (!$source) { continue }
            & curl.exe -q --fail --silent --show-error --location --proto '=https' --proto-redir '=https' --connect-timeout 20 --speed-limit 512 --speed-time 45 --max-time 900 --output $File $source
            if ($LASTEXITCODE -eq 0) { $downloaded = $true; break }
            Write-Warning "Transfer interrupted: $name"
        }
        if (!$downloaded) { throw "Download failed: $Url" }
    }
    if ((Get-FileHash -LiteralPath $File -Algorithm SHA256).Hash -ne $Sha256) {
        throw "Checksum mismatch. Installation stopped: $Url"
    }
}

function Test-EcutRuntime([string]$App) {
    $exe = Join-Path $App 'runtime\python.exe'
    Push-Location -LiteralPath $App
    try {
        $check = @'
import editor, mcp_server, subprocess
from pathlib import Path
assert editor.ROOT == Path.cwd()
assert mcp_server.ROOT == editor.ROOT
assert len(editor.demo) == 4
for tool in (editor.ff, editor.probe):
    assert Path(tool).parent == editor.ROOT
    subprocess.run([tool, '-version'], check=True, stdout=subprocess.DEVNULL)
from timeline import clip
assert editor.snapshot({'clips':[clip(editor.demo['lake0'])], 'ratio':'16:9'}, 0.1)['data']
'@
        & $exe -X utf8 -B -c $check
        if ($LASTEXITCODE -ne 0) { throw 'Ecut startup or preview test failed.' }
    } finally { Pop-Location }
}

function Install-EcutPortable {
    if (Test-Path -LiteralPath $Destination) {
        if (!(Test-Path -LiteralPath $marker -PathType Leaf) -or
            (Get-Content -LiteralPath $marker -Raw).Trim() -ne 'Ecut-portable-1') {
            throw "Destination already exists. Choose an unused -Destination. No files were changed: $Destination"
        }
        Write-Host 'Checking the existing Ecut installation. No files will be replaced.'
        Test-EcutRuntime $Destination
        return
    }
    $files = @(
        'annotations.py','codex_notes.py','editor.py','mcp_server.py','timeline.py',
        'changes.py','screening.py','dictation.py',
        'live.py','live_client.py','web\live.js','web\live.css',
        'web\revisions.js','web\revisions.css',
        'styles.py','web\styles.js','web\styles.css','web\style_history.js','web\style_history.css',
        'Lucide-LICENSE.txt','README.md','requirements.txt','使用说明.md',
        'web\app.js','web\icons.js','web\index.html','web\logo.svg',
        'web\review.css','web\review.js','web\style.css',
        'web\changes.js','web\changes.css','web\dictate.js',
        'web\separate.js','web\separate.css','web\screening.js','web\screening.css',
        'web\audio_ranges.js','web\audio_ranges.css',
        'demo\lake0.mp4','demo\lake1.mp4','demo\lake2.mp4','demo\water.m4a'
    )
    foreach ($name in $files) {
        if (!(Test-Path -LiteralPath (Join-Path $PSScriptRoot $name) -PathType Leaf)) {
            throw "Missing $name. Extract the complete Ecut repository before running this installer."
        }
    }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Directory]::CreateDirectory($parent) | Out-Null
    $tempName = '.ecut-setup-' + [Guid]::NewGuid().ToString('N')
    $stage = Join-Path $parent $tempName
    New-Item -ItemType Directory -Path $stage -ErrorAction Stop | Out-Null
    try {
        $app = Join-Path $stage 'app'
        $runtime = Join-Path $app 'runtime'
        foreach ($dir in @($runtime, (Join-Path $app 'web'), (Join-Path $app 'demo'))) {
            [IO.Directory]::CreateDirectory($dir) | Out-Null
        }
        foreach ($name in $files) {
            Copy-Item -LiteralPath (Join-Path $PSScriptRoot $name) -Destination (Join-Path $app $name)
        }
        $pyZip = Join-Path $stage 'python.zip'
        $pilZip = Join-Path $stage 'pillow.zip'
        $ffZip = Join-Path $stage 'ffmpeg.zip'
        Get-EcutPackage 'https://www.python.org/ftp/python/3.14.11/python-3.14.11-embed-amd64.zip' '52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964' $pyZip
        Get-EcutPackage 'https://files.pythonhosted.org/packages/50/e2/7ad17747517e4c813dca78257d6bb593466f8231baf1384bc98d92745edb/pillow-13.0.0-cp314-cp314-win_amd64.whl' 'f7cbb7a64e7ec664775195e4f81923bc8a93d9451b963f844e59118f63147a7a' $pilZip
        Get-EcutPackage 'https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.1-essentials_build.zip' 'b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd' $ffZip 'https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip'

        [IO.Compression.ZipFile]::ExtractToDirectory($pyZip, $runtime)
        [IO.Compression.ZipFile]::ExtractToDirectory($pilZip, $runtime)
        Set-Content -LiteralPath (Join-Path $runtime 'python314._pth') -Encoding ASCII -Value @('python314.zip','.','..')
        $ff = [IO.Compression.ZipFile]::OpenRead($ffZip)
        try {
            foreach ($tool in @('ffmpeg.exe','ffprobe.exe')) {
                $entry = $ff.GetEntry("ffmpeg-9.1-essentials_build/bin/$tool")
                if (!$entry) { throw "FFmpeg archive is missing $tool" }
                [IO.Compression.ZipFileExtensions]::ExtractToFile($entry,(Join-Path $app $tool))
            }
        } finally { $ff.Dispose() }
        $start = @(
            '@echo off','setlocal','cd /d "%~dp0"',
            '"runtime\python.exe" -X utf8 -B "mcp_server.py" --launch','if errorlevel 1 pause'
        )
        Set-Content -LiteralPath (Join-Path $app 'Ecut.cmd') -Encoding ASCII -Value $start
        Set-Content -LiteralPath (Join-Path $app '.ecut-portable') -Encoding ASCII -Value 'Ecut-portable-1'
        [IO.Directory]::Move($app, $Destination)
    } finally {
        # Only remove this run's temporary directory, never an existing installation.
        $current = Get-Item -LiteralPath $stage -Force
        if ($current.FullName -eq $stage -and $current.Name -eq $tempName -and
            !($current.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            Remove-Item -LiteralPath $current.FullName -Force -Recurse
        }
    }
    Test-EcutRuntime $Destination
}

function Connect-EcutCodex {
    $cli = Get-Command -Name codex.exe,codex.cmd -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1 -ExpandProperty Source
    if (!$cli) { throw 'Ecut installed. Codex CLI not found. Re-run with -ConnectCodex in a Codex local task.' }
    $existing = & $cli mcp list --json
    if ($LASTEXITCODE -ne 0) { throw 'Cannot check existing MCP entries. No configuration changed.' }
    $old = ($existing | Out-String | ConvertFrom-Json) | Where-Object { $_.name -eq 'Ecut' }
    if ($old) {
        if (!$old.enabled -or $old.transport.command -ne $python -or $old.transport.args -notcontains $server) {
            throw 'A different or disabled Ecut MCP entry exists. It was left unchanged.'
        }
        Write-Host 'This installation is already registered with Codex.'
        return
    }
    & $cli mcp add Ecut -- $python -X utf8 -B $server
    if ($LASTEXITCODE -ne 0) { throw 'The app installed, but MCP registration failed.' }
    & $cli mcp get Ecut --json | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not verify the Ecut MCP registration.' }
    Write-Host 'Ecut registered. Start a new local Codex chat to use the tools.'
}

Install-EcutPortable
Write-Host "Ecut ready. Launch with: $launcher"
if ($ConnectCodex) { Connect-EcutCodex }
