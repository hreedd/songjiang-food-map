@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === 松江大学城美食表 - 数据更新 ===
echo.
"C:\Users\86133\AppData\Roaming\Xiaomi MiMo\resources\runtimes\win32-x64\python\python.exe" update_data.py
echo.
pause
