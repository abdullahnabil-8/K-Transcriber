#!/usr/bin/env python3
"""K-Transcriber — تفريغ مقاطع صوتية/مرئية طويلة إلى نص (faster-whisper، محليًّا بلا إنترنت بعد أول تشغيل).

الاستعمال:
    python transcribe.py abu.mp3
    python transcribe.py abu.mp3 --lang tr            # تركي
    python transcribe.py abu.mp3 --lang auto          # كشف اللغة تلقائيًّا
    python transcribe.py "مجلد الدروس"                # كل الملفات في المجلد
    python transcribe.py abu.mp3 --model large-v3     # أدق وأبطأ
    python transcribe.py abu.mp3 --prompt "ابن تيمية، الطحاوية"

المخرجات بجانب الملف (أو في --out):
    abu.txt           النص كاملًا مقسّمًا فقرات
    abu_timed.txt     كل جملة بتوقيتها [ساعة:دقيقة:ثانية] — يُكتب أولًا بأول
    abu.srt           ملف ترجمة
    abu_removed.txt   ما حُذف أو قُلّص بوصفه هلوسة (للمراجعة) — إن وُجد
"""
import os, sys, re, time, argparse, warnings
from pathlib import Path

warnings.filterwarnings("ignore")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
for _s in (sys.stdout, sys.stderr):
    try: _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass

# بجانب السكربت، أو بجانب ملف exe في نسخة التطبيق
HERE = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent


class TranscribeError(Exception):
    """خطأ يُعرض للمستخدم كما هو."""
MEDIA_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".flac", ".wma", ".amr",
             ".mp4", ".mkv", ".mov", ".avi", ".webm", ".3gp"}

# عبارات يهلوس بها Whisper في الصمت أو الموسيقى (تُقارن بعد التطبيع)
JUNK = ["اشتركوا في القناه", "اشترك في القناه", "لا تنسوا الاشتراك", "ترجمه نانسي قنقر", "نانسي قنقر",
        "شكرا للمشاهده", "شكرا على المشاهده", "شكرا لكم على المشاهده", "شكرا لحسن استماعكم",
        "amara org", "subtitles by", "translated by", "thanks for watching", "izlediginiz icin tesekkurler",
        "abone olmayi unutmayin"]


def norm(s):
    s = re.sub(r"[ً-ٰٟۖ-ۭـ]", "", s.lower())      # تشكيل وتطويل
    s = re.sub("[إأآٱ]", "ا", s).replace("ة", "ه").replace("ى", "ي")
    s = s.translate(str.maketrans("çğıöşü", "cgiosu"))
    s = re.sub(r"[^\w\s]", " ", s)
    return " ".join(s.split())


def hms(t):
    t = int(t); return f"{t // 3600:02d}:{t % 3600 // 60:02d}:{t % 60:02d}"


def srt_time(t):
    ms = int(round(t * 1000)); return f"{ms // 3600000:02d}:{ms % 3600000 // 60000:02d}:{ms % 60000 // 1000:02d},{ms % 1000:03d}"


REPEAT = re.compile(r"(\b\S+(?:\s+\S+){0,3}?)(?:\s+\1){3,}")   # عبارة (1-4 كلمات) تكررت 4 مرات فأكثر


def clean(seg, prev):
    """يعيد (النص، سبب الحذف/التعديل أو None، هل يُحذف)."""
    t = seg.text.strip()
    n = norm(t)
    if not n:
        return t, "فارغ", True
    if any(j in n for j in JUNK):
        return t, "عبارة دخيلة", True
    if n == prev and len(n.split()) >= 3:      # الكلمة القصيرة قد تُكرَّر عمدًا (تأكيد، تعليم)
        return t, "تكرار للجملة السابقة", True
    if seg.no_speech_prob > 0.6 and seg.avg_logprob < -1.0:
        return t, "صمت أو ضجيج غالبًا", True
    t2 = REPEAT.sub(lambda m: " ".join([m.group(1)] * 2), t)
    if t2 != t:
        return t2, "تكرار داخلي قُلّص", False
    return t, None, False


def add_nvidia_libs():
    """مكتبات CUDA المثبتة بـ pip (nvidia-cublas/cudnn) لا تُرى تلقائيًّا: ويندوز ← نضيف مجلداتها،
    لينكس ← نحمّلها مسبقًا. (ماك لا يوجد فيه NVIDIA.)"""
    import importlib.util
    dirs = []
    for name in ("nvidia.cublas", "nvidia.cudnn"):
        try:
            spec = importlib.util.find_spec(name)
        except Exception:
            continue
        dirs += list(spec.submodule_search_locations or []) if spec else []
    if os.name == "nt":
        for p in dirs:
            b = os.path.join(p, "bin")
            if os.path.isdir(b):
                os.add_dll_directory(b)
                os.environ["PATH"] = b + os.pathsep + os.environ.get("PATH", "")
    elif sys.platform.startswith("linux"):
        import ctypes, glob
        libs = [f for p in dirs for f in sorted(glob.glob(os.path.join(p, "lib", "lib*.so*")))]
        libs.sort(key=lambda f: ("cublasLt" not in f, "cudnn.so" not in os.path.basename(f)))
        for _ in range(2):                       # جولتان: بعض المكتبات تعتمد على غيرها
            for f in libs:
                try: ctypes.CDLL(f, mode=ctypes.RTLD_GLOBAL)
                except OSError: pass


