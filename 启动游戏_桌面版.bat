@echo off
chcp 65001 >nul
title 沉默的四方 - 桌面版
cd /d "%~dp0"

set "PYEXE=py"
where py >nul 2>nul || set "PYEXE=python"

%PYEXE% desktop\app.py %*
if errorlevel 1 (
    echo.
    echo 启动失败，请检查上面提示的错误信息。
    pause
)
