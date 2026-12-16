@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === 手工加店（高德没收录的店，如美食城档口） ===
echo.
"C:\Users\86133\AppData\Roaming\Xiaomi MiMo\resources\runtimes\win32-x64\python\python.exe" add_store.py
echo.
"C:\Users\86133\AppData\Roaming\Xiaomi MiMo\resources\runtimes\win32-x64\python\python.exe" clean.py
echo.
pause
