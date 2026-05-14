@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 启动 A股量化回测系统...
start "" http://127.0.0.1:5000
C:\Users\k\miniconda3\envs\quant\python.exe server.py
pause
