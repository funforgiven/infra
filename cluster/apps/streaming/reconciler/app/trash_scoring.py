"""Upstream TRaSH Guides anime-remux-1080p sync + SeaDex release scorer."""

from __future__ import annotations

from dataclasses import dataclass, field
import io
import json
import logging
import re
import tarfile
from typing import Any
import urllib.request

logger = logging.getLogger("anime-reconciler.scoring")

QUALITY_ORDER = {
    "bluray_1080p": 60,
    "web_1080p": 50,
    "bluray_720p": 40,
    "web_720p": 30,
    "bluray_480p": 20,
    "web_480p": 15,
    "dvd": 10,
    "sdtv": 5,
    "disallowed": 0,
}

# Built-in baseline used only if GitHub is unreachable on very first boot before cache exists.
FALLBACK_RULESET: dict[str, Any] = {
    "profile_name": "[Anime] Remux-1080p (fallback)",
    "score_set": "anime-sonarr",
    "min_format_score": 100,
    "cutoff_format_score": 10000,
    "min_upgrade_format_score": 1,
    "disallowed_resolutions": ["2160p"],
    "custom_formats": [
        {
            "trash_id": "fallback-web-tier-01",
            "name": "Anime Web Tier 01",
            "score": 600,
            "specifications": [
                {"name": "WEBDL", "implementation": "SourceSpecification", "negate": False, "required": False, "fields": {"value": 3}},
                {"name": "WEBRIP", "implementation": "SourceSpecification", "negate": False, "required": False, "fields": {"value": 4}},
                {"name": "SubsPlease", "implementation": "ReleaseTitleSpecification", "negate": False, "required": False, "fields": {"value": r"\b(SubsPlease|Erai-raws|VARYG|ToonsHub|LostYears|EMBER)\b"}},
            ],
        },
        {
            "trash_id": "fallback-bd-tier-01",
            "name": "Anime BD Tier 01",
            "score": 1400,
            "specifications": [
                {"name": "Bluray", "implementation": "SourceSpecification", "negate": False, "required": False, "fields": {"value": 6}},
                {"name": "Bluray Remux", "implementation": "SourceSpecification", "negate": False, "required": False, "fields": {"value": 7}},
                {"name": "TopBD", "implementation": "ReleaseTitleSpecification", "negate": False, "required": False, "fields": {"value": r"\b(MTBB|Kaleido|SCY|GJM|CTR|FLsnow|Yameii|PAS|Vodes|LostYears|SubsPlease|Erai-raws)\b"}},
            ],
        },
        {
            "trash_id": "fallback-lq",
            "name": "Anime LQ Groups",
            "score": -10000,
            "specifications": [
                {"name": "LQ", "implementation": "ReleaseTitleSpecification", "negate": False, "required": False, "fields": {"value": r"\b(HorribleSubs|ASW|DKB|Mini|Kayoanime|Cleo|YuiSubs)\b"}},
            ],
        },
        {
            "trash_id": "fallback-dubs-only",
            "name": "Dubs Only",
            "score": -10000,
            "specifications": [
                {"name": "DubOnly", "implementation": "ReleaseTitleSpecification", "negate": False, "required": False, "fields": {"value": r"\b(English[\s._-]Dub|Dub[\s._-]Only)\b"}},
            ],
        },
    ],
}


@dataclass(frozen=True)
class SeaDexInfo:
    best_ids: frozenset[int] = frozenset()
    best_btihs: frozenset[str] = frozenset()
    alt_ids: frozenset[int] = frozenset()
    alt_btihs: frozenset[str] = frozenset()

    def tier_for(self, release_id: int | None, btih: str | None) -> int:
        norm = (btih or "").strip().lower()
        if (release_id is not None and release_id in self.best_ids) or (
            norm and norm in self.best_btihs
        ):
            return 2
        if (release_id is not None and release_id in self.alt_ids) or (
            norm and norm in self.alt_btihs
        ):
            return 1
        return 0


@dataclass(frozen=True)
class ReleaseCandidate:
    source: str  # "tsukihime" | "amenzb"
    release_uid: str
    name: str
    nzb_url: str
    size_bytes: int
    episode_no: int | None
    filecount: int | None = None
    group: str | None = None
    btih: str | None = None
    tsukihime_id: int | None = None
    audio_langs: tuple[str, ...] = ()
    sub_langs: tuple[str, ...] = ()
    source_date: int = 0


