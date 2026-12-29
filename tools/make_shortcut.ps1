<#
.SYNOPSIS
    Create a "Mesa Adventure" shortcut to the launcher, with the game's icon.
.DESCRIPTION
    Windows cannot give a .bat file its own icon, so the shortcut carries it. Shortcuts store absolute
    paths, so run this again after moving the repo folder.
.PARAMETER Desktop
    Put the shortcut on the desktop instead of in the repo folder.
#>
param([switch]$Desktop)

$ErrorActionPreference = "Stop"
$RepoPath = Split-Path -Parent $PSScriptRoot
$BatPath = Join-Path $RepoPath "Play Mesa Adventure.bat"
$IconPath = Join-Path $RepoPath "assets\app_icon\mesa_adventure.ico"
foreach ($p in @($BatPath, $IconPath)) {
    if (-not (Test-Path $p)) { throw "Not found: $p" }
}

$folder = if ($Desktop) { [Environment]::GetFolderPath("Desktop") } else { $RepoPath }
$linkPath = Join-Path $folder "Mesa Adventure.lnk"
$link = (New-Object -ComObject WScript.Shell).CreateShortcut($linkPath)
$link.TargetPath = $BatPath
$link.WorkingDirectory = $RepoPath
$link.IconLocation = "$IconPath,0"
$link.Description = "Play Mesa Adventure"
$link.Save()
Write-Host "Created $linkPath"
