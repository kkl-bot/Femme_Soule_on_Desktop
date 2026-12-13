#Requires -Version 7.0
param(
    [Parameter(Mandatory)]
    [ValidatePattern('^\d{1,4}\.\d{1,4}\.\d{1,4}$')]
    [string]$Version,
    [string]$MakeNSIS = 'makensis.exe',
    [string]$AppDir = (Join-Path $PSScriptRoot '..\dist\留一杯')
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$source = (Get-Item -LiteralPath $AppDir).FullName
$compiler = (Get-Command $MakeNSIS -CommandType Application).Source
$stage = Join-Path $root ("build\installer-" + [guid]::NewGuid().ToString('N'))
$setup = 'Femme-Soule-Desktop-Setup-x64.exe'

# Accept only a fresh onedir layout. Never include the workspace or a loose art directory.
foreach ($name in '留一杯.exe', '_internal\art.rcc', '_internal\base_library.zip') {
    if (!(Test-Path -LiteralPath (Join-Path $source $name) -PathType Leaf)) {
        throw "Missing $name. Run tools/build.ps1 first."
    }
}
$items = Get-ChildItem -LiteralPath $source -Recurse -Force
$files = @($items | Where-Object { !$_.PSIsContainer })
$bytes = ($files | Measure-Object -Property Length -Sum).Sum
$sizeKiB = [math]::Ceiling($bytes / 1024)
$remove = foreach ($item in $items) {
    $rel = [IO.Path]::GetRelativePath($source, $item.FullName)
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint -or $rel -match '[$"\r\n]') {
        throw "Unexpected path in application bundle: $rel"
    }
    if ($item.PSIsContainer) { continue }
    if ($rel -notin '留一杯.exe', '_internal\art.rcc', '_internal\base_library.zip' -and
        $rel -notmatch '^_internal\\.+\.(dll|pyd|qm)$') {
        throw "Unexpected file in application bundle: $rel"
    }
    'Delete "$INSTDIR\' + $rel + '"'
}
# Remove only files installed by this build. Keep user data and non-empty directories.
$remove += foreach ($dir in ($items | Where-Object PSIsContainer | Sort-Object FullName -Descending)) {
    'RMDir "$INSTDIR\' + [IO.Path]::GetRelativePath($source, $dir.FullName) + '"'
}
New-Item -ItemType Directory -Path $stage | Out-Null
$remove | Set-Content -LiteralPath (Join-Path $stage 'remove.nsh') -Encoding utf8BOM

$outfile = Join-Path $stage $setup
& $compiler '/V2' '/INPUTCHARSET' 'UTF8' "/DVERSION=$Version" "/DAPPDIR=$source" `
    "/DSTAGE=$stage" "/DOUTFILE=$outfile" "/DSIZE_KIB=$sizeKiB" (Join-Path $PSScriptRoot 'installer.nsi')
if ($LASTEXITCODE -ne 0) { throw "NSIS exited with code $LASTEXITCODE" }
$target = Join-Path $root "dist\$setup"
Copy-Item -LiteralPath $outfile -Destination $target
Write-Host "Installer: $target"
Write-Host "SHA-256: $((Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash)"
