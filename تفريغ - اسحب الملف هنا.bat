@echo off
chcp 65001 >nul
set PYTHONUTF8=1
if "%~1"=="" (
  echo.
  echo   Drag an audio/video file ^(or folder^) and drop it onto this file.
  echo   اسحب ملف الصوت او المجلد وافلته على هذا الملف
  echo.
  pause
  exit /b
)
python "%~dp0transcribe.py" %*
echo.
pause
