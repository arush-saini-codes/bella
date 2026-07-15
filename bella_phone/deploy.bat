@echo off
echo Building release APK...
call flutter build apk --release
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Flutter build failed with error code %errorlevel%. Aborting deployment.
    goto end
)

echo.
echo SCPing release APK to Bella server...
scp build\app\outputs\flutter-apk\app-release.apk arush-saini@100.118.12.67:~/servers/bella-server/uploads/bella-phone.apk
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] SCP transfer failed with error code %errorlevel%.
    goto end
)

echo.
echo ===============================================================================
echo Deployment successful!
echo Download URL: https://arush-saini-vivobook-asuslaptop-x515ja-x515ja.tailcec657.ts.net/updates/bella-phone.apk
echo ===============================================================================

:end
echo.
pause
