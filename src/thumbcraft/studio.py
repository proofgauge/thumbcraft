"""Local dark-mode web studio built on the standard library http.server."""

from __future__ import annotations

import base64
import io
import json
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from PIL import Image, ImageOps

from .analyze import analyze, mobile_preview, safe_zone_overlay
from .effects import GRADES
from .presets import PRESET_NAMES, PRESETS
from .render import render

MAX_UPLOAD = 25 * 1024 * 1024

STUDIO_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>thumbcraft studio</title>
<style>
:root{--bg:#0b0d12;--panel:#14171f;--line:#262b38;--text:#e8ecf4;--muted:#8c96a8;--gold:#e8b84a;--green:#4ad692;--red:#f05c5c}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 Inter,system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
header{display:flex;align-items:baseline;gap:14px;padding:18px 28px;border-bottom:1px solid var(--line)}
header h1{margin:0;font-size:24px;letter-spacing:2px;font-weight:800}
header h1 span{color:var(--gold);font-size:13px;letter-spacing:0;margin-left:6px}
header p{margin:0;color:var(--muted)}
main{display:grid;grid-template-columns:340px 1fr;gap:22px;padding:22px 28px}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:18px}
label{display:block;color:var(--muted);font-size:12px;letter-spacing:.8px;text-transform:uppercase;margin:14px 0 6px}
input[type=text],select{width:100%;background:#0e1117;color:var(--text);border:1px solid var(--line);border-radius:8px;padding:9px 10px;font:inherit}
input[type=color]{width:48px;height:34px;border:1px solid var(--line);border-radius:8px;background:#0e1117;padding:2px}
.presets{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.presets button{background:#0e1117;color:var(--text);border:1px solid var(--line);border-radius:8px;padding:9px 6px;cursor:pointer;font:inherit;font-size:13px}
.presets button.active{border-color:var(--gold);color:var(--gold);box-shadow:0 0 0 1px var(--gold) inset}
.row{display:flex;gap:14px;align-items:center;flex-wrap:wrap}
.check{display:flex;align-items:center;gap:6px;color:var(--text);font-size:13px}
.actions{display:flex;gap:10px;margin-top:18px}
.btn{flex:1;background:var(--gold);color:#1a1408;border:0;border-radius:8px;padding:10px;font-weight:700;cursor:pointer}
.btn.secondary{background:#0e1117;color:var(--text);border:1px solid var(--line)}
.stage{display:flex;flex-direction:column;gap:16px}
.preview{position:relative;background:#000;border-radius:12px;overflow:hidden;border:1px solid var(--line);aspect-ratio:16/9}
.preview img{width:100%;height:100%;display:block;object-fit:contain}
.side{display:grid;grid-template-columns:auto 1fr;gap:16px}
.mobile{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px}
.mobile img{display:block;width:168px;height:94px;image-rendering:auto;border-radius:6px;margin-top:8px}
.mobile .big{width:336px;height:188px;margin-top:10px}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}
.metric{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px 12px}
.metric .k{color:var(--muted);font-size:11px;letter-spacing:.8px;text-transform:uppercase}
.metric .v{font-size:22px;font-weight:700;margin-top:2px}
.ok{color:var(--green)} .warn{color:var(--gold)} .bad{color:var(--red)}
.notes{color:var(--muted);font-size:13px;margin:0;padding-left:18px}
.small{font-size:12px;color:var(--muted)}
</style>
</head>
<body>
<header><h1>THUMBCRAFT <span>studio v1.0.0</span></h1><p>YouTube thumbnail compositor · safe-zone &amp; legibility checks</p></header>
<main>
<section class="panel">
  <label>Preset</label>
  <div class="presets" id="presets"></div>
  <label for="title">Headline</label>
  <input type="text" id="title" placeholder="Use | for a line break">
  <label for="subtitle">Subtitle</label>
  <input type="text" id="subtitle">
  <label for="badge">Badge</label>
  <input type="text" id="badge">
  <label>Accent &amp; grade</label>
  <div class="row"><input type="color" id="accent"><select id="grade" style="flex:1"></select></div>
  <label for="size">Output size</label>
  <select id="size"><option value="720p">1280×720</option><option value="1080p">1920×1080</option></select>
  <label for="image">Subject image (optional PNG/JPG)</label>
  <input type="file" id="image" accept="image/png,image/jpeg">
  <label>View</label>
  <div class="row">
    <label class="check" style="margin:0"><input type="checkbox" id="safe"> Safe zones</label>
  </div>
  <div class="actions">
    <button class="btn" id="download">Download PNG</button>
    <button class="btn secondary" id="reset">Reset copy</button>
  </div>
</section>
<section class="stage">
  <div class="preview"><img id="preview" alt="thumbnail preview"></div>
  <div class="metrics">
    <div class="metric"><div class="k">Contrast</div><div class="v" id="m-contrast">–</div></div>
    <div class="metric"><div class="k">Timestamp zone</div><div class="v" id="m-ts">–</div></div>
    <div class="metric"><div class="k">Mobile</div><div class="v" id="m-mobile">–</div></div>
    <div class="metric"><div class="k">Score</div><div class="v" id="m-score">–</div></div>
  </div>
  <div class="side">
    <div class="mobile"><div class="small">MOBILE FEED · 168×94</div><img id="mobile" alt="mobile preview"><img id="mobile2" class="big" alt="mobile preview 2x"></div>
    <div class="panel"><div class="small">NOTES</div><ul class="notes" id="notes"></ul><p class="small" id="verdict"></p></div>
  </div>
</section>
</main>
<script>
let meta=null, preset=null, imageData=null, timer=null;
const $=id=>document.getElementById(id);
async function init(){
  meta=await (await fetch('/api/presets')).json();
  const box=$('presets');
  meta.presets.forEach(p=>{const b=document.createElement('button');b.textContent=p.label;b.dataset.name=p.name;b.onclick=()=>select(p.name);box.appendChild(b);});
  const g=$('grade');g.innerHTML='<option value="">preset default</option>'+meta.grades.map(x=>'<option>'+x+'</option>').join('');
  $('image').onchange=e=>{const f=e.target.files[0];if(!f){imageData=null;schedule();return;}const r=new FileReader();r.onload=()=>{imageData=r.result;schedule();};r.readAsDataURL(f);};
  ['title','subtitle','badge','accent','grade','size','safe'].forEach(id=>$(id).addEventListener('input',schedule));
  $('reset').onclick=()=>{select(preset);imageData=null;$('image').value='';};
  $('download').onclick=download;
  select(meta.presets[0].name);
}
function select(name){
  preset=name;const p=meta.presets.find(x=>x.name===name);
  document.querySelectorAll('.presets button').forEach(b=>b.classList.toggle('active',b.dataset.name===name));
  $('title').value=p.title.replace(/\n/g,' | ');$('subtitle').value=p.subtitle;$('badge').value=p.badge;
  $('accent').value=p.accent;$('grade').value='';
  schedule();
}
function payload(extra){
  return Object.assign({preset, title:$('title').value.replace(/\s*\|\s*/g,'\n'), subtitle:$('subtitle').value,
    badge:$('badge').value, accent:$('accent').value, grade:$('grade').value, size:$('size').value,
    safe_zones:$('safe').checked, image:imageData}, extra||{});
}
function schedule(){clearTimeout(timer);timer=setTimeout(update,180);}
async function post(body){
  const r=await fetch('/api/render',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  if(!r.ok) throw new Error(await r.text());
  return r.json();
}
async function update(){
  try{
    const d=await post(payload());
    $('preview').src=d.image; $('mobile').src=d.mobile; $('mobile2').src=d.mobile;
    const a=d.analysis;
    $('m-contrast').textContent=a.headline_contrast.toFixed(1)+':1';
    $('m-contrast').className='v '+(a.headline_contrast>=4.5?'ok':a.headline_contrast>=3?'warn':'bad');
    $('m-ts').textContent=a.timestamp_status;
    $('m-ts').className='v '+(a.timestamp_status==='clear'?'ok':'bad');
    $('m-mobile').textContent=Math.round(a.mobile_readability);
    $('m-mobile').className='v '+(a.mobile_readability>=60?'ok':'warn');
    $('m-score').textContent=Math.round(a.score);
    $('m-score').className='v '+(a.score>=85?'ok':a.score>=65?'warn':'bad');
    $('notes').innerHTML=(a.notes.length?a.notes:['No issues detected.']).map(n=>'<li>'+n+'</li>').join('');
    $('verdict').textContent='Verdict: '+a.verdict+' · '+a.word_count+' words ('+a.word_count_status+')';
  }catch(e){$('verdict').textContent='Error: '+e.message;}
}
async function download(){
  const d=await post(payload({safe_zones:false}));
  const a=document.createElement('a');a.href=d.image;a.download='thumbcraft-'+preset+'-'+$('size').value+'.png';a.click();
}
init();
</script>
</body>
</html>
"""


def _preset_meta() -> dict:
    items = []
    for name in PRESET_NAMES:
        p = PRESETS[name]
        items.append(
            {
                "name": name,
                "label": p.label,
                "description": p.description,
                "title": p.demo_title,
                "subtitle": p.demo_subtitle,
                "badge": p.demo_badge,
                "accent": "#{:02x}{:02x}{:02x}".format(*p.accent),
            }
        )
    return {"presets": items, "grades": list(GRADES)}


def _decode_image(data: str | None) -> Image.Image | None:
    if not data:
        return None
    if "," in data:
        data = data.split(",", 1)[1]
    raw = base64.b64decode(data)
    with Image.open(io.BytesIO(raw)) as image:
        return ImageOps.exif_transpose(image).convert("RGBA")


def _png_data_url(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def render_request(body: dict) -> dict:
    """Render from a studio JSON payload and return images + analysis."""
    preset = body.get("preset") or "docu-verdict"
    kwargs = {}
    for key in ("title", "subtitle", "badge"):
        if key in body and body[key] is not None:
            kwargs[key] = str(body[key])
    image = _decode_image(body.get("image"))
    res = render(
        preset=preset,
        image=image,
        size=body.get("size") or "720p",
        accent=body.get("accent") or None,
        grade_name=body.get("grade") or None,
        **kwargs,
    )
    report = analyze(res)
    shown = safe_zone_overlay(res.image, report) if body.get("safe_zones") else res.image
    return {
        "image": _png_data_url(shown),
        "mobile": _png_data_url(mobile_preview(res.image)),
        "analysis": report.to_dict(),
    }


class StudioHandler(BaseHTTPRequestHandler):
    server_version = "thumbcraft-studio/1.0"

    def log_message(self, format: str, *args) -> None:  # quiet by default
        pass

    def _send(self, status: int, body: bytes, ctype: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, obj: dict) -> None:
        self._send(status, json.dumps(obj).encode("utf-8"), "application/json")

    def do_GET(self) -> None:
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            self._send(HTTPStatus.OK, STUDIO_HTML.encode("utf-8"), "text/html; charset=utf-8")
        elif url.path == "/api/presets":
            self._json(HTTPStatus.OK, _preset_meta())
        elif url.path == "/api/render":
            q = {k: v[0] for k, v in parse_qs(url.query).items()}
            q["safe_zones"] = q.get("safe_zones") in ("1", "true")
            try:
                self._json(HTTPStatus.OK, render_request(q))
            except (ValueError, OSError) as exc:
                self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
        else:
            self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})

    def do_POST(self) -> None:
        if urlparse(self.path).path != "/api/render":
            self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_UPLOAD:
            self._json(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, {"error": "upload too large"})
            return
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
            self._json(HTTPStatus.OK, render_request(body))
        except (ValueError, OSError) as exc:
            self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})


def make_server(host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), StudioHandler)


def serve(host: str = "127.0.0.1", port: int = 8765, open_browser: bool = False) -> None:
    httpd = make_server(host, port)
    url = f"http://{host}:{httpd.server_address[1]}/"
    print(f"thumbcraft studio running at {url}  (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
