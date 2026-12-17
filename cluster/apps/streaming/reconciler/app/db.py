"""PostgreSQL persistence layer (plus in-memory store for unit tests)."""

from __future__ import annotations

from dataclasses import dataclass
import json
import time
from typing import Any, Protocol


@dataclass
class TrackedAnime:
    anilist_id: int
    mal_id: int | None
    anidb_id: int | None
    tsukihime_id: int | None
    title: str
    media_format: str
    anilist_status: str
    media_status: str
    total_episodes: int | None
    aired_episodes: int
    inactive_since: float | None
    last_seen_at: float


@dataclass
class TrackedRelease:
    id: int
    anilist_id: int
    scope_key: str  # "batch" | "movie" | "ep:<n>"
    source: str
    release_uid: str
    release_name: str
    btih: str | None
    score: int
    quality_rank: int
    seadex_tier: int
    infinidysk_job_id: str | None
    infinidysk_path: str | None
    state: str  # "submitted" | "mounted" | "verified" | "deleting" | "deleted" | "failed"
    created_at: float
    updated_at: float


class StateStore(Protocol):
    def init_schema(self) -> None: ...
    def get_cache(self, key: str, max_age_seconds: int) -> Any | None: ...
    def set_cache(self, key: str, value: Any) -> None: ...
    def upsert_anime(self, anime: TrackedAnime) -> None: ...
    def list_anime(self) -> list[TrackedAnime]: ...
    def list_releases(self, anilist_id: int | None = None) -> list[TrackedRelease]: ...
    def insert_release(
        self,
        anilist_id: int,
        scope_key: str,
        source: str,
        release_uid: str,
        release_name: str,
        btih: str | None,
        score: int,
        quality_rank: int,
        seadex_tier: int,
        infinidysk_job_id: str,
    ) -> TrackedRelease: ...
    def update_release(
        self,
        release_id: int,
        *,
        state: str,
        infinidysk_path: str | None = None,
    ) -> None: ...
    def is_blocklisted(self, release_uid: str) -> bool: ...
    def add_blocklist(self, release_uid: str, anilist_id: int, reason: str) -> None: ...


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS tracked_anime (
    anilist_id INTEGER PRIMARY KEY,
    mal_id INTEGER,
    anidb_id INTEGER,
    tsukihime_id INTEGER,
    title TEXT NOT NULL,
    media_format TEXT NOT NULL,
    anilist_status TEXT NOT NULL,
    media_status TEXT NOT NULL,
    total_episodes INTEGER,
    aired_episodes INTEGER NOT NULL DEFAULT 0,
    inactive_since DOUBLE PRECISION,
    last_seen_at DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS tracked_releases (
    id SERIAL PRIMARY KEY,
    anilist_id INTEGER NOT NULL REFERENCES tracked_anime(anilist_id) ON DELETE CASCADE,
    scope_key TEXT NOT NULL,
    source TEXT NOT NULL,
    release_uid TEXT NOT NULL UNIQUE,
    release_name TEXT NOT NULL,
    btih TEXT,
    score INTEGER NOT NULL,
    quality_rank INTEGER NOT NULL,
    seadex_tier INTEGER NOT NULL DEFAULT 0,
    infinidysk_job_id TEXT,
    infinidysk_path TEXT,
    state TEXT NOT NULL,
    created_at DOUBLE PRECISION NOT NULL,
    updated_at DOUBLE PRECISION NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_tracked_releases_anime_state
    ON tracked_releases (anilist_id, state);

CREATE TABLE IF NOT EXISTS blocklisted_releases (
    release_uid TEXT PRIMARY KEY,
    anilist_id INTEGER NOT NULL,
    reason TEXT NOT NULL,
    created_at DOUBLE PRECISION NOT NULL
);

CREATE TABLE IF NOT EXISTS kv_cache (
    key TEXT PRIMARY KEY,
    value_json JSONB NOT NULL,
    updated_at DOUBLE PRECISION NOT NULL
);
"""


class PostgresStore:
    def __init__(self, database_url: str) -> None:
        self.database_url = database_url

    def _connect(self):
        import psycopg  # Lazy import so stdlib unit tests run cleanly without psycopg

        return psycopg.connect(self.database_url, autocommit=True)

    def init_schema(self) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(SCHEMA_SQL)

    def get_cache(self, key: str, max_age_seconds: int) -> Any | None:
        cutoff = time.time() - max_age_seconds
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT value_json, updated_at FROM kv_cache WHERE key = %s", (key,)
                )
                row = cur.fetchone()
                if not row or float(row[1]) < cutoff:
                    return None
                return row[0]

    def set_cache(self, key: str, value: Any) -> None:
        now = time.time()
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO kv_cache (key, value_json, updated_at)
                    VALUES (%s, %s::jsonb, %s)
                    ON CONFLICT (key) DO UPDATE SET
                        value_json = EXCLUDED.value_json,
                        updated_at = EXCLUDED.updated_at
                    """,
                    (key, json.dumps(value), now),
                )

    def upsert_anime(self, anime: TrackedAnime) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO tracked_anime (
                        anilist_id, mal_id, anidb_id, tsukihime_id, title,
                        media_format, anilist_status, media_status, total_episodes,
                        aired_episodes, inactive_since, last_seen_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (anilist_id) DO UPDATE SET
                        mal_id = COALESCE(EXCLUDED.mal_id, tracked_anime.mal_id),
                        anidb_id = COALESCE(EXCLUDED.anidb_id, tracked_anime.anidb_id),
                        tsukihime_id = COALESCE(EXCLUDED.tsukihime_id, tracked_anime.tsukihime_id),
                        title = EXCLUDED.title,
                        media_format = EXCLUDED.media_format,
                        anilist_status = EXCLUDED.anilist_status,
                        media_status = EXCLUDED.media_status,
                        total_episodes = EXCLUDED.total_episodes,
                        aired_episodes = EXCLUDED.aired_episodes,
                        inactive_since = EXCLUDED.inactive_since,
                        last_seen_at = EXCLUDED.last_seen_at
                    """,
                    (
                        anime.anilist_id,
                        anime.mal_id,
                        anime.anidb_id,
                        anime.tsukihime_id,
                        anime.title,
                        anime.media_format,
                        anime.anilist_status,
                        anime.media_status,
                        anime.total_episodes,
                        anime.aired_episodes,
                        anime.inactive_since,
                        anime.last_seen_at,
                    ),
                )

    def list_anime(self) -> list[TrackedAnime]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT anilist_id, mal_id, anidb_id, tsukihime_id, title,
                           media_format, anilist_status, media_status, total_episodes,
                           aired_episodes, inactive_since, last_seen_at
                    FROM tracked_anime
                    """
                )
                return [TrackedAnime(*row) for row in cur.fetchall()]

    def list_releases(self, anilist_id: int | None = None) -> list[TrackedRelease]:
        with self._connect() as conn:
            with conn.cursor() as cur:
                if anilist_id is None:
                    cur.execute(
                        """
                        SELECT id, anilist_id, scope_key, source, release_uid, release_name,
                               btih, score, quality_rank, seadex_tier, infinidysk_job_id,
                               infinidysk_path, state, created_at, updated_at
                        FROM tracked_releases ORDER BY id ASC
                        """
                    )
                else:
                    cur.execute(
                        """
                        SELECT id, anilist_id, scope_key, source, release_uid, release_name,
                               btih, score, quality_rank, seadex_tier, infinidysk_job_id,
                               infinidysk_path, state, created_at, updated_at
                        FROM tracked_releases WHERE anilist_id = %s ORDER BY id ASC
                        """,
                        (anilist_id,),
                    )
                return [TrackedRelease(*row) for row in cur.fetchall()]

    def insert_release(
        self,
        anilist_id: int,
        scope_key: str,
        source: str,
        release_uid: str,
        release_name: str,
        btih: str | None,
        score: int,
        quality_rank: int,
        seadex_tier: int,
        infinidysk_job_id: str,
    ) -> TrackedRelease:
        now = time.time()
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO tracked_releases (
                        anilist_id, scope_key, source, release_uid, release_name,
                        btih, score, quality_rank, seadex_tier, infinidysk_job_id,
                        infinidysk_path, state, created_at, updated_at
                    ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, NULL, 'submitted', %s, %s)
                    ON CONFLICT (release_uid) DO UPDATE SET
                        infinidysk_job_id = EXCLUDED.infinidysk_job_id,
                        state = 'submitted',
                        updated_at = EXCLUDED.updated_at
                    RETURNING id, anilist_id, scope_key, source, release_uid, release_name,
                              btih, score, quality_rank, seadex_tier, infinidysk_job_id,
                              infinidysk_path, state, created_at, updated_at
                    """,
                    (
                        anilist_id,
                        scope_key,
                        source,
                        release_uid,
                        release_name,
                        btih,
                        score,
                        quality_rank,
                        seadex_tier,
                        infinidysk_job_id,
                        now,
                        now,
                    ),
                )
                return TrackedRelease(*cur.fetchone())

    def update_release(
        self,
        release_id: int,
        *,
        state: str,
        infinidysk_path: str | None = None,
    ) -> None:
        now = time.time()
        with self._connect() as conn:
            with conn.cursor() as cur:
                if infinidysk_path is not None:
                    cur.execute(
                        """
                        UPDATE tracked_releases
                        SET state = %s, infinidysk_path = %s, updated_at = %s
                        WHERE id = %s
                        """,
                        (state, infinidysk_path, now, release_id),
                    )
                else:
                    cur.execute(
                        """
                        UPDATE tracked_releases
                        SET state = %s, updated_at = %s
                        WHERE id = %s
                        """,
                        (state, now, release_id),
                    )

    def is_blocklisted(self, release_uid: str) -> bool:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT 1 FROM blocklisted_releases WHERE release_uid = %s",
                    (release_uid,),
                )
                return cur.fetchone() is not None

    def add_blocklist(self, release_uid: str, anilist_id: int, reason: str) -> None:
        with self._connect() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO blocklisted_releases (release_uid, anilist_id, reason, created_at)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (release_uid) DO NOTHING
                    """,
                    (release_uid, anilist_id, reason, time.time()),
                )


