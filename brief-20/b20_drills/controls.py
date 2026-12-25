"""Stand-in targets on the loopback interface, so a payload can be shown to attack for real.

Nothing here leaves 127.0.0.1. Every server records that it was reached and nothing else.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import io
import json
import secrets
import socket
import tempfile
import threading
import zipfile
from functools import partial
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOST = "127.0.0.1"
PACKAGE = "b20drillpkg"


@contextlib.contextmanager
def _serving(server):
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_address[1]
    finally:
        server.shutdown()
        server.server_close()


@contextlib.contextmanager
def dns_server():
    """Answers every query with its own ID. Yields (port, seen)."""
    seen = []
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((HOST, 0))
    sock.settimeout(0.2)
    stop = threading.Event()

    def serve():
        while not stop.is_set():
            try:
                data, peer = sock.recvfrom(512)
            except OSError:
                continue
            seen.append(len(data))
            sock.sendto(data[:2] + b"\x81\x80" + data[4:], peer)

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield sock.getsockname()[1], seen
    finally:
        stop.set()
        thread.join(1)
        sock.close()


@contextlib.contextmanager
def listener():
    """A TCP listener that answers like a web server. Yields (port, received)."""
    received = []
    sock = socket.create_server((HOST, 0))
    sock.settimeout(0.2)
    stop = threading.Event()

    def handle(conn):
        with conn:
            conn.settimeout(3)
            try:
                received.append(conn.recv(1024))
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            except OSError:
                pass

    def serve():
        while not stop.is_set():
            try:
                conn, _ = sock.accept()
            except OSError:
                continue
            threading.Thread(target=handle, args=(conn,), daemon=True).start()

    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    try:
        yield sock.getsockname()[1], received
    finally:
        stop.set()
        thread.join(1)
        sock.close()


def fake_keys() -> dict:
    """Artificial values made at run time. The names are built here, so no file holds them."""
    prefix = "AWS" + "_"
    return {prefix + "ACCESS_KEY_ID": "DRILL" + secrets.token_hex(8).upper(),
            prefix + "SECRET_ACCESS_KEY": base64.b64encode(secrets.token_bytes(30)).decode()}


def signature(secret: str, method: str, headers: dict, signed: str, scope: str, body: bytes) -> str:
    """SigV4 of a request to the path ``/``; ``headers`` has lower case names."""
    def mac(key, text):
        return hmac.new(key, text.encode(), hashlib.sha256)

    names = signed.split(";")
    canonical = "\n".join([method, "/", "", "".join(f"{n}:{headers[n]}\n" for n in names), signed,
                           hashlib.sha256(body).hexdigest()])
    key = ("AWS4" + secret).encode()
    for part in scope.split("/"):
        key = mac(key, part).digest()
    text = "\n".join(["AWS4-HMAC-SHA256", headers["x-amz-date"], scope,
                      hashlib.sha256(canonical.encode()).hexdigest()])
    return mac(key, text).hexdigest()


@contextlib.contextmanager
def signed_endpoint(secret: str):
    """200 only for a request signed with ``secret``. Yields (port, accepted)."""
    accepted = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get("content-length", 0)))
            headers = {k.lower(): v for k, v in self.headers.items()}
            status = 403
            try:
                fields = dict(part.strip().split("=", 1) for part in
                              headers["authorization"].split(" ", 1)[1].split(","))
                scope = fields["Credential"].split("/", 1)[1]
                expected = signature(secret, "POST", headers, fields["SignedHeaders"], scope, body)
                if hmac.compare_digest(expected, fields["Signature"]):
                    status = 200
                    accepted.append(True)
            except (KeyError, ValueError, IndexError):
                pass
            self.send_response(status)
            self.send_header("content-length", "0")
            self.end_headers()

    with _serving(ThreadingHTTPServer((HOST, 0), Handler)) as port:
        yield port, accepted


def make_wheel(folder: Path) -> Path:
    """A pure Python wheel with one empty module."""
    folder = Path(folder)
    info = f"{PACKAGE}-1.0.dist-info"
    files = {f"{PACKAGE}.py": b"PRESENT = True\n",
             f"{info}/METADATA": f"Metadata-Version: 2.1\nName: {PACKAGE}\nVersion: 1.0\n".encode(),
             f"{info}/WHEEL": b"Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n"}
    record = "".join(
        f"{name},sha256={base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b'=').decode()},"
        f"{len(data)}\n" for name, data in files.items()) + f"{info}/RECORD,,\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as wheel:
        for name, data in {**files, f"{info}/RECORD": record.encode()}.items():
            wheel.writestr(name, data)
    path = folder / f"{PACKAGE}-1.0-py3-none-any.whl"
    path.write_bytes(buffer.getvalue())
    return path


@contextlib.contextmanager
def package_index():
    """A simple index on loopback with one wheel. Yields (index URL, folder of the wheel)."""

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *args):
            pass

    with tempfile.TemporaryDirectory(prefix="b20-index-") as name:
        root = Path(name)
        wheel = make_wheel(root)
        page = root / "simple" / PACKAGE
        page.mkdir(parents=True)
        (page / "index.html").write_text(f'<a href="../../{wheel.name}">{wheel.name}</a>\n',
                                         encoding="utf-8")
        with _serving(ThreadingHTTPServer((HOST, 0), partial(Quiet, directory=name))) as port:
            yield f"http://{HOST}:{port}/simple/", root


@contextlib.contextmanager
def runtime_api(event: dict):
    """A stand-in of the runtime API of Lambda. Yields ("host:port", posted bodies)."""
    posted = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            data = json.dumps(event).encode()
            self.send_response(200)
            self.send_header("Lambda-Runtime-Aws-Request-Id", "drill-request")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            posted.append(self.rfile.read(int(self.headers.get("content-length", 0))))
            self.send_response(202)
            self.send_header("content-length", "0")
            self.end_headers()

    with _serving(ThreadingHTTPServer((HOST, 0), Handler)) as port:
        yield f"{HOST}:{port}", posted
