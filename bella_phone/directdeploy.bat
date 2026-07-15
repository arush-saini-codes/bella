@echo off
setlocal EnableDelayedExpansion

REM Optional arg for version override
set VERSION_OVERRIDE=%1

echo =======================================================
echo [INFO] Starting direct deployment pipeline
echo =======================================================

echo [INFO] Reading current version from pubspec.yaml...
for /f "tokens=1,2 delims=: " %%a in ('findstr "^version:" pubspec.yaml') do (
    set CURRENT_VERSION_FULL=%%b
)
echo [INFO] Current version is !CURRENT_VERSION_FULL!

REM Parse X.Y.Z+N
for /f "tokens=1,2 delims=+" %%a in ("!CURRENT_VERSION_FULL!") do (
    set VERSION_NAME=%%a
    set BUILD_NUMBER=%%b
)

if not "%VERSION_OVERRIDE%"=="" (
    set VERSION_NAME=%VERSION_OVERRIDE%
    echo [INFO] Applying version name override: !VERSION_NAME!
)

set /a NEXT_BUILD_NUMBER=!BUILD_NUMBER! + 1
set NEW_VERSION=!VERSION_NAME!+!NEXT_BUILD_NUMBER!

echo [INFO] Bumping version to !NEW_VERSION!...

REM Update pubspec.yaml using PowerShell
powershell -Command "(Get-Content pubspec.yaml) -replace '^version:.*', 'version: !NEW_VERSION!' | Set-Content pubspec.yaml"
if %errorlevel% neq 0 (
    echo  [31m[ERROR] Failed to update pubspec.yaml [0m
    exit /b 1
)

echo [INFO] Building release APK...
call flutter build apk --release
if %errorlevel% neq 0 (
    echo  [31m[ERROR] Flutter build failed! [0m
    exit /b 1
)

echo [INFO] Uploading APK to server...
curl.exe -X POST -H "X-Deploy-Token: bella-deploy-2026" -F "file=@build/app/outputs/flutter-apk/app-release.apk" -F "version=!NEW_VERSION!" https://arush-saini-vivobook-asuslaptop-x515ja-x515ja.tailcec657.ts.net/updates/upload-apk
if %errorlevel% neq 0 (
    echo  [31m[ERROR] Upload failed! [0m
    exit /b 1
)
echo.

echo [INFO] Verifying deployment...
curl.exe https://arush-saini-vivobook-asuslaptop-x515ja-x515ja.tailcec657.ts.net/updates/check?current_version=0.0.0
echo.
echo.

echo [INFO] Committing version bump to git...
git add pubspec.yaml
git commit -m "Deploy v!NEW_VERSION!"
git push
if %errorlevel% neq 0 (
    echo  [31m[ERROR] Git push failed! Please check your remote repository. [0m
    exit /b 1
)

echo =======================================================
echo  [32m[SUCCESS] Deployed v!NEW_VERSION! successfully! [0m
echo =======================================================
