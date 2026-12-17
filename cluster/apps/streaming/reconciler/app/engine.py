"""Core pure-ID anime reconciliation loop with make-before-break upgrades and session-safe deletes."""

from __future__ import annotations

from dataclasses import dataclass, field
import logging
import os
import threading
import time
from typing import Any

from .config import Config
from .db import StateStore, TrackedAnime, TrackedRelease
from .downstream import ActiveSession, InfiniDyskClient, JellyfinClient, ShokoClient
from .sources import (
    AmeNzbClient,
    AniListAnime,
    AniListClient,
    CrossIds,
    TsukihimeClient,
    fetch_anilist_cross_index,
)
from .trash_scoring import (
    FALLBACK_RULESET,
    ReleaseCandidate,
    ScoredRelease,
    SeaDexInfo,
    TrashScorer,
    fetch_trash_ruleset,
)

logger = logging.getLogger("anime-reconciler.engine")


@dataclass
class ReconcilerMetrics:
    last_sync_timestamp: float = 0.0
    last_sync_success: int = 0
    sync_runs_total: int = 0
    sync_errors_total: int = 0
    submissions_total: int = 0
    upgrades_total: int = 0
    deletions_total: int = 0
    deletions_deferred_total: int = 0
    blocklisted_total: int = 0
    active_anime_count: int = 0
    inflight_jobs: int = 0
    trash_cfs_loaded: int = 0
    releases_by_state: dict[str, int] = field(default_factory=dict)

    def render_prometheus(self) -> str:
        lines = [
            "# HELP anime_reconciler_last_sync_timestamp_seconds Unix timestamp of last reconcile attempt.",
            "# TYPE anime_reconciler_last_sync_timestamp_seconds gauge",
            f"anime_reconciler_last_sync_timestamp_seconds {self.last_sync_timestamp:.3f}",
            "# HELP anime_reconciler_last_sync_success 1 if last reconcile succeeded, 0 otherwise.",
            "# TYPE anime_reconciler_last_sync_success gauge",
            f"anime_reconciler_last_sync_success {self.last_sync_success}",
            "# HELP anime_reconciler_sync_runs_total Total reconcile runs executed.",
            "# TYPE anime_reconciler_sync_runs_total counter",
            f"anime_reconciler_sync_runs_total {self.sync_runs_total}",
            "# HELP anime_reconciler_sync_errors_total Total reconcile errors.",
            "# TYPE anime_reconciler_sync_errors_total counter",
            f"anime_reconciler_sync_errors_total {self.sync_errors_total}",
            "# HELP anime_reconciler_submissions_total Total NZBs submitted to InfiniDysk.",
            "# TYPE anime_reconciler_submissions_total counter",
            f"anime_reconciler_submissions_total {self.submissions_total}",
            "# HELP anime_reconciler_upgrades_total Total make-before-break upgrade NZBs submitted.",
            "# TYPE anime_reconciler_upgrades_total counter",
            f"anime_reconciler_upgrades_total {self.upgrades_total}",
            "# HELP anime_reconciler_deletions_total Total releases deleted from InfiniDysk.",
            "# TYPE anime_reconciler_deletions_total counter",
            f"anime_reconciler_deletions_total {self.deletions_total}",
            "# HELP anime_reconciler_deletions_deferred_total Deletions deferred due to active Jellyfin playback.",
            "# TYPE anime_reconciler_deletions_deferred_total counter",
            f"anime_reconciler_deletions_deferred_total {self.deletions_deferred_total}",
            "# HELP anime_reconciler_blocklisted_total Failed releases auto-blocklisted.",
            "# TYPE anime_reconciler_blocklisted_total counter",
            f"anime_reconciler_blocklisted_total {self.blocklisted_total}",
            "# HELP anime_reconciler_active_anime Active AniList titles tracked.",
            "# TYPE anime_reconciler_active_anime gauge",
            f"anime_reconciler_active_anime {self.active_anime_count}",
            "# HELP anime_reconciler_inflight_jobs Current unverified InfiniDysk/Shoko jobs in flight.",
            "# TYPE anime_reconciler_inflight_jobs gauge",
            f"anime_reconciler_inflight_jobs {self.inflight_jobs}",
            "# HELP anime_reconciler_trash_cfs_loaded Number of TRaSH Guides custom formats loaded.",
            "# TYPE anime_reconciler_trash_cfs_loaded gauge",
            f"anime_reconciler_trash_cfs_loaded {self.trash_cfs_loaded}",
            "# HELP anime_reconciler_releases Tracked releases by state.",
            "# TYPE anime_reconciler_releases gauge",
        ]
        for state in ("submitted", "mounted", "verified", "deleting", "deleted", "failed"):
            lines.append(
                f'anime_reconciler_releases{{state="{state}"}} {self.releases_by_state.get(state, 0)}'
            )
        return "\n".join(lines) + "\n"


