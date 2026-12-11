"""يولّد صور دليل الاستعمال في docs/guide/ من الواجهة الحقيقية ببيانات وهمية (يحتاج Chrome أو Edge).

    python docs/guide/make.py
"""
import os, sys, json, shutil, subprocess, tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
UI = ROOT / "ui"
OUT = HERE
BROWSERS = [r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"]
BROWSER = next(b for b in BROWSERS if os.path.exists(b))
TMP = Path(tempfile.mkdtemp(prefix="kt-guide-"))

# ── بيانات وهمية ──
D = "C:\\Users\\User\\Documents\\دروس\\"
FILES = [("درس-التجويد.mp3", 48e6), ("محاضرة-الأخلاق.mp4", 320e6), ("لقاء-إذاعي.m4a", 22e6)]
HOT = "درس في التجويد، النون الساكنة، الإدغام، الإخفاء"
LIVE = "ننتقل الآن إلى الحكم الثاني من أحكام النون الساكنة والتنوين وهو الإدغام"


def outs(stem, removed=False):
    o = [dict(kind="txt", path=f"{D}{stem}.txt"), dict(kind="timed", path=f"{D}{stem}_timed.txt"),
         dict(kind="srt", path=f"{D}{stem}.srt")]
    return o + ([dict(kind="removed", path=f"{D}{stem}_removed.txt")] if removed else [])


MOCK = """
window.pywebview={api:{system_info:async()=>({gpu:false,old_gpu:false,cached:%(cached)s}),
 model_plan:async k=>({cached:false,size:1.62e9,folder:'C:\\\\Users\\\\User\\\\.cache\\\\huggingface\\\\hub',free:212.4e9}),
 pick_files:async()=>[],pick_folder:async()=>[],start:async()=>true,stop:()=>{},open_path:()=>{},reveal:()=>{}}};
try{localStorage.clear()}catch(e){}
window.addEventListener('load',()=>setTimeout(async()=>{
  window.dispatchEvent(new Event('pywebviewready'));
  await new Promise(r=>setTimeout(r,150));
  const files=%(files)s;
  %(script)s
  document.title='ready';
},50));
"""

STATES = {
    "app-empty": dict(cached={}, script=""),
    "app-files": dict(cached={}, script=f"addItems(files); $('hot').value={json.dumps(HOT)}; document.body.classList.add('dragging');"),
    "app-dialog": dict(cached={}, script=f"addItems(files); $('hot').value={json.dumps(HOT)}; await toggleRun();"),
    "app-running": dict(cached={"turbo": True}, script=f"""addItems(files); $('hot').value={json.dumps(HOT)};
        S.running=true; render(); setDevice(false);
        onEvent({{type:'file',id:1,status:'running',p:.46,elapsed:128,eta:151,n:63,last:{json.dumps(LIVE)}}});"""),
    "app-done": dict(cached={"turbo": True}, script=f"""addItems(files); $('hot').value={json.dumps(HOT)};
        onEvent({{type:'file',id:1,status:'done',sentences:212,elapsed:279,removed:3,outputs:{json.dumps(outs('درس-التجويد', True), ensure_ascii=False)}}});
        onEvent({{type:'file',id:2,status:'done',sentences:540,elapsed:812,removed:0,outputs:{json.dumps(outs('محاضرة-الأخلاق'), ensure_ascii=False)}}});
        onEvent({{type:'file',id:3,status:'done',sentences:96,elapsed:104,removed:0,outputs:{json.dumps(outs('لقاء-إذاعي'), ensure_ascii=False)}}});
        onEvent({{type:'all_done',stopped:false}}); document.getElementById('toast').classList.remove('show');"""),
}


def shoot(html_path, png, w, h):
    subprocess.run([BROWSER, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2",
                    f"--window-size={w},{h}", "--virtual-time-budget=4000", "--allow-file-access-from-files",
                    f"--screenshot={png}", html_path.as_uri()], check=True, capture_output=True)


def app_shots():
    src = (UI / "index.html").read_text(encoding="utf-8")
    src = src.replace("url(fonts/", f"url({(UI / 'fonts').as_uri()}/")
    files = json.dumps([dict(path=D + n, name=n, size=s, done=False) for n, s in FILES], ensure_ascii=False)
    for name, st in STATES.items():
        mock = MOCK % dict(cached=json.dumps(st["cached"]), files=files, script=st["script"])
        page = TMP / f"{name}.html"
        # الصورة الثابتة لا تحتاج الضبابية خلف النافذة، والمتصفح بلا واجهة لا يرسم الضبابية المتداخلة
        css = "<style>.veil{backdrop-filter:none!important;-webkit-backdrop-filter:none!important;background:rgba(21,26,46,.22)}.dlg{background:linear-gradient(145deg,#FDFCFA,#F3F1EC)!important}</style>"
        page.write_text(src.replace("</head>", css + "</head>", 1).replace("<script>", f"<script>{mock}</script>\n<script>", 1), encoding="utf-8")
        shoot(page, TMP / f"{name}.png", 1080, 780)


def cards(steps_file="steps.json", prefix="step"):
    tpl = (HERE / "src" / "card.html").read_text(encoding="utf-8")
    steps = json.loads((HERE / "src" / steps_file).read_text(encoding="utf-8"))
    for i, st in enumerate(steps, 1):
        if st.get("shot"):
            body = f'<div class="win"><div class="bar"><i></i><span>K-Transcriber — تفريغ الصوت إلى نص</span></div><img src="{(TMP / (st["shot"] + ".png")).as_uri()}"></div>'
        else:
            body = (HERE / "src" / f"{st['frame']}.html").read_text(encoding="utf-8")
        page = TMP / f"card{i}.html"
        page.write_text(tpl.replace("{{N}}", str(i)).replace("{{TOTAL}}", str(len(steps)))
                        .replace("{{TITLE}}", nowrap(st["title"])).replace("{{SUB}}", nowrap(st["sub"]))
                        .replace("{{BODY}}", body).replace("{{FONTS}}", (UI / "fonts").as_uri())
                        .replace("{{ASSETS}}", (ROOT / "assets").as_uri()), encoding="utf-8")
        shoot(page, OUT / f"{prefix}-{i}.png", 1280, 860)
        print("✔", f"{prefix}-{i}.png", st["title"])
    return len(steps)


def gif(n, prefix="step", name="demo.gif", ms=2600):
    from PIL import Image
    frames = []
    for i in range(1, n + 1):
        im = Image.open(OUT / f"{prefix}-{i}.png").convert("RGB")
        im = im.resize((960, round(im.height * 960 / im.width)), Image.LANCZOS)
        frames.append(im.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE))
    frames[0].save(OUT / name, save_all=True, append_images=frames[1:], duration=ms, loop=0, optimize=True)
    print("✔", name, f"{(OUT / name).stat().st_size / 1e6:.1f} MB")


