@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Installing requirements...
python -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Python not found or install failed. See README.md
  pause
  exit /b 1
)
echo.
python transcribe.py --gpu-check
if not errorlevel 1 python -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
echo.
echo Done.
pause