def gpu_compute_type():
    """أفضل نوع حساب يدعمه كرت NVIDIA، أو None إن لم يوجد كرت مناسب."""
    try:
        import ctranslate2
        if ctranslate2.get_cuda_device_count() == 0:
            return None, False
        types = ctranslate2.get_supported_compute_types("cuda")
    except Exception:
        return None, False
    return next((t for t in ("float16", "int8_float16", "int8") if t in types), None), True


def _print(msg):
    print(msg, flush=True)


def load_model(name, device, log=_print):
    from faster_whisper import WhisperModel
    log(f"تحميل النموذج «{name}» … (أول مرة يُنزَّل من الإنترنت: turbo ≈ 1.6GB، large-v3 ≈ 3GB)")
    if device in ("auto", "cuda"):
        import numpy as np
        ct, has_gpu = gpu_compute_type()
        if has_gpu and not ct:
            log("  كرت الشاشة قديم لا يدعم التسريع ← المعالج")
            if device == "cuda":
                raise TranscribeError("كرت الشاشة لا يدعم float16/int8.")
        if ct:
            add_nvidia_libs()
            try:
                m = WhisperModel(name, device="cuda", compute_type=ct)
                list(m.transcribe(np.zeros(16000, np.float32), language="en")[0])   # تجربة فعلية
                return m, "كرت الشاشة (GPU)"
            except Exception as e:
                if device == "cuda":
                    raise
                log(f"  كرت الشاشة غير متاح ({str(e).splitlines()[0][:90]}) ← المعالج")
        elif device == "cuda":
            raise TranscribeError("لا يوجد كرت شاشة NVIDIA.")
    m = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=os.cpu_count() or 4)
    return m, "المعالج (CPU)"


def hotwords(a):
    parts = []
    pf = Path(a.prompt_file) if getattr(a, "prompt_file", None) else HERE / "prompt.txt"
    if pf.exists():
        parts += [l.strip() for l in pf.read_text(encoding="utf-8").splitlines()
                  if l.strip() and not l.lstrip().startswith("#")]
    if a.prompt:
        parts.append(a.prompt)
    return " ".join(parts) or None


def bar(p, elapsed, n):
    w = 30; f = int(w * p)
    eta = elapsed / p * (1 - p) if p > 0.01 else 0
    sys.stdout.write(f"\r  [{'█' * f}{'░' * (w - f)}] {p * 100:5.1f}%  مضى {hms(elapsed)}  "
                     f"متبقٍّ ≈ {hms(eta) if eta else '--:--:--'}  جمل: {n}   ")
    sys.stdout.flush()


def transcribe(model, src, a, hot, on_progress=None, should_stop=None, log=_print):
    """يفرّغ ملفًا واحدًا. on_progress(نسبة، ثوانٍ مضت، عدد الجمل، آخر جملة) و should_stop() للواجهة.
    يعيد قاموسًا: status = done | stopped | skipped، ومسارات المخرجات."""
    out = Path(a.out) if a.out else src.parent
    out.mkdir(parents=True, exist_ok=True)
    stem = out / src.stem
    p_txt, p_timed, p_srt, p_rm = (Path(f"{stem}{s}") for s in (".txt", "_timed.txt", ".srt", "_removed.txt"))
    result = dict(txt=p_txt, timed=p_timed, srt=p_srt, removed=None, folder=out)
    if p_txt.exists() and not a.force:
        log(f"⏭  {src.name}: مُفرَّغ سابقًا ({p_txt.name}). استعمل --force لإعادته.")
        return dict(result, status="skipped")
    if on_progress is None:
        on_progress = lambda p, el, n, last: bar(p, el, n)

    log(f"\n▶ {src.name}")
    segments, info = model.transcribe(
        str(src), language=None if a.lang == "auto" else a.lang, beam_size=5,
        vad_filter=not a.no_vad, vad_parameters=dict(min_silence_duration_ms=500),
        condition_on_previous_text=False,       # يمنع دخوله في حلقة تكرار في المقاطع الطويلة
        hotwords=hot)
    dur = info.duration or 1
    result.update(duration=dur, language=info.language)
    log(f"  المدة {hms(dur)} · اللغة {info.language}"
        + (f" (ثقة {info.language_probability:.0%})" if a.lang == "auto" else ""))

    kept, removed, prev, t0, interrupted = [], [], "", time.time(), False
    on_progress(0, 0, 0, "")
    with open(p_timed, "w", encoding="utf-8") as ft, open(p_srt, "w", encoding="utf-8") as fs:
        try:
            for seg in segments:
                text, why, drop = clean(seg, prev)
                if why:
                    removed.append(f"[{hms(seg.start)}] {why}: {seg.text.strip()}")
                if not drop:
                    kept.append((seg.start, seg.end, text)); prev = norm(text)
                    ft.write(f"[{hms(seg.start)} → {hms(seg.end)}] {text}\n"); ft.flush()
                    fs.write(f"{len(kept)}\n{srt_time(seg.start)} --> {srt_time(seg.end)}\n{text}\n\n"); fs.flush()
                on_progress(min(seg.end / dur, 1), time.time() - t0, len(kept), "" if drop else text)
                if should_stop and should_stop():
                    interrupted = True
                    break
        except KeyboardInterrupt:
            interrupted = True
    if not interrupted:
        on_progress(1, time.time() - t0, len(kept), "")
    if should_stop is None:        # سطر جديد بعد شريط الطرفية
        print()

    # النص الكامل: فقرة جديدة عند وقفة ≥ 2 ث أو بعد ~150 كلمة
    paras, cur, words, last = [], [], 0, None
    for s, e, t in kept:
        if cur and (s - last >= 2.0 or words >= 150):
            paras.append(" ".join(cur)); cur, words = [], 0
        cur.append(t); words += len(t.split()); last = e
    if cur:
        paras.append(" ".join(cur))
    final_txt = p_txt if not interrupted else Path(f"{stem}_partial.txt")
    final_txt.write_text("\n\n".join(paras) + "\n", encoding="utf-8")
    if removed:
        p_rm.write_text("\n".join(removed) + "\n", encoding="utf-8")
    elif p_rm.exists():
        p_rm.unlink()

    el = time.time() - t0
    log(f"  {'⚠ توقف قبل النهاية' if interrupted else '✔ انتهى'} في {hms(el)}"
        f" (أسرع من الزمن الحقيقي ×{dur / max(el, 1):.1f}) · {len(kept)} جملة"
        + (f" · {len(removed)} حُذف/قُلّص ← {p_rm.name}" if removed else ""))
    log(f"  {final_txt}\n  {p_timed}\n  {p_srt}")
    result.update(txt=final_txt, removed=p_rm if removed else None, sentences=len(kept),
                  removed_count=len(removed), elapsed=el, status="stopped" if interrupted else "done")
    if interrupted and should_stop is None:
        raise KeyboardInterrupt
    return result


