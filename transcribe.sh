#!/bin/sh
# ماك ولينكس:  ./transcribe.sh abu.mp3 [خيارات]   — أو بلا شيء فيطلب منك سحب الملف إلى النافذة.
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="$DIR/.venv/bin/python"
[ -x "$PY" ] || PY=python3
command -v "$PY" >/dev/null 2>&1 || PY=python
if [ $# -eq 0 ]; then
  echo
  echo "  اسحب ملف الصوت (أو مجلدًا) إلى هذه النافذة، ثم اضغط Enter:"
  printf "  > "
  read -r LINE
  [ -z "$LINE" ] && exit 0
  eval "set -- $LINE"          # يفكّ المسار كما يلصقه Terminal (مسافات بـ \ أو بين علامتي تنصيص)
fi
"$PY" "$DIR/transcribe.py" "$@"
