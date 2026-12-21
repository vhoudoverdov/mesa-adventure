# Mesa Adventure — Standalone Windows `.exe` Builder

Builds a self-contained Windows `--onedir` deliverable (`MesaAdventure.exe` + `_internal/`) using an isolated `.build-venv` inside this folder.

## Building

From the repository root in PowerShell:
```powershell
.\tools\exe-builder\build_exe.ps1
```

Useful options:
```powershell
# Clean rebuild and also produce a ready-to-share .zip archive
.\tools\exe-builder\build_exe.ps1 -Clean -Zip

# Build with a visible console window (handy for debugging)
.\tools\exe-builder\build_exe.ps1 -Console

# Point at a different checkout path or custom app name
.\tools\exe-builder\build_exe.ps1 -RepoPath "C:\path\to\mesa-adventure" -AppName "MesaAdventure"
```

## Running & Sharing

Double-click:
```text
tools\exe-builder\dist\MesaAdventure\MesaAdventure.exe
```

To run on another 64-bit Windows PC (no Python required), copy or zip the entire `dist\MesaAdventure\` folder together.

- **Saves & caches:** stored in `%USERPROFILE%\.mesa-adventure\` (`save.json`, `cache\`, and `crash.log` on error).
- **CLI flags:** supported when launched from a terminal (e.g. `MesaAdventure.exe --no-save`).
