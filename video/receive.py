"""Hands film.js to the page and saves the frames it sends back. Only this computer can reach it.

  python video/receive.py
"""
import http.server
import pathlib
import re

HERE = pathlib.Path(__file__).parent
FRAMES = HERE.parent / "cache" / "frames"
APP, PORT, LARGEST = "http://localhost:8123", 8124, 60_000_000
NAME = re.compile(r"/([\w-]+/)?[\w-]+\.(jpg|json)")


class Receive(http.server.BaseHTTPRequestHandler):
    def reply(self, code, body=b"", kind="text/plain"):
        self.send_response(code)
        self.send_header("Access-Control-Allow-Origin", APP)
        self.send_header("Access-Control-Allow-Headers", "content-type")
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.reply(204)

    def do_GET(self):
        if self.path.split("?")[0] != "/film.js":
            return self.reply(404)
        self.reply(200, (HERE / "film.js").read_bytes(), "text/javascript")

    def do_POST(self):
        size = int(self.headers.get("Content-Length", 0))
        if self.headers.get("Origin") != APP or not NAME.fullmatch(self.path) or size > LARGEST:
            return self.reply(400)
        out = FRAMES / self.path.lstrip("/")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(self.rfile.read(size))
        self.reply(200)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Receive).serve_forever()