# ── نسخة عمودية لحالة واتساب (1080×1920): بداية، ثماني خطوات، خاتمة ──
REPO = "github.com/abdullahnabil-8/K-Transcriber"
STORY_TIMES = (2.5, 3.5, 4.0)          # البداية، كل خطوة، الخاتمة (ثوانٍ)


def nowrap(text):
    """أسماء الملفات اللاتينية لا تنكسر بين سطرين."""
    import re
    return re.sub(r"(?:\./|--)?[A-Za-z0-9][A-Za-z0-9._/ -]*[A-Za-z0-9]", lambda m: f'<span class="{"cmd" if m.group(0).startswith(("./", "--", "sh ", "cd")) else "ltr"}">{m.group(0)}</span>', text)


def story():
    from PIL import Image
    tpl = (HERE / "src" / "story.html").read_text(encoding="utf-8")
    steps = json.loads((HERE / "src" / "steps.json").read_text(encoding="utf-8"))
    logo = (ROOT / "assets" / "icon.png").as_uri()
    brand = f'<div class="brand"><img src="{logo}">K-Transcriber</div>'
    dots = lambda k: '<div class="dots">' + "".join(f'<i class="{"on" if j == k else ""}"></i>' for j in range(1, len(steps) + 1)) + "</div>"
    pages = [f'''<div class="hero"><img class="logo" src="{logo}"><h1>K-Transcriber</h1>
        <p class="sub">حوّل الصوت والفيديو إلى نص مكتوب، على جهازك</p>
        <div class="pills"><div class="pill">✓ <b>مجاني</b> وبلا اشتراك</div><div class="pill">✓ ملفاتك <b>لا تُرفع</b> إلى أي مكان</div>
        <div class="pill">✓ العربية والتركية والإنجليزية</div></div>
        <div class="cta">طريقة الاستعمال في ٨ خطوات ←</div></div>''']
    for i, st in enumerate(steps, 1):
        crop = TMP / f"crop{i}.png"
        Image.open(OUT / f"step-{i}.png").crop(tuple(st.get("crop", (120, 440, 2440, 1700)))).save(crop)
        pages.append(f'''{brand}<div class="clay-num">{i}</div><h1>{st["title"]}</h1><p class="sub">{nowrap(st["sub"])}</p>
            <div class="shot"><img src="{crop.as_uri()}"></div>{dots(i)}''')
    pages.append(f'''<div class="hero"><img class="logo" src="{logo}"><h1>K-Transcriber</h1>
        <p class="sub">مجاني لويندوز 10 أو 11</p>
        <div class="url">{REPO}</div><p class="small">ابحث في GitHub عن K-Transcriber،<br>ثم اضغط «نزّل البرنامج لويندوز»</p></div>''')
    pngs = []
    for k, body in enumerate(pages):
        page = TMP / f"story{k}.html"
        page.write_text(tpl.replace("{{BODY}}", body).replace("{{FONTS}}", (UI / "fonts").as_uri()), encoding="utf-8")
        png = TMP / f"story{k}.png"
        shoot(page, png, 540, 960)
        pngs.append(png)
    durs = [STORY_TIMES[0]] + [STORY_TIMES[1]] * len(steps) + [STORY_TIMES[2]]
    dest = ROOT / "release"
    dest.mkdir(exist_ok=True)

    # GIF خفيف: 540×960، ألوان قليلة، بلا حركة بين الصور
    frames = [Image.open(p).convert("RGB").resize((540, 960), Image.LANCZOS)
              .quantize(colors=64, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE) for p in pngs]
    frames[0].save(dest / "K-Transcriber-status.gif", save_all=True, append_images=frames[1:],
                   duration=[int(d * 1000) for d in durs], loop=0, optimize=True)

    # MP4 بدقة كاملة: واتساب يحوّل GIF إلى فيديو على أي حال، والفيديو أوضح وأخف
    import av
    out = av.open(str(dest / "K-Transcriber-status.mp4"), "w")
    vs = out.add_stream("libx264" if "libx264" in av.codecs_available else "h264", rate=10)
    vs.width, vs.height, vs.pix_fmt = 1080, 1920, "yuv420p"
    vs.options = {"crf": "26", "preset": "slow", "tune": "stillimage"}
    for p, d in zip(pngs, durs):
        fr = av.VideoFrame.from_image(Image.open(p).convert("RGB").resize((1080, 1920), Image.LANCZOS))
        for _ in range(round(d * 10)):
            for pkt in vs.encode(fr):
                out.mux(pkt)
    for pkt in vs.encode():
        out.mux(pkt)
    out.close()
    for f in ("K-Transcriber-status.gif", "K-Transcriber-status.mp4"):
        print("✔", f, f"{(dest / f).stat().st_size / 1e6:.1f} MB")
    print(f"المدة {sum(durs):.0f} ث")


if __name__ == "__main__":
    if "--story" in sys.argv:          # من صور الخطوات الموجودة، دون إعادة تصويرها
        story()
    elif "--mac" in sys.argv:          # خطوات الماك (سطر الأوامر)، كلها رسوم توضيحية
        gif(cards("mac-steps.json", "mac"), "mac", "mac.gif", 4000)
    else:
        app_shots()
        gif(cards())
    shutil.rmtree(TMP, ignore_errors=True)
