@echo off
chcp 65001 >nul
cd /d "%~dp0"

py -3 -c "import numpy, scipy, soundfile" >nul 2>&1
if errorlevel 1 (
  echo 第一次运行，正在安装依赖（之后双击即可打开）...
  py -3 -m pip install numpy scipy soundfile
  if errorlevel 1 (
    echo 需要先安装 Python 3：https://www.python.org/downloads/
    echo 安装时勾选 Add python.exe to PATH
    pause
    exit /b 1
  )
)

where pyw >nul 2>&1
if %errorlevel%==0 (
  start "" pyw -3 "%~dp0desktop.py" %*
  exit /b 0
)
py -3 "%~dp0desktop.py" %*
