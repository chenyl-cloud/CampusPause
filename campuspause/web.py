"""Local-only browser adapter. The API and a small list of static assets are public to this origin."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie, CookieError
import json
import re
import secrets
import sqlite3
from urllib.parse import parse_qs, urlsplit

from .comparison import compare
from .runtime import ROOT
from .service import Conflict

ASSETS = ROOT / "web"
STATIC = {
    "/": ("index.html", "text/html"),
    "/app.css": ("app.css", "text/css"),
    "/app.js": ("app.js", "text/javascript"),
    "/components.js": ("components.js", "text/javascript"),
    "/scenes.js": ("scenes.js", "text/javascript"),
    "/icon.svg": ("icon.svg", "image/svg+xml"),
    "/study.json": ("study.json", "application/json"),
    "/v6.json": ("v6.json", "application/json"),
    "/holdout.json": (ROOT / "results" / "v6" / "holdout.json", "application/json"),
    "/examples/online_v6.json": (ROOT / "examples" / "online_v6.json", "application/json"),
    "/examples/online_v2.json": (ROOT / "examples" / "online_v2.json", "application/json"),
    "/examples/offline_v6.json": (ROOT / "examples" / "offline_v6.json", "application/json"),
    "/examples/offline_v2.json": (ROOT / "examples" / "offline_v2.json", "application/json"),
    "/examples/online.json": (ROOT / "examples" / "online.json", "application/json"),
    "/examples/offline.json": (ROOT / "examples" / "offline.json", "application/json"),
    "/examples/retest.json": (ROOT / "examples" / "retest.json", "application/json"),
}
CSP = (
    "default-src 'self'; connect-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "font-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; "
    "frame-src 'none'; form-action 'none'; base-uri 'none'"
)


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, app, port):
        self.app = app
        super().__init__(("127.0.0.1", port), Handler)


class Handler(BaseHTTPRequestHandler):
    server_version = "CampusPause"
    sys_version = ""
    timeout = 15

    def log_message(self, *args):
        # Query strings and server exceptions should never enter access logs.
        pass

    def respond(self, status, body, content_type="application/json", *, cookie=None):
        if isinstance(body, dict):
            body = json.dumps(
                body, ensure_ascii=False, allow_nan=False, separators=(",", ":")
            ).encode("utf8")
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Permissions-Policy", "geolocation=(), camera=(), microphone=()")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def identity(self):
        self.name = f"cp_{self.server.server_address[1]}"
        try:
            token = SimpleCookie(self.headers.get("Cookie", "")).get(self.name)
        except CookieError:
            return None
        if token and re.fullmatch("[a-f0-9]{48}", token.value):
            return token.value
        return None

    def handle_api(self, path, query):
        if self.headers.get("X-CampusPause") != "1":
            return self.respond(403, dict(error="仅支持本机网页操作"))
        owner = self.identity()
        if self.command in ("GET", "HEAD"):
            if path != "/api/state":
                return self.respond(404, dict(error="页面不存在"))
            space = parse_qs(query).get("space", ["demo"])[0]
            fresh = owner is None
            owner = owner or secrets.token_hex(24)
            view = self.server.app.read(owner, space)
            cookie = (
                self.name + "=" + owner + "; Path=/; HttpOnly; SameSite=Strict" if fresh else None
            )
            return self.respond(200, view, cookie=cookie)
        if path not in ("/api/change", "/api/compare"):
            return self.respond(404, dict(error="接口不存在"))
        if not owner or self.headers.get("Origin") != "http://" + self.headers["Host"]:
            return self.respond(403, dict(error="浏览器会话已失效，请刷新页面"))
        if self.headers.get_content_type() != "application/json" or self.headers.get(
            "Transfer-Encoding"
        ):
            return self.respond(415, dict(error="需要 JSON 请求"))
        lengths = self.headers.get_all("Content-Length", [])
        if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,9}", lengths[0]):
            return self.respond(400, dict(error="请求长度不正确"))
        size = int(lengths[0])
        if size > 16384:
            return self.respond(413, dict(error="请求过长，请精简后再试"))
        try:
            data = json.loads(self.rfile.read(size).decode("utf8"))
            json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf8")
        except (UnicodeError, ValueError, RecursionError):
            return self.respond(400, dict(error="请求格式不正确"))
        if path == "/api/compare":
            return self.respond(200, compare(data))
        view = self.server.app.change(owner, data)
        cookie = None
        if view.get("space") == "personal" and data["op"] in (
            "remember",
            "erase",
            "preference",
            "chat",
        ):
            cookie = self.name + "=" + owner + "; Path=/; HttpOnly; SameSite=Strict"
            if view["remember"]:
                cookie += "; Max-Age=31536000"
            elif view.get("preference_max_age"):
                cookie += f"; Max-Age={view['preference_max_age']}"
        self.respond(200, view, cookie=cookie)

    def dispatch(self):
        host = self.headers.get_all("Host", [])
        port = self.server.server_address[1]
        if len(host) != 1 or host[0] not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            return self.respond(403, dict(error="请用本机地址访问"))
        try:
            url = urlsplit(self.path)
            if url.path.startswith("/api/"):
                return self.handle_api(url.path, url.query)
            if url.path not in STATIC or self.command not in ("GET", "HEAD"):
                return self.respond(404, dict(error="页面不存在"))
            filename, kind = STATIC[url.path]
            self.respond(200, (ASSETS / filename).read_bytes(), kind)
        except Conflict as exc:
            self.respond(409, dict(error=str(exc)))
        except (UnicodeError, TypeError, OverflowError, RecursionError):
            self.respond(400, dict(error="请核对输入格式"))
        except ValueError as exc:
            self.respond(400, dict(error=str(exc)))
        except (TimeoutError, ConnectionError):
            self.close_connection = True
        except (sqlite3.Error, OSError):
            self.respond(500, dict(error="无法访问本机文件，请检查存储目录或重新启动"))
        except Exception:
            self.respond(500, dict(error="本轮操作失败，请重试或重新打开页面"))

    do_POST = do_GET = do_HEAD = dispatch
