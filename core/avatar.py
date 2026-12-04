"""Avatar fingerprinting and pixel-similarity comparison for OpenID <-> QQ matching.

Uses QQ's public avatar endpoints:
- Official OpenID avatar (works without friend relation or special API scope):
  ``https://q.qlogo.cn/qqapp/{appid}/{openid}/100``
- Numeric QQ avatar:
  ``https://q1.qlogo.cn/g?b=qq&nk={qq}&s=100``

Because QQ re-encodes avatars slightly differently across the two CDNs, raw byte
hashes do not match even for the exact same user. Instead, we compare a 64-bit
difference hash (dHash) and a 16x16 RGB thumbnail mean absolute difference (MAD),
while filtering out QQ's default fallback penguin avatar to prevent false positives.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import time
from dataclasses import dataclass
from typing import Any

import aiohttp

from astrbot.api import logger

try:
    from PIL import Image
except ImportError:  # pragma: no cover - Pillow is bundled with AstrBot
    Image = None  # type: ignore[assignment]

AVATAR_CACHE_TTL_SEC = 86400
DEFAULT_FALLBACK_OPENID = "0" * 32
AVATAR_MATCH_MAX_MAD = 5.0
AVATAR_MATCH_MAX_DHASH = 4
AVATAR_MISMATCH_MIN_MAD = 18.0
AVATAR_MISMATCH_MIN_DHASH = 12


def official_avatar_url(appid: str, openid: str, size: int = 100) -> str:
    """Build QQ Official OpenID avatar URL on ``q.qlogo.cn``.

    Args:
        appid: Official Bot AppID.
        openid: Member or user OpenID.
        size: Avatar size (``40``, ``100``, or ``640``).

    Returns:
        Public HTTPS avatar URL, or empty string if inputs are missing.
    """
    clean_app = str(appid or "").strip()
    clean_oid = str(openid or "").strip()
    if not clean_app or not clean_oid:
        return ""
    return f"https://q.qlogo.cn/qqapp/{clean_app}/{clean_oid}/{size}"


def qq_avatar_url(qq: str, size: int = 100) -> str:
    """Build numeric QQ avatar URL on ``q1.qlogo.cn``.

    Args:
        qq: Numeric QQ number.
        size: Avatar size (``40``, ``100``, or ``640``).

    Returns:
        Public HTTPS avatar URL, or empty string if ``qq`` is empty.
    """
    clean_qq = str(qq or "").strip()
    if not clean_qq:
        return ""
    return f"https://q1.qlogo.cn/g?b=qq&nk={clean_qq}&s={size}"


@dataclass(slots=True)
class AvatarFingerprint:
    """Compact perceptual fingerprint of a 100x100 QQ avatar."""

    cache_key: str
    dhash: int
    rgb16: bytes
    sha256: str = ""
    is_default: bool = False
    fetched_at: int = 0


def compute_fingerprint(
    cache_key: str,
    raw_bytes: bytes,
    *,
    default_fp: AvatarFingerprint | None = None,
) -> AvatarFingerprint | None:
    """Decode raw image bytes into a 64-bit dHash + 16x16 RGB fingerprint.

    Args:
        cache_key: Logical key such as ``oid:{appid}:{openid}`` or ``qq:{uin}``.
        raw_bytes: Downloaded JPEG/PNG avatar bytes.
        default_fp: Optional default fallback avatar fingerprint to flag generic avatars.

    Returns:
        Computed ``AvatarFingerprint``, or None if Pillow is unavailable or decoding fails.
    """
    if Image is None or not raw_bytes:
        return None
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            rgb_img = img.convert("RGB")
            rgb16 = rgb_img.resize((16, 16), Image.Resampling.BILINEAR).tobytes()
            gray = list(
                rgb_img.convert("L").resize((9, 8), Image.Resampling.BILINEAR).getdata()
            )
    except Exception:
        return None

    bits = 0
    for row in range(8):
        offset = row * 9
        for col in range(8):
            bits = (bits << 1) | (
                1 if gray[offset + col] > gray[offset + col + 1] else 0
            )

    fp = AvatarFingerprint(
        cache_key=cache_key,
        dhash=bits,
        rgb16=rgb16,
        sha256=hashlib.sha256(raw_bytes).hexdigest()[:32],
        is_default=False,
        fetched_at=int(time.time()),
    )
    if default_fp is not None:
        dist = (fp.dhash ^ default_fp.dhash).bit_count()
        if dist <= 3:
            mad = sum(
                abs(a - b) for a, b in zip(fp.rgb16, default_fp.rgb16, strict=True)
            ) / len(fp.rgb16)
            if mad <= 2.5:
                fp.is_default = True
    return fp


def compare_fingerprints(a: AvatarFingerprint, b: AvatarFingerprint) -> dict[str, Any]:
    """Compare two avatar fingerprints for pixel and structural similarity.

    Args:
        a: First avatar fingerprint (typically official OpenID).
        b: Second avatar fingerprint (typically numeric QQ).

    Returns:
        Dict with ``matched``, ``mismatched``, ``mad``, ``dhash_dist``, and ``is_default``.
    """
    dhash_dist = (a.dhash ^ b.dhash).bit_count()
    is_default = bool(a.is_default or b.is_default)
    mad = sum(abs(x - y) for x, y in zip(a.rgb16, b.rgb16, strict=True)) / max(
        1, len(a.rgb16)
    )
    matched = (
        not is_default
        and mad <= AVATAR_MATCH_MAX_MAD
        and dhash_dist <= AVATAR_MATCH_MAX_DHASH
    )
    mismatched = (
        not is_default
        and mad >= AVATAR_MISMATCH_MIN_MAD
        and dhash_dist >= AVATAR_MISMATCH_MIN_DHASH
    )
    return {
        "matched": matched,
        "mismatched": mismatched,
        "mad": round(mad, 2),
        "dhash_dist": dhash_dist,
        "is_default": is_default,
    }


class AvatarMatcher:
    """Async downloader, SQLite cache, and batch comparator for QQ avatars."""

    def __init__(self, store: Any, settings: Any) -> None:
        self.store = store
        self.settings = settings
        self._session: aiohttp.ClientSession | None = None
        self._sem = asyncio.Semaphore(12)
        self._default_fp: AvatarFingerprint | None = None

    async def close(self) -> None:
        """Close the shared HTTP session if open."""
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None

    async def _ensure_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(
                total=min(
                    10, max(5, int(getattr(self.settings, "request_timeout_sec", 10)))
                )
            )
            self._session = aiohttp.ClientSession(
                timeout=timeout,
                headers={"User-Agent": "Mozilla/5.0"},
            )
        return self._session

    async def _download_bytes(self, url: str) -> bytes | None:
        session = await self._ensure_session()
        async with self._sem:
            try:
                async with session.get(url) as resp:
                    if resp.status != 200:
                        return None
                    data = await resp.read()
                    return data if data else None
            except Exception as exc:
                logger.debug("Avatar fetch failed for %s: %s", url, exc)
                return None

    async def _get_default_fingerprint(self, appid: str) -> AvatarFingerprint | None:
        if self._default_fp is not None:
            return self._default_fp
        cache_key = "default:qqapp"
        cached = await self.store.get_avatar_fingerprints(
            [cache_key], max_age_sec=AVATAR_CACHE_TTL_SEC * 7
        )
        row = cached.get(cache_key)
        if row is not None:
            self._default_fp = AvatarFingerprint(
                cache_key=cache_key,
                dhash=int(row["dhash"], 16),
                rgb16=bytes(row["rgb16"]),
                sha256=row["sha256"],
                is_default=True,
                fetched_at=row["fetched_at"],
            )
            return self._default_fp

        url = official_avatar_url(appid or "0", DEFAULT_FALLBACK_OPENID, size=100)
        raw = await self._download_bytes(url)
        if not raw:
            return None
        fp = compute_fingerprint(cache_key, raw)
        if fp is not None:
            fp.is_default = True
            self._default_fp = fp
            await self.store.upsert_avatar_fingerprints(
                [
                    {
                        "cache_key": fp.cache_key,
                        "dhash": f"{fp.dhash:016x}",
                        "rgb16": fp.rgb16,
                        "sha256": fp.sha256,
                        "is_default": True,
                        "fetched_at": fp.fetched_at,
                    }
                ]
            )
        return self._default_fp

    async def fetch_fingerprints(
        self,
        items: list[tuple[str, str]],
        *,
        appid: str = "",
        force_refresh: bool = False,
        max_fetch: int = 200,
    ) -> dict[str, AvatarFingerprint]:
        """Load cached avatar fingerprints and concurrently fetch missing ones.

        Args:
            items: Ordered list of ``(cache_key, avatar_url)`` tuples.
            appid: Official Bot AppID (used to initialize default fallback avatar).
            force_refresh: Ignore SQLite cache TTL and re-download avatars.
            max_fetch: Cap on uncached HTTP fetches in a single call.

        Returns:
            Dictionary mapping ``cache_key -> AvatarFingerprint``.
        """
        if Image is None or not items:
            return {}

        dedup: list[tuple[str, str]] = []
        seen: set[str] = set()
        for key, url in items:
            if not key or not url or key in seen:
                continue
            seen.add(key)
            dedup.append((key, url))

        result: dict[str, AvatarFingerprint] = {}
        if not force_refresh:
            cached = await self.store.get_avatar_fingerprints(
                [k for k, _ in dedup], max_age_sec=AVATAR_CACHE_TTL_SEC
            )
            for key, row in cached.items():
                try:
                    result[key] = AvatarFingerprint(
                        cache_key=key,
                        dhash=int(row["dhash"], 16),
                        rgb16=bytes(row["rgb16"]),
                        sha256=row["sha256"],
                        is_default=bool(row["is_default"]),
                        fetched_at=int(row["fetched_at"]),
                    )
                except Exception:
                    continue

        missing = [(k, u) for k, u in dedup if k not in result][: max(0, max_fetch)]
        if not missing:
            return result

        default_fp = await self._get_default_fingerprint(appid)

        async def _worker(key: str, url: str) -> AvatarFingerprint | None:
            raw = await self._download_bytes(url)
            if not raw:
                return None
            return compute_fingerprint(key, raw, default_fp=default_fp)

        fetched_list = await asyncio.gather(
            *(_worker(k, u) for k, u in missing), return_exceptions=False
        )
        to_store: list[dict[str, Any]] = []
        for fp in fetched_list:
            if fp is None:
                continue
            result[fp.cache_key] = fp
            to_store.append(
                {
                    "cache_key": fp.cache_key,
                    "dhash": f"{fp.dhash:016x}",
                    "rgb16": fp.rgb16,
                    "sha256": fp.sha256,
                    "is_default": fp.is_default,
                    "fetched_at": fp.fetched_at,
                }
            )
        if to_store:
            await self.store.upsert_avatar_fingerprints(to_store)
        return result

    async def compute_group_avatar_signals(
        self,
        appid: str,
        observed_members: list[dict[str, Any]],
        web_members: list[dict[str, Any]],
        *,
        force_refresh: bool = False,
        max_web_fetch: int = 200,
    ) -> tuple[dict[str, dict[str, dict[str, Any]]], dict[str, int]]:
        """Compute pairwise avatar similarity signals between observed and web members.

        Prioritizes fetching avatars of web members whose nickname/card overlaps
        with observed members so large groups still resolve name collisions fast.

        Args:
            appid: Official Bot AppID.
            observed_members: Official-side observed member rows.
            web_members: Real QQ member rows from ``qun.qq.com``.
            force_refresh: Bypass 24-hour SQLite fingerprint cache.
            max_web_fetch: Maximum uncached QQ avatars to download per call.

        Returns:
            Tuple of ``(signals_by_openid, stats)`` where ``signals_by_openid`` maps
            ``openid -> {uin -> compare_result}`` for matched or name-adjacent pairs.
        """
        if Image is None or not observed_members or not web_members:
            return {}, {"observed_avatars": 0, "web_avatars": 0, "avatar_matches": 0}

        obs_items: list[tuple[str, str]] = []
        obs_names: set[str] = set()
        for obs in observed_members:
            oid = str(obs.get("openid") or "").strip()
            if not oid:
                continue
            # Prefer permanent 100x100 q.qlogo.cn URL over expiring signed thirdqq URLs.
            url = (
                official_avatar_url(appid, oid)
                if appid
                else str(obs.get("avatar") or "").strip()
            )
            obs_items.append((f"oid:{appid}:{oid}", url))
            for field in ("username", "member_nickname"):
                name = " ".join(str(obs.get(field) or "").strip().split())
                if name:
                    obs_names.add(name)

        # Put name-overlapping web members first so they always fit within max_web_fetch.
        priority_web: list[tuple[str, str]] = []
        other_web: list[tuple[str, str]] = []
        for web in web_members:
            uin = str(web.get("uin") or "").strip()
            if not uin:
                continue
            pair = (f"qq:{uin}", qq_avatar_url(uin))
            w_nick = " ".join(str(web.get("nick") or "").strip().split())
            w_card = " ".join(str(web.get("card") or "").strip().split())
            if (w_nick and w_nick in obs_names) or (w_card and w_card in obs_names):
                priority_web.append(pair)
            else:
                other_web.append(pair)

        obs_fps = await self.fetch_fingerprints(
            obs_items,
            appid=appid,
            force_refresh=force_refresh,
            max_fetch=min(100, len(obs_items)),
        )
        web_fps = await self.fetch_fingerprints(
            priority_web + other_web,
            appid=appid,
            force_refresh=force_refresh,
            max_fetch=max_web_fetch,
        )

        # Map web uin -> (fp, nick, card, join_time, last_speak_time) for fast inner loop.
        web_entries: list[tuple[str, AvatarFingerprint, str, str, int, int]] = []
        for web in web_members:
            uin = str(web.get("uin") or "").strip()
            fp = web_fps.get(f"qq:{uin}")
            if fp is None:
                continue
            web_entries.append(
                (
                    uin,
                    fp,
                    " ".join(str(web.get("nick") or "").strip().split()),
                    " ".join(str(web.get("card") or "").strip().split()),
                    int(web.get("join_time") or 0),
                    int(web.get("last_speak_time") or 0),
                )
            )

        signals: dict[str, dict[str, dict[str, Any]]] = {}
        match_pairs = 0
        for obs in observed_members:
            oid = str(obs.get("openid") or "").strip()
            ofp = obs_fps.get(f"oid:{appid}:{oid}")
            if ofp is None:
                continue
            o_nick = " ".join(str(obs.get("username") or "").strip().split())
            o_card = " ".join(str(obs.get("member_nickname") or "").strip().split())
            o_join = int(obs.get("joined_at") or 0)
            o_seen = int(obs.get("last_seen_at") or 0)
            per_oid: dict[str, dict[str, Any]] = {}
            for uin, wfp, w_nick, w_card, w_join, w_speak in web_entries:
                same_name = (bool(o_nick) and o_nick == w_nick) or (
                    bool(o_card) and o_card == w_card
                )
                time_adjacent = (
                    o_join > 0 and w_join > 0 and abs(o_join - w_join) <= 60
                ) or (o_seen > 0 and w_speak > 0 and abs(o_seen - w_speak) <= 60)
                dhash_dist = (ofp.dhash ^ wfp.dhash).bit_count()
                # Fast-path skip when neither structurally close nor name/time-adjacent.
                if (
                    not same_name
                    and not time_adjacent
                    and dhash_dist > AVATAR_MATCH_MAX_DHASH
                ):
                    continue
                cmp = compare_fingerprints(ofp, wfp)
                if cmp["matched"] or (
                    (same_name or time_adjacent)
                    and (cmp["mismatched"] or cmp["is_default"])
                ):
                    per_oid[uin] = cmp
                    if cmp["matched"]:
                        match_pairs += 1
            if per_oid:
                signals[oid] = per_oid

        return signals, {
            "observed_avatars": len(obs_fps),
            "web_avatars": len(web_fps),
            "avatar_matches": match_pairs,
        }
