@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
set PY=py -3
%PY% --version >nul 2>nul || set PY=python
%PY% --version >nul 2>nul || (echo Please install Python first, then run this again. 请先安装 Python，装好后再双击一次 & start https://www.python.org/downloads/ & pause & exit /b)
%PY% -c "import openpyxl" 2>nul || %PY% -m pip install openpyxl
%PY% iphone_scan.py
pause
