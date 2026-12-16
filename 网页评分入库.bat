@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo === 网页评分入库 ===
echo 自动找下载目录最新的 survey_我的评分*.csv，写入数据库并重建榜单。
echo.
"C:\Users\86133\AppData\Roaming\Xiaomi MiMo\resources\runtimes\win32-x64\python\python.exe" import_survey.py --web
echo.
"C:\Users\86133\AppData\Roaming\Xiaomi MiMo\resources\runtimes\win32-x64\python\python.exe" clean.py
echo.
pause