def main():
    ap = argparse.ArgumentParser(description="تفريغ صوت/فيديو إلى نص")
    ap.add_argument("inputs", nargs="*", help="ملفات أو مجلدات")
    ap.add_argument("--model", default="turbo",
                    help="turbo (افتراضي) | large-v3 | medium | small … أو مسار مجلد نموذج محلي")
    ap.add_argument("--lang", default="ar", help="ar (افتراضي) | tr | en | auto …")
    ap.add_argument("--prompt", help="كلمات وأسماء متوقعة تساعده على كتابتها صحيحة")
    ap.add_argument("--prompt-file", help="ملف كلمات مساعدة (الافتراضي prompt.txt بجانب السكربت)")
    ap.add_argument("--device", default="auto", choices=["auto", "cpu", "cuda"])
    ap.add_argument("--out", help="مجلد المخرجات (الافتراضي: بجانب الملف)")
    ap.add_argument("--no-vad", action="store_true", help="لا تتجاهل الصمت")
    ap.add_argument("--force", action="store_true", help="أعد تفريغ ما فُرِّغ سابقًا")
    ap.add_argument("--gpu-check", action="store_true",
                    help="(لبرنامج التثبيت) هل يوجد كرت NVIDIA يستحق تثبيت حزمه؟ رمز الخروج 0 = نعم")
    a = ap.parse_args()

    if a.gpu_check:
        ct, has_gpu = gpu_compute_type()
        print("كرت الشاشة: " + (f"مناسب ({ct}) ← تُثبَّت حزمه" if ct else
                                "قديم لا يدعم التسريع ← يُكتفى بالمعالج" if has_gpu else
                                "لا يوجد NVIDIA ← يُكتفى بالمعالج"))
        sys.exit(0 if ct else 1)
    if not a.inputs:
        ap.error("أعطني ملفًا أو مجلدًا واحدًا على الأقل")

    files = []
    for i in a.inputs:
        p = Path(i)
        if p.is_dir():
            files += sorted(f for f in p.rglob("*") if f.suffix.lower() in MEDIA_EXT)
        elif p.is_file():
            files.append(p)
        else:
            print(f"✖ غير موجود: {i}")
    if not files:
        sys.exit("لا توجد ملفات للتفريغ.")

    try:
        model, where = load_model(a.model, a.device)
    except TranscribeError as e:
        sys.exit(str(e))
    hot = hotwords(a)
    print(f"يعمل على: {where} · اللغة: {a.lang} · الملفات: {len(files)}"
          + (f"\nكلمات مساعدة: {hot[:80]}{'…' if len(hot) > 80 else ''}" if hot else ""), flush=True)
    try:
        for f in files:
            transcribe(model, f, a, hot)
    except KeyboardInterrupt:
        print("\nأُوقف. ما فُرِّغ محفوظ (_timed.txt و .srt و _partial.txt).")
        sys.exit(1)


if __name__ == "__main__":
    main()
