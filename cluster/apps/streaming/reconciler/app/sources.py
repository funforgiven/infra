"""Pure-ID upstream clients: AniList GraphQL, TsukiHime REST/SeaDex, AniBridge mappings, optional AmeNZB."""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import re
from typing import Any
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from .trash_scoring import ReleaseCandidate, SeaDexInfo

logger = logging.getLogger("anime-reconciler.sources")

ACTIVE_STATUSES = ("CURRENT", "REPEATING", "PAUSED", "PLANNING")
STATUS_PRIORITY = {
    "CURRENT": 0,
    "REPEATING": 1,
    "PAUSED": 2,
    "PLANNING": 3,
}

ANILIST_QUERY = """
query ($userName: String!) {
  MediaListCollection(userName: $userName, type: ANIME) {
    lists {
      status
      entries {
        status
        progress
        updatedAt
        media {
          id
          idMal
          format
          status
          episodes
          title {
            romaji
            english
          }
          nextAiringEpisode {
            episode
            airingAt
          }
        }
      }
    }
  }
}
"""


@dataclass(frozen=True)
class AniListAnime:
    anilist_id: int
    mal_id: int | None
    title: str
    media_format: str
    list_status: str
    media_status: str
    total_episodes: int | None
    next_airing_episode: int | None
    progress: int
    updated_at: int

    @property
    def is_active(self) -> bool:
        return self.list_status in STATUS_PRIORITY

    @property
    def priority(self) -> int:
        return STATUS_PRIORITY.get(self.list_status, 99)

    @property
    def is_movie(self) -> bool:
        return self.media_format == "MOVIE"

    @property
    def aired_episodes(self) -> int:
        if self.media_status == "NOT_YET_RELEASED":
            return 0
        if self.is_movie:
            return 1
        if self.next_airing_episode is not None:
            return max(0, self.next_airing_episode - 1)
        if self.total_episodes is not None:
            return max(0, self.total_episodes)
        return 0


@dataclass(frozen=True)
class TsukihimeAnime:
    tsukihime_id: int
    anilist_id: int
    mal_id: int | None
    anidb_id: int | None
    title: str
    is_movie: bool
    total_episodes: int | None


@dataclass(frozen=True)
class CrossIds:
    anilist_id: int
    anidb_id: int | None = None
    tvdb_id: int | None = None
    tvdb_season: int | None = None
    tvdb_ep_offset: int = 0
    tmdb_id: int | None = None
    imdb_id: str | None = None


def _http_get_bytes(url: str, headers: dict[str, str] | None = None, timeout: int = 25) -> bytes:
    hdrs = {"User-Agent": "homelab-anime-reconciler/1.0"}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _http_get_json(url: str, headers: dict[str, str] | None = None, timeout: int = 25) -> Any:
    return json.loads(_http_get_bytes(url, headers=headers, timeout=timeout).decode("utf-8"))


class AniListClient:
    def __init__(self, username: str, token: str = "", timeout: int = 25) -> None:
        self.username = username
        self.token = token
        self.timeout = timeout

    def fetch_all(self) -> list[AniListAnime]:
        if not self.username:
            raise ValueError("ANILIST_USERNAME is required")
        payload = json.dumps(
            {"query": ANILIST_QUERY, "variables": {"userName": self.username}}
        ).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": "homelab-anime-reconciler/1.0",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(
            "https://graphql.anilist.co", data=payload, headers=headers, method="POST"
        )
        with urllib.request.urlopen(req, timeout=self.timeout) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        if body.get("errors"):
            raise RuntimeError(f"AniList GraphQL error: {body['errors']}")
        collection = (body.get("data") or {}).get("MediaListCollection")
        if collection is None or not isinstance(collection.get("lists"), list):
            raise RuntimeError("AniList returned incomplete MediaListCollection")

        by_id: dict[int, AniListAnime] = {}
        for lst in collection["lists"]:
            for entry in lst.get("entries") or []:
                media = entry.get("media") or {}
                aid = media.get("id")
                if not aid:
                    continue
                status = str(entry.get("status") or lst.get("status") or "").upper()
                title_obj = media.get("title") or {}
                title = title_obj.get("english") or title_obj.get("romaji") or f"anilist:{aid}"
                next_ep = (media.get("nextAiringEpisode") or {}).get("episode")
                anime = AniListAnime(
                    anilist_id=int(aid),
                    mal_id=int(media["idMal"]) if media.get("idMal") else None,
                    title=str(title),
                    media_format=str(media.get("format") or "TV").upper(),
                    list_status=status,
                    media_status=str(media.get("status") or "FINISHED").upper(),
                    total_episodes=int(media["episodes"]) if media.get("episodes") else None,
                    next_airing_episode=int(next_ep) if next_ep else None,
                    progress=int(entry.get("progress") or 0),
                    updated_at=int(entry.get("updatedAt") or 0),
                )
                prev = by_id.get(anime.anilist_id)
                # If a show appears in a custom list as well, keep the highest-priority active status
                if prev is None or anime.priority < prev.priority:
                    by_id[anime.anilist_id] = anime

        result = list(by_id.values())
        result.sort(key=lambda a: (a.priority, -a.updated_at, a.anilist_id))
        return result


