"""Regressions for XP rollovers, stale clients and the read-only boundary."""

import hmac
import json
import sys
import threading
import time
import unittest
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import server


class ReportsTest(unittest.TestCase):
    def setUp(self):
        server.characters.clear()
        server.samples.clear()
        self.report = {
            "version": 1,
            "name": "Example",
            "server": "One",
            "at": 1000,
            "level": 50,
            "xp": 80,
            "max_xp": 100,
        }

    def publish(self, **fields):
        data = {**self.report, **fields}
        return server.record(server.report(data, data["at"]))

    def test_rollover_and_stale_restart(self):
        self.publish()
        self.publish(level=51, xp=15, at=1060)
        self.assertEqual(server.snapshot(1060)["members"][0]["xp_rate"], 35)
        self.assertFalse(server.snapshot(1151)["members"][0]["online"])
        self.publish(level=51, xp=49, at=1160)
        self.assertNotIn("xp_rate", server.snapshot(1160)["members"][0])

    def test_clock_skew_and_duplicate_do_not_extend_online_status(self):
        payload = {**self.report, "at": 1060, "received_at": 3000}
        self.assertEqual(server.record(server.report(payload, 1000)), 204)
        self.assertEqual(server.record(server.report(payload, 1070)), 204)
        row = server.snapshot(1091)["members"][0]
        self.assertEqual(row["received_at"], 1000)
        self.assertFalse(row["online"])

    def test_identity_ordering_and_field_allowlist(self):
        self.publish(account="omit", private_setting="omit")
        self.publish(server="Two")
        self.assertEqual(self.publish(), 204)
        self.assertEqual(self.publish(at=990), 409)
        rows = server.snapshot(1001)["members"]
        self.assertEqual(len(rows), 2)
        self.assertNotIn("account", rows[0])
        self.assertNotIn("private_setting", rows[0])
        self.assertEqual(server.snapshot(1000 + server.RETENTION + 1)["members"], [])

    def test_staged_proof_and_legacy_retirement(self):
        old = b"legacy" * 8
        new = b"replacement" * 6
        body = json.dumps(
            {**self.report, "at": int(time.time()), "publisher_auth": "spoofed"}
        ).encode()

        def proof(key, payload):
            return (
                "v1="
                + hmac.new(
                    key, b"legion-party/v1 POST /v1/report\n" + payload, "sha256"
                ).hexdigest()
            )

        with ThreadingHTTPServer(("127.0.0.1", 0), server.Publisher) as listener:
            listener.ingest_key, listener.proof_key = old, new
            worker = threading.Thread(target=listener.serve_forever)
            worker.start()
            try:
                for status, headers in [
                    (204, {"X-Stats-Key": old.decode()}),
                    (204, {"X-Stats-Proof": proof(new, body)}),
                    (401, {"X-Stats-Key": new.decode()}),
                    (401, {"X-Stats-Proof": proof(old, body)}),
                    (401, {"X-Stats-Proof": proof(new, body + b" ")}),
                    (
                        401,
                        {
                            "X-Stats-Proof": proof(new, body),
                            "X-Stats-Key": old.decode(),
                        },
                    ),
                    (
                        401,
                        {
                            "X-Stats-Proof": proof(new, body),
                            "Authorization": "Bearer synthetic",
                        },
                    ),
                ]:
                    with self.subTest(status=status, headers=list(headers)):
                        conn = HTTPConnection(*listener.server_address, timeout=3)
                        try:
                            conn.request("POST", "/v1/report", body, headers)
                            self.assertEqual(conn.getresponse().status, status)
                        finally:
                            conn.close()
                self.assertEqual(
                    server.snapshot(time.time())["members"][0]["publisher_auth"],
                    "legacy",
                )
                next_body = json.dumps(
                    {**self.report, "at": int(time.time()) + 1}
                ).encode()
                conn = HTTPConnection(*listener.server_address, timeout=3)
                try:
                    conn.request(
                        "POST",
                        "/v1/report",
                        next_body,
                        {"X-Stats-Proof": proof(new, next_body)},
                    )
                    self.assertEqual(conn.getresponse().status, 204)
                    self.assertEqual(
                        server.snapshot(time.time())["members"][0]["publisher_auth"],
                        "proof-v1",
                    )
                finally:
                    conn.close()
                listener.ingest_key = b""
                conn = HTTPConnection(*listener.server_address, timeout=3)
                try:
                    conn.request(
                        "POST", "/v1/report", body, {"X-Stats-Key": old.decode()}
                    )
                    self.assertEqual(conn.getresponse().status, 401)
                finally:
                    conn.close()
            finally:
                listener.shutdown()
                worker.join(timeout=3)

    def test_viewer_and_publisher_are_separate(self):
        for handler, method, path, expected in [
            (server.Reader, "POST", "/v1/report", 405),
            (server.Reader, "GET", "/api/party", 200),
            (server.Publisher, "POST", "/v1/report", 401),
        ]:
            with (
                self.subTest(handler=handler.__name__, path=path),
                ThreadingHTTPServer(("127.0.0.1", 0), handler) as listener,
            ):
                listener.ingest_key = b"unusable-test-value"
                worker = threading.Thread(target=listener.handle_request)
                worker.start()
                conn = HTTPConnection(*listener.server_address, timeout=3)
                try:
                    conn.request(method, path)
                    response = conn.getresponse()
                    self.assertEqual(response.status, expected)
                    if expected == 200:
                        self.assertEqual(json.loads(response.read())["members"], [])
                finally:
                    conn.close()
                    worker.join(timeout=3)
