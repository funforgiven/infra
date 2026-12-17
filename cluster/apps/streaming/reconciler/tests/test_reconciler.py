"""Pure-stdlib unit tests for TRaSH/SeaDex scoring, make-before-break upgrades, and session guards."""

from __future__ import annotations

import io
import json
import pathlib
import sys
import tarfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from app.config import Config
from app.db import MemoryStore
from app.downstream import ActiveSession, InfiniDyskJob
from app.engine import ReconcilerEngine
from app.sources import AniListAnime, TsukihimeAnime, build_anilist_cross_index
from app.trash_scoring import (
    FALLBACK_RULESET,
    ReleaseCandidate,
    SeaDexInfo,
    TrashScorer,
    parse_trash_tarball,
)


def _test_config(**overrides) -> Config:
    base = dict(
        database_url="postgresql://test",
        anilist_username="tester",
        anilist_token="tok",
        tsukihime_api_url="https://api.tsukihime.org",
        tsukihime_storage_url="https://storage.tsukihime.org",
        amenzb_url="https://amenzb.moe",
        amenzb_api_key="",
        infinidysk_url="http://infinidysk:3000",
        infinidysk_sab_api_key="sab",
        infinidysk_admin_api_key="adm",
        infinidysk_webdav_user="rclone",
        infinidysk_webdav_password="pw",
        infinidysk_category="anime",
        shoko_url="http://shoko:8111",
        shoko_api_key="shk",
        jellyfin_url="http://jellyfin:8096",
        jellyfin_api_key="jf",
        reconciler_api_token="sync",
        trash_tarball_url="https://example.invalid/trash.tar.gz",
        mappings_url="https://example.invalid/mappings.min.json",
        max_inflight_jobs=2,
        sync_interval_seconds=300,
        completion_grace_seconds=1800,
        trash_refresh_hours=24,
        mappings_refresh_hours=24,
        http_timeout_seconds=10,
        listen_port=8080,
    )
    base.update(overrides)
    return Config(**base)


class FakeAniList:
    def __init__(self, entries: list[AniListAnime], fail: bool = False) -> None:
        self.entries = entries
        self.fail = fail

    def fetch_all(self) -> list[AniListAnime]:
        if self.fail:
            raise RuntimeError("AniList 502")
        return list(self.entries)


class FakeTsukiHime:
    def __init__(
        self,
        animes: dict[int, TsukihimeAnime],
        releases: dict[int, list[ReleaseCandidate]],
        seadex: dict[int, SeaDexInfo] | None = None,
    ) -> None:
        self.animes = animes
        self.releases = releases
        self.seadex = seadex or {}

    def resolve_anime(self, anilist_id: int, mal_id: int | None = None):
        return self.animes.get(anilist_id)

    def fetch_seadex(self, anilist_id: int) -> SeaDexInfo:
        return self.seadex.get(anilist_id, SeaDexInfo())

    def fetch_releases(self, tsukihime_id: int):
        return list(self.releases.get(tsukihime_id, []))

    def download_nzb(self, url: str) -> bytes:
        return f"<nzb>{url}</nzb>".encode("utf-8")


class FakeAmeNzb:
    def __init__(self, enabled: bool = False, by_ep: dict[tuple[int, int], list[ReleaseCandidate]] | None = None) -> None:
        self.enabled = enabled
        self.by_ep = by_ep or {}

    def search_episode(self, cross, ep: int):
        return list(self.by_ep.get((cross.tvdb_id, ep), []))

    def search_movie(self, cross):
        return []

    def download_nzb(self, url: str) -> bytes:
        return f"<nzb>{url}</nzb>".encode("utf-8")


class FakeInfiniDysk:
    def __init__(self) -> None:
        self.jobs: dict[str, InfiniDyskJob] = {}
        self.submitted: list[str] = []
        self.deleted: list[tuple[str | None, str | None]] = []
        self._n = 1

    def submit_nzb(self, nzb_bytes: bytes, filename: str) -> str:
        jid = f"job-{self._n}"
        self._n += 1
        self.submitted.append(filename)
        self.jobs[jid] = InfiniDyskJob(job_id=jid, status="queued")
        return jid

    def list_jobs(self) -> dict[str, InfiniDyskJob]:
        return dict(self.jobs)

    def delete_release(self, job_id: str | None, content_path: str | None) -> None:
        self.deleted.append((job_id, content_path))
        if job_id:
            self.jobs.pop(job_id, None)


class FakeShoko:
    def __init__(self, hashed_paths: set[str] | None = None) -> None:
        self.hashed_paths = hashed_paths if hashed_paths is not None else set()
        self.scans = 0

    def is_path_hashed(self, path: str) -> bool:
        return path in self.hashed_paths

    def trigger_import_scan(self) -> None:
        self.scans += 1