class TsukihimeClient:
    def __init__(self, api_url: str, storage_url: str, timeout: int = 25) -> None:
        self.api_url = api_url.rstrip("/")
        self.storage_url = storage_url.rstrip("/")
        self.timeout = timeout

    def nzb_url_for(self, release_id: int, name: str) -> str:
        safe_name = urllib.parse.quote(name.replace("/", "_"), safe="")
        return f"{self.storage_url}/nzbs/{release_id}/{safe_name}.nzb"

    def resolve_anime(self, anilist_id: int, mal_id: int | None = None) -> TsukihimeAnime | None:
        for path in [f"/v1/animes/anilist/{anilist_id}"] + (
            [f"/v1/animes/mal/{mal_id}"] if mal_id else []
        ):
            url = f"{self.api_url}{path}"
            try:
                data = _http_get_json(url, timeout=self.timeout)
            except urllib.error.HTTPError as exc:
                if exc.code == 404:
                    continue
                raise
            if not isinstance(data, dict) or not data.get("id"):
                continue
            return TsukihimeAnime(
                tsukihime_id=int(data["id"]),
                anilist_id=int(data.get("anilist") or anilist_id),
                mal_id=int(data["mal"]) if data.get("mal") else mal_id,
                anidb_id=int(data["anidb"]) if data.get("anidb") else None,
                title=str(data.get("english_title") or data.get("title") or f"anilist:{anilist_id}"),
                is_movie=bool(data.get("is_movie")),
                total_episodes=int(data["total_episodes"]) if data.get("total_episodes") else None,
            )
        return None

    def fetch_seadex(self, anilist_id: int) -> SeaDexInfo:
        url = f"{self.api_url}/v1/seadex/{anilist_id}"
        try:
            data = _http_get_json(url, timeout=self.timeout)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return SeaDexInfo()
            raise
        results = data.get("results") or []
        best_count = int(data.get("best_count") or 0)
        best_ids: set[int] = set()
        best_btihs: set[str] = set()
        alt_ids: set[int] = set()
        alt_btihs: set[str] = set()
        for idx, item in enumerate(results):
            is_best = bool(item.get("is_best")) or idx < best_count
            tid = item.get("id")
            btih = (item.get("btih") or "").strip().lower()
            if is_best:
                if tid is not None:
                    best_ids.add(int(tid))
                if btih:
                    best_btihs.add(btih)
            else:
                if tid is not None:
                    alt_ids.add(int(tid))
                if btih:
                    alt_btihs.add(btih)
        return SeaDexInfo(
            best_ids=frozenset(best_ids),
            best_btihs=frozenset(best_btihs),
            alt_ids=frozenset(alt_ids),
            alt_btihs=frozenset(alt_btihs),
        )

    def fetch_releases(self, tsukihime_id: int, max_pages: int = 5) -> list[ReleaseCandidate]:
        out: list[ReleaseCandidate] = []
        seen: set[int] = set()
        for page in range(max_pages):
            offset = page * 100
            url = f"{self.api_url}/v1/animes/{tsukihime_id}?limit=100&offset={offset}"
            data = _http_get_json(url, timeout=self.timeout)
            rows = data.get("results") or []
            for row in rows:
                if int(row.get("has_nzb") or 0) != 1:
                    continue
                if row.get("animetosho") is True:
                    continue
                rid = row.get("id")
                name = row.get("name")
                if rid is None or not name or int(rid) in seen:
                    continue
                rid_int = int(rid)
                seen.add(rid_int)
                ep_raw = row.get("episode_no")
                ep_no = int(ep_raw) if ep_raw is not None else None
                grp = row.get("group")
                grp_name = grp.get("name") if isinstance(grp, dict) else None
                out.append(
                    ReleaseCandidate(
                        source="tsukihime",
                        release_uid=f"tsukihime:{rid_int}",
                        name=str(name),
                        nzb_url=self.nzb_url_for(rid_int, str(name)),
                        size_bytes=int(row.get("totalsize") or 0),
                        episode_no=ep_no,
                        filecount=int(row["filecount"]) if row.get("filecount") is not None else None,
                        group=str(grp_name) if grp_name else None,
                        btih=str(row["btih"]).lower() if row.get("btih") else None,
                        tsukihime_id=rid_int,
                        audio_langs=tuple(str(x) for x in (row.get("audiolangs") or [])),
                        sub_langs=tuple(str(x) for x in (row.get("sublangs") or [])),
                        source_date=int(row.get("source_date") or 0),
                    )
                )
            if len(rows) < 100:
                break
        return out

    def download_nzb(self, url: str) -> bytes:
        return _http_get_bytes(url, timeout=self.timeout)


