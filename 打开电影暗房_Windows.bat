@echo off
chcp 65001 >nul
cd /d "%~dp0"

echo 正在启动本地电影暗房并自动打开浏览器...
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 studio.py serve --open
    goto :done
)

where python >nul 2>nul
if %errorlevel%==0 (
    python studio.py serve --open
    goto :done
)

echo 未检测到 Python 3。请先前往 https://www.python.org/downloads/ 安装 Python 3.10 或更高版本（勾选 Add Python to PATH）后重试。

:done
echo.
pause