class FakeJellyfin:
    def __init__(self, sessions: list[ActiveSession] | None = None, fail: bool = False) -> None:
        self.sessions = sessions or []
        self.fail = fail

    def active_sessions(self) -> list[ActiveSession]:
        if self.fail:
            raise RuntimeError("Jellyfin restarting")
        return list(self.sessions)


class ReconcilerTests(unittest.TestCase):
    def test_trash_tarball_parse_and_seadex_scoring(self) -> None:
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            def add_json(rel: str, obj: dict) -> None:
                raw = json.dumps(obj).encode("utf-8")
                info = tarfile.TarInfo(name=f"Guides-master/{rel}")
                info.size = len(raw)
                tf.addfile(info, io.BytesIO(raw))

            add_json(
                "docs/json/sonarr/quality-profiles/anime-remux-1080p.json",
                {
                    "name": "[Anime] Remux-1080p",
                    "trash_score_set": "anime-sonarr",
                    "minFormatScore": 100,
                    "items": [
                        {"name": "Bluray 1080p", "allowed": True},
                        {"name": "WEB 1080p", "allowed": True},
                        {"name": "WEB 2160p", "allowed": False},
                    ],
                    "formatItems": {
                        "Anime Web Tier 01": "cf-web-1",
                        "Anime LQ Groups": "cf-lq",
                    },
                },
            )
            add_json(
                "docs/json/sonarr/cf/anime-web-tier-01.json",
                {
                    "trash_id": "cf-web-1",
                    "name": "Anime Web Tier 01",
                    "trash_scores": {"anime-sonarr": 600},
                    "specifications": [
                        {"name": "WEBDL", "implementation": "SourceSpecification", "negate": False, "required": False, "fields": {"value": 3}},
                        {"name": "SubsPlease", "implementation": "ReleaseTitleSpecification", "negate": False, "required": False, "fields": {"value": r"\bSubsPlease\b"}},
                    ],
                },
            )
            add_json(
                "docs/json/sonarr/cf/anime-lq-groups.json",
                {
                    "trash_id": "cf-lq",
                    "name": "Anime LQ Groups",
                    "trash_scores": {"default": -10000},
                    "specifications": [
                        {"name": "DKB", "implementation": "ReleaseTitleSpecification", "negate": False, "required": False, "fields": {"value": r"\bDKB\b"}},
                    ],
                },
            )

        rules = parse_trash_tarball(buf.getvalue())
        scorer = TrashScorer(rules)
        good = ReleaseCandidate("tsukihime", "tsukihime:1", "[SubsPlease] Show - 01 (1080p).mkv", "https://x/1.nzb", 1000, 1, 1, "SubsPlease", "aaa", 1, ("jpn",), ("eng",))
        lq = ReleaseCandidate("tsukihime", "tsukihime:2", "[DKB] Show - 01 [1080p].mkv", "https://x/2.nzb", 500, 1, 1, "DKB", "bbb", 2, ("jpn",), ("eng",))
        uhd = ReleaseCandidate("tsukihime", "tsukihime:3", "[SubsPlease] Show - 01 (2160p).mkv", "https://x/3.nzb", 4000, 1, 1, "SubsPlease", "ccc", 3)
        seadex_bd = ReleaseCandidate("tsukihime", "tsukihime:4", "[NicheFansub] Show - 01 [BD 1080p].mkv", "https://x/4.nzb", 2000, 1, 1, "NicheFansub", "ddd", 4)

        self.assertTrue(scorer.score(good).allowed)
        self.assertEqual(scorer.score(good).total_score, 600)
        self.assertFalse(scorer.score(lq).allowed)
        self.assertFalse(scorer.score(uhd).allowed)
        sd_scored = scorer.score(seadex_bd, SeaDexInfo(best_btihs=frozenset({"ddd"})))
        self.assertTrue(sd_scored.allowed)
        self.assertGreater(sd_scored.rank_key, scorer.score(good).rank_key)

    def test_make_before_break_upgrade_and_active_session_guard(self) -> None:
        now = [1000.0]
        store = MemoryStore()
        anime = AniListAnime(204389, 63140, "Wild Last Boss S2", "ONA", "CURRENT", "RELEASING", 12, 2, 0, 100)
        tsuki = TsukihimeAnime(9765, 204389, 63140, 19000, "Wild Last Boss S2", False, 12)
        ep1_web = ReleaseCandidate("tsukihime", "tsukihime:10", "[SubsPlease] Show - 01 (1080p).mkv", "https://s/10.nzb", 1200, 1, 1, "SubsPlease", "h1", 10)
        ep1_bd = ReleaseCandidate("tsukihime", "tsukihime:20", "[MTBB] Show - 01 [BD 1080p].mkv", "https://s/20.nzb", 2400, 1, 1, "MTBB", "h2", 20)

        tsuki_client = FakeTsukiHime({204389: tsuki}, {9765: [ep1_web]})
        inf = FakeInfiniDysk()
        shoko = FakeShoko()
        jf = FakeJellyfin()

        engine = ReconcilerEngine(
            _test_config(),
            store,
            FakeAniList([anime]),
            tsuki_client,
            FakeAmeNzb(),
            inf,
            shoko,
            jf,
            trash_fetcher=lambda *a, **k: FALLBACK_RULESET,
            clock=lambda: now[0],
        )

        # Pass 1: grabs initial SubsPlease WEB-DL immediately
        self.assertTrue(engine.run_once())
        rels = store.list_releases(204389)
        self.assertEqual(len(rels), 1)
        self.assertEqual(rels[0].release_uid, "tsukihime:10")
        self.assertEqual(rels[0].state, "submitted")

        # Mark job-1 mounted and hashed by Shoko
        inf.jobs["job-1"] = InfiniDyskJob("job-1", "completed", path="/content/anime/job-1")
        shoko.hashed_paths.add("/content/anime/job-1")
        self.assertTrue(engine.run_once())
        self.assertEqual(store.list_releases(204389)[0].state, "verified")

        # Better BD release appears -> upgrade submitted while OLD stays verified!
        tsuki_client.releases[9765].append(ep1_bd)
        self.assertTrue(engine.run_once())
        rels = store.list_releases(204389)
        self.assertEqual(len(rels), 2)
        self.assertEqual(rels[0].state, "verified")  # old release STILL intact!
        self.assertEqual(rels[1].state, "submitted")
        self.assertEqual(len(inf.deleted), 0)

        # Upgrade mounts & Shoko hashes it, BUT user is actively watching this anime in Jellyfin!
        inf.jobs["job-2"] = InfiniDyskJob("job-2", "completed", path="/content/anime/job-2")
        shoko.hashed_paths.add("/content/anime/job-2")
        jf.sessions = [ActiveSession("sess-1", "/mnt/usenet/content/anime/job-1/ep1.mkv", 204389, 19000)]
        self.assertTrue(engine.run_once())
        rels = store.list_releases(204389)
        self.assertEqual(rels[0].state, "deleting")
        self.assertEqual(rels[1].state, "verified")
        self.assertEqual(len(inf.deleted), 0)  # DEFERRED because session is active!
        self.assertEqual(engine.metrics.deletions_deferred_total, 1)

        # Session ends -> old release cleanly deleted!
        jf.sessions = []
        self.assertTrue(engine.run_once())
        self.assertEqual(store.list_releases(204389)[0].state, "deleted")
        self.assertEqual(len(inf.deleted), 1)

    def test_failed_nzb_auto_blocklists_and_retries_next_best(self) -> None:
        store = MemoryStore()
        anime = AniListAnime(100, 100, "Test Anime", "TV", "CURRENT", "RELEASING", 12, 2, 0, 100)
        tsuki = TsukihimeAnime(1, 100, 100, 1, "Test Anime", False, 12)
        r1 = ReleaseCandidate("tsukihime", "tsukihime:101", "[MTBB] Test - 01 [BD 1080p].mkv", "https://s/101.nzb", 2000, 1, 1, "MTBB", "a1", 101)
        r2 = ReleaseCandidate("tsukihime", "tsukihime:102", "[SubsPlease] Test - 01 (1080p).mkv", "https://s/102.nzb", 1200, 1, 1, "SubsPlease", "a2", 102)
        inf = FakeInfiniDysk()
        engine = ReconcilerEngine(
            _test_config(),
            store,
            FakeAniList([anime]),
            FakeTsukiHime({100: tsuki}, {1: [r1, r2]}),
            FakeAmeNzb(),
            inf,
            FakeShoko(),
            FakeJellyfin(),
            trash_fetcher=lambda *a, **k: FALLBACK_RULESET,
        )
        engine.run_once()
        self.assertEqual(store.list_releases(100)[0].release_uid, "tsukihime:101")

        # Mark first NZB failed in InfiniDysk -> next pass blocklists 101 and submits 102!
        inf.jobs["job-1"] = InfiniDyskJob("job-1", "failed", fail_message="missing articles")
        engine.run_once()
        self.assertTrue(store.is_blocklisted("tsukihime:101"))
        uids = [r.release_uid for r in store.list_releases(100)]
        self.assertEqual(uids, ["tsukihime:101", "tsukihime:102"])

    def test_partial_anilist_failure_never_deletes_and_completed_respects_grace(self) -> None:
        now = [5000.0]
        store = MemoryStore()
        anime = AniListAnime(55, 55, "Show", "TV", "CURRENT", "FINISHED", 1, None, 0, 100)
        tsuki = TsukihimeAnime(5, 55, 55, 5, "Show", False, 1)
        r1 = ReleaseCandidate("tsukihime", "tsukihime:501", "[SubsPlease] Show - 01 (1080p).mkv", "https://s/501.nzb", 1200, 1, 1, "SubsPlease", "z1", 501)
        al = FakeAniList([anime])
        inf = FakeInfiniDysk()
        shoko = FakeShoko({"/content/anime/job-1"})
        engine = ReconcilerEngine(
            _test_config(completion_grace_seconds=600),
            store,
            al,
            FakeTsukiHime({55: tsuki}, {5: [r1]}),
            FakeAmeNzb(),
            inf,
            shoko,
            FakeJellyfin(),
            trash_fetcher=lambda *a, **k: FALLBACK_RULESET,
            clock=lambda: now[0],
        )
        engine.run_once()
        inf.jobs["job-1"] = InfiniDyskJob("job-1", "completed", path="/content/anime/job-1")
        engine.run_once()
        self.assertEqual(store.list_releases(55)[0].state, "verified")

        # AniList fails -> nothing deleted!
        al.fail = True
        self.assertFalse(engine.run_once())
        self.assertEqual(store.list_releases(55)[0].state, "verified")
        self.assertEqual(len(inf.deleted), 0)

        # Moves to COMPLETED -> held during 600s grace window, then deleted
        al.fail = False
        al.entries = [AniListAnime(55, 55, "Show", "TV", "COMPLETED", "FINISHED", 1, None, 1, 200)]
        engine.run_once()
        self.assertEqual(store.list_releases(55)[0].state, "verified")
        now[0] += 601.0
        engine.run_once()
        self.assertEqual(store.list_releases(55)[0].state, "deleted")
        self.assertEqual(len(inf.deleted), 1)

    def test_concurrency_gate_and_anibridge_cross_mapping(self) -> None:
        idx = build_anilist_cross_index(
            {
                "anidb:10:R": {
                    "anilist:777": {"1-12": "1-12"},
                    "tvdb_show:9999:s2": {"1-12": "1-12"},
                    "imdb:tt1234567": {"1-12": "1-12"},
                }
            }
        )
        self.assertEqual(idx["777"]["tvdb_id"], 9999)
        self.assertEqual(idx["777"]["tvdb_season"], 2)
        self.assertEqual(idx["777"]["anidb_id"], 10)

        store = MemoryStore()
        a_watch = AniListAnime(777, 777, "Active", "TV", "CURRENT", "FINISHED", 3, None, 0, 100)
        a_plan = AniListAnime(888, 888, "Planned", "TV", "PLANNING", "FINISHED", 1, None, 0, 90)
        amenzb = FakeAmeNzb(
            enabled=True,
            by_ep={
                (9999, 1): [ReleaseCandidate("amenzb", "amenzb:1", "[SubsPlease] Active S02E01 (1080p)", "https://amenzb/1", 1000, 1, 1)],
                (9999, 2): [ReleaseCandidate("amenzb", "amenzb:2", "[SubsPlease] Active S02E02 (1080p)", "https://amenzb/2", 1000, 2, 1)],
                (9999, 3): [ReleaseCandidate("amenzb", "amenzb:3", "[SubsPlease] Active S02E03 (1080p)", "https://amenzb/3", 1000, 3, 1)],
            },
        )
        inf = FakeInfiniDysk()
        engine = ReconcilerEngine(
            _test_config(max_inflight_jobs=2, amenzb_api_key="key"),
            store,
            FakeAniList([a_plan, a_watch]),
            FakeTsukiHime({}, {}),
            amenzb,
            inf,
            FakeShoko(),
            FakeJellyfin(),
            trash_fetcher=lambda *a, **k: FALLBACK_RULESET,
            mappings_fetcher=lambda *a, **k: idx,
        )
        engine.run_once()
        # Capped at max_inflight_jobs=2 and prioritized CURRENT before PLANNING!
        self.assertEqual(len(store.list_releases()), 2)
        self.assertTrue(all(r.anilist_id == 777 for r in store.list_releases()))


if __name__ == "__main__":
    unittest.main()