@dataclass(frozen=True)
class ScoredRelease:
    candidate: ReleaseCandidate
    allowed: bool
    reject_reason: str | None
    quality_bucket: str
    quality_rank: int
    trash_score: int
    seadex_tier: int
    matched_cfs: tuple[str, ...] = field(default_factory=tuple)

    @property
    def total_score(self) -> int:
        seadex_bonus = 10000 if self.seadex_tier == 2 else (5000 if self.seadex_tier == 1 else 0)
        return self.trash_score + seadex_bonus

    @property
    def rank_key(self) -> tuple[int, int, int, int]:
        return (self.seadex_tier, self.quality_rank, self.total_score, self.candidate.size_bytes)


def parse_trash_tarball(tar_bytes: bytes) -> dict[str, Any]:
    """Extract anime-remux-1080p quality profile and all referenced Sonarr CFs."""
    profile: dict[str, Any] | None = None
    cfs_by_id: dict[str, dict[str, Any]] = {}

    with tarfile.open(fileobj=io.BytesIO(tar_bytes), mode="r:gz") as tf:
        for member in tf.getmembers():
            if not member.isfile() or not member.name.endswith(".json"):
                continue
            parts = member.name.split("/", 1)
            rel = parts[1] if len(parts) == 2 else member.name
            if rel == "docs/json/sonarr/quality-profiles/anime-remux-1080p.json":
                fh = tf.extractfile(member)
                if fh is not None:
                    profile = json.loads(fh.read().decode("utf-8"))
            elif rel.startswith("docs/json/sonarr/cf/"):
                fh = tf.extractfile(member)
                if fh is not None:
                    cf = json.loads(fh.read().decode("utf-8"))
                    tid = cf.get("trash_id")
                    if tid:
                        cfs_by_id[tid] = cf

    if profile is None:
        raise ValueError("anime-remux-1080p.json not found in TRaSH Guides archive")

    score_set = profile.get("trash_score_set") or "anime-sonarr"
    disallowed_res: set[str] = set()
    for item in profile.get("items", []):
        if item.get("allowed"):
            continue
        names = [item.get("name", "")] + list(item.get("items", []))
        for n in names:
            m = re.search(r"(2160p|1080p|720p|576p|480p)", n, re.IGNORECASE)
            if m:
                disallowed_res.add(m.group(1).lower())
            if "raw-hd" in n.lower():
                disallowed_res.add("raw-hd")

    compiled_cfs: list[dict[str, Any]] = []
    for cf_name, trash_id in (profile.get("formatItems") or {}).items():
        cf = cfs_by_id.get(trash_id)
        if not cf:
            continue
        scores = cf.get("trash_scores") or {}
        score = scores.get(score_set)
        if score is None:
            score = scores.get("default", 0)
        compiled_cfs.append(
            {
                "trash_id": trash_id,
                "name": cf.get("name") or cf_name,
                "score": int(score),
                "specifications": cf.get("specifications") or [],
            }
        )

    return {
        "profile_name": profile.get("name", "[Anime] Remux-1080p"),
        "score_set": score_set,
        "min_format_score": int(profile.get("minFormatScore", 100)),
        "cutoff_format_score": int(profile.get("cutoffFormatScore", 10000)),
        "min_upgrade_format_score": int(profile.get("minUpgradeFormatScore", 1)),
        "disallowed_resolutions": sorted(disallowed_res),
        "custom_formats": compiled_cfs,
    }


