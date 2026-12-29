@echo off
chcp 65001 >nul
title 沉默的四方 - 网页版
cd /d "%~dp0"

set "PYEXE=py"
where py >nul 2>nul || set "PYEXE=python"

echo 正在启动网页版，浏览器会自动打开；关闭这个黑窗口即停止服务。
echo.
%PYEXE% web\app.py %*
if errorlevel 1 (
    echo.
    echo 启动失败，请检查上面提示的错误信息。
    pause
)
