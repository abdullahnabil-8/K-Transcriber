#!/bin/sh
# ماك: انقر مرتين على هذا الملف، ثم اسحب ملف الصوت إلى النافذة.
sh "$(dirname "$0")/transcribe.sh"
echo; echo "اضغط Enter للإغلاق"; read -r _
