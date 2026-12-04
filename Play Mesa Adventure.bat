@echo off
setlocal enabledelayedexpansion
title Mesa Adventure Launcher
cd /d "%~dp0"

set "VENV_PY=.venv\Scripts\python.exe"
set "MARKER=.venv\.deps_ok"

if not exist "%VENV_PY%" (
    echo [Mesa Adventure] First-time setup: checking for Python 3.10+...
    set "SYS_PY="

    where py >nul 2>nul
    if !errorlevel! equ 0 (
        py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
        if !errorlevel! equ 0 set "SYS_PY=py -3"
    )

    if not defined SYS_PY (
        where python >nul 2>nul
        if !errorlevel! equ 0 (
            python -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
            if !errorlevel! equ 0 set "SYS_PY=python"
        )
    )

    if not defined SYS_PY (
        echo.
        echo Python 3.10 or newer is required to run Mesa Adventure.
        echo Install it from: https://www.python.org/downloads/
        echo   ^(Check "Add python.exe to PATH" during installation.^)
        echo Or run in PowerShell: winget install Python.Python.3.12
        echo.
        pause
        exit /b 1
    )

    echo [Mesa Adventure] Creating isolated Python environment ^(.venv^)...
    !SYS_PY! -m venv .venv
    if !errorlevel! neq 0 (
        echo [Mesa Adventure] Failed to create .venv.
        pause
        exit /b 1
    )
)

set "NEED_INSTALL=0"
if not exist "%MARKER%" (
    "%VENV_PY%" -c "import ursina, numpy" >nul 2>nul
    if !errorlevel! neq 0 (
        set "NEED_INSTALL=1"
    ) else (
        echo ok > "%MARKER%"
    )
)

if "%NEED_INSTALL%"=="1" (
    echo [Mesa Adventure] Installing pinned dependencies ^(Ursina + NumPy^)... This only happens once.
    if exist "requirements.lock" (
        "%VENV_PY%" -m pip install --disable-pip-version-check -r requirements.lock
        if !errorlevel! equ 0 "%VENV_PY%" -m pip install --disable-pip-version-check --no-deps -e .
    ) else (
        "%VENV_PY%" -m pip install --disable-pip-version-check -e .
    )
    if !errorlevel! neq 0 (
        echo.
        echo [Mesa Adventure] Dependency installation failed. Check your internet connection and try again.
        pause
        exit /b 1
    )
    echo ok > "%MARKER%"
)

"%VENV_PY%" main.py %*
if !errorlevel! neq 0 (
    echo.
    echo [Mesa Adventure] Exited with error code !errorlevel!.
    pause
)
endlocal
