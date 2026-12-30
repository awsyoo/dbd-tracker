# Capture-only Windows acceptance. No game injection, saved screenshots or match database writes.
param(
    [ValidateRange(10, 600)][int]$Seconds = 60,
    [switch]$Soak,
    [string]$Python = "python",
    [string]$OutputDirectory = (Join-Path $env:LOCALAPPDATA "DBD Tracker\capture-diagnostics")
)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Push-Location $root
try {
    $runDirectory = Join-Path $OutputDirectory (Get-Date -Format "yyyyMMdd-HHmmss")
    New-Item -ItemType Directory -Force -Path $runDirectory | Out-Null
    $cases = @(
        @{Name="persistent-wgc"; Args=@("--backend","wgc","--seconds","$Seconds")},
        @{Name="legacy-wgc"; Args=@("--backend","legacy-wgc","--seconds","$Seconds")},
        @{Name="foreground-gdi"; Args=@("--backend","gdi","--seconds","$Seconds")},
        @{Name="wgc-recovery"; Args=@("--backend","wgc","--seconds","$Seconds","--fault-after","$([Math]::Max(1,[Math]::Floor($Seconds/3)))")},
        @{Name="wgc-background"; Args=@("--backend","wgc","--background","--seconds","$Seconds")}
    )
    if ($Soak) {
        $cases += @{Name="wgc-eight-hour"; Args=@("--backend","wgc","--seconds","28800")}
    }
    $results = @()
    foreach ($case in $cases) {
        Write-Host "Case: $($case.Name). Use the same window and scene for comparisons."
        if ($case.Name -eq "wgc-background") {
            Write-Host "After capture starts: Alt+Tab, overlap, minimize/restore and resize DBD."
        }
        Read-Host "Press Enter, then foreground DBD within five seconds"
        Start-Sleep -Seconds 5
        $log = Join-Path $runDirectory ($case.Name + ".jsonl")
        $probeArgs = $case.Args
        & $Python -m dbd_tracker.capture.diagnostics @probeArgs | ForEach-Object {
            Write-Host $_
            [IO.File]::AppendAllText($log, ([string]$_ + [Environment]::NewLine), [Text.UTF8Encoding]::new($false))
        }
        $code = $LASTEXITCODE
        $results += [pscustomobject]@{Case=$case.Name; ExitCode=$code; Log=$log}
    }
    $results | Format-Table -AutoSize
    $results | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $runDirectory "summary.json")
    Write-Host "Logs: $runDirectory"
    if ($results | Where-Object { $_.ExitCode -ne 0 }) { exit 1 }
} finally {
    Pop-Location
}
