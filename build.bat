@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem يبني تطبيق K-Transcriber في dist\K-Transcriber  (يحتاج Python 3.10–3.12)

if not exist .venv (
  python -m venv .venv || goto :fail
)
.venv\Scripts\python -m pip install -q --upgrade pip
.venv\Scripts\python -m pip install -q -r requirements.txt "pywebview>=5.3" pyinstaller || goto :fail

.venv\Scripts\pyinstaller --noconfirm --clean --windowed --name K-Transcriber ^
  --icon assets\icon.ico ^
  --add-data "ui;ui" ^
  --collect-data faster_whisper ^
  --collect-binaries ctranslate2 ^
  --exclude-module tkinter ^
  app.py || goto :fail

copy /y prompt.txt dist\K-Transcriber\ >nul
echo.
echo Done: dist\K-Transcriber\K-Transcriber.exe
exit /b 0

:fail
echo.
echo Build failed.
exit /b 1
