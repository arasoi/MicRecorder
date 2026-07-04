@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ============================================
echo  MicRecorder - PyInstaller Build Script
echo ============================================
echo.

:: ── 1. Install / upgrade PyInstaller ───────────────────────────────────────
echo [1/4] Installing PyInstaller...
pip install --quiet --upgrade pyinstaller
if %errorlevel% neq 0 (
    echo ERROR: pip failed. Make sure Python is in your PATH.
    pause & exit /b 1
)

:: ── 2. Locate ffmpeg.exe ───────────────────────────────────────────────────
echo [2/4] Locating FFmpeg...
set FFMPEG_PATH=
for /f "tokens=*" %%i in ('where ffmpeg 2^>nul') do (
    if "!FFMPEG_PATH!"=="" set FFMPEG_PATH=%%i
)
if "!FFMPEG_PATH!"=="" (
    echo ERROR: ffmpeg.exe not found in PATH.
    echo        Install FFmpeg from https://ffmpeg.org/download.html and add it to PATH.
    pause & exit /b 1
)
echo        Found: !FFMPEG_PATH!

:: ── 3. Build ───────────────────────────────────────────────────────────────
echo [3/4] Building MicRecorder  ^(this may take a minute^)...
pyinstaller ^
    --onedir ^
    --windowed ^
    --name "MicRecorder" ^
    --add-binary "!FFMPEG_PATH!;." ^
    --clean ^
    app.py

if %errorlevel% neq 0 (
    echo.
    echo ERROR: PyInstaller build failed. See output above.
    pause & exit /b 1
)

:: ── 4. Done ────────────────────────────────────────────────────────────────
echo [4/4] Done!
echo.
if exist dist\MicRecorder\MicRecorder.exe (
    echo  Output: %~dp0dist\MicRecorder\
    echo.
    echo  Share the entire dist\MicRecorder\ folder — FFmpeg is bundled inside.
    echo  Run MicRecorder.exe from inside that folder.
    echo  No installation required on the target machine.
) else (
    echo  WARNING: dist\MicRecorder.exe not found after build.
)
echo.
pause
