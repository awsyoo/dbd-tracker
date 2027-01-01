$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
$installer = @(Get-ChildItem (Join-Path $root 'release') -Filter '*-Setup.exe')
if ($installer.Count -ne 1) { throw 'Expected exactly one installer' }
$installDir = Join-Path $env:RUNNER_TEMP 'DBD Tracker Smoke'
$homeDir = Join-Path $env:RUNNER_TEMP 'DBD Tracker Smoke Data'
$env:DBD_TRACKER_HOME = $homeDir

function Run-Success([string]$file, [string[]]$argsList) {
    $process = Start-Process -FilePath $file -ArgumentList $argsList -PassThru -Wait
    if ($process.ExitCode -ne 0) { throw "$file failed: $($process.ExitCode)" }
}

$argsList = @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/DIR=`"$installDir`"")
Run-Success $installer[0].FullName $argsList
$exe = Join-Path $installDir 'DBDTracker.exe'
if (!(Test-Path $exe)) { throw 'Installed app missing' }
Run-Success $exe @('--self-test')
Run-Success $exe @('--qt-self-test')
Run-Success $exe @('--qt-production-self-test')
# A fresh installer must never modify an existing profile, even on reinstall.
New-Item -ItemType Directory -Force (Join-Path $homeDir 'data') | Out-Null
$marker = Join-Path $homeDir 'data\dbd.sqlite'
$config = Join-Path $homeDir 'config.json'
python -c "import os, sqlite3; from pathlib import Path; p=Path(os.environ['DBD_TRACKER_HOME'])/'data'/'dbd.sqlite'; c=sqlite3.connect(p); c.execute('CREATE TABLE matches(id INTEGER PRIMARY KEY)'); c.execute('INSERT INTO matches VALUES (1)'); c.commit(); c.close()"
if ($LASTEXITCODE -ne 0) { throw 'Test profile creation failed' }
Set-Content -Path $config -Value '{"my_nickname":"SmokeTest"}'
$before = (Get-FileHash $marker).Hash
$beforeConfig = (Get-FileHash $config).Hash
Run-Success $installer[0].FullName $argsList
Run-Success $exe @('--self-test')
if ((Get-FileHash $marker).Hash -ne $before -or (Get-FileHash $config).Hash -ne $beforeConfig) {
    throw 'Reinstallation modified profile'
}
$uninstall = @(Get-ChildItem $installDir -Filter 'unins*.exe')
if ($uninstall.Count -ne 1) { throw 'Uninstaller missing' }
Run-Success $uninstall[0].FullName @('/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART')
if (Test-Path $exe) { throw 'App was not removed' }
if ((Get-FileHash $marker).Hash -ne $before -or (Get-FileHash $config).Hash -ne $beforeConfig) {
    throw 'Uninstallation modified profile'
}
