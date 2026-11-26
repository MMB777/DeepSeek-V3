#!/usr/bin/env python3
"""
عارض شاشة الماك عبر الجوال
Mac Screen Viewer - stream your iMac screen to your phone's browser (same Wi-Fi).

Usage on the Mac:
    python3 screen_viewer.py              # port 8000, random password
    python3 screen_viewer.py --port 9000 --password mypass --fps 5 --width 1280

Then open on the phone:  http://<mac-ip>:8000/?key=<password>

Works with the Python standard library only (uses macOS `screencapture`).
Installing `pip3 install mss pillow` makes it faster and lighter on bandwidth.
"""
import argparse
import io
import os
import secrets
import socket
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

# ---------------------------------------------------------------- capture ---
try:
    import mss  # type: ignore
    from PIL import Image  # type: ignore
    HAVE_FAST = True
except ImportError:
    HAVE_FAST = False


class Capturer:
    """Grabs the screen in a background thread and keeps the latest JPEG."""

    def __init__(self, fps: float, width: int, quality: int):
        self.interval = 1.0 / fps
        self.width = width
        self.quality = quality
        self.frame = b""
        self.seq = 0
        self.cond = threading.Condition()
        self.clients = 0
        threading.Thread(target=self._loop, daemon=True).start()

    def _grab_fast(self, sct):
        shot = sct.grab(sct.monitors[1])
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        if self.width and img.width > self.width:
            h = int(img.height * self.width / img.width)
            img = img.resize((self.width, h), Image.BILINEAR)
        buf = io.BytesIO()
        img.save(buf, "JPEG", quality=self.quality)
        return buf.getvalue()

    def _grab_builtin(self, path):
        # -x: no sound, -C: include cursor, -t jpg: JPEG output
        subprocess.run(["screencapture", "-x", "-C", "-t", "jpg", path], check=True)
        if self.width:
            subprocess.run(
                ["sips", "--resampleWidth", str(self.width),
                 "-s", "formatOptions", str(self.quality), path],
                check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            )
        with open(path, "rb") as f:
            return f.read()

    def _loop(self):
        sct = mss.mss() if HAVE_FAST else None
        tmp = os.path.join(tempfile.gettempdir(), "screen_viewer_frame.jpg")
        while True:
            if self.clients == 0:          # nobody watching -> stay idle
                time.sleep(0.3)
                continue
            start = time.time()
            try:
                data = self._grab_fast(sct) if sct else self._grab_builtin(tmp)
                with self.cond:
                    self.frame = data
                    self.seq += 1
                    self.cond.notify_all()
            except Exception as e:  # noqa: BLE001
                print("capture error:", e)
                time.sleep(1)
            time.sleep(max(0.0, self.interval - (time.time() - start)))

    def wait_frame(self, last_seq):
        """Block until a frame newer than last_seq exists; return (seq, frame)."""
        with self.cond:
            self.cond.wait_for(lambda: self.seq != last_seq, timeout=5)
            return self.seq, self.frame


# ------------------------------------------------------------------- web ----
PAGE = """<!doctype html>
<html lang="ar" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=5">
<title>شاشة الماك</title>
<style>
  html,body{margin:0;background:#000;color:#ddd;font-family:-apple-system,sans-serif;height:100%}
  #bar{position:fixed;top:0;inset-inline:0;padding:6px 10px;background:#000a;font-size:13px;
       display:flex;justify-content:space-between;align-items:center;z-index:2}
  button{background:#333;color:#fff;border:0;border-radius:6px;padding:6px 10px;font-size:13px}
  #wrap{height:100%;overflow:auto;display:flex;align-items:center;justify-content:center}
  img{max-width:100%;max-height:100%;touch-action:pinch-zoom}
  img.full{max-width:none;max-height:none}
</style></head><body>
<div id="bar"><span id="st">🟢 بث مباشر</span>
  <span><button onclick="z()">تكبير/تصغير</button>
  <button onclick="document.documentElement.requestFullscreen&&document.documentElement.requestFullscreen()">ملء الشاشة</button></span></div>
<div id="wrap"><img id="s" src="/stream?key=KEY" alt="screen"></div>
<script>
 const s=document.getElementById('s');
 function z(){s.classList.toggle('full')}
 s.onerror=()=>{document.getElementById('st').textContent='🔴 انقطع الاتصال... إعادة المحاولة';
   setTimeout(()=>{s.src='/stream?key=KEY&t='+Date.now()},2000)};
 s.onload=()=>{document.getElementById('st').textContent='🟢 بث مباشر'};
</script></body></html>"""


def make_handler(cap: Capturer, password: str):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _authorized(self):
            q = parse_qs(urlparse(self.path).query)
            return secrets.compare_digest(q.get("key", [""])[0], password)

        def do_GET(self):
            path = urlparse(self.path).path
            if not self._authorized():
                self.send_response(403)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write("كلمة المرور غير صحيحة - أضف ?key=PASSWORD للرابط".encode())
                return
            if path == "/":
                body = PAGE.replace("KEY", password).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif path == "/stream":
                self._stream()
            else:
                self.send_error(404)

        def _stream(self):
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            cap.clients += 1
            print(f"+ viewer connected ({self.client_address[0]}) - viewers: {cap.clients}")
            last = 0
            try:
                while True:
                    seq, frame = cap.wait_frame(last)
                    if seq == last or not frame:
                        continue
                    last = seq
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n")
                    self.wfile.write(f"Content-Length: {len(frame)}\r\n\r\n".encode())
                    self.wfile.write(frame + b"\r\n")
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                cap.clients -= 1
                print(f"- viewer left - viewers: {cap.clients}")

    return Handler


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def main():
    ap = argparse.ArgumentParser(description="Stream the Mac screen to a phone browser")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--password", default=secrets.token_urlsafe(6))
    ap.add_argument("--fps", type=float, default=4, help="frames per second")
    ap.add_argument("--width", type=int, default=1280, help="resize width (0 = original)")
    ap.add_argument("--quality", type=int, default=60, help="JPEG quality 1-100")
    a = ap.parse_args()

    cap = Capturer(a.fps, a.width, a.quality)
    server = ThreadingHTTPServer(("0.0.0.0", a.port), make_handler(cap, a.password))
    url = f"http://{local_ip()}:{a.port}/?key={a.password}"
    print("=" * 60)
    print(" عارض شاشة الماك يعمل الآن / Mac Screen Viewer is running")
    print(f" المحرك / engine : {'mss + Pillow (fast)' if HAVE_FAST else 'screencapture (built-in)'}")
    print(f" افتح هذا الرابط في الجوال / open on phone:\n   {url}")
    print(" للإيقاف اضغط Ctrl+C")
    print("=" * 60)
    try:
        import qrcode  # optional: pip3 install qrcode
        qr = qrcode.QRCode(border=1)
        qr.add_data(url)
        qr.print_ascii(invert=True)
    except ImportError:
        pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nتم الإيقاف.")


if __name__ == "__main__":
    main()
