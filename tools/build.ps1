param([string]$Python = 'python', [switch]$Codex)

$ErrorActionPreference = 'Stop'
$name = if ($Codex) { '万魔殿-Codex' } else { '万魔殿' }
$root = (Get-Item -LiteralPath $PSScriptRoot).Parent.FullName
$build = Join-Path $root 'build'
$dist = Join-Path $root 'dist'
$target = Join-Path $dist $name
$stage = Join-Path $build ("package-{0:yyyyMMdd-HHmmss-fff}" -f (Get-Date))
$ready = Join-Path $stage $name

# Keep staging and publication inside ordinary project directories.
foreach ($path in @($build, $dist, $target)) {
    if (Test-Path -LiteralPath $path) {
        $item = Get-Item -LiteralPath $path -Force
        if (!$item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
            throw "Expected a local directory: $path"
        }
    }
}
if ((Test-Path -LiteralPath $target) -and !(Test-Path -LiteralPath (Join-Path $target "$name.exe") -PathType Leaf)) {
    throw "Unrecognized output folder, left untouched: $target"
}

# Build into a fresh directory so that a failed build leaves the last one usable.
New-Item -ItemType Directory -Path $stage | Out-Null
$variant = @()
if ($Codex) { $variant = @('--', '--codex') }
& $Python -m PyInstaller --distpath $stage --workpath $build (Join-Path $PSScriptRoot 'shot.spec') @variant
if ($LASTEXITCODE -ne 0) { throw "PyInstaller exited with code $LASTEXITCODE" }

$internal = Join-Path $ready '_internal'
$art = Join-Path $internal 'art.rcc'
if (!(Test-Path -LiteralPath (Join-Path $ready "$name.exe") -PathType Leaf) -or
    !(Test-Path -LiteralPath $art -PathType Leaf) -or
    (Get-Item -LiteralPath $art).Length -eq 0) {
    throw "Incomplete application or assets in $ready"
}
if (Get-ChildItem -LiteralPath $ready -File -Recurse | Where-Object Extension -in '.png','.gif') {
    throw "Unexpected loose artwork in $ready"
}
foreach ($plugin in 'qgif.dll', 'qwindows.dll', 'qoffscreen.dll') {
    if (!(Get-ChildItem -LiteralPath $internal -Filter $plugin -File -Recurse)) {
        throw "Missing Qt plugin: $plugin"
    }
}

New-Item -ItemType Directory -Path $dist -Force | Out-Null
if (Test-Path -LiteralPath $target) {
    $previous = Join-Path $stage 'previous'
    Move-Item -LiteralPath $target -Destination $previous
    Write-Host "Previous build saved in $previous"
}
Move-Item -LiteralPath $ready -Destination $target
Write-Host (Join-Path $target "$name.exe")
