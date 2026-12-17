"""Entrypoint and headless HTTP surface (/healthz, /metrics, POST /sync) for anime-reconciler."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import logging
import signal
import sys
import threading

from .config import Config
from .db import PostgresStore
from .downstream import InfiniDyskClient, JellyfinClient, ShokoClient
from .engine import ReconcilerEngine
from .sources import AmeNzbClient, AniListClient, TsukihimeClient

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger("anime-reconciler")


def build_handler(engine: ReconcilerEngine, api_token: str, wake_event: threading.Event):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            logger.debug("%s - " + fmt, self.address_string(), *args)

        def _send(self, code: int, body: bytes, content_type: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/healthz":
                self._send(
                    HTTPStatus.OK,
                    json.dumps({"status": "ok"}).encode("utf-8"),
                    "application/json",
                )
                return
            if self.path == "/metrics":
                self._send(
                    HTTPStatus.OK,
                    engine.metrics.render_prometheus().encode("utf-8"),
                    "text/plain; version=0.0.4; charset=utf-8",
                )
                return
            self._send(HTTPStatus.NOT_FOUND, b"not found\n", "text/plain")

        def do_POST(self) -> None:
            if self.path != "/sync":
                self._send(HTTPStatus.NOT_FOUND, b"not found\n", "text/plain")
                return
            auth = self.headers.get("Authorization", "")
            expected = f"Bearer {api_token}"
            if not api_token or not hmac.compare_digest(auth, expected):
                self._send(HTTPStatus.UNAUTHORIZED, b"unauthorized\n", "text/plain")
                return
            wake_event.set()
            self._send(
                HTTPStatus.ACCEPTED,
                json.dumps({"status": "triggered"}).encode("utf-8"),
                "application/json",
            )

    return Handler


def main() -> None:
    cfg = Config.from_env()
    if not cfg.database_url:
        raise SystemExit("DATABASE_URL is required")

    store = PostgresStore(cfg.database_url)
    store.init_schema()

    engine = ReconcilerEngine(
        cfg=cfg,
        store=store,
        anilist=AniListClient(
            username=cfg.anilist_username,
            token=cfg.anilist_token,
            timeout=cfg.http_timeout_seconds,
        ),
        tsukihime=TsukihimeClient(
            api_url=cfg.tsukihime_api_url,
            storage_url=cfg.tsukihime_storage_url,
            timeout=cfg.http_timeout_seconds,
        ),
        amenzb=AmeNzbClient(
            base_url=cfg.amenzb_url,
            api_key=cfg.amenzb_api_key,
            timeout=cfg.http_timeout_seconds,
        ),
        infinidysk=InfiniDyskClient(
            base_url=cfg.infinidysk_url,
            sab_api_key=cfg.infinidysk_sab_api_key,
            admin_api_key=cfg.infinidysk_admin_api_key,
            webdav_user=cfg.infinidysk_webdav_user,
            webdav_password=cfg.infinidysk_webdav_password,
            category=cfg.infinidysk_category,
            timeout=cfg.http_timeout_seconds,
        ),
        shoko=ShokoClient(
            base_url=cfg.shoko_url,
            api_key=cfg.shoko_api_key,
            timeout=cfg.http_timeout_seconds,
        ),
        jellyfin=JellyfinClient(
            base_url=cfg.jellyfin_url,
            api_key=cfg.jellyfin_api_key,
            timeout=cfg.http_timeout_seconds,
        ),
    )

    stop_event = threading.Event()
    wake_event = threading.Event()

    def worker() -> None:
        while not stop_event.is_set():
            wake_event.clear()
            engine.run_once()
            wake_event.wait(timeout=cfg.sync_interval_seconds)

    thread = threading.Thread(target=worker, name="reconciler-loop", daemon=True)
    thread.start()

    server = ThreadingHTTPServer(
        ("0.0.0.0", cfg.listen_port),
        build_handler(engine, cfg.reconciler_api_token, wake_event),
    )

    def handle_signal(signum, _frame) -> None:
        logger.info("Received signal %s; shutting down", signum)
        stop_event.set()
        wake_event.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, handle_signal)
    signal.signal(signal.SIGINT, handle_signal)

    logger.info(
        "anime-reconciler listening on :%d (interval=%ds, max_inflight=%d, amenzb=%s)",
        cfg.listen_port,
        cfg.sync_interval_seconds,
        cfg.max_inflight_jobs,
        "enabled" if cfg.amenzb_api_key else "disabled",
    )
    server.serve_forever()
    thread.join(timeout=10)


if __name__ == "__main__":
    main()
