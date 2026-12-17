"""Clients for InfiniDysk, Shoko Server v6, and Jellyfin active playback sessions."""

from __future__ import annotations

import base64
from dataclasses import dataclass
import json
import logging
import os
import secrets
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

logger = logging.getLogger("anime-reconciler.downstream")


@dataclass(frozen=True)
class InfiniDyskJob:
    job_id: str
    status: str  # "queued" | "completed" | "failed"
    path: str | None = None
    fail_message: str | None = None


@dataclass(frozen=True)
class ActiveSession:
    session_id: str
    item_path: str
    anilist_id: int | None
    anidb_id: int | None


class InfiniDyskClient:
    def __init__(
        self,
        base_url: str,
        sab_api_key: str,
        admin_api_key: str,
        webdav_user: str,
        webdav_password: str,
        category: str = "anime",
        timeout: int = 25,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.sab_api_key = sab_api_key
        self.admin_api_key = admin_api_key
        self.webdav_user = webdav_user
        self.webdav_password = webdav_password
        self.category = category
        self.timeout = timeout

    def _admin_headers(self) -> dict[str, str]:
        headers = {"User-Agent": "homelab-anime-reconciler/1.0", "Accept": "application/json"}
        if self.admin_api_key:
            headers["Authorization"] = f"Bearer {self.admin_api_key}"
            headers["X-Api-Key"] = self.admin_api_key
        return headers

    def _webdav_headers(self) -> dict[str, str]:
        headers = {"User-Agent": "homelab-anime-reconciler/1.0"}
        if self.webdav_user and self.webdav_password:
            token = base64.b64encode(
                f"{self.webdav_user}:{self.webdav_password}".encode("utf-8")
            ).decode("ascii")
            headers["Authorization"] = f"Basic {token}"
        return headers

    def submit_nzb(self, nzb_bytes: bytes, filename: str) -> str:
        safe_name = os.path.basename(filename).replace('"', "_")
        if not safe_name.lower().endswith(".nzb"):
            safe_name += ".nzb"
        boundary = f"----reconciler-{secrets.token_hex(12)}"
        parts = [
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="category"\r\n\r\n'
                f"{self.category}\r\n"
            ).encode("utf-8"),
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="nzb"; filename="{safe_name}"\r\n'
                f"Content-Type: application/x-nzb\r\n\r\n"
            ).encode("utf-8")
            + nzb_bytes
            + f"\r\n--{boundary}--\r\n".encode("utf-8"),
        ]
        body = b"".join(parts)
        headers = self._admin_headers()
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        req = urllib.request.Request(
            f"{self.base_url}/api/v1/queue",
            data=body,
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        job_id = str(payload.get("id") or "")
        if not job_id:
            raise RuntimeError(f"InfiniDysk /api/v1/queue returned no id: {payload}")
        return job_id

    def list_jobs(self) -> dict[str, InfiniDyskJob]:
        jobs: dict[str, InfiniDyskJob] = {}
        # Queue (in-flight)
        q_req = urllib.request.Request(
            f"{self.base_url}/api/v1/queue?limit=200",
            headers=self._admin_headers(),
            method="GET",
        )
        try:
            with urllib.request.urlopen(q_req, timeout=self.timeout) as resp:
                q_rows = json.loads(resp.read().decode("utf-8"))
            if isinstance(q_rows, list):
                for row in q_rows:
                    jid = str(row.get("id") or "")
                    if jid:
                        jobs[jid] = InfiniDyskJob(job_id=jid, status="queued")
        except urllib.error.HTTPError as exc:
            logger.warning("InfiniDysk /api/v1/queue returned HTTP %s", exc.code)

        # History (completed/failed)
        h_req = urllib.request.Request(
            f"{self.base_url}/api/v1/history?limit=200",
            headers=self._admin_headers(),
            method="GET",
        )
        with urllib.request.urlopen(h_req, timeout=self.timeout) as resp:
            h_rows = json.loads(resp.read().decode("utf-8"))
        if isinstance(h_rows, list):
            for row in h_rows:
                jid = str(row.get("id") or "")
                if not jid:
                    continue
                status = str(row.get("status") or "").lower()
                jobs[jid] = InfiniDyskJob(
                    job_id=jid,
                    status="completed" if status == "completed" else "failed",
                    path=row.get("path"),
                    fail_message=row.get("fail_message"),
                )
        return jobs

    def _resolve_item_id(self, content_path: str) -> str | None:
        norm = content_path.rstrip("/")
        if not norm.startswith("/"):
            norm = f"/{norm}"
        if not norm.startswith("/content/"):
            norm = f"/content{norm}"

        # Prefer direct path resolution, then fall back to parent directory search.
        resolve_q = urllib.parse.urlencode({"path": norm})
        try:
            req = urllib.request.Request(
                f"{self.base_url}/api/v1/files/resolve?{resolve_q}",
                headers=self._admin_headers(),
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if data.get("item_id"):
                return str(data["item_id"])
        except urllib.error.HTTPError as exc:
            if exc.code not in (404, 410):
                logger.debug("files/resolve for %s returned HTTP %s", norm, exc.code)

        parent = os.path.dirname(norm) or "/content"
        leaf = os.path.basename(norm)
        list_q = urllib.parse.urlencode({"path": parent, "search": leaf})
        try:
            req = urllib.request.Request(
                f"{self.base_url}/api/v1/files?{list_q}",
                headers=self._admin_headers(),
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            for entry in data.get("entries") or []:
                if str(entry.get("path") or "").rstrip("/") == norm and entry.get("item_id"):
                    return str(entry["item_id"])
        except urllib.error.HTTPError as exc:
            if exc.code not in (404, 410):
                raise
        return None

    def delete_release(self, job_id: str | None, content_path: str | None) -> None:
        if content_path:
            item_id = self._resolve_item_id(content_path)
            if item_id:
                req = urllib.request.Request(
                    f"{self.base_url}/api/v1/files/{urllib.parse.quote(item_id, safe='')}?forget_history=true",
                    headers=self._admin_headers(),
                    method="DELETE",
                )
                try:
                    with urllib.request.urlopen(req, timeout=self.timeout):
                        pass
                except urllib.error.HTTPError as exc:
                    if exc.code not in (404, 410):
                        raise

        if job_id:
            req = urllib.request.Request(
                f"{self.base_url}/api/v1/queue/{urllib.parse.quote(str(job_id), safe='')}",
                headers=self._admin_headers(),
                method="DELETE",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout):
                    pass
            except urllib.error.HTTPError as exc:
                if exc.code not in (404, 410):
                    logger.warning("DELETE /api/v1/queue/%s returned HTTP %s", job_id, exc.code)


class ShokoClient:
    def __init__(self, base_url: str, api_key: str = "", timeout: int = 20) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key)

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json", "User-Agent": "homelab-anime-reconciler/1.0"}
        if self.api_key:
            headers["apikey"] = self.api_key
        return headers

    def is_path_hashed(self, content_path: str) -> bool:
        """Return True once Shoko has hashed and recognized at least one file under content_path."""
        if not self.configured:
            return True
        leaf = os.path.basename(content_path.rstrip("/"))
        if not leaf:
            return False
        q = urllib.parse.urlencode({"query": leaf, "pageSize": "50"})
        req = urllib.request.Request(
            f"{self.base_url}/api/v3/File/Search?{q}",
            headers=self._headers(),
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            logger.warning("Shoko verification check failed for %s: %s", leaf, exc)
            return False
        items = data.get("List") if isinstance(data, dict) else data
        if not isinstance(items, list):
            return False
        for item in items:
            hashes = item.get("Hashes")
            if isinstance(hashes, dict) and hashes.get("ED2K"):
                return True
            if isinstance(hashes, list):
                for entry in hashes:
                    if (
                        isinstance(entry, dict)
                        and str(entry.get("Type") or "").upper() == "ED2K"
                        and entry.get("Value")
                    ):
                        return True
        return False

    def trigger_import_scan(self) -> None:
        if not self.configured:
            return
        req = urllib.request.Request(
            f"{self.base_url}/api/v3/Action/RunImport",
            headers=self._headers(),
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout):
                pass
        except Exception as exc:
            logger.debug("Shoko RunImport trigger failed (non-fatal): %s", exc)


class JellyfinClient:
    def __init__(self, base_url: str, api_key: str = "", timeout: int = 15) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self.base_url and self.api_key)

    def active_sessions(self) -> list[ActiveSession]:
        """Return active or paused playback sessions so deletions never break a watch session."""
        if not self.configured:
            return []
        req = urllib.request.Request(
            f"{self.base_url}/Sessions",
            headers={
                "Accept": "application/json",
                "Authorization": f'MediaBrowser Token="{self.api_key}"',
                "User-Agent": "homelab-anime-reconciler/1.0",
            },
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            rows = json.loads(resp.read().decode("utf-8"))
        sessions: list[ActiveSession] = []
        if not isinstance(rows, list):
            return sessions
        for row in rows:
            item = row.get("NowPlayingItem")
            if not isinstance(item, dict):
                continue
            pids = item.get("ProviderIds") or {}
            al_raw = pids.get("AniList") or pids.get("Anilist")
            adb_raw = pids.get("AniDB") or pids.get("Anidb")
            sessions.append(
                ActiveSession(
                    session_id=str(row.get("Id") or ""),
                    item_path=str(item.get("Path") or ""),
                    anilist_id=int(al_raw) if str(al_raw or "").isdigit() else None,
                    anidb_id=int(adb_raw) if str(adb_raw or "").isdigit() else None,
                )
            )
        return sessions
