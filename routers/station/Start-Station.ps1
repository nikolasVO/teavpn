$ErrorActionPreference = 'Stop'
$TaskStationScript = Join-Path $PSScriptRoot 'station.py'
if (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 $TaskStationScript start
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python $TaskStationScript start
} else {
    throw 'Install Python 3.10 or newer, then run Start-Station.cmd.'
}
if ($LASTEXITCODE -ne 0) { throw 'TeaVPN Station stopped. See the error code above.' }
