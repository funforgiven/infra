"""Environment-backed runtime configuration for anime-reconciler."""

from __future__ import annotations

from dataclasses import dataclass
import os


def _env_int(name: str, default: int, minimum: int = 0) -> int:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    return max(minimum, int(raw))


@dataclass(frozen=True)
class Config:
    database_url: str
    anilist_username: str
    anilist_token: str
    tsukihime_api_url: str
    tsukihime_storage_url: str
    amenzb_url: str
    amenzb_api_key: str
    infinidysk_url: str
    infinidysk_sab_api_key: str
    infinidysk_admin_api_key: str
    infinidysk_webdav_user: str
    infinidysk_webdav_password: str
    infinidysk_category: str
    shoko_url: str
    shoko_api_key: str
    jellyfin_url: str
    jellyfin_api_key: str
    reconciler_api_token: str
    trash_tarball_url: str
    mappings_url: str
    max_inflight_jobs: int
    sync_interval_seconds: int
    completion_grace_seconds: int
    trash_refresh_hours: int
    mappings_refresh_hours: int
    http_timeout_seconds: int
    listen_port: int

    @classmethod
    def from_env(cls) -> "Config":
        return cls(
            database_url=os.environ.get("DATABASE_URL", "").strip(),
            anilist_username=os.environ.get("ANILIST_USERNAME", "").strip(),
            anilist_token=os.environ.get("ANILIST_TOKEN", "").strip(),
            tsukihime_api_url=os.environ.get(
                "TSUKIHIME_API_URL", "https://api.tsukihime.org"
            ).rstrip("/"),
            tsukihime_storage_url=os.environ.get(
                "TSUKIHIME_STORAGE_URL", "https://storage.tsukihime.org"
            ).rstrip("/"),
            amenzb_url=os.environ.get("AMENZB_URL", "https://amenzb.moe").rstrip("/"),
            amenzb_api_key=os.environ.get("AMENZB_API_KEY", "").strip(),
            infinidysk_url=os.environ.get(
                "INFINIDYSK_URL", "http://infinidysk.streaming.svc.cluster.local:3000"
            ).rstrip("/"),
            infinidysk_sab_api_key=os.environ.get("INFINIDYSK_SAB_API_KEY", "").strip(),
            infinidysk_admin_api_key=os.environ.get(
                "INFINIDYSK_ADMIN_API_KEY", ""
            ).strip(),
            infinidysk_webdav_user=os.environ.get(
                "INFINIDYSK_WEBDAV_USER", "rclone"
            ).strip(),
            infinidysk_webdav_password=os.environ.get(
                "INFINIDYSK_WEBDAV_PASSWORD", ""
            ).strip(),
            infinidysk_category=os.environ.get("INFINIDYSK_CATEGORY", "anime").strip(),
            shoko_url=os.environ.get(
                "SHOKO_URL", "http://shoko.streaming.svc.cluster.local:8111"
            ).rstrip("/"),
            shoko_api_key=os.environ.get("SHOKO_API_KEY", "").strip(),
            jellyfin_url=os.environ.get(
                "JELLYFIN_URL", "http://jellyfin.streaming.svc.cluster.local:8096"
            ).rstrip("/"),
            jellyfin_api_key=os.environ.get("JELLYFIN_API_KEY", "").strip(),
            reconciler_api_token=os.environ.get("RECONCILER_API_TOKEN", "").strip(),
            trash_tarball_url=os.environ.get(
                "TRASH_TARBALL_URL",
                "https://codeload.github.com/TRaSH-Guides/Guides/tar.gz/master",
            ).strip(),
            mappings_url=os.environ.get(
                "MAPPINGS_URL",
                "https://github.com/anibridge/anibridge-mappings/releases/latest/download/mappings.min.json",
            ).strip(),
            max_inflight_jobs=_env_int("MAX_INFLIGHT_JOBS", 2, minimum=1),
            sync_interval_seconds=_env_int("SYNC_INTERVAL_SECONDS", 300, minimum=30),
            completion_grace_seconds=_env_int("COMPLETION_GRACE_SECONDS", 1800, minimum=0),
            trash_refresh_hours=_env_int("TRASH_REFRESH_HOURS", 24, minimum=1),
            mappings_refresh_hours=_env_int("MAPPINGS_REFRESH_HOURS", 24, minimum=1),
            http_timeout_seconds=_env_int("HTTP_TIMEOUT_SECONDS", 25, minimum=5),
            listen_port=_env_int("LISTEN_PORT", 8080, minimum=1),
        )
