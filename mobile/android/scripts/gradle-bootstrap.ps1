$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$cache = Join-Path $env:USERPROFILE '.gradle/tea-bootstrap'
$gradle = Join-Path $cache 'gradle-8.13/bin/gradle.bat'
if (-not (Test-Path $gradle)) {
    New-Item -ItemType Directory -Force -Path $cache | Out-Null
    $temp = Join-Path $cache ([Guid]::NewGuid().ToString())
    New-Item -ItemType Directory -Path $temp | Out-Null
    try {
        $zip = Join-Path $temp 'gradle.zip'
        Invoke-WebRequest 'https://services.gradle.org/distributions/gradle-8.13-bin.zip' -OutFile $zip
        $expected = (Invoke-WebRequest 'https://services.gradle.org/distributions/gradle-8.13-bin.zip.sha256').Content.Trim().ToLowerInvariant()
        $actual = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLowerInvariant()
        if ($expected.Length -ne 64 -or $actual -ne $expected) { throw 'Gradle checksum mismatch' }
        Expand-Archive $zip -DestinationPath $temp
        Move-Item (Join-Path $temp 'gradle-8.13') $cache
    } finally { Remove-Item $temp -Recurse -Force -ErrorAction SilentlyContinue }
}
Set-Location $root
& $gradle @args
exit $LASTEXITCODE
