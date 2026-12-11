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


def cards():
    tpl = (HERE / "src" / "card.html").read_text(encoding="utf-8")
    steps = json.loads((HERE / "src" / "steps.json").read_text(encoding="utf-8"))
    for i, st in enumerate(steps, 1):
        if st.get("shot"):
            body = f'<div class="win"><div class="bar"><i></i><span>K-Transcriber — تفريغ الصوت إلى نص</span></div><img src="{(TMP / (st["shot"] + ".png")).as_uri()}"></div>'
        else:
            body = (HERE / "src" / f"{st['frame']}.html").read_text(encoding="utf-8")
        page = TMP / f"card{i}.html"
        page.write_text(tpl.replace("{{N}}", str(i)).replace("{{TOTAL}}", str(len(steps)))
                        .replace("{{TITLE}}", st["title"]).replace("{{SUB}}", st["sub"])
                        .replace("{{BODY}}", body).replace("{{FONTS}}", (UI / "fonts").as_uri())
                        .replace("{{ASSETS}}", (ROOT / "assets").as_uri()), encoding="utf-8")
        shoot(page, OUT / f"step-{i}.png", 1280, 860)
        print("✔", f"step-{i}.png", st["title"])
    return len(steps)


def gif(n):
    from PIL import Image
    frames = []
    for i in range(1, n + 1):
        im = Image.open(OUT / f"step-{i}.png").convert("RGB")
        im = im.resize((960, round(im.height * 960 / im.width)), Image.LANCZOS)
        frames.append(im.quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE))
    frames[0].save(OUT / "demo.gif", save_all=True, append_images=frames[1:], duration=2600, loop=0, optimize=True)
    print("✔ demo.gif", f"{(OUT / 'demo.gif').stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    app_shots()
    gif(cards())
    shutil.rmtree(TMP, ignore_errors=True)
