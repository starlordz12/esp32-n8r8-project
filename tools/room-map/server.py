"""On-demand loopback companion to the Pi's authenticated RuView service."""
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import errno
from pathlib import Path
import threading
import time
import urllib.request

from sensing import Experiment, Windows, SECONDS, TRIAL

ROOT = Path(__file__).resolve().parent
PORT = 13034
ORIGIN = f"127.0.0.1:{PORT}"
ASSETS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
          "/style.css": ("style.css", "text/css")}
SCENES = ["empty", "a", "b", "c", "ab", "ac", "bc"]


class Monitor:
    def __init__(self):
        self.windows = Windows()
        self.experiment = Experiment(SCENES[:3])
        self.last_window = self.last_read = 0
        self.polled = time.monotonic()
        self.connected = False
        self.lock = threading.Lock()

    def sample(self, frame, now):
        self.connected = frame is not None
        try:
            vector = self.windows.add(frame, time.time())
        except (KeyError, AttributeError, TypeError, ValueError, OverflowError):
            self.windows = Windows()
            vector = None
        if self.windows.interrupted:
            self.last_window = 0
            self.experiment.clear()
        self.last_read = now
        if vector:
            self.last_window = now
        elif now - self.last_window > SECONDS + .6:
            self.experiment.clear()
        self.experiment.update(self.windows.signature, vector, now)

    def usable(self, now):
        return (now - self.last_read < .65 and len(self.windows.signature) >= 2
                and now - self.last_window < SECONDS + .6 and self.last_window > 0)

    def action(self, data, now):
        action = data.get("action")
        if action == "reset":
            labels = data["labels"]
            if (not isinstance(labels, list) or labels[:2] != ["empty", "a"]
                    or labels != [s for s in SCENES if s in labels]
                    or any(zone not in labels for s in labels[1:] for zone in s)):
                raise ValueError("Select a valid set of scenes.")
            self.experiment = Experiment(labels)
        elif action == "begin" and self.usable(now):
            self.experiment.begin(data["label"], self.windows.signature, now)
        elif action == "cancel":
            self.experiment.cancel("Trial cancelled.")
        else:
            raise ValueError("Wait for at least two steady links.")

    def status(self, now):
        self.polled = now
        exp = self.experiment
        job = exp.capture
        compatible = not exp.signature or exp.signature == self.windows.signature
        ok = self.usable(now) and compatible
        return dict(online=self.connected and now - self.last_read < .65,
                    nodes=self.windows.stats if now - self.last_read < .65 else [],
                    usable=ok, compatible=compatible, labels=exp.labels, trained=list(exp.trials),
                    checks=exp.checks, ready=exp.ready(), message=exp.message,
                    match=exp.match if ok and exp.ready() and not job else None,
                    capture=dict(label=job["label"], wait=max(0, round(job["start"] - now)),
                                 count=len(job["rows"]), total=TRIAL) if job else None)


monitor = Monitor()


def sample_loop(request):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    while True:
        if time.monotonic() - monitor.polled > 5:
            with monitor.lock:
                monitor.sample(None, time.monotonic())
            time.sleep(.5)
            continue
        try:
            with opener.open(request, timeout=.55) as response:
                frame = json.loads(response.read(2_000_000))
        except (OSError, ValueError, RecursionError, HTTPException):
            frame = None
        with monitor.lock:
            monitor.sample(frame, time.monotonic())
        time.sleep(.065 if monitor.windows.signature else .35)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def allowed(self):
        return self.headers.get("Host") == ORIGIN and self.headers.get("Sec-Fetch-Site") != "cross-site"

    def reply(self, data, mime="application/json", status=200):
        body = data if isinstance(data, bytes) else json.dumps(data, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not self.allowed():
            return self.send_error(403)
        if self.path == "/status":
            with monitor.lock:
                data = monitor.status(time.monotonic())
            return self.reply(data)
        if self.path == "/layout":
            path = ROOT / "layout.local.json"
            return self.reply(path.read_bytes() if path.is_file() else {})
        if self.path in ASSETS:
            path, mime = ASSETS[self.path]
            return self.reply((ROOT / path).read_bytes(), mime)
        self.send_error(404)

    def do_POST(self):
        if (not self.allowed() or self.path != "/trial" or
                self.headers.get("Origin") != "http://" + ORIGIN or
                self.headers.get("Content-Type") != "application/json"):
            return self.send_error(403)
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 512:
                return self.send_error(400)
            data = json.loads(self.rfile.read(size))
            with monitor.lock:
                monitor.action(data, time.monotonic())
        except (ValueError, TypeError, AttributeError, KeyError) as e:
            return self.reply({"error": str(e) if type(e) is ValueError else "Invalid trial."}, status=400)
        self.reply({"ok": True})


def serve():
    env = Path.home() / "esp32-n8r8-project/deploy/pi/.env"
    token = next((line.partition("=")[2].strip().strip("\"'") for line in env.read_text().splitlines()
                  if line.startswith("RUVIEW_API_TOKEN=")), "")
    if not token:
        raise SystemExit("Missing local RuView token.")
    request = urllib.request.Request("http://127.0.0.1:3000/api/v1/sensing/latest",
                                     headers={"Authorization": "Bearer " + token})
    try:
        listener = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    except OSError as exc:
        if exc.errno != errno.EADDRINUSE:
            raise
        # An interrupted SSH connection can leave the idle timer running.
        # Keep this replacement tunnel up without polling or resetting the model.
        print("Room map ready", flush=True)
        import socket
        while True:
            time.sleep(10)
            try:
                with socket.create_connection(("127.0.0.1", PORT), timeout=2):
                    pass
            except OSError:
                return
    with listener as server:
        server.timeout = 1
        threading.Thread(target=sample_loop, args=(request,), daemon=True).start()
        print("Room map ready", flush=True)
        while time.monotonic() - monitor.polled < 1800:
            server.handle_request()


if __name__ == "__main__":
    serve()
