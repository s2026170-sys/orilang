"""Local web UI for OriLang: run a program in the browser and
download the folding diagram as PNG / SVG.

  python3 orilang_server.py            # http://127.0.0.1:8765
  python3 orilang_server.py --port 9000

Standard library only (PNG rendering additionally uses Pillow when
installed, same as the CLI; without it the SVG download still
works).  Programs are validated before any image is produced:
an invalid diagram returns the validator's problems and no image,
matching the CLI's default behaviour.  Binds to 127.0.0.1 only.
"""
from __future__ import annotations

import argparse
import base64
import contextlib
import io
import json
import pathlib
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = pathlib.Path(__file__).resolve().parent
EXAMPLES_DIR = HERE / "examples"
MAX_SOURCE = 1_000_000  # bytes; diagrams are small programs

PAGE = """<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8">
<title>OriLang 折図メーカー</title>
<style>
body{font-family:sans-serif;margin:16px;background:#fafafa;color:#111}
textarea{width:100%;height:320px;font-family:monospace;font-size:13px}
button{padding:6px 14px;margin:4px 4px 4px 0;font-size:14px}
#err{color:#b91c1c;white-space:pre-wrap;font-family:monospace}
#out img,#out svg{max-width:100%;background:#fff;border:1px solid #ccc}
</style></head><body>
<h2>OriLang 折図メーカー</h2>
<p>例を選ぶか、OriLangプログラムを貼って「実行」を押してください。
検証を通った折図だけ画像になります。</p>
<select id="ex"></select>
<button id="load">例を読み込む</button>
<textarea id="src" spellcheck="false"></textarea><br>
<label>名前 <input id="name" value="diagram"></label>
<label>1行のコマ数 <input id="cols" type="number" value="3" min="1" max="8" style="width:48px"></label>
<button id="run">実行</button>
<button id="dlpng" disabled>PNGダウンロード</button>
<button id="dlsvg" disabled>SVGダウンロード</button>
<div id="err"></div>
<div id="out"></div>
<script>
let pngB64=null, svgText=null;
const $=id=>document.getElementById(id);
fetch('/api/examples').then(r=>r.json()).then(d=>{
  for(const n of d.examples){const o=document.createElement('option');
    o.value=n;o.textContent=n;$('ex').appendChild(o);}
  if(d.examples.length){$('ex').value=d.examples.includes('crane.ori2')?'crane.ori2':d.examples[0];load();}
});
function load(){const n=$('ex').value;if(!n)return;
  fetch('/api/example?name='+encodeURIComponent(n)).then(r=>r.json()).then(d=>{
    $('src').value=d.source;$('name').value=n.replace(/\\.ori2$/,'');});}
$('load').onclick=load;
$('run').onclick=()=>{
  $('err').textContent='実行中…';$('out').innerHTML='';
  pngB64=null;svgText=null;$('dlpng').disabled=true;$('dlsvg').disabled=true;
  fetch('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({source:$('src').value,cols:+$('cols').value||3})})
  .then(r=>r.json()).then(d=>{
    if(!d.ok){$('err').textContent='エラー:\\n'+d.problems.join('\\n');return;}
    $('err').textContent='検証OK（'+d.panels+'コマ）';
    svgText=d.svg;pngB64=d.png_base64;
    $('dlsvg').disabled=false;$('dlpng').disabled=!pngB64;
    if(pngB64){const img=document.createElement('img');
      img.src='data:image/png;base64,'+pngB64;$('out').appendChild(img);}
    else{$('out').innerHTML=svgText;}
  }).catch(e=>{$('err').textContent='通信エラー: '+e;});
};
function download(blob,filename){const a=document.createElement('a');
  a.href=URL.createObjectURL(blob);a.download=filename;a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),1000);}
$('dlpng').onclick=()=>{if(!pngB64)return;
  const bin=atob(pngB64),buf=new Uint8Array(bin.length);
  for(let i=0;i<bin.length;i++)buf[i]=bin.charCodeAt(i);
  download(new Blob([buf],{type:'image/png'}),$('name').value+'.png');};
$('dlsvg').onclick=()=>{if(svgText)
  download(new Blob([svgText],{type:'image/svg+xml'}),$('name').value+'.svg');};
</script></body></html>
"""


def run_program(source: str, cols: int = 3) -> dict:
    """Validate then render.  Invalid -> problems, no image."""
    from orilang import render_svg
    from validate import panel_records, validate_panels

    cols = max(1, min(8, int(cols or 3)))
    try:
        panels, vm = panel_records(source)
    except Exception as e:
        return {"ok": False, "problems": [f"execution failed: {e}"]}
    problems = validate_panels(panels, vm)
    if problems:
        return {"ok": False, "problems": problems}
    svg = render_svg(vm.history, cols=cols)
    png_b64 = None
    try:
        from orilang_cli import _write_png
        with tempfile.NamedTemporaryFile(suffix=".png") as f:
            with contextlib.redirect_stdout(io.StringIO()):
                ok = _write_png(vm.history, f.name, cols, 0.0)
            if ok:
                png_b64 = base64.b64encode(
                    pathlib.Path(f.name).read_bytes()).decode()
    except Exception:
        png_b64 = None  # Pillow missing etc.: SVG still offered
    return {"ok": True, "panels": len(panels), "svg": svg,
            "png_base64": png_b64}


class Handler(BaseHTTPRequestHandler):
    def _json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            body = PAGE.encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif u.path == "/api/examples":
            names = sorted(p.name for p in EXAMPLES_DIR.glob("*.ori2"))
            self._json({"examples": names})
        elif u.path == "/api/example":
            name = parse_qs(u.query).get("name", [""])[0]
            path = (EXAMPLES_DIR / name).resolve()
            if path.parent != EXAMPLES_DIR.resolve() \
                    or path.suffix != ".ori2" or not path.is_file():
                self._json({"error": "no such example"}, 404)
                return
            self._json({"name": name,
                        "source": path.read_text(encoding="utf-8")})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        if urlparse(self.path).path != "/api/run":
            self._json({"error": "not found"}, 404)
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length > MAX_SOURCE:
            self._json({"ok": False,
                        "problems": ["source too large"]}, 413)
            return
        try:
            req = json.loads(self.rfile.read(length) or b"{}")
            source = req["source"]
            if not isinstance(source, str):
                raise ValueError("source must be a string")
        except Exception as e:
            self._json({"ok": False,
                        "problems": [f"bad request: {e}"]}, 400)
            return
        self._json(run_program(source, req.get("cols", 3)))

    def log_message(self, fmt, *args):
        pass  # keep the terminal quiet


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--host", default="127.0.0.1",
                    help="bind address (default 127.0.0.1, local only)")
    args = ap.parse_args(argv)
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"OriLang server: http://{args.host}:{args.port}  "
          "(Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
