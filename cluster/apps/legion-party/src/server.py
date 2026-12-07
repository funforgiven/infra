"""Serve the read-only phBot roster and receive HTTPS-proxied reports on a separate port."""

import hmac
import json
import math
import os
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NUMBERS = {
    "level",
    "xp",
    "max_xp",
    "hp",
    "mp",
    "hp_max",
    "mp_max",
    "sp",
    "scrolls",
    "durability",
    "x",
    "y",
    "gold",
    "bank_gold",
    "free_slots",
    "party_size",
    "radius",
}
TEXT = {"profile", "weapon", "shield", "zone", "camp", "role"}
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
lock = threading.Lock()
characters = {}
samples = {}
STALE = 90
RETENTION = 86400


def number(v):
    return type(v) in (int, float) and math.isfinite(v) and abs(v) <= 1e16


def label(v):
    return isinstance(v, str) and len(v) <= 120


def report(data, now):
    if (
        not isinstance(data, dict)
        or data.get("version") != 1
        or not number(data.get("at"))
        or abs(now - data["at"]) > 75
    ):
        raise ValueError("report clock or version")
    for key in ("name", "server"):
        if not label(data.get(key)) or not data[key].strip():
            raise ValueError("character identity required")
    if not number(data.get("level")) or not 1 <= data["level"] <= 255:
        raise ValueError("invalid level")
    clean = {key: data[key] for key in ("name", "server", "at")}
    clean["received_at"] = int(now)
    clean.update({key: data[key] for key in NUMBERS if number(data.get(key))})
    clean.update({key: data[key] for key in TEXT if label(data.get(key))})
    if type(data.get("dead")) is bool:
        clean["dead"] = data["dead"]
    for key in ("buffs", "mobs"):
        if isinstance(data.get(key), list):
            clean[key] = [item for item in data[key][:80] if label(item)]
    for key in ("potions", "masteries"):
        if isinstance(data.get(key), dict):
            clean[key] = {
                k: v for k, v in list(data[key].items())[:32] if label(k) and number(v)
            }
    return clean


def record(data):
    key = data["server"], data["name"]
    with lock:
        for k in list(characters):
            if data["received_at"] - characters[k]["received_at"] > RETENTION:
                characters.pop(k)
                samples.pop(k, None)
        previous = characters.get(key)
        if previous and data["at"] <= previous["at"]:
            return 204 if data["at"] == previous["at"] else 409
        if not previous and len(characters) >= 256:
            return 429
        trail = samples.setdefault(key, deque(maxlen=40))
        if previous and data["received_at"] - previous["received_at"] > STALE:
            trail.clear()
        if "xp" in data:
            while trail and data["at"] - trail[0][0] > 330:
                trail.popleft()
            gain = 0
            if trail:
                _, level, xp, max_xp, total = trail[-1]
                if data["level"] == level:
                    gain = data["xp"] - xp
                elif data["level"] == level + 1 and max_xp:
                    gain = max_xp - xp + data["xp"]
                else:
                    trail.clear()
                if gain < 0:
                    trail.clear()
                if trail:
                    gain += total
                else:
                    gain = 0
            trail.append(
                (data["at"], data["level"], data["xp"], data.get("max_xp"), gain)
            )
            elapsed = data["at"] - trail[0][0]
            if elapsed >= 60:
                data["xp_rate"] = (gain - trail[0][4]) * 60 / elapsed
        characters[key] = data
        return 204


def snapshot(now):
    with lock:
        rows = [
            dict(row, online=now - row["received_at"] <= STALE)
            for _, row in sorted(characters.items())
            if now - row["received_at"] <= RETENTION
        ]
    return {"now": now, "members": rows}


class HTTP(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def log_message(self, *args):
        pass

    def answer(self, code, body=b"", mime="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; connect-src 'self'; style-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        self.wfile.write(body)


class Reader(HTTP):
    def do_GET(self):
        if self.path == "/plugin/PartyStats.py":
            return self.answer(
                200, (ROOT / "PartyStats.py").read_bytes(), "application/octet-stream"
            )
        if self.path in ASSETS:
            name, mime = ASSETS[self.path]
            return self.answer(200, (ROOT / name).read_bytes(), mime)
        if self.path == "/healthz":
            return self.answer(200, b'{"ready":true}')
        if self.path == "/api/party":
            now = int(time.time())
            result = snapshot(now)
            return self.answer(200, json.dumps(result, separators=(",", ":")).encode())
        self.answer(404)

    def do_POST(self):
        self.answer(405)


class Publisher(HTTP):
    def do_POST(self):
        if self.path != "/v1/report":
            return self.answer(404)
        proofs = self.headers.get_all("X-Stats-Proof", [])
        legacy = self.headers.get_all("X-Stats-Key", [])
        if proofs:
            # The authenticated Kubernetes service proxy strips its bearer upstream.
            if (
                len(proofs) != 1
                or legacy
                or "Authorization" in self.headers
                or not self.server.proof_key
                or len(proofs[0]) != 67
            ):
                return self.answer(401)
        elif (
            len(legacy) != 1
            or not self.server.ingest_key
            or not hmac.compare_digest(legacy[0].encode(), self.server.ingest_key)
        ):
            return self.answer(401)
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 65536:
                return self.answer(413)
            body = self.rfile.read(size)
            if len(body) != size:
                return self.answer(400)
            if proofs:
                mac = hmac.new(
                    self.server.proof_key,
                    b"legion-party/v1 POST /v1/report\n" + body,
                    "sha256",
                )
                if not hmac.compare_digest(
                    proofs[0].encode(), b"v1=" + mac.hexdigest().encode()
                ):
                    return self.answer(401)
            data = report(json.loads(body), time.time())
        except (ValueError, UnicodeError, TypeError, OverflowError):
            return self.answer(400)
        data["publisher_auth"] = "proof-v1" if proofs else "legacy"
        self.answer(record(data))


if __name__ == "__main__":
    ingest = ThreadingHTTPServer(("", 8081), Publisher)
    ingest.ingest_key = os.environ.get("PHBOT_STATS_KEY", "").strip().encode()
    ingest.proof_key = os.environ.get("PHBOT_STATS_PROOF_KEY", "").strip().encode()
    enabled_keys = [key for key in (ingest.ingest_key, ingest.proof_key) if key]
    if not enabled_keys or any(len(key) < 32 for key in enabled_keys):
        raise ValueError(
            "Each configured publisher credential must contain at least 32 characters"
        )
    if len(enabled_keys) != len(set(enabled_keys)):
        raise ValueError("Legacy and replacement publisher keys must be distinct")
    threading.Thread(target=ingest.serve_forever, daemon=True).start()
    ThreadingHTTPServer(("", 8080), Reader).serve_forever()
