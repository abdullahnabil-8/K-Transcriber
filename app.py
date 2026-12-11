"""K-Transcriber — واجهة سطح المكتب (ويندوز) فوق transcribe.py.

التشغيل أثناء التطوير:   python app.py
البناء إلى exe:          build.bat
"""
import os, sys, json, time, threading, subprocess, types, traceback
from pathlib import Path

# التنزيل العادي يكتب في مجلد النماذج أولًا بأول فنقيس التقدّم؛ أما xet فلا يكتب إلا في النهاية
os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

import webview
from webview.dom import DOMEventHandler

import transcribe as T

RES = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))   # ملفات الواجهة داخل الحزمة

# المفتاح ← (مستودع النموذج، الحجم التقريبي للعرض)
MODELS = {
    "turbo": "mobiuslabsgmbh/faster-whisper-large-v3-turbo",
    "large-v3": "Systran/faster-whisper-large-v3",
    "small": "Systran/faster-whisper-small",
}
MODEL_SIZES = {"turbo": 1.62e9, "large-v3": 3.09e9, "small": 0.48e9}   # بالبايت، تقريبًا
MODEL_FILES = ["config.json", "preprocessor_config.json", "model.bin", "tokenizer.json", "vocabulary.*"]


def human_mb(b):
    return f"{b / 1e9:.2f} GB" if b >= 1e9 else f"{b / 1e6:.0f} MB"


