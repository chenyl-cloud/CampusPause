import io
import json
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace


class Client:
    def __init__(self, raw):
        self.data = io.BytesIO(raw)
        self.output = io.BytesIO()

    def sendall(self, data):
        self.output.write(data)

    def makefile(self, *_):
        return self.data

    def settimeout(self, seconds):
        pass


class LocalAPI(unittest.TestCase):
    def setUp(self):
        from campuspause.service import Service

        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.server = SimpleNamespace(server_address=("127.0.0.1", 8765), app=Service(tmp.name))

    def visit(
        self,
        path="/api/state?space=demo",
        *,
        body=None,
        host="127.0.0.1:8765",
        origin="http://127.0.0.1:8765",
        cookie="",
        header=True,
        raw=None,
    ):
        from campuspause.web import Handler

        method = "POST" if (body is not None or raw is not None) else "GET"
        headers = [f"{method} {path} HTTP/1.1", f"Host: {host}", f"Cookie: {cookie}"]
        if header:
            headers.append("X-CampusPause: 1")
        payload = b""
        if method == "POST":
            payload = raw if raw is not None else json.dumps(body).encode()
            headers.extend(
                [
                    f"Origin: {origin}",
                    f"Content-Length: {len(payload)}",
                    "Content-Type: application/json",
                ]
            )
        client = Client(("\r\n".join(headers) + "\r\n\r\n").encode() + payload)
        Handler(client, ("127.0.0.1", 35020), self.server)
        info, data = client.output.getvalue().split(b"\r\n\r\n", 1)
        self.status = int(info.split()[1])
        self.headers = dict(line.split(": ", 1) for line in info.decode().splitlines()[1:])
        self.body = data
        return self.status

    def test_independent_cookie_lifetimes(self):
        self.visit("/api/state?space=personal")
        cookie = self.headers["Set-Cookie"].split(";")[0]

        def call(op, **kw):
            body = dict(revision=json.loads(self.body)["revision"], op=op, space="personal", **kw)
            self.assertEqual(
                self.visit("/api/change", body=body, cookie=cookie), 200, self.body[:120]
            )
            return self.headers["Set-Cookie"]

        self.assertNotIn(
            "Max-Age", call("preference", action="choose", field="company", value="solo")
        )
        self.assertRegex(
            call("preference", action="confirm", confirmed=True), r"Max-Age=259(?:2000|199[0-9])"
        )
        self.assertIn("Max-Age=31536000", call("remember", enabled=True))
        self.assertRegex(call("remember", enabled=False), "Max-Age=259")
        self.assertNotIn("Max-Age", call("preference", action="disable"))

    def test_host_origin_json_method_and_revision_boundaries(self):
        self.assertEqual(self.visit(), 200)
        cookie = self.headers["Set-Cookie"].split(";")[0]
        self.assertIn("HttpOnly", self.headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", self.headers["Set-Cookie"])
        self.assertIn("no-store", self.headers["Cache-Control"])
        d = json.loads(self.body)
        args = dict(
            op="arrange",
            space="demo",
            revision=d["revision"],
            values=dict(day="today", start="17:00", end="18:20", activity="read"),
        )
        self.assertEqual(self.visit("/api/change", body=args, cookie=cookie), 200)
        self.assertEqual(json.loads(self.body)["current"]["plan"]["end"], "18:20")
        self.assertEqual(self.visit("/api/change", body=args, cookie=cookie), 409)
        self.assertEqual(self.visit(host="test.invalid"), 403)
        self.assertEqual(self.visit(header=False), 403)
        self.assertEqual(
            self.visit("/api/change", body=args, cookie=cookie, origin="https://test.invalid"), 403
        )
        self.assertEqual(self.visit("/api/change", raw=b"bad json", cookie=cookie), 400)
        self.assertEqual(self.visit("/api/change", raw=b" " * 25000, cookie=cookie), 413)
        self.assertEqual(self.visit("/api/change", body=args), 403)

    def test_source_credentials_and_data_are_never_a_static_route(self):
        for path in [
            "/.env",
            "/data/raw/",
            "/../../README.md",
            "/models/energy/full.json",
            "/agent.py",
            "/api/change",
        ]:
            self.assertEqual(self.visit(path), 404, path)
        self.assertEqual(self.visit("/"), 200)
        self.assertIn("CampusPause", self.body.decode())
        self.assertIn("default-src 'self'", self.headers["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", self.headers["Content-Security-Policy"])