def build_anilist_cross_index(raw_mappings: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """Index AniBridge v3 mappings.min.json by str(anilist_id) -> TVDB/TMDB/IMDb/AniDB."""
    index: dict[str, dict[str, Any]] = {}
    for key, targets in raw_mappings.items():
        if key == "$meta" or not isinstance(targets, dict):
            continue
        anidb_id: int | None = None
        if key.startswith("anidb:"):
            parts = key.split(":")
            if len(parts) >= 2 and parts[1].isdigit():
                anidb_id = int(parts[1])

        anilist_keys = [k for k in targets if k.startswith("anilist:")]
        if not anilist_keys:
            continue

        tvdb_id: int | None = None
        tvdb_season: int | None = None
        tvdb_offset = 0
        tmdb_id: int | None = None
        imdb_id: str | None = None

        for tk, ranges in targets.items():
            if tk.startswith("tvdb_show:") and tvdb_id is None:
                m = re.match(r"^tvdb_show:(\d+):s(\d+)$", tk)
                if m:
                    tvdb_id = int(m.group(1))
                    tvdb_season = int(m.group(2))
                    if isinstance(ranges, dict) and ranges:
                        first_src, first_dst = next(iter(ranges.items()))
                        ms = re.match(r"^(\d+)", str(first_src))
                        md = re.match(r"^(\d+)", str(first_dst))
                        if ms and md:
                            tvdb_offset = int(md.group(1)) - int(ms.group(1))
            elif (tk.startswith("tmdb_movie:") or tk.startswith("tmdb_show:")) and tmdb_id is None:
                parts = tk.split(":")
                if len(parts) >= 2 and parts[1].isdigit():
                    tmdb_id = int(parts[1])
            elif tk.startswith("imdb:") and imdb_id is None:
                imdb_id = tk.split(":", 1)[1]

        for ak in anilist_keys:
            aid = ak.split(":", 1)[1]
            if not aid.isdigit():
                continue
            existing = index.get(aid) or {}
            index[aid] = {
                "anidb_id": existing.get("anidb_id") or anidb_id,
                "tvdb_id": existing.get("tvdb_id") or tvdb_id,
                "tvdb_season": existing.get("tvdb_season") if existing.get("tvdb_season") is not None else tvdb_season,
                "tvdb_ep_offset": existing.get("tvdb_ep_offset", tvdb_offset),
                "tmdb_id": existing.get("tmdb_id") or tmdb_id,
                "imdb_id": existing.get("imdb_id") or imdb_id,
            }
    return index


def fetch_anilist_cross_index(mappings_url: str, timeout: int = 30) -> dict[str, dict[str, Any]]:
    raw = _http_get_json(mappings_url, timeout=timeout)
    return build_anilist_cross_index(raw)


class AmeNzbClient:
    """Optional ID-only Newznab client for amenzb.moe (never sends fuzzy text queries)."""

    def __init__(self, base_url: str, api_key: str, timeout: int = 25) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    @property
    def enabled(self) -> bool:
        return bool(self.base_url and self.api_key)

    def _query(self, params: dict[str, str], episode_no: int | None) -> list[ReleaseCandidate]:
        if not self.enabled:
            return []
        q = dict(params)
        q["apikey"] = self.api_key
        url = f"{self.base_url}/api?{urllib.parse.urlencode(q)}"
        xml_bytes = _http_get_bytes(url, timeout=self.timeout)
        root = ET.fromstring(xml_bytes)
        ns = {"newznab": "http://www.newznab.com/DTD/2010/feeds/attributes/"}
        out: list[ReleaseCandidate] = []
        for item in root.findall("./channel/item"):
            title = (item.findtext("title") or "").strip()
            guid = (item.findtext("guid") or "").strip()
            enclosure = item.find("enclosure")
            nzb_url = (enclosure.attrib.get("url") if enclosure is not None else "") or (
                item.findtext("link") or ""
            ).strip()
            if not title or not nzb_url:
                continue
            size = 0
            if enclosure is not None and enclosure.attrib.get("length", "").isdigit():
                size = int(enclosure.attrib["length"])
            for attr in item.findall("newznab:attr", ns):
                if attr.attrib.get("name") == "size" and attr.attrib.get("value", "").isdigit():
                    size = int(attr.attrib["value"])
            uid_core = guid or nzb_url
            out.append(
                ReleaseCandidate(
                    source="amenzb",
                    release_uid=f"amenzb:{uid_core}",
                    name=title,
                    nzb_url=nzb_url,
                    size_bytes=size,
                    episode_no=episode_no,
                    filecount=1 if episode_no is not None else None,
                )
            )
        return out

    def search_episode(self, cross: CrossIds, episode_no: int) -> list[ReleaseCandidate]:
        if not self.enabled:
            return []
        if cross.tvdb_id and cross.tvdb_season is not None:
            mapped_ep = episode_no + cross.tvdb_ep_offset
            return self._query(
                {
                    "t": "tvsearch",
                    "tvdbid": str(cross.tvdb_id),
                    "season": str(cross.tvdb_season),
                    "ep": str(mapped_ep),
                    "cat": "5070",
                    "limit": "50",
                },
                episode_no=episode_no,
            )
        if cross.imdb_id and cross.tvdb_season is not None:
            mapped_ep = episode_no + cross.tvdb_ep_offset
            return self._query(
                {
                    "t": "tvsearch",
                    "imdbid": cross.imdb_id.removeprefix("tt"),
                    "season": str(cross.tvdb_season),
                    "ep": str(mapped_ep),
                    "cat": "5070",
                    "limit": "50",
                },
                episode_no=episode_no,
            )
        return []

    def search_movie(self, cross: CrossIds) -> list[ReleaseCandidate]:
        if not self.enabled:
            return []
        if cross.tmdb_id:
            return self._query(
                {"t": "movie", "tmdbid": str(cross.tmdb_id), "cat": "2060", "limit": "50"},
                episode_no=None,
            )
        if cross.imdb_id:
            return self._query(
                {
                    "t": "movie",
                    "imdbid": cross.imdb_id.removeprefix("tt"),
                    "cat": "2060",
                    "limit": "50",
                },
                episode_no=None,
            )
        return []

    def download_nzb(self, url: str) -> bytes:
        return _http_get_bytes(url, timeout=self.timeout)