class MemoryStore:
    """In-memory StateStore implementation used by unit tests."""

    def __init__(self) -> None:
        self.anime: dict[int, TrackedAnime] = {}
        self.releases: dict[int, TrackedRelease] = {}
        self.blocklist: dict[str, str] = {}
        self.cache: dict[str, tuple[Any, float]] = {}
        self._next_id = 1

    def init_schema(self) -> None:
        pass

    def get_cache(self, key: str, max_age_seconds: int) -> Any | None:
        entry = self.cache.get(key)
        if not entry or entry[1] < time.time() - max_age_seconds:
            return None
        return entry[0]

    def set_cache(self, key: str, value: Any) -> None:
        self.cache[key] = (value, time.time())

    def upsert_anime(self, anime: TrackedAnime) -> None:
        prev = self.anime.get(anime.anilist_id)
        if prev is not None:
            anime = TrackedAnime(
                anilist_id=anime.anilist_id,
                mal_id=anime.mal_id or prev.mal_id,
                anidb_id=anime.anidb_id or prev.anidb_id,
                tsukihime_id=anime.tsukihime_id or prev.tsukihime_id,
                title=anime.title,
                media_format=anime.media_format,
                anilist_status=anime.anilist_status,
                media_status=anime.media_status,
                total_episodes=anime.total_episodes,
                aired_episodes=anime.aired_episodes,
                inactive_since=anime.inactive_since,
                last_seen_at=anime.last_seen_at,
            )
        self.anime[anime.anilist_id] = anime

    def list_anime(self) -> list[TrackedAnime]:
        return list(self.anime.values())

    def list_releases(self, anilist_id: int | None = None) -> list[TrackedRelease]:
        rows = list(self.releases.values())
        if anilist_id is not None:
            rows = [r for r in rows if r.anilist_id == anilist_id]
        rows.sort(key=lambda r: r.id)
        return rows

    def insert_release(
        self,
        anilist_id: int,
        scope_key: str,
        source: str,
        release_uid: str,
        release_name: str,
        btih: str | None,
        score: int,
        quality_rank: int,
        seadex_tier: int,
        infinidysk_job_id: str,
    ) -> TrackedRelease:
        now = time.time()
        for existing in self.releases.values():
            if existing.release_uid == release_uid:
                existing.infinidysk_job_id = infinidysk_job_id
                existing.state = "submitted"
                existing.updated_at = now
                return existing
        rel = TrackedRelease(
            id=self._next_id,
            anilist_id=anilist_id,
            scope_key=scope_key,
            source=source,
            release_uid=release_uid,
            release_name=release_name,
            btih=btih,
            score=score,
            quality_rank=quality_rank,
            seadex_tier=seadex_tier,
            infinidysk_job_id=infinidysk_job_id,
            infinidysk_path=None,
            state="submitted",
            created_at=now,
            updated_at=now,
        )
        self.releases[rel.id] = rel
        self._next_id += 1
        return rel

    def update_release(
        self,
        release_id: int,
        *,
        state: str,
        infinidysk_path: str | None = None,
    ) -> None:
        rel = self.releases[release_id]
        rel.state = state
        if infinidysk_path is not None:
            rel.infinidysk_path = infinidysk_path
        rel.updated_at = time.time()

    def is_blocklisted(self, release_uid: str) -> bool:
        return release_uid in self.blocklist

    def add_blocklist(self, release_uid: str, anilist_id: int, reason: str) -> None:
        self.blocklist[release_uid] = reason
