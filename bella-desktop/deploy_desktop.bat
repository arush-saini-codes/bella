@echo off
echo Building Bella Desktop App...
cd /d "%~dp0"
python -m PyInstaller -y --name Bella --noconsole --add-data "frontend;frontend" --hidden-import webview --hidden-import clr --hidden-import pythonnet --hidden-import bottle --hidden-import requests --exclude-module torch --exclude-module torchvision --exclude-module tensorflow --exclude-module pandas --exclude-module scipy --exclude-module matplotlib --exclude-module pyarrow main.py
echo.
echo Build complete!
echo Executable is located at: %~dp0dist\Bella\Bella.exe
echo.
pause
