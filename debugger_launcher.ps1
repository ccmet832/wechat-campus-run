$ErrorActionPreference = 'Continue'
$base = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:USERPROFILE = Join-Path $base 'wmpfhome'
$env:HOME = $env:USERPROFILE
$exe = Join-Path $base 'wmpfdebugger\wmpfdebugger.exe'
$log = Join-Path $base 'wmpfdebugger\wmpf_elevated.log'
& $exe *> $log