def fetch_trash_ruleset(tarball_url: str, timeout: int = 30) -> dict[str, Any]:
    req = urllib.request.Request(
        tarball_url, headers={"User-Agent": "homelab-anime-reconciler/1.0"}
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
    return parse_trash_tarball(data)


def detect_media_facts(name: str, group: str | None = None) -> dict[str, Any]:
    lower = name.lower()

    resolution = "unknown"
    if re.search(r"\b(2160p|4k|uhd)\b", lower):
        resolution = "2160p"
    elif re.search(r"\b(1080p|1920x1080)\b", lower):
        resolution = "1080p"
    elif re.search(r"\b(720p|1280x720)\b", lower):
        resolution = "720p"
    elif re.search(r"\b576p\b", lower):
        resolution = "576p"
    elif re.search(r"\b(480p|540p|848x480)\b", lower):
        resolution = "480p"

    is_remux = bool(re.search(r"\bremux\b", lower))
    if re.search(r"\b(blu[\s._-]?ray|bdrip|bdremux|bdmv|bd)\b", lower):
        source = "bluray_remux" if is_remux else "bluray"
    elif re.search(r"\bweb[\s._-]?rip\b", lower):
        source = "webrip"
    elif re.search(r"\b(web[\s._-]?dl|web|cr|crunchyroll|hidive|amzn|nf|dsnp|b-global|abema|funi|adn)\b", lower):
        source = "webdl"
    elif re.search(r"\b(dvd|dvdrip)\b", lower):
        source = "dvd"
    elif re.search(r"\b(hdtv|tvrip|at-x|bs11|tokyo\s*mx)\b", lower):
        source = "hdtv"
    else:
        # SubsPlease / Erai-raws / fansubs without explicit WEB tag are simulcast WEB-DLs
        source = "webdl"

    parsed_group = group
    if not parsed_group:
        m = re.match(r"^\s*\[([^\]]+)\]", name)
        if m:
            parsed_group = m.group(1).strip()
        else:
            m2 = re.search(r"-([A-Za-z0-9_]+)(?:\.[A-Za-z0-9]{2,4})?$", name.strip())
            if m2:
                parsed_group = m2.group(1).strip()

    if resolution == "2160p" or resolution == "576p":
        bucket = "disallowed"
    elif resolution == "1080p":
        bucket = "bluray_1080p" if source in ("bluray", "bluray_remux") else "web_1080p"
    elif resolution == "720p":
        bucket = "bluray_720p" if source in ("bluray", "bluray_remux") else "web_720p"
    elif resolution == "480p":
        bucket = "bluray_480p" if source in ("bluray", "bluray_remux") else "web_480p"
    elif source == "dvd":
        bucket = "dvd"
    elif source == "hdtv":
        bucket = "sdtv"
    else:
        bucket = "web_1080p" if source == "webdl" else "disallowed"

    return {
        "resolution": resolution,
        "source": source,
        "is_remux": is_remux,
        "group": parsed_group or "",
        "bucket": bucket,
    }


def _compile_regex(pattern: str) -> re.Pattern[str] | None:
    if not pattern:
        return None
    # Strip PCRE-only inline modifiers Python's `re` handles via flags or rejects mid-pattern
    cleaned = pattern.replace("(?i)", "")
    try:
        return re.compile(cleaned, re.IGNORECASE)
    except re.error:
        logger.debug("Skipping incompatible TRaSH regex: %s", pattern)
        return None


def _eval_spec(spec: dict[str, Any], candidate: ReleaseCandidate, facts: dict[str, Any]) -> bool:
    impl = spec.get("implementation", "")
    fields = spec.get("fields") or {}
    val = fields.get("value")
    spec_name = (spec.get("name") or "").lower()
    matched = False

    if impl == "ReleaseTitleSpecification":
        rx = _compile_regex(str(val or ""))
        if rx is not None:
            matched = bool(rx.search(candidate.name))
    elif impl == "ReleaseGroupSpecification":
        rx = _compile_regex(str(val or ""))
        if rx is not None:
            matched = bool(rx.search(facts["group"]) or rx.search(candidate.name))
    elif impl == "SourceSpecification":
        src = facts["source"]
        # Sonarr Source enum + TRaSH naming: 1/2=TV or WEB, 3=WEBDL, 4=WEBRIP, 5=DVD, 6=Bluray, 7=BlurayRaw/Remux
        if "remux" in spec_name or val == 7:
            matched = src == "bluray_remux"
        elif "bluray" in spec_name or val == 6:
            matched = src in ("bluray", "bluray_remux")
        elif "dvd" in spec_name or val == 5:
            matched = src == "dvd"
        elif "webrip" in spec_name or val == 4:
            matched = src == "webrip"
        elif "webdl" in spec_name or "web-dl" in spec_name or val == 3:
            matched = src == "webdl"
        elif "web" in spec_name:
            matched = src in ("webdl", "webrip")
        elif "tv" in spec_name or val in (1, 2):
            matched = src == "hdtv"
    elif impl == "ResolutionSpecification":
        res_map = {480: "480p", 576: "576p", 720: "720p", 1080: "1080p", 2160: "2160p"}
        target = res_map.get(val, str(val).lower())
        matched = facts["resolution"] == target
    elif impl == "QualityModifierSpecification":
        # 5 = REMUX in Sonarr
        if "remux" in spec_name or val == 5:
            matched = facts["is_remux"]
    elif impl == "LanguageSpecification":
        # Match audio/sub language hints when provided by TsukiHime or title
        langs = {l.lower() for l in (*candidate.audio_langs, *candidate.sub_langs)}
        if "japanese" in spec_name or val == 8:
            matched = ("jpn" in langs or "ja" in langs) or not candidate.audio_langs
        elif "english" in spec_name or val == 1:
            matched = "eng" in langs or "en" in langs or bool(re.search(r"\b(dual[\s._-]?audio|eng)\b", candidate.name, re.I))
        elif "french" in spec_name or val == 2:
            matched = "fre" in langs or "fra" in langs or "fr" in langs or bool(re.search(r"\b(vostfr|french)\b", candidate.name, re.I))
        else:
            matched = False
    else:
        matched = False

    if spec.get("negate"):
        matched = not matched
    return matched


class TrashScorer:
    """Evaluates releases against synced TRaSH Guides anime-remux-1080p + SeaDex."""

    def __init__(self, ruleset: dict[str, Any] | None = None) -> None:
        self.ruleset = ruleset or FALLBACK_RULESET

    @property
    def cf_count(self) -> int:
        return len(self.ruleset.get("custom_formats") or [])

    def _matches_cf(self, cf: dict[str, Any], candidate: ReleaseCandidate, facts: dict[str, Any]) -> bool:
        specs = cf.get("specifications") or []
        if not specs:
            return False

        optional_by_impl: dict[str, list[bool]] = {}
        for spec in specs:
            ok = _eval_spec(spec, candidate, facts)
            if spec.get("required"):
                if not ok:
                    return False
            else:
                impl = spec.get("implementation", "other")
                optional_by_impl.setdefault(impl, []).append(ok)

        for results in optional_by_impl.values():
            if not any(results):
                return False
        return True

    def score(self, candidate: ReleaseCandidate, seadex: SeaDexInfo | None = None) -> ScoredRelease:
        facts = detect_media_facts(candidate.name, candidate.group)
        seadex_tier = seadex.tier_for(candidate.tsukihime_id, candidate.btih) if seadex else 0

        disallowed = set(self.ruleset.get("disallowed_resolutions") or ["2160p"])
        if seadex_tier == 0 and (
            facts["resolution"] in disallowed or facts["bucket"] == "disallowed"
        ):
            return ScoredRelease(
                candidate=candidate,
                allowed=False,
                reject_reason=f"disallowed_resolution:{facts['resolution']}",
                quality_bucket=facts["bucket"],
                quality_rank=0,
                trash_score=0,
                seadex_tier=0,
            )

        # Require English subtitles when TsukiHime explicitly reports subtitle languages
        if seadex_tier == 0 and candidate.sub_langs:
            norm_subs = {s.lower() for s in candidate.sub_langs}
            if not (norm_subs & {"eng", "en", "english"}):
                return ScoredRelease(
                    candidate=candidate,
                    allowed=False,
                    reject_reason="missing_english_subtitles",
                    quality_bucket=facts["bucket"],
                    quality_rank=QUALITY_ORDER.get(facts["bucket"], 0),
                    trash_score=0,
                    seadex_tier=0,
                )

        total = 0
        matched_names: list[str] = []
        for cf in self.ruleset.get("custom_formats") or []:
            if self._matches_cf(cf, candidate, facts):
                total += int(cf.get("score", 0))
                matched_names.append(str(cf.get("name", cf.get("trash_id", ""))))

        min_score = int(self.ruleset.get("min_format_score", 100))
        q_rank = QUALITY_ORDER.get(facts["bucket"], 0)
        # SeaDex releases always qualify even if a niche BD fansub group isn't in TRaSH tiers
        if seadex_tier == 0 and total < min_score:
            return ScoredRelease(
                candidate=candidate,
                allowed=False,
                reject_reason=f"below_min_score:{total}<{min_score}",
                quality_bucket=facts["bucket"],
                quality_rank=q_rank,
                trash_score=total,
                seadex_tier=0,
                matched_cfs=tuple(matched_names),
            )

        return ScoredRelease(
            candidate=candidate,
            allowed=True,
            reject_reason=None,
            quality_bucket=facts["bucket"],
            quality_rank=max(q_rank, QUALITY_ORDER["bluray_1080p"] if seadex_tier > 0 else q_rank),
            trash_score=total,
            seadex_tier=seadex_tier,
            matched_cfs=tuple(matched_names),
        )
