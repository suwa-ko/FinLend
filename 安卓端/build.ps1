param(
    [Parameter(Mandatory)][string]$PlatformJar,
    [Parameter(Mandatory)][string]$BuildTools,
    [Parameter(Mandatory)][string]$Jdk,
    [Parameter(Mandatory)][string]$KeyStore,
    [string]$KeyAlias = 'finlend-demo',
    [string]$ApiOrigin = 'https://loan.xn--pss13c6b559adjzlkg.online'
)

$ErrorActionPreference = 'Stop'
$origin = [Uri]$ApiOrigin
if (!$origin.IsAbsoluteUri -or $origin.Scheme -ne 'https' -or $origin.AbsolutePath -ne '/' -or
    $origin.UserInfo -or $origin.Query -or $origin.Fragment) { throw 'ApiOrigin must be an HTTPS origin.' }
if (!$env:FINLEND_ANDROID_KEY_PASSWORD) { throw 'Set FINLEND_ANDROID_KEY_PASSWORD.' }
$KeyStore = (Resolve-Path -LiteralPath $KeyStore).Path
$PlatformJar = (Resolve-Path -LiteralPath $PlatformJar).Path
$BuildTools = (Resolve-Path -LiteralPath $BuildTools).Path
$Jdk = (Resolve-Path -LiteralPath $Jdk).Path

function Invoke-BuildTool($Tool, [string[]]$Arguments) {
    & $Tool @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Tool exited with code $LASTEXITCODE." }
}

$output = Join-Path $PSScriptRoot 'build'
$work = Join-Path ([IO.Path]::GetTempPath()) ('finlend-android-' + [Guid]::NewGuid().ToString('N'))
$web = Join-Path $work 'web'
$inApp = Join-Path $work 'in-app'
$classes = Join-Path $work 'classes'
$dex = Join-Path $work 'dex'
New-Item -ItemType Directory -Path $output,$classes,$dex -Force | Out-Null
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'AndroidManifest.xml'),(Join-Path $PSScriptRoot 'res'),(Join-Path $PSScriptRoot 'src') -Destination $work -Recurse
$values = New-Item -ItemType Directory -Path (Join-Path $work 'res/values') -Force
$hostOrigin = [Security.SecurityElement]::Escape($origin.GetLeftPart([UriPartial]::Authority))
[xml]$manifest = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'AndroidManifest.xml') -Raw
$androidNamespace = 'http://schemas.android.com/apk/res/android'
$version = $manifest.DocumentElement.GetAttribute('versionName',$androidNamespace)
$versionCode = $manifest.DocumentElement.GetAttribute('versionCode',$androidNamespace)
$assetBase = "/mobile/v$versionCode/"
'<resources><string name="update_origin" translatable="false">{0}</string><string name="app_asset_base" translatable="false">{1}</string></resources>' -f $hostOrigin,$assetBase |
    Set-Content -Encoding utf8 -LiteralPath (Join-Path $values.FullName 'release.xml')
$artifact = "FinLend-$version.apk"
$frontend = Join-Path (Split-Path $PSScriptRoot) '前端'
$previousOrigin = $env:VITE_ANDROID_API_ORIGIN
$previousAssetBase = $env:VITE_ANDROID_ASSET_BASE
Push-Location -LiteralPath $frontend
try {
    $env:VITE_ANDROID_API_ORIGIN = $origin.GetLeftPart([UriPartial]::Authority)
    $env:VITE_ANDROID_ASSET_BASE = $assetBase
    Invoke-BuildTool 'npm.cmd' @('run','build','--','--mode','android','--outDir',$web)
} finally {
    $env:VITE_ANDROID_API_ORIGIN = $previousOrigin
    $env:VITE_ANDROID_ASSET_BASE = $previousAssetBase
    Pop-Location
}

Invoke-BuildTool 'node.exe' @((Join-Path $PSScriptRoot 'inline-web.mjs'),$web,$inApp,$assetBase)

$aapt = Join-Path $BuildTools 'aapt2.exe'
$java = Join-Path $Jdk 'bin/java.exe'
$res = Join-Path $work 'resources.zip'
$raw = Join-Path $work 'raw.apk'
$aligned = Join-Path $work 'aligned.apk'
$apk = Join-Path $work $artifact
Invoke-BuildTool $aapt @('compile','--dir',(Join-Path $work 'res'),'-o',$res)
Invoke-BuildTool $aapt @('link','-o',$raw,'-I',$PlatformJar,'--manifest',(Join-Path $work 'AndroidManifest.xml'),'-A',$inApp,$res)
$sources = @(Get-ChildItem -LiteralPath (Join-Path $work 'src') -Recurse -Filter '*.java' |
    Select-Object -ExpandProperty FullName)
Invoke-BuildTool (Join-Path $Jdk 'bin/javac.exe') (@('--release','8','-encoding','UTF-8','-classpath',$PlatformJar,'-d',$classes) + $sources)
$compiled = @(Get-ChildItem -LiteralPath $classes -Recurse -Filter '*.class' | Select-Object -ExpandProperty FullName)
Invoke-BuildTool $java (@('-cp',(Join-Path $BuildTools 'lib/d8.jar'),'com.android.tools.r8.D8','--lib',$PlatformJar,'--min-api','26','--output',$dex) + $compiled)
Add-Type -AssemblyName System.IO.Compression.FileSystem
$archive = [IO.Compression.ZipFile]::Open($raw, [IO.Compression.ZipArchiveMode]::Update)
try {
    [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($archive,(Join-Path $dex 'classes.dex'),'classes.dex') | Out-Null
} finally {
    $archive.Dispose()
}
Invoke-BuildTool (Join-Path $BuildTools 'zipalign.exe') @('-f','-p','4',$raw,$aligned)
$signer = Join-Path $BuildTools 'lib/apksigner.jar'
Invoke-BuildTool $java @('-jar',$signer,'sign','--ks',$KeyStore,'--ks-key-alias',$KeyAlias,
    '--ks-pass','env:FINLEND_ANDROID_KEY_PASSWORD','--out',$apk,$aligned)
Invoke-BuildTool $java @('-jar',$signer,'verify','--verbose','--print-certs',$apk)
$release = Join-Path $output $artifact
[IO.File]::WriteAllBytes($release,[IO.File]::ReadAllBytes($apk))
Get-Item -LiteralPath $release