class Api:
    def __init__(self):
        self._window = None
        self._model = None
        self._model_key = None
        self._where = ""
        self._stop_flag = threading.Event()
        self._worker = None

    # ── إرسال الأحداث إلى الواجهة ──
    def _emit(self, **ev):
        if self._window:
            try:
                self._window.evaluate_js(f"window.onEvent({json.dumps(ev, ensure_ascii=False)})")
            except Exception:
                pass

    # ── الملفات ──
    @staticmethod
    def _outputs(src):
        """مخرجات التفريغ الموجودة لملف: [{kind, path}] بترتيب العرض."""
        src = Path(src)
        cands = [("txt", ".txt"), ("partial", "_partial.txt"), ("timed", "_timed.txt"),
                 ("srt", ".srt"), ("removed", "_removed.txt")]
        out = [dict(kind=k, path=str(src.with_name(src.stem + suf))) for k, suf in cands]
        out = [o for o in out if os.path.exists(o["path"])]
        if any(o["kind"] == "txt" for o in out):          # النص الكامل يغني عن الجزئي
            out = [o for o in out if o["kind"] != "partial"]
        return out

    @classmethod
    def _expand(cls, paths):
        out = []
        for p in paths:
            p = Path(p)
            if p.is_dir():
                out += sorted(str(f) for f in p.rglob("*") if f.suffix.lower() in T.MEDIA_EXT)
            elif p.is_file() and p.suffix.lower() in T.MEDIA_EXT:
                out.append(str(p))
        items = []
        for f in out:
            done = Path(f).with_suffix(".txt").exists()
            items.append(dict(path=f, name=Path(f).name, size=os.path.getsize(f), done=done,
                              outputs=cls._outputs(f) if done else []))
        return items

    def pick_files(self):
        exts = ";".join(f"*{e}" for e in sorted(T.MEDIA_EXT))
        res = self._window.create_file_dialog(
            webview.OPEN_DIALOG, allow_multiple=True,
            file_types=(f"ملفات الصوت والفيديو ({exts})", "كل الملفات (*.*)"))
        return self._expand(res or [])

    def pick_folder(self):
        res = self._window.create_file_dialog(webview.FOLDER_DIALOG)
        return self._expand(res or [])

    def open_path(self, path):
        if path and os.path.exists(path):
            os.startfile(path)

    def reveal(self, path):
        if path and os.path.exists(path):
            subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])

    def on_drop(self, e):
        files = (e.get("dataTransfer") or {}).get("files") or []
        paths = [f.get("pywebviewFullPath") for f in files if f.get("pywebviewFullPath")]
        items = self._expand(paths)
        self._emit(type="dropped", items=items, rejected=len(paths) > 0 and not items)

    # ── معلومات الجهاز ──
    def system_info(self):
        ct, has_gpu = T.gpu_compute_type()
        cached = {k: self._cached_path(r) is not None for k, r in MODELS.items()}
        return dict(gpu=bool(ct), old_gpu=has_gpu and not ct, cached=cached)

    def model_plan(self, key):
        """ما يُعرض للمستخدم قبل التنزيل: هل النموذج منزَّل، وحجمه، ومكانه، والمساحة الفارغة."""
        import shutil
        from huggingface_hub import constants
        repo = MODELS[key]
        cache = Path(constants.HF_HUB_CACHE)
        probe = cache
        while not probe.exists() and probe.parent != probe:
            probe = probe.parent
        try:
            free = shutil.disk_usage(probe).free
        except Exception:
            free = None
        return dict(cached=self._cached_path(repo) is not None, size=MODEL_SIZES[key],
                    folder=str(cache), free=free, source="huggingface.co/" + repo)

    # ── النموذج: تنزيل بنسبة تقدّم ثم تحميل ──
    @staticmethod
    def _cached_path(repo):
        from huggingface_hub import snapshot_download
        try:
            p = snapshot_download(repo, allow_patterns=MODEL_FILES, local_files_only=True)
        except Exception:
            return None
        return p if (Path(p) / "model.bin").exists() else None     # تنزيل ناقص لا يُعدّ

    def _download(self, key, repo):
        from huggingface_hub import snapshot_download, HfApi, constants
        import fnmatch
        try:
            info = HfApi().model_info(repo, files_metadata=True)
            total = sum(s.size or 0 for s in info.siblings
                        if any(fnmatch.fnmatch(s.rfilename, p) for p in MODEL_FILES))
        except Exception:
            raise T.TranscribeError("تعذّر الاتصال لتنزيل النموذج. تأكد من الإنترنت ثم أعد المحاولة "
                                    "(التنزيل مرة واحدة فقط، وبعدها يعمل البرنامج بلا إنترنت).")
        folder = Path(constants.HF_HUB_CACHE) / ("models--" + repo.replace("/", "--"))
        box = {}

        def run():
            try:
                box["path"] = snapshot_download(repo, allow_patterns=MODEL_FILES)
            except Exception as e:
                box["err"] = e

        th = threading.Thread(target=run, daemon=True)
        th.start()
        t0 = time.time()
        while th.is_alive():
            got = sum(f.stat().st_size for f in folder.rglob("*") if f.is_file()) if folder.exists() else 0
            p = min(got / total, 0.999) if total else 0
            el = time.time() - t0
            self._emit(type="model", phase="download", key=key, p=p,
                       label=f"{got / 1e9:.2f} / {total / 1e9:.2f} GB",
                       eta=(el / p * (1 - p)) if p > 0.02 else None)
            th.join(0.5)
        if "err" in box:
            raise T.TranscribeError("انقطع تنزيل النموذج. تأكد من الإنترنت ثم أعد المحاولة؛ "
                                    "سيُكمل من حيث توقف.")
        return box["path"]

    def _ensure_model(self, key):
        if self._model is not None and self._model_key == key:
            return
        repo = MODELS[key]
        path = self._cached_path(repo) or self._download(key, repo)
        self._emit(type="model", phase="load", key=key)
        self._model = None
        self._model, self._where = T.load_model(path, "auto", log=lambda m: None)
        self._model_key = key
        self._emit(type="model", phase="ready", key=key, where=self._where)

    # ── التفريغ ──
    def start(self, items, opts):
        if self._worker and self._worker.is_alive():
            return False
        self._stop_flag.clear()
        self._worker = threading.Thread(target=self._run, args=(items, opts), daemon=True)
        self._worker.start()
        return True

    def stop(self):
        self._stop_flag.set()

    def _run(self, items, opts):
        try:
            self._ensure_model(opts.get("model", "turbo"))
        except T.TranscribeError as e:
            self._emit(type="fatal", msg=str(e))
            return
        except Exception as e:
            traceback.print_exc()
            self._emit(type="fatal", msg=f"تعذّر تحميل النموذج: {str(e).splitlines()[0][:160]}")
            return

        hot = T.hotwords(types.SimpleNamespace(prompt_file=None, prompt=(opts.get("hot") or "").strip() or None))
        for it in items:
            if self._stop_flag.is_set():
                break
            fid = it["id"]
            a = types.SimpleNamespace(out=None, force=bool(it.get("force")), lang=opts.get("lang", "ar"),
                                      no_vad=False, prompt=None, prompt_file=None)
            last_emit = [0.0]

            def prog(p, el, n, last, fid=fid):
                now = time.time()
                if now - last_emit[0] < 0.25 and p < 1:
                    return
                last_emit[0] = now
                eta = el / p * (1 - p) if p > 0.01 else None
                self._emit(type="file", id=fid, status="running", p=p, elapsed=el, eta=eta, n=n, last=last)

            self._emit(type="file", id=fid, status="running", p=0, elapsed=0, eta=None, n=0, last="")
            try:
                r = T.transcribe(self._model, Path(it["path"]), a, hot,
                                 on_progress=prog, should_stop=self._stop_flag.is_set, log=lambda m: None)
                self._emit(type="file", id=fid, status=r["status"],
                           txt=str(r["txt"]), folder=str(r["folder"]),
                           sentences=r.get("sentences"), removed=r.get("removed_count", 0),
                           outputs=self._outputs(it["path"]),
                           elapsed=r.get("elapsed"), duration=r.get("duration"))
            except Exception as e:
                traceback.print_exc()
                self._emit(type="file", id=fid, status="error",
                           msg=f"تعذّر فتح الملف أو تفريغه: {str(e).splitlines()[0][:140]}")
        self._emit(type="all_done", stopped=self._stop_flag.is_set())


def bind(window, api):
    doc = window.dom.document
    doc.events.dragover += DOMEventHandler(lambda e: None, True, True)
    doc.events.drop += DOMEventHandler(api.on_drop, True, True)


def selftest(path, model="small"):
    """فحص النسخة المبنية بلا واجهة:  K-Transcriber.exe --selftest ملف.mp3  ← selftest.json بجانب الملف."""
    api, evs = Api(), []
    api._emit = lambda **ev: evs.append(ev)
    api._run([dict(id=1, path=path, force=True)], dict(lang="ar", model=model))
    Path(path).with_name("selftest.json").write_text(
        json.dumps([e for e in evs if e.get("status") != "running"], ensure_ascii=False, indent=1), encoding="utf-8")


def main():
    if len(sys.argv) >= 3 and sys.argv[1] == "--selftest":
        return selftest(sys.argv[2], *sys.argv[3:4])
    api = Api()
    window = webview.create_window(
        "K-Transcriber — تفريغ الصوت إلى نص", url=str(RES / "ui" / "index.html"), js_api=api,
        width=1080, height=780, min_size=(900, 680), background_color="#F6F4EF", text_select=True)
    api._window = window
    webview.start(bind, (window, api), debug=bool(os.environ.get("KTRANSCRIBER_DEBUG")))
    api._stop_flag.set()


if __name__ == "__main__":
    main()
