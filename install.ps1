param(
    [switch]$Uninstall,
    [string]$Target
)

$ErrorActionPreference = "Stop"

$src = Join-Path $PSScriptRoot "extensions"
$all = @("connected_groups", "fill_holes", "smart_nesting")
$labels = @("Group Touching Objects", "Fill Holes + White Outline", "Smart Nesting")

if (-not $Target) {
    $Target = Join-Path $env:APPDATA "inkscape\extensions"
}

$names = $all
if ($PSBoundParameters.Count -eq 0) {
    Write-Host "Inkscape Toolbox"
    Write-Host ""
    Write-Host "  1) Everything"
    for ($i = 0; $i -lt $labels.Count; $i++) {
        Write-Host ("  {0}) {1}" -f ($i + 2), $labels[$i])
    }
    Write-Host "  5) Uninstall everything"
    Write-Host ""
    $ans = Read-Host "Choose one or more (e.g. 2,4) [1]"
    if (-not $ans) { $ans = "1" }
    $names = @()
    foreach ($a in ($ans -split "[,\s]+" | Where-Object { $_ })) {
        switch ($a) {
            "1" { $names = $all }
            "2" { $names += $all[0] }
            "3" { $names += $all[1] }
            "4" { $names += $all[2] }
            "5" { $names = $all; $Uninstall = $true }
            default { Write-Host "Invalid choice: $a"; exit 1 }
        }
    }
}

if ($Uninstall) {
    foreach ($n in $names) {
        foreach ($ext in @("inx", "py")) {
            $f = Join-Path $Target "$n.$ext"
            if (Test-Path $f) { Remove-Item $f -Force }
        }
    }
    Write-Host "Removed from $Target"
    exit 0
}

New-Item -ItemType Directory -Force -Path $Target | Out-Null
foreach ($n in $names) {
    foreach ($ext in @("inx", "py")) {
        Copy-Item (Join-Path $src "$n.$ext") (Join-Path $Target "$n.$ext") -Force
    }
}
Write-Host "Installed to $Target"
Write-Host "Restart Inkscape to load the extensions."
