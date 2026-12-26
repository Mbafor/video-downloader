"""
Video downloader for your laptop and phone.

Double-click start_downloader.bat (or run: python video_downloader.py).
A page opens on the laptop. Scan its QR code to open the same page on a phone
that is on the same Wi-Fi.

Laptop copies are saved in Videos/Downloaded.
Only download videos you own, that are openly licensed,
or that you have permission to save.
"""
import json
import secrets
import shutil
import socket
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

SAVE_TO = Path.home() / "Videos" / "Downloaded"
PORT = 8765
KEY_FILE = Path.home() / ".video_downloader_key"


def load_key():
    """Same key every time, so a phone bookmark keeps working. Delete the file for a new key."""
    if KEY_FILE.exists() and KEY_FILE.read_text().strip():
        return KEY_FILE.read_text().strip()
    key = secrets.token_urlsafe(9)
    KEY_FILE.write_text(key)
    return key


KEY = load_key()  # stops other people on the Wi-Fi from using the page
# yt-dlp downloads, imageio-ffmpeg joins picture and sound,
# deno runs the JavaScript YouTube needs, segno draws the QR code.
PACKAGES = ["yt-dlp[default]", "imageio-ffmpeg", "deno", "segno"]
JOBS = {}


def update_packages():
    """Old versions are the most common reason downloads fail, so update every run."""
    print("Checking for updates (the first run takes a few minutes)...")
    result = subprocess.run(
        [sys.executable, "-m", "pip", "install", "-q", "-U", *PACKAGES],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        print("Could not update. Trying with what is already installed.")
        print(result.stderr.strip()[-500:])


def build_options(quality, job):
    import deno
    import imageio_ffmpeg

    def progress(d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                codec = d.get("info_dict", {}).get("vcodec")
                part = "sound" if codec == "none" else "video"
                job["message"] = f"Downloading {part} ({total / 1e6:.0f} MB)... {100 * d['downloaded_bytes'] / total:.0f}%"
        elif d["status"] == "finished":
            job["message"] = "Finishing the file..."

    options = {
        "outtmpl": str(SAVE_TO / "%(title).100B [%(id)s] QUALITY.%(ext)s").replace("QUALITY", quality),
        "ffmpeg_location": imageio_ffmpeg.get_ffmpeg_exe(),
        "js_runtimes": {"deno": {"path": str(deno.find_deno_bin())}},
        "noplaylist": True,
        "windowsfilenames": True,
        "retries": 10,
        "quiet": True,
        "noprogress": True,
        "color": "never",
        "progress_hooks": [progress],
    }
    if quality == "audio":
        options["format"] = "bestaudio/best"
        options["postprocessors"] = [
            {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "192"}
        ]
    else:
        options["format"] = "bv*+ba/b"
        # H.264 + AAC in MP4 plays in every phone gallery
        options["format_sort"] = [f"res:{quality}", "vcodec:h264", "acodec:aac"]
        options["merge_output_format"] = "mp4"
    return options


def run_job(job, link, quality):
    import yt_dlp

    try:
        with yt_dlp.YoutubeDL(build_options(quality, job)) as ydl:
            info = ydl.extract_info(link, download=True)
        if info.get("entries") is not None:
            info = next(e for e in info["entries"] if e)
        path = Path(info["requested_downloads"][0]["filepath"])
        job.update(state="done", message="Ready", path=path, name=path.name)
        print("Saved:", path)
    except Exception as error:  # show any failure on the page
        job.update(state="error", message=str(error))
        print("Failed:", error)


def wifi_address():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        try:
            s.connect(("10.255.255.255", 1))  # sends nothing; just picks the network
            return s.getsockname()[0]
        except OSError:
            return "127.0.0.1"


PAGE = """<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Video Downloader</title><style>
:root{color-scheme:light dark}
body{font:17px/1.5 system-ui,sans-serif;max-width:440px;margin:0 auto;padding:28px 18px}
h1{font-size:24px;margin:0 0 18px}label{display:block;margin:14px 0 6px;font-weight:600}
input,select,button,a.b{font:inherit;width:100%;box-sizing:border-box;padding:13px;border-radius:10px;border:1px solid #8888}
button,a.b{display:block;margin-top:18px;background:#0b6b4f;color:#fff;border:0;font-weight:600;text-align:center;text-decoration:none}
button:disabled{opacity:.6}#s{margin-top:16px;overflow-wrap:anywhere}
#q{margin-top:32px;text-align:center}#q img{width:190px;background:#fff;border-radius:10px}
</style><h1>Video Downloader</h1>
<form id="f"><label for="l">Video link</label>
<input id="l" type="url" required placeholder="Paste the link here">
<label for="k">Quality</label><select id="k"><option value="720">Good (720p)</option>
<option value="1080">Best (1080p)</option><option value="480">Small file (480p)</option>
<option value="audio">Sound only (MP3)</option></select>
<button id="b">Get video</button></form><div id="s" role="status"></div><div id="r"></div>__QR__
<script>
const K="__KEY__",$=i=>document.getElementById(i),local=["localhost","127.0.0.1"].includes(location.hostname);
$("f").onsubmit=async e=>{e.preventDefault();$("b").disabled=true;$("r").textContent="";$("s").textContent="Starting...";
try{let j=await(await fetch("/start?key="+K,{method:"POST",body:JSON.stringify({link:$("l").value,quality:$("k").value})})).json();
if(!j.id)throw Error(j.message);
for(;;){await new Promise(r=>setTimeout(r,1000));
const s=await(await fetch(`/status?key=${K}&id=${j.id}`)).json();
if(s.state=="error")throw Error(s.message);
if(s.state=="done"){if(local)$("s").textContent="Saved on this laptop in Videos > Downloaded: "+s.name;
else{$("s").textContent=s.name;const a=document.createElement("a");a.className="b";a.textContent="Save to this phone";
a.href=`/file?key=${K}&id=${j.id}`;$("r").append(a)}break}
$("s").textContent=s.message}}
catch(x){$("s").textContent="That did not work: "+x.message}$("b").disabled=false};
</script></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body, kind="application/json", code=200):
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def request_parts(self):
        url = urlparse(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if not secrets.compare_digest(query.get("key", "").encode(), KEY.encode()):
            self.reply("Open the page from the QR code on the laptop.", "text/plain", 403)
            return None, None
        return url.path, query

    def do_GET(self):
        path, query = self.request_parts()
        if path is None:
            return
        if path == "/":
            import segno
            qr = ""
            if self.client_address[0] == "127.0.0.1":
                link = f"http://{wifi_address()}:{PORT}/?key={KEY}"
                qr = (f'<div id="q"><p>On your phone (same Wi-Fi), scan this:</p>'
                      f'<img alt="QR code for the phone page" src="{segno.make(link).svg_data_uri(scale=5)}">'
                      f'</div>')
            return self.reply(PAGE.replace("__KEY__", KEY).replace("__QR__", qr), "text/html")
        job = JOBS.get(query.get("id"))
        if job is None:
            return self.reply({"state": "error", "message": "Not found"}, code=404)
        if path == "/status":
            return self.reply({k: job.get(k) for k in ("state", "message", "name")})
        if path == "/file" and job["state"] == "done":
            file = job["path"]
            self.send_response(200)
            self.send_header("Content-Type", "audio/mpeg" if file.suffix == ".mp3" else "video/mp4")
            self.send_header("Content-Length", str(file.stat().st_size))
            self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(file.name)}")
            self.end_headers()
            with file.open("rb") as f:
                try:
                    shutil.copyfileobj(f, self.wfile, 1 << 20)
                except ConnectionError:
                    pass
            return None
        return self.reply({"state": "error", "message": "Not found"}, code=404)

    def do_POST(self):
        path, _ = self.request_parts()
        if path is None:
            return
        try:
            size = min(int(self.headers.get("Content-Length", 0)), 10000)
            data = json.loads(self.rfile.read(size))
            link, quality = data["link"].strip(), data["quality"]
        except (ValueError, KeyError, AttributeError, TypeError):
            return self.reply({"message": "Bad request"}, code=400)
        if (path != "/start" or not link.startswith(("http://", "https://"))
                or quality not in ("1080", "720", "480", "audio")):
            return self.reply({"message": "Please paste a full video link."}, code=400)
        job_id = secrets.token_hex(6)
        JOBS[job_id] = {"state": "working", "message": "Reading the link..."}
        threading.Thread(target=run_job, args=(JOBS[job_id], link, quality), daemon=True).start()
        self.reply({"id": job_id})


def already_running():
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", PORT)) == 0


def main():
    if already_running():
        print("The downloader is already open. Showing its page.")
        webbrowser.open(f"http://127.0.0.1:{PORT}/?key={KEY}")
        return
    update_packages()
    SAVE_TO.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"\nLaptop page: http://127.0.0.1:{PORT}/?key={KEY}")
    print(f"Phone page:  http://{wifi_address()}:{PORT}/?key={KEY}")
    print("\nKeep this window open while you download. Close it to stop.\n")
    webbrowser.open(f"http://127.0.0.1:{PORT}/?key={KEY}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
