#!/bin/sh
# تثبيت K-Transcriber على ماك ولينكس (مرة واحدة):   sh install.sh
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3 غير مثبت. ماك: python.org أو  brew install python   ·  لينكس: sudo apt install python3 python3-venv"
  exit 1
fi
echo "إنشاء بيئة خاصة بالبرنامج (.venv) …"
python3 -m venv .venv || { echo "فشل. على لينكس جرّب: sudo apt install python3-venv"; exit 1; }
.venv/bin/python -m pip install -q --upgrade pip
.venv/bin/python -m pip install -r requirements.txt || { echo "فشل التثبيت."; exit 1; }
if [ "$(uname)" = "Linux" ] && .venv/bin/python transcribe.py --gpu-check; then
  .venv/bin/python -m pip install nvidia-cublas-cu12 "nvidia-cudnn-cu12==9.*"
fi
chmod +x transcribe.sh ./*.command 2>/dev/null
echo
echo "تم التثبيت. للتشغيل: ./transcribe.sh ملف.mp3   (أو على ماك: انقر مرتين على «تفريغ.command»)"
