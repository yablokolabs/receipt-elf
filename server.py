"""Receipt Elf web server. Runs on the Sprite's port 8080 with only the standard library."""
import base64
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from receipt_elf import agent

HERE = os.path.dirname(os.path.abspath(__file__))
SYNC_EVERY = int(os.environ.get("ELF_SYNC_SECONDS", "60"))
status = {"last_sync": None, "last_error": None, "added": 0}


def background_sync():
    while True:
        try:
            added = agent.sync()
            status.update(last_sync=time.time(), last_error=None, added=status["added"] + len(added))
        except Exception as e:  # keep the elf alive
            status.update(last_error=str(e)[:300])
        time.sleep(SYNC_EVERY)


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="application/json"):
        data = body if isinstance(body, bytes) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "static", "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        if self.path == "/api/receipts":
            return self._send(200, {"receipts": agent.list_receipts(), "status": status})
        demo = os.environ.get("ELF_DEMO_VIDEO", os.path.expanduser("~/video/receipt-elf.mp4"))
        if self.path == "/demo.mp4" and os.path.isfile(demo):   # the demo video, for whoever can open this Sprite
            with open(demo, "rb") as f:
                return self._send(200, f.read(), "video/mp4")
        return self._send(404, {"error": "not found"})

    def do_POST(self):
        try:
            if self.path == "/api/sync":
                added = agent.sync()
                status.update(last_sync=time.time(), added=status["added"] + len(added))
                return self._send(200, {"added": added})
            if self.path == "/api/upload":
                name = self.headers.get("X-File-Name") or f"receipt-{int(time.time())}.jpg"
                name, content = os.path.basename(name), self._body()
                try:
                    fid = agent.box_upload(name, content)
                except Exception as e:  # Box down: still read the receipt
                    rec = agent.ingest(name, content, f"local-{int(time.time()*1000)}")
                    return self._send(200, {"added": [rec], "box_error": str(e)[:200]})
                return self._send(200, {"box_file_id": fid, "added": agent.sync()})
            if self.path == "/api/summary":
                rep = agent.summary(json.loads(self._body() or b"{}").get("month"))
                rep["audio_mp3_b64"] = base64.b64encode(agent.speak(rep["recap"])).decode()
                return self._send(200, rep)
            if self.path in ("/api/ask", "/api/voice"):
                if self.path == "/api/voice":
                    question = agent.hear(self._body(), self.headers.get("Content-Type") or "audio/webm")
                else:
                    question = json.loads(self._body() or b"{}").get("question", "")
                answer = agent.ask(question)
                audio = base64.b64encode(agent.speak(answer)).decode()
                return self._send(200, {"question": question, "answer": answer, "audio_mp3_b64": audio})
            return self._send(404, {"error": "not found"})
        except Exception as e:
            return self._send(500, {"error": str(e)[:500]})

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    threading.Thread(target=background_sync, daemon=True).start()
    port = int(os.environ.get("PORT", "8080"))
    print(f"Receipt Elf listening on :{port}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
