@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 这是「做成免 Python 的 exe」脚本，要立刻打开软件请双击 hitouta.bat
echo.
python -m pip install -r requirements.txt pyinstaller
python -m PyInstaller --noconfirm --clean --windowed --name hitouta ^
  --collect-all numpy --collect-all scipy --collect-binaries soundfile ^
  --hidden-import engine --hidden-import engine.synth --hidden-import engine.analyze ^
  --hidden-import engine.kana --hidden-import engine.utau --hidden-import engine.edit ^
  --hidden-import engine.demo --hidden-import engine.formants ^
  desktop.py
echo.
echo Portable folder: dist\hitouta\
echo Copy that whole folder anywhere and run hitouta.exe
pause