def _release_rank(rel: TrackedRelease) -> tuple[int, int, int]:
    return (rel.seadex_tier, rel.quality_rank, rel.score)


def _scored_rank(sr: ScoredRelease) -> tuple[int, int, int]:
    return (sr.seadex_tier, sr.quality_rank, sr.total_score)


def _session_blocks_release(
    session: ActiveSession,
    anime: TrackedAnime | None,
    rel: TrackedRelease,
) -> bool:
    if session.anilist_id is not None and session.anilist_id == rel.anilist_id:
        return True
    if anime and anime.anidb_id is not None and session.anidb_id == anime.anidb_id:
        return True
    if rel.infinidysk_path and session.item_path:
        leaf = os.path.basename(rel.infinidysk_path.rstrip("/"))
        if leaf and leaf in session.item_path:
            return True
    return False


class ReconcilerEngine:
    def __init__(
        self,
        cfg: Config,
        store: StateStore,
        anilist: AniListClient,
        tsukihime: TsukihimeClient,
        amenzb: AmeNzbClient,
        infinidysk: InfiniDyskClient,
        shoko: ShokoClient,
        jellyfin: JellyfinClient,
        *,
        trash_fetcher=fetch_trash_ruleset,
        mappings_fetcher=fetch_anilist_cross_index,
        clock=time.time,
    ) -> None:
        self.cfg = cfg
        self.store = store
        self.anilist = anilist
        self.tsukihime = tsukihime
        self.amenzb = amenzb
        self.infinidysk = infinidysk
        self.shoko = shoko
        self.jellyfin = jellyfin
        self._trash_fetcher = trash_fetcher
        self._mappings_fetcher = mappings_fetcher
        self._clock = clock
        self.metrics = ReconcilerMetrics()
        self._lock = threading.Lock()
        self._scorer = TrashScorer(FALLBACK_RULESET)
        self._cross_index: dict[str, dict[str, Any]] = {}

    def _refresh_rules_and_mappings(self) -> None:
        trash_max_age = self.cfg.trash_refresh_hours * 3600
        cached_trash = self.store.get_cache("trash_anime_ruleset", trash_max_age)
        if cached_trash is None:
            try:
                cached_trash = self._trash_fetcher(
                    self.cfg.trash_tarball_url, timeout=self.cfg.http_timeout_seconds
                )
                self.store.set_cache("trash_anime_ruleset", cached_trash)
                logger.info(
                    "Synced upstream TRaSH profile %s (%d custom formats)",
                    cached_trash.get("profile_name"),
                    len(cached_trash.get("custom_formats") or []),
                )
            except Exception as exc:
                logger.warning("Failed to refresh TRaSH Guides ruleset: %s", exc)
                cached_trash = self.store.get_cache("trash_anime_ruleset", 365 * 86400) or FALLBACK_RULESET
        self._scorer = TrashScorer(cached_trash)
        self.metrics.trash_cfs_loaded = self._scorer.cf_count

        if self.amenzb.enabled:
            map_max_age = self.cfg.mappings_refresh_hours * 3600
            cached_map = self.store.get_cache("anibridge_cross_index", map_max_age)
            if cached_map is None:
                try:
                    cached_map = self._mappings_fetcher(
                        self.cfg.mappings_url, timeout=self.cfg.http_timeout_seconds
                    )
                    self.store.set_cache("anibridge_cross_index", cached_map)
                    logger.info("Synced AniBridge cross-ID mappings (%d AniList entries)", len(cached_map))
                except Exception as exc:
                    logger.warning("Failed to refresh AniBridge mappings: %s", exc)
                    cached_map = self.store.get_cache("anibridge_cross_index", 365 * 86400) or {}
            self._cross_index = cached_map

    def _sync_downstream_states(self) -> int:
        jobs = self.infinidysk.list_jobs()
        newly_mounted = False
        releases = self.store.list_releases()

        for rel in releases:
            if rel.state not in ("submitted", "mounted"):
                continue
            job = jobs.get(rel.infinidysk_job_id or "")
            if rel.state == "submitted":
                if job is None:
                    continue
                if job.status == "failed":
                    reason = job.fail_message or "infinidysk_job_failed"
                    logger.warning(
                        "Release %s failed in InfiniDysk (%s); blocklisting",
                        rel.release_uid,
                        reason,
                    )
                    self.store.update_release(rel.id, state="failed")
                    self.store.add_blocklist(rel.release_uid, rel.anilist_id, reason)
                    self.metrics.blocklisted_total += 1
                    continue
                if job.status == "completed":
                    self.store.update_release(rel.id, state="mounted", infinidysk_path=job.path)
                    rel.state = "mounted"
                    rel.infinidysk_path = job.path
                    newly_mounted = True

            if rel.state == "mounted":
                if not rel.infinidysk_path or self.shoko.is_path_hashed(rel.infinidysk_path):
                    self.store.update_release(rel.id, state="verified")
                    rel.state = "verified"

        if newly_mounted:
            self.shoko.trigger_import_scan()

        # Make-before-break retirement: once a higher-ranked release is verified, mark superseded older ones deleting
        by_anime: dict[int, list[TrackedRelease]] = {}
        for rel in self.store.list_releases():
            if rel.state in ("submitted", "mounted", "verified"):
                by_anime.setdefault(rel.anilist_id, []).append(rel)

        for anilist_id, rels in by_anime.items():
            verified = [r for r in rels if r.state == "verified"]
            if not verified:
                continue
            verified_batches = [r for r in verified if r.scope_key == "batch"]
            best_batch = max(verified_batches, key=_release_rank) if verified_batches else None

            # Group by scope_key and retire older lower-ranked releases once a better one is verified
            by_scope: dict[str, list[TrackedRelease]] = {}
            for r in rels:
                by_scope.setdefault(r.scope_key, []).append(r)

            for scope_key, srels in by_scope.items():
                s_verified = [r for r in srels if r.state == "verified"]
                if len(s_verified) > 1:
                    winner = max(s_verified, key=lambda r: (_release_rank(r), r.id))
                    for loser in s_verified:
                        if loser.id != winner.id:
                            logger.info(
                                "Retiring superseded %s release %s (replaced by verified %s)",
                                scope_key,
                                loser.release_uid,
                                winner.release_uid,
                            )
                            self.store.update_release(loser.id, state="deleting")
                # If a verified batch covers individual episodes at >= quality, retire the individual episode NZBs
                if best_batch is not None and scope_key.startswith("ep:"):
                    for ep_rel in s_verified:
                        if _release_rank(best_batch) >= _release_rank(ep_rel):
                            logger.info(
                                "Retiring episode %s (%s) superseded by verified batch %s",
                                scope_key,
                                ep_rel.release_uid,
                                best_batch.release_uid,
                            )
                            self.store.update_release(ep_rel.id, state="deleting")

        inflight = sum(
            1 for r in self.store.list_releases() if r.state in ("submitted", "mounted")
        )
        self.metrics.inflight_jobs = inflight
        return inflight

    def _cross_ids_for(self, anilist_id: int, anidb_id: int | None) -> CrossIds:
        row = self._cross_index.get(str(anilist_id)) or {}
        return CrossIds(
            anilist_id=anilist_id,
            anidb_id=anidb_id or row.get("anidb_id"),
            tvdb_id=row.get("tvdb_id"),
            tvdb_season=row.get("tvdb_season"),
            tvdb_ep_offset=int(row.get("tvdb_ep_offset") or 0),
            tmdb_id=row.get("tmdb_id"),
            imdb_id=row.get("imdb_id"),
        )

    def _select_targets(
        self,
        anime: AniListAnime,
        candidates: list[ReleaseCandidate],
        seadex: SeaDexInfo,
        inferred_aired: int,
    ) -> dict[str, ScoredRelease]:
        scored = [
            self._scorer.score(c, seadex=seadex)
            for c in candidates
            if not self.store.is_blocklisted(c.release_uid)
        ]
        allowed = [s for s in scored if s.allowed]
        if not allowed:
            return {}

        if anime.is_movie:
            best = max(allowed, key=lambda s: s.rank_key)
            return {"movie": best}

        target_eps = max(anime.aired_episodes, inferred_aired)
        if target_eps <= 0:
            return {}

        best_by_ep: dict[int, ScoredRelease] = {}
        batches: list[ScoredRelease] = []
        for sr in allowed:
            ep = sr.candidate.episode_no
            if ep is None:
                fc = sr.candidate.filecount
                if target_eps >= 2 and (fc is None or fc >= target_eps):
                    batches.append(sr)
            elif 1 <= ep <= target_eps:
                prev = best_by_ep.get(ep)
                if prev is None or sr.rank_key > prev.rank_key:
                    best_by_ep[ep] = sr

        # Prefer a complete season batch on finished shows (or SeaDex batches) when >= per-episode rank
        if batches and (anime.media_status == "FINISHED" or any(b.seadex_tier > 0 for b in batches)):
            best_batch = max(batches, key=lambda s: s.rank_key)
            ep_max_rank = max((_scored_rank(v) for v in best_by_ep.values()), default=(0, 0, 0))
            if best_batch.seadex_tier > 0 or _scored_rank(best_batch) >= ep_max_rank:
                return {"batch": best_batch}

        return {f"ep:{ep}": sr for ep, sr in sorted(best_by_ep.items())}

    def _reconcile_active_anime(self, anime: AniListAnime, inflight: int, now: float) -> int:
        if anime.media_status == "NOT_YET_RELEASED":
            self.store.upsert_anime(
                TrackedAnime(
                    anilist_id=anime.anilist_id,
                    mal_id=anime.mal_id,
                    anidb_id=None,
                    tsukihime_id=None,
                    title=anime.title,
                    media_format=anime.media_format,
                    anilist_status=anime.list_status,
                    media_status=anime.media_status,
                    total_episodes=anime.total_episodes,
                    aired_episodes=0,
                    inactive_since=None,
                    last_seen_at=now,
                )
            )
            return inflight

        tsuki = self.tsukihime.resolve_anime(anime.anilist_id, anime.mal_id)
        seadex = self.tsukihime.fetch_seadex(anime.anilist_id)
        candidates: list[ReleaseCandidate] = []
        if tsuki is not None:
            candidates.extend(self.tsukihime.fetch_releases(tsuki.tsukihime_id))

        inferred_aired = max(
            (c.episode_no for c in candidates if c.episode_no is not None), default=0
        )
        effective_aired = max(anime.aired_episodes, inferred_aired)

        cross = self._cross_ids_for(anime.anilist_id, tsuki.anidb_id if tsuki else None)
        self.store.upsert_anime(
            TrackedAnime(
                anilist_id=anime.anilist_id,
                mal_id=anime.mal_id or (tsuki.mal_id if tsuki else None),
                anidb_id=cross.anidb_id,
                tsukihime_id=tsuki.tsukihime_id if tsuki else None,
                title=anime.title,
                media_format=anime.media_format,
                anilist_status=anime.list_status,
                media_status=anime.media_status,
                total_episodes=anime.total_episodes or (tsuki.total_episodes if tsuki else None),
                aired_episodes=effective_aired,
                inactive_since=None,
                last_seen_at=now,
            )
        )

        # Optional ID-only AmeNZB lookup for episodes/movies where TsukiHime has no qualifying NZB
        targets = self._select_targets(anime, candidates, seadex, inferred_aired)
        if self.amenzb.enabled:
            if anime.is_movie and "movie" not in targets:
                candidates.extend(self.amenzb.search_movie(cross))
                targets = self._select_targets(anime, candidates, seadex, inferred_aired)
            elif not anime.is_movie and "batch" not in targets and effective_aired > 0:
                missing_eps = [ep for ep in range(1, effective_aired + 1) if f"ep:{ep}" not in targets]
                for ep in missing_eps:
                    candidates.extend(self.amenzb.search_episode(cross, ep))
                if missing_eps:
                    targets = self._select_targets(anime, candidates, seadex, inferred_aired)

        existing = [
            r
            for r in self.store.list_releases(anime.anilist_id)
            if r.state in ("submitted", "mounted", "verified")
        ]
        existing_uids = {r.release_uid for r in existing}
        verified_batch = max(
            (r for r in existing if r.scope_key == "batch" and r.state == "verified"),
            key=_release_rank,
            default=None,
        )

        for scope_key, winner in targets.items():
            if inflight >= self.cfg.max_inflight_jobs:
                break
            if winner.candidate.release_uid in existing_uids:
                continue

            same_scope = [r for r in existing if r.scope_key == scope_key]
            # If an upgrade for this exact scope is already in flight, wait for it to finish
            if any(r.state in ("submitted", "mounted") for r in same_scope):
                continue

            current_best = max(same_scope, key=_release_rank, default=None)
            is_upgrade = False
            if current_best is not None:
                if _scored_rank(winner) <= _release_rank(current_best):
                    continue
                is_upgrade = True
            elif verified_batch is not None and scope_key.startswith("ep:"):
                if _scored_rank(winner) <= _release_rank(verified_batch):
                    continue
                is_upgrade = True

            # Download NZB bytes and submit directly to InfiniDysk SABnzbd API
            try:
                if winner.candidate.source == "tsukihime":
                    nzb_bytes = self.tsukihime.download_nzb(winner.candidate.nzb_url)
                else:
                    nzb_bytes = self.amenzb.download_nzb(winner.candidate.nzb_url)
                nzb_filename = f"al-{anime.anilist_id}-{scope_key.replace(':', '-')}-{winner.candidate.name}.nzb"
                job_id = self.infinidysk.submit_nzb(nzb_bytes, nzb_filename)
            except Exception as exc:
                logger.warning(
                    "Failed submitting %s (%s) for anilist:%d: %s",
                    winner.candidate.release_uid,
                    scope_key,
                    anime.anilist_id,
                    exc,
                )
                continue

            self.store.insert_release(
                anilist_id=anime.anilist_id,
                scope_key=scope_key,
                source=winner.candidate.source,
                release_uid=winner.candidate.release_uid,
                release_name=winner.candidate.name,
                btih=winner.candidate.btih,
                score=winner.total_score,
                quality_rank=winner.quality_rank,
                seadex_tier=winner.seadex_tier,
                infinidysk_job_id=job_id,
            )
            existing_uids.add(winner.candidate.release_uid)
            inflight += 1
            self.metrics.submissions_total += 1
            if is_upgrade:
                self.metrics.upgrades_total += 1
            logger.info(
                "%s anilist:%d %s -> %s (score=%d, seadex=%d, job=%s)",
                "Upgrading" if is_upgrade else "Queued",
                anime.anilist_id,
                scope_key,
                winner.candidate.release_uid,
                winner.total_score,
                winner.seadex_tier,
                job_id,
            )

        return inflight

    def _schedule_inactive_cleanups(self, all_anilist: list[AniListAnime], now: float) -> None:
        by_id = {a.anilist_id: a for a in all_anilist}
        for tracked in self.store.list_anime():
            entry = by_id.get(tracked.anilist_id)
            if entry is not None and entry.is_active:
                continue

            new_status = entry.list_status if entry is not None else "REMOVED"
            grace = self.cfg.completion_grace_seconds if new_status == "COMPLETED" else 0
            inactive_since = tracked.inactive_since if tracked.inactive_since is not None else now
            self.store.upsert_anime(
                TrackedAnime(
                    anilist_id=tracked.anilist_id,
                    mal_id=tracked.mal_id,
                    anidb_id=tracked.anidb_id,
                    tsukihime_id=tracked.tsukihime_id,
                    title=tracked.title,
                    media_format=tracked.media_format,
                    anilist_status=new_status,
                    media_status=tracked.media_status,
                    total_episodes=tracked.total_episodes,
                    aired_episodes=tracked.aired_episodes,
                    inactive_since=inactive_since,
                    last_seen_at=now,
                )
            )

            if now - inactive_since < grace:
                continue

            for rel in self.store.list_releases(tracked.anilist_id):
                if rel.state in ("submitted", "mounted", "verified"):
                    logger.info(
                        "Scheduling cleanup for %s anilist:%d release %s",
                        new_status,
                        tracked.anilist_id,
                        rel.release_uid,
                    )
                    self.store.update_release(rel.id, state="deleting")

    def _execute_safe_deletions(self) -> None:
        pending = [r for r in self.store.list_releases() if r.state == "deleting"]
        if not pending:
            return

        # Fail CLOSED: if Jellyfin session check errors, defer ALL deletions this cycle!
        try:
            sessions = self.jellyfin.active_sessions()
        except Exception as exc:
            logger.warning("Jellyfin /Sessions check failed; deferring %d deletions: %s", len(pending), exc)
            self.metrics.deletions_deferred_total += len(pending)
            return

        anime_by_id = {a.anilist_id: a for a in self.store.list_anime()}
        for rel in pending:
            anime = anime_by_id.get(rel.anilist_id)
            if any(_session_blocks_release(s, anime, rel) for s in sessions):
                logger.info(
                    "Deferring deletion of %s (anilist:%d) — active Jellyfin playback session",
                    rel.release_uid,
                    rel.anilist_id,
                )
                self.metrics.deletions_deferred_total += 1
                continue
            try:
                self.infinidysk.delete_release(rel.infinidysk_job_id, rel.infinidysk_path)
                self.store.update_release(rel.id, state="deleted")
                self.metrics.deletions_total += 1
                logger.info("Deleted release %s from InfiniDysk", rel.release_uid)
            except Exception as exc:
                logger.warning("Failed deleting %s from InfiniDysk: %s", rel.release_uid, exc)

    def _update_state_metrics(self) -> None:
        counts: dict[str, int] = {}
        for rel in self.store.list_releases():
            counts[rel.state] = counts.get(rel.state, 0) + 1
        self.metrics.releases_by_state = counts
        self.metrics.inflight_jobs = counts.get("submitted", 0) + counts.get("mounted", 0)

    def run_once(self) -> bool:
        if not self._lock.acquire(blocking=False):
            logger.info("Sync already in progress; skipping overlapping trigger")
            return True
        now = self._clock()
        self.metrics.sync_runs_total += 1
        self.metrics.last_sync_timestamp = now
        try:
            self._refresh_rules_and_mappings()
            inflight = self._sync_downstream_states()

            # Must succeed completely before evaluating any active sync or inactive deletion
            all_anilist = self.anilist.fetch_all()
            active = [a for a in all_anilist if a.is_active]
            self.metrics.active_anime_count = len(active)

            self._schedule_inactive_cleanups(all_anilist, now)
            self._execute_safe_deletions()

            for anime in active:
                if inflight >= self.cfg.max_inflight_jobs:
                    break
                try:
                    inflight = self._reconcile_active_anime(anime, inflight, now)
                except Exception as exc:
                    logger.warning("Reconcile error for anilist:%d (%s): %s", anime.anilist_id, anime.title, exc)

            self._update_state_metrics()
            self.metrics.last_sync_success = 1
            return True
        except Exception as exc:
            logger.exception("Reconcile pass failed: %s", exc)
            self.metrics.sync_errors_total += 1
            self.metrics.last_sync_success = 0
            self._update_state_metrics()
            return False
        finally:
            self._lock.release()
