"""AstrBot QQ Official Plus plugin entry point.

Provides:
1. QQ Official Bot API v2 and identity mappings via an AstrBot plugin service;
2. Single-SQLite AppID-isolated OpenID <-> QQ identity mapping and group pairing;
3. Pure-HTTPS qun.qq.com QR login, web member scraping, and automatic group/member matching;
4. Optional verified QQ injection into LLM chat context;
5. AstrBot Plugin View (dashboard) for visual management and API diagnostics.
"""

from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.platform import MessageType
from astrbot.api.provider import ProviderRequest
from astrbot.api.star import Context, Star
from astrbot.core.star.star_tools import StarTools

from .core.avatar import (
    AvatarMatcher,
    compare_fingerprints,
    official_avatar_url,
    qq_avatar_url,
)
from .core.bots import OFFICIAL_ADAPTER_NAMES, OfficialBotResolver
from .core.llm_injector import inject_verified_qq_into_llm_request
from .core.matcher import match_group_members, match_groups_automatically
from .core.membership import MembershipEvents
from .core.models import (
    GroupMappingRecord,
    OfficialAPIResult,
    PluginSettings,
    load_or_migrate_settings_file,
    load_settings,
    save_settings_file,
)
from .core.official_client import OfficialAPIClient, parse_rfc3339_to_unix
from .core.page_api import PLUGIN_NAME, QQOfficialPlusPageAPI
from .core.service import QQOfficialServiceImpl
from .core.storage import MappingStore
from .core.web_qun import WebQunError, WebQunManager
from .core.web_sync import WebSync
from .service_protocol import QQOfficialService

USER_INFO_CACHE_TTL_SEC = 3600
WEB_AUTO_SYNC_COOLDOWN_SEC = 300


def _read_plugin_version() -> str:
    """Read plugin version from sibling ``metadata.yaml``."""
    path = Path(__file__).parent / "metadata.yaml"
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("version:"):
                return line.partition(":")[2].strip()
    except OSError:
        pass
    return "0.5.0"


@dataclass
class _ObservationBatch:
    refresh_group: bool = False
    new_group: bool = False
    openids: set[str] = field(default_factory=set)


class QQOfficialPlusPlugin(Star):
    """QQ Official Bot enhancement and identity mapping plugin."""

    def __init__(self, context: Context, config: AstrBotConfig | None = None) -> None:
        super().__init__(context)
        self.context = context
        self.raw_config = config or {}
        self.plugin_version = _read_plugin_version()
        self.data_dir = Path(StarTools.get_data_dir(PLUGIN_NAME))
        self.settings_file = self.data_dir / "settings.json"
        self.settings: PluginSettings = load_or_migrate_settings_file(
            self.settings_file, self.raw_config
        )
        self.store = MappingStore(self.data_dir / "qq_official_plus.db")
        self.resolver = OfficialBotResolver(context, self.store)
        self.official_client = OfficialAPIClient(self.resolver, self.settings)
        self.web_qun = WebQunManager(
            self.settings, session_file=self.data_dir / "web_qun_session.json"
        )
        self.avatar_matcher = AvatarMatcher(self.store, self.settings)
        self._user_info_checked_at: dict[tuple[str, str], float] = {}
        self._group_info_checked_at: dict[tuple[str, str], float] = {}
        self._auto_pair_checked_at: dict[str, float] = {}
        self._web_members_synced_at: dict[str, float] = {}
        self._web_friends_synced_at: float = 0.0
        self._pending: OrderedDict[tuple[str, str], _ObservationBatch] = OrderedDict()
        self._observer_task: asyncio.Task[None] | None = None
        self._stopping = False
        self.web_sync = WebSync(self)
        self.membership = MembershipEvents(self.resolver, self.web_sync.schedule_group)
        self.page_api = QQOfficialPlusPageAPI(self)
        self.page_api.register()

    def update_settings(self, payload: dict[str, Any]) -> PluginSettings:
        """Persist updated Page settings and hot-apply them across all components.

        Args:
            payload: Nested settings dict with ``llm_inject``, ``observer``,
                ``matching``, and ``web_login`` sections.

        Returns:
            Newly normalized and active ``PluginSettings``.
        """
        updated = load_settings(payload)
        save_settings_file(self.settings_file, updated)
        self.settings = updated
        self.official_client.settings = updated
        self.web_qun.settings = updated
        self.avatar_matcher.settings = updated
        return updated

    async def refresh_bot_profile(self, appid: str) -> tuple[Any, Any]:
        """Fetch live ``GET /users/@me`` profile and persist name, avatar, and Bot QQ.

        Extracts the Bot's numeric QQ (``robot_uin``) directly from the official
        ``share_url`` query string when present.

        Args:
            appid: Official Bot AppID.

        Returns:
            Tuple of ``(updated_bot_or_None, official_api_result)``.
        """
        me_res = await self.official_client.get_bot_info(appid)
        if not me_res.ok or not isinstance(me_res.data, dict):
            return None, me_res
        username = str(me_res.data.get("username") or "").strip()
        avatar = str(me_res.data.get("avatar") or "").strip()
        bot_qq = ""
        share_url = str(me_res.data.get("share_url") or "").strip()
        if share_url:
            query = parse_qs(urlparse(share_url).query)
            for key in ("robot_uin", "uin"):
                values = query.get(key)
                if values:
                    candidate = str(values[0] or "").strip()
                    if candidate.isdigit():
                        bot_qq = candidate
                        break
        updated = await self.store.upsert_bot(
            appid,
            bot_name=username or None,
            bot_avatar=avatar or None,
            bot_qq=bot_qq or None,
        )
        return updated, me_res

    async def initialize(self) -> None:
        """Initialize SQLite schema, restore web session, and sync QQ Official adapters."""
        await self.store.initialize()
        restored_web = await self.web_qun.restore_session()
        bots = await self.resolver.sync_and_list_bots()
        for bot in bots:
            if bot.online and (not bot.bot_qq or not bot.bot_name):
                with suppress(Exception):
                    await self.refresh_bot_profile(bot.appid)
        self.context.service.provide(
            (
                QQOfficialService,
                QQOfficialServiceImpl(self.resolver, self.store, self.official_client),
            )
        )
        if self.resolver.iter_live_adapters():
            await self.bind_membership_events()
        if restored_web:
            await self.web_sync.start()
        logger.info(
            "astrbot_plugin_qq_official_plus initialized (db=%s, discovered_bots=%d, web_session_restored=%s)",
            self.store.db_path,
            len(bots),
            restored_web,
        )

    @filter.on_platform_loaded()
    async def bind_membership_events(self) -> None:
        if not self._stopping and self.settings.refresh_on_member_change:
            self.membership.start()
        else:
            await self.membership.stop()

    async def terminate(self) -> None:
        """Release HTTP sessions and SQLite connection on plugin unload."""
        self._stopping = True
        self._pending.clear()
        if self._observer_task is not None:
            self._observer_task.cancel()
            with suppress(asyncio.CancelledError):
                await self._observer_task
        await self.membership.stop()
        await self.web_sync.stop()
        await self.avatar_matcher.close()
        await self.web_qun.close()
        await self.store.close()

    async def enrich_user_profile(
        self, appid: str, openid: str, *, force: bool = False
    ) -> dict[str, Any]:
        """Query ``GET /v2/users/{user_openid}/info`` to enrich username and avatar.

        Results are throttled per ``(appid, openid)`` for one hour unless
        ``force=True``. Error ``40184001`` (no friend relation) is handled
        quietly without raising.

        Args:
            appid: Official Bot AppID.
            openid: Target user OpenID.
            force: Bypass the in-memory cooldown cache.

        Returns:
            Dictionary describing the outcome (``ok``, ``skipped``, ``qq_code``,
            ``username``, ``avatar``, ``message``).
        """
        clean_oid = str(openid or "").strip()
        if not appid or not clean_oid:
            return {"ok": False, "skipped": True, "message": "empty openid"}

        cache_key = (appid, clean_oid)
        now = time.monotonic()
        if not force:
            last = self._user_info_checked_at.get(cache_key)
            if last is not None and (now - last) < USER_INFO_CACHE_TTL_SEC:
                return {"ok": True, "skipped": True, "message": "cached"}

        res = await self.official_client.get_user_info(appid, clean_oid)
        if not res.ok or not isinstance(res.data, dict):
            return {
                "ok": False,
                "skipped": False,
                "code": res.code,
                "qq_code": res.qq_code,
                "message": res.message,
            }

        username = str(res.data.get("username") or "").strip()
        avatar = str(res.data.get("avatar") or "").strip()
        if username or avatar:
            await self.store.update_observed_user_profile(
                appid, clean_oid, username=username, avatar=avatar
            )
        self._user_info_checked_at[cache_key] = time.monotonic()
        return {
            "ok": True,
            "skipped": False,
            "username": username,
            "avatar": avatar,
            "union_openid": str(res.data.get("union_openid") or "").strip(),
            "allow_proactive_msg": res.data.get("allow_proactive_msg"),
        }

    async def refresh_group_official_metadata(
        self, appid: str, group_openid: str, *, force: bool = False
    ) -> tuple[
        GroupMappingRecord | None, OfficialAPIResult | None, OfficialAPIResult | None
    ]:
        """Fetch official ``/info`` and ``/bot_state`` for one group and persist metadata.

        Throttled per ``(appid, group_openid)`` for one hour unless ``force=True``.

        Args:
            appid: Official Bot AppID.
            group_openid: Target group OpenID.
            force: Bypass cooldown cache.

        Returns:
            Tuple of ``(updated_group_record_or_None, info_res_or_None, state_res_or_None)``.
        """
        clean_gid = str(group_openid or "").strip()
        if not appid or not clean_gid:
            return None, None, None
        cache_key = (appid, clean_gid)
        now = time.monotonic()
        if not force:
            last = self._group_info_checked_at.get(cache_key)
            if last is not None and (now - last) < USER_INFO_CACHE_TTL_SEC:
                return None, None, None
        return await self.sync_official_group_metadata(appid, clean_gid)

    async def sync_official_group_metadata(
        self, appid: str, group_openid: str
    ) -> tuple[GroupMappingRecord, OfficialAPIResult, OfficialAPIResult]:
        """Fetch and store the official group and bot metadata."""
        info_res = await self.official_client.get_group_info(appid, group_openid)
        state_res = await self.official_client.get_group_bot_state(appid, group_openid)

        group_name: str | None = None
        member_count: int | None = None
        group_finger_memo: str | None = None
        group_class_text: str | None = None
        group_tags: list[str] | None = None
        owner_openid: str | None = None
        union_group_openid: str | None = None
        if info_res.ok and isinstance(info_res.data, dict):
            raw_name = str(info_res.data.get("group_name") or "").strip()
            if raw_name:
                group_name = raw_name
            raw_count = info_res.data.get(
                "group_member_num", info_res.data.get("member_count")
            )
            if raw_count is not None:
                try:
                    member_count = int(raw_count)
                except (TypeError, ValueError):
                    member_count = None
            if "group_finger_memo" in info_res.data:
                group_finger_memo = str(
                    info_res.data.get("group_finger_memo") or ""
                ).strip()
            if "group_class_text" in info_res.data:
                group_class_text = str(
                    info_res.data.get("group_class_text") or ""
                ).strip()
            if isinstance(info_res.data.get("group_tags"), list):
                group_tags = [
                    str(t).strip()
                    for t in info_res.data["group_tags"]
                    if str(t).strip()
                ]
            raw_owner_oid = str(info_res.data.get("owner_openid") or "").strip()
            if raw_owner_oid:
                owner_openid = raw_owner_oid
            raw_union_gid = str(info_res.data.get("union_group_openid") or "").strip()
            if raw_union_gid:
                union_group_openid = raw_union_gid

        bot_is_admin: bool | None = None
        bot_joined_at: int | None = None
        if state_res.ok and isinstance(state_res.data, dict):
            for key in ("is_admin", "is_group_admin", "admin"):
                if key in state_res.data and isinstance(state_res.data[key], bool):
                    bot_is_admin = state_res.data[key]
                    break
            if bot_is_admin is None:
                role = (
                    str(
                        state_res.data.get("member_role")
                        or state_res.data.get("role")
                        or ""
                    )
                    .strip()
                    .lower()
                )
                if role in {"1", "admin", "administrator", "manager"}:
                    bot_is_admin = True
                elif role in {"0", "owner", "2", "member", "normal"}:
                    bot_is_admin = False
            bot_joined_at = parse_rfc3339_to_unix(
                state_res.data.get("joined_at") or state_res.data.get("join_time")
            )

        updated = await self.store.upsert_group(
            appid,
            group_openid,
            group_name=group_name,
            member_count=member_count,
            bot_is_admin=bot_is_admin,
            group_finger_memo=group_finger_memo,
            group_class_text=group_class_text,
            group_tags=group_tags,
            bot_joined_at=bot_joined_at,
            owner_openid=owner_openid,
            union_group_openid=union_group_openid,
        )
        if owner_openid and self.settings.record_members_from_events:
            with suppress(Exception):
                await self.store.upsert_observed_members(
                    appid,
                    group_openid,
                    [{"openid": owner_openid, "member_role": "owner"}],
                    source="group_info",
                )
        if all(r.ok and isinstance(r.data, dict) for r in (info_res, state_res)):
            self._group_info_checked_at[appid, group_openid] = time.monotonic()
        return updated, info_res, state_res

    async def build_group_auto_match_preview(
        self, appid: str, *, refresh_official: bool = False
    ) -> dict[str, Any]:
        """Build unified ``group_openid <-> group_qq`` verification suggestions.

        Automatically ensures Bot QQ/profile and official group metadata are populated,
        and performs lightweight single-request ``search_group_members(key=bot_qq)``
        probes on candidate web groups that do not yet have full member snapshots.

        Args:
            appid: Official Bot AppID.
            refresh_official: Force-refresh ``/info`` and ``/bot_state`` for all groups.

        Returns:
            Dictionary returned by ``match_groups_automatically``.
        """
        bot = await self.store.get_bot(appid)
        is_online = self.resolver.find_adapter(appid) is not None
        if is_online and (bot is None or not bot.bot_qq or not bot.bot_name):
            with suppress(Exception):
                updated_bot, _ = await self.refresh_bot_profile(appid)
                if updated_bot is not None:
                    bot = updated_bot

        groups = await self.store.list_groups(appid)
        if is_online and groups:
            refreshed_any = False
            for grp in groups:
                need_meta = (
                    refresh_official
                    or not grp.group_name
                    or grp.member_count is None
                    or grp.bot_joined_at is None
                    or not grp.owner_openid
                )
                if need_meta:
                    with suppress(Exception):
                        updated_grp, _, _ = await self.refresh_group_official_metadata(
                            appid, grp.group_openid, force=refresh_official
                        )
                        if updated_grp is not None:
                            refreshed_any = True
            if refreshed_any:
                groups = await self.store.list_groups(appid)

        web_groups = self.web_qun.get_cached_group_list()
        web_logged_in = self.web_qun.get_session_status()["logged_in"]
        if not web_groups and web_logged_in:
            try:
                web_groups = await self.web_qun.fetch_group_list()
            except WebQunError as exc:
                logger.warning(
                    "Failed to refresh web group list for auto-match: %s", exc
                )

        snapshots = await self.store.list_web_snapshot_summaries()
        web_profiles = await self.store.list_web_group_profiles()
        web_members_by_group: dict[str, list[dict[str, Any]]] = {}
        for snap in snapshots:
            gc = snap["group_qq"]
            web_members_by_group[gc] = await self.store.list_web_group_members(gc)

        # Probe candidate web groups without full snapshots using a single
        # search_group_members(key=bot_qq) request so bot presence, join time,
        # admin role, and exact member count verify immediately.
        bot_probe_by_group: dict[str, dict[str, Any]] = {}
        probe_key = (bot.bot_qq if bot else "") or (bot.bot_name if bot else "")
        if web_logged_in and probe_key and web_groups and groups:
            official_names = {
                str(g.group_name or "").strip().lower()
                for g in groups
                if str(g.group_name or "").strip()
            }
            priority_gcs: list[dict[str, Any]] = []
            other_gcs: list[dict[str, Any]] = []
            for wg in web_groups:
                gc = str(wg.get("group_qq") or "").strip()
                if not gc or not gc.isdigit() or gc in web_members_by_group:
                    continue
                if not self.web_qun.can_fetch_members(gc):
                    continue
                wg_name = str(wg.get("group_name") or "").strip().lower()
                if wg_name and any(
                    wg_name == on or (len(on) >= 2 and (on in wg_name or wg_name in on))
                    for on in official_names
                ):
                    priority_gcs.append(wg)
                else:
                    other_gcs.append(wg)

            other_gcs.sort(
                key=lambda item: (
                    0
                    if item.get("relation") == "create"
                    else (1 if item.get("relation") == "manage" else 2)
                )
            )
            targets = [*priority_gcs, *other_gcs][:30]
            if targets:
                sem = asyncio.Semaphore(5)

                async def _probe_one(wg_item: dict[str, Any]) -> None:
                    gc_val = str(wg_item.get("group_qq") or "").strip()
                    async with sem:
                        try:
                            res = await self.web_qun.probe_group_for_member(
                                gc_val, probe_key
                            )
                            bot_probe_by_group[gc_val] = res
                            await self.store.upsert_web_group_profile(
                                gc_val,
                                group_name=str(wg_item.get("group_name") or "") or None,
                                owner_qq=str(wg_item.get("owner") or "") or None,
                                member_count=res.get("count"),
                                max_member_count=res.get("max_count"),
                            )
                        except WebQunError as exc:
                            logger.debug(
                                "Lightweight Bot probe failed for group %s: %s",
                                gc_val,
                                exc,
                            )

                await asyncio.gather(*(_probe_one(wg) for wg in targets))
                if bot_probe_by_group:
                    web_profiles = await self.store.list_web_group_profiles()

        observed_by_group: dict[str, list[dict[str, Any]]] = {}
        for grp in groups:
            observed_by_group[
                grp.group_openid
            ] = await self.store.list_observed_members(appid, grp.group_openid)
        confirmed_records = await self.store.export_user_mappings(appid)
        confirmed_qq_by_openid = {
            rec.openid: rec.qq
            for rec in confirmed_records
            if rec.status == "confirmed" and rec.qq
        }

        owner_avatar_signals: dict[str, dict[str, dict[str, Any]]] = {}
        if self.settings.enable_avatar_matching and groups:
            owner_oids = list(
                dict.fromkeys(
                    g.owner_openid
                    for g in groups
                    if g.owner_openid and g.owner_openid not in confirmed_qq_by_openid
                )
            )
            owner_qqs: list[str] = []
            seen_oqq: set[str] = set()
            for wg in web_groups:
                oq = str(wg.get("owner") or "").strip()
                if oq.isdigit() and oq not in seen_oqq:
                    seen_oqq.add(oq)
                    owner_qqs.append(oq)
            for prof in web_profiles.values():
                oq = str(prof.get("owner_qq") or "").strip()
                if oq.isdigit() and oq not in seen_oqq:
                    seen_oqq.add(oq)
                    owner_qqs.append(oq)
            if owner_oids and owner_qqs:
                obs_fps = await self.avatar_matcher.fetch_fingerprints(
                    [
                        (
                            f"official:{appid}:{oid}",
                            official_avatar_url(appid, oid, 100),
                        )
                        for oid in owner_oids
                    ],
                    appid=appid,
                    max_fetch=40,
                )
                qq_fps = await self.avatar_matcher.fetch_fingerprints(
                    [(f"qq:{oq}", qq_avatar_url(oq, 100)) for oq in owner_qqs],
                    appid=appid,
                    max_fetch=60,
                )
                for oid in owner_oids:
                    ofp = obs_fps.get(f"official:{appid}:{oid}")
                    if ofp is None or ofp.is_default:
                        continue
                    per_oid: dict[str, dict[str, Any]] = {}
                    for oq in owner_qqs:
                        qfp = qq_fps.get(f"qq:{oq}")
                        if qfp is None or qfp.is_default:
                            continue
                        cmp = compare_fingerprints(ofp, qfp)
                        if cmp["matched"] or cmp["mismatched"]:
                            per_oid[oq] = cmp
                    if per_oid:
                        owner_avatar_signals[oid] = per_oid

        return match_groups_automatically(
            groups,
            web_groups,
            bot_qq=bot.bot_qq if bot else "",
            bot_name=bot.bot_name if bot else "",
            web_members_by_group=web_members_by_group,
            web_profiles_by_group=web_profiles,
            observed_by_group=observed_by_group,
            confirmed_qq_by_openid=confirmed_qq_by_openid,
            bot_probe_by_group=bot_probe_by_group,
            owner_avatar_signals=owner_avatar_signals,
        )

    async def sync_web_group_profile(
        self, group_qq: str, *, member_count: int | None, max_member_count: int | None
    ) -> str | None:
        """Save group metadata obtained from QQ web endpoints for group pairing."""
        group = next(
            (
                item
                for item in self.web_qun.get_cached_group_list()
                if item.get("group_qq") == group_qq
            ),
            {},
        )
        await self.store.upsert_web_group_profile(
            group_qq,
            group_name=group.get("group_name") or None,
            owner_qq=group.get("owner") or None,
            member_count=member_count,
            max_member_count=max_member_count,
        )

        details_all = await self.web_qun.fetch_group_info_all(group_qq)
        if details_all["ok"]:
            profile = details_all["profile"]
            await self.store.upsert_web_group_profile(
                group_qq,
                group_name=profile.get("group_name") or None,
                owner_qq=profile.get("owner_qq") or None,
                member_count=profile.get("member_count")
                if profile.get("member_count") is not None
                else member_count,
                max_member_count=profile.get("max_member_count")
                if profile.get("max_member_count") is not None
                else max_member_count,
                intro=profile.get("intro"),
                class_text=profile.get("class_text") or None,
                tags=profile.get("tags") or None,
                create_time=profile.get("create_time"),
            )
            return "qun_info_group_all"

        details = await self.web_qun.fetch_group_info_brief(group_qq)
        if not details["ok"]:
            return None

        profile = details["profile"]
        await self.store.upsert_web_group_profile(
            group_qq,
            group_name=profile.get("group_name") or None,
            owner_qq=profile.get("owner_qq") or None,
            intro=profile.get("intro"),
        )
        return "qun_group_brief"

    async def ensure_web_group_members(
        self, group_qq: str, *, force_refresh: bool = False
    ) -> list[dict[str, Any]]:
        """Return cached web group members, auto-fetching from ``qun.qq.com`` when needed.

        Automatically fetches the real-QQ member roster whenever the local snapshot
        is empty (or ``force_refresh=True``) and the persisted ``qun.qq.com`` web
        session is active, throttled by ``WEB_AUTO_SYNC_COOLDOWN_SEC`` per group.

        Args:
            group_qq: Numeric QQ group number.
            force_refresh: Attempt a live refresh even when cached rows exist
                (still subject to cooldown).

        Returns:
            List of cached or freshly fetched web group member dicts.
        """
        clean_gc = str(group_qq or "").strip()
        if not clean_gc.isdigit():
            return []
        cached = await self.store.list_web_group_members(clean_gc)
        if (cached and not force_refresh) or not self.web_qun.can_fetch_members(
            clean_gc
        ):
            return cached
        if not self.web_qun.get_session_status()["logged_in"]:
            return cached

        now = time.monotonic()
        last = self._web_members_synced_at.get(clean_gc)
        if last is not None and (now - last) < WEB_AUTO_SYNC_COOLDOWN_SEC:
            return cached

        try:
            fetched, _, _ = await self.web_sync.sync_group(clean_gc)
            logger.info(
                "Auto-fetched web member snapshot for paired group %s (%d members)",
                clean_gc,
                len(fetched["members"]),
            )
            return await self.store.list_web_group_members(clean_gc)
        except WebQunError as exc:
            logger.debug(
                "Auto-fetch web group members failed for group %s: %s", clean_gc, exc
            )
            return cached

    async def auto_pair_high_confidence_groups(
        self, appid: str, *, match_members: bool = True, force: bool = False
    ) -> int:
        """Automatically pair unpaired official groups with high/verified web matches.

        For every newly paired group, also auto-fetches its web member snapshot
        (when logged in) and auto-matches any previously observed members.

        Args:
            appid: Official Bot AppID.
            match_members: Immediately auto-match observed users in newly paired groups.
            force: Bypass the per-AppID cooldown throttle.

        Returns:
            Number of newly paired groups.
        """
        groups = await self.store.list_groups(appid)
        if not any(not grp.group_qq for grp in groups):
            return 0
        web_groups = self.web_qun.get_cached_group_list()
        snapshots = await self.store.list_web_snapshot_summaries()
        web_logged_in = self.web_qun.get_session_status()["logged_in"]
        if not web_groups and not snapshots and not web_logged_in:
            return 0

        now = time.monotonic()
        if not force:
            last = self._auto_pair_checked_at.get(appid)
            if last is not None and (now - last) < WEB_AUTO_SYNC_COOLDOWN_SEC:
                return 0

        preview = await self.build_group_auto_match_preview(
            appid, refresh_official=False
        )
        paired = 0
        for item in preview.get("suggestions", []):
            if item.get("already_paired"):
                continue
            if item.get("confidence") not in {"verified", "high"}:
                continue
            g_oid = str(item.get("group_openid") or "").strip()
            g_qq = str(item.get("suggested_group_qq") or "").strip()
            if not g_oid or not g_qq.isdigit():
                continue
            await self.store.upsert_group(
                appid,
                g_oid,
                group_qq=g_qq,
                group_name=str(
                    item.get("official_group_name") or item.get("web_group_name") or ""
                )
                or None,
                source="auto_match",
            )
            paired += 1
            if match_members:
                with suppress(Exception):
                    await self.auto_match_group_observed(appid, g_oid)
        self._auto_pair_checked_at[appid] = time.monotonic()
        return paired

    async def auto_match_group_observed(
        self,
        appid: str,
        group_openid: str,
        *,
        only_openids: set[str] | None = None,
        use_avatar: bool | None = None,
        force_refresh_avatars: bool = False,
        max_web_fetch: int = 80,
    ) -> int:
        """Auto-match observed members of a paired group against its web QQ snapshot.

        Automatically fetches the web member snapshot when missing (or stale on a
        miss) while ``qun.qq.com`` is logged in. Never overwrites ``confirmed`` rows.

        Args:
            appid: Official Bot AppID.
            group_openid: Target group OpenID.
            only_openids: Optional subset of OpenIDs to evaluate and write.
            use_avatar: Override ``settings.enable_avatar_matching``.
            force_refresh_avatars: Ignore 24h avatar cache when comparing.
            max_web_fetch: Cap on uncached QQ avatars fetched during this run.

        Returns:
            Number of mappings written or updated.
        """
        group_record = await self.store.get_group(appid, group_openid)
        group_qq = group_record.group_qq if group_record else ""
        if not group_qq:
            return 0
        observed = await self.store.list_observed_members(appid, group_openid)
        if only_openids is not None:
            observed = [
                row for row in observed if str(row.get("openid") or "") in only_openids
            ]

        had_snapshot_before = bool(await self.store.list_web_group_members(group_qq))
        web_members = await self.ensure_web_group_members(group_qq)
        bot = await self.store.get_bot(appid)
        exclude_uins = {bot.bot_qq} if bot and bot.bot_qq else None

        owner_written = 0
        owner_openid = group_record.owner_openid if group_record else ""
        if owner_openid and (only_openids is None or owner_openid in only_openids):
            owner_qq = ""
            owner_nick = ""
            owner_card = ""
            for mem in web_members:
                if int(mem.get("role", 2)) == 0:
                    owner_qq = str(mem.get("uin") or "").strip()
                    owner_nick = str(mem.get("nick") or "")
                    owner_card = str(mem.get("card") or "")
                    break
            if not owner_qq:
                profiles = await self.store.list_web_group_profiles()
                owner_qq = str(
                    (profiles.get(group_qq) or {}).get("owner_qq") or ""
                ).strip()
            if not owner_qq:
                cached_wg = next(
                    (
                        item
                        for item in self.web_qun.get_cached_group_list()
                        if item.get("group_qq") == group_qq
                    ),
                    None,
                )
                if cached_wg:
                    owner_qq = str(cached_wg.get("owner") or "").strip()
            if owner_qq.isdigit() and (
                not exclude_uins or owner_qq not in exclude_uins
            ):
                owner_status = (
                    "confirmed"
                    if (
                        self.settings.auto_confirm_enabled
                        and 0.98 >= self.settings.auto_confirm_threshold
                    )
                    else "candidate"
                )
                _, changed = await self.store.upsert_user_mapping(
                    appid,
                    owner_openid,
                    owner_qq,
                    status=owner_status,
                    source="group_owner_verified",
                    confidence=0.98,
                    nickname=owner_nick,
                    group_card=owner_card,
                    overwrite_confirmed=False,
                )
                if changed:
                    owner_written = 1

        if not observed or not web_members:
            return owner_written

        existing = await self.store.export_user_mappings(appid)
        enable_av = (
            self.settings.enable_avatar_matching if use_avatar is None else use_avatar
        )

        async def _run_match(members_pool: list[dict[str, Any]]) -> int:
            avatar_signals: dict[str, dict[str, dict[str, Any]]] | None = None
            if enable_av:
                (
                    avatar_signals,
                    _,
                ) = await self.avatar_matcher.compute_group_avatar_signals(
                    appid,
                    observed,
                    members_pool,
                    force_refresh=force_refresh_avatars,
                    max_web_fetch=max_web_fetch,
                )

            preview = match_group_members(
                observed,
                members_pool,
                existing,
                tolerance_seconds=self.settings.join_time_tolerance_seconds,
                speak_time_tolerance_seconds=self.settings.speak_time_tolerance_seconds,
                auto_confirm_enabled=self.settings.auto_confirm_enabled,
                auto_confirm_threshold=self.settings.auto_confirm_threshold,
                avatar_signals=avatar_signals,
                appid=appid,
                exclude_uins=exclude_uins,
            )
            count = 0
            for item in preview.get("matches", []):
                oid = str(item.get("openid") or "").strip()
                if only_openids is not None and oid not in only_openids:
                    continue
                src = str(item.get("source") or "event_auto_match")
                _, changed = await self.store.upsert_user_mapping(
                    appid,
                    oid,
                    str(item["qq"]),
                    status=str(item.get("suggested_status") or "candidate"),
                    source=src,
                    confidence=float(item.get("confidence", 0.6)),
                    nickname=str(item.get("nickname") or ""),
                    group_card=str(item.get("group_card") or ""),
                    overwrite_confirmed=False,
                )
                if changed:
                    count += 1
            return count

        written = await _run_match(web_members)
        # If an older cached snapshot missed a newly joined member, refresh once (throttled).
        if written == 0 and had_snapshot_before:
            refreshed_members = await self.ensure_web_group_members(
                group_qq, force_refresh=True
            )
            if refreshed_members != web_members:
                written = await _run_match(refreshed_members)
        return written + owner_written

    async def auto_match_unmapped_by_avatar(
        self,
        appid: str,
        *,
        openids: list[str] | None = None,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """Match unmapped observed OpenIDs via avatar + name against cached web snapshots.

        For users observed in a paired group, matches against that group's web
        members; for C2C or unpaired-group users, matches across all cached web
        members. Never overwrites existing ``confirmed`` mappings.

        Args:
            appid: Official Bot AppID.
            openids: Optional list of specific OpenIDs to evaluate.
            force_refresh: Ignore cached avatar fingerprints and re-download.

        Returns:
            Summary dict with ``checked``, ``matched``, ``conflicts``, and ``matches``.
        """
        unmapped = await self.store.list_unmapped_observed_members(appid)
        if openids:
            wanted = {str(o).strip() for o in openids if str(o).strip()}
            unmapped = [row for row in unmapped if str(row["openid"]) in wanted]
        if not unmapped:
            return {"checked": 0, "matched": 0, "conflicts": 0, "matches": []}

        # Bucket observed rows by target web member pool (paired group_qq or global).
        buckets: dict[str, list[dict[str, Any]]] = {}
        for row in unmapped:
            g_qq = str(row.get("group_qq") or "").strip()
            buckets.setdefault(g_qq, []).append(row)

        existing = await self.store.export_user_mappings(appid)
        bot = await self.store.get_bot(appid)
        exclude_uins = {bot.bot_qq} if bot and bot.bot_qq else None
        all_web_cache: list[dict[str, Any]] | None = None
        total_matched = 0
        total_conflicts = 0
        matched_rows: list[dict[str, Any]] = []

        for g_qq, obs_rows in buckets.items():
            if g_qq:
                web_members = await self.ensure_web_group_members(g_qq)
            else:
                if all_web_cache is None:
                    friends = await self.store.list_web_friends()
                    if (
                        not friends
                        and self.web_qun.get_session_status()["logged_in"]
                        and (time.monotonic() - self._web_friends_synced_at)
                        >= WEB_AUTO_SYNC_COOLDOWN_SEC
                    ):
                        with suppress(WebQunError):
                            fetched_friends = await self.web_qun.fetch_friend_list()
                            await self.store.replace_web_friends(fetched_friends)
                            self._web_friends_synced_at = time.monotonic()
                            friends = await self.store.list_web_friends()
                    merged: dict[str, dict[str, Any]] = {}
                    for mem in await self.store.list_all_web_group_members():
                        merged[str(mem["uin"])] = mem
                    for friend in friends:
                        merged.setdefault(str(friend["uin"]), friend)
                    all_web_cache = list(merged.values())
                web_members = all_web_cache
            if not web_members:
                continue

            avatar_signals, _ = await self.avatar_matcher.compute_group_avatar_signals(
                appid,
                obs_rows,
                web_members,
                force_refresh=force_refresh,
                max_web_fetch=200,
            )
            preview = match_group_members(
                obs_rows,
                web_members,
                existing,
                tolerance_seconds=self.settings.join_time_tolerance_seconds,
                speak_time_tolerance_seconds=self.settings.speak_time_tolerance_seconds,
                auto_confirm_enabled=self.settings.auto_confirm_enabled,
                auto_confirm_threshold=self.settings.auto_confirm_threshold,
                avatar_signals=avatar_signals,
                appid=appid,
                exclude_uins=exclude_uins,
            )
            total_conflicts += len(preview.get("conflicts", []))
            for item in preview.get("matches", []):
                # For global C2C fallback, require an actual avatar match to avoid cross-group name collisions.
                if not g_qq and not item.get("avatar_matched"):
                    continue
                src = str(item.get("source") or "avatar_match")
                _, changed = await self.store.upsert_user_mapping(
                    appid,
                    str(item["openid"]),
                    str(item["qq"]),
                    status=str(item.get("suggested_status") or "candidate"),
                    source=src,
                    confidence=float(item.get("confidence", 0.6)),
                    nickname=str(item.get("nickname") or ""),
                    group_card=str(item.get("group_card") or ""),
                    overwrite_confirmed=False,
                )
                if changed:
                    total_matched += 1
                    matched_rows.append(item)

        return {
            "checked": len(unmapped),
            "matched": total_matched,
            "conflicts": total_conflicts,
            "matches": matched_rows,
        }

    @filter.platform_adapter_type(
        filter.PlatformAdapterType.QQOFFICIAL
        | filter.PlatformAdapterType.QQOFFICIAL_WEBHOOK,
        priority=100,
    )
    async def observe_official_event(self, event: AstrMessageEvent) -> None:
        """Passively record seen QQ Official groups/members and auto-match candidates.

        Args:
            event: Incoming QQ Official WebSocket or Webhook message event.
        """
        if (
            not self.settings.record_groups_from_events
            and not self.settings.record_members_from_events
        ):
            return
        if str(event.get_platform_name() or "") not in OFFICIAL_ADAPTER_NAMES:
            return

        msg_type = event.get_message_type()
        if msg_type not in (MessageType.GROUP_MESSAGE, MessageType.FRIEND_MESSAGE):
            return

        platform_id = str(event.get_platform_id() or "").strip()
        appid = await self.resolver.resolve_appid(platform_id)
        if not appid:
            return

        is_group = msg_type == MessageType.GROUP_MESSAGE
        group_openid = str(event.get_group_id() or "").strip() if is_group else ""

        try:
            refresh_group = bool(
                is_group and group_openid and self.settings.record_groups_from_events
            )
            is_new_group = False
            seen_openids: set[str] = set()
            if refresh_group:
                existing_group = await self.store.get_group(appid, group_openid)
                is_new_group = existing_group is None
                group_obj = getattr(event.message_obj, "group", None)
                group_name = str(getattr(group_obj, "group_name", "") or "").strip()
                member_count = getattr(group_obj, "member_count", None)
                await self.store.upsert_group(
                    appid,
                    group_openid,
                    group_name=group_name or None,
                    member_count=member_count
                    if isinstance(member_count, int)
                    else None,
                    touch_seen=True,
                )
            if self.settings.record_members_from_events:
                observed: list[dict[str, Any]] = []
                raw_msg = getattr(event.message_obj, "raw_message", None)
                author = getattr(raw_msg, "author", None)
                msg_ts = parse_rfc3339_to_unix(
                    getattr(raw_msg, "timestamp", None)
                    or getattr(event.message_obj, "timestamp", None)
                )
                sender_openid = str(event.get_sender_id() or "").strip()
                if sender_openid:
                    # Prefer separate username and member_nickname from raw botpy payload.
                    raw_username = str(getattr(author, "username", "") or "").strip()
                    raw_card = str(getattr(author, "member_nickname", "") or "").strip()
                    raw_avatar = str(getattr(author, "avatar", "") or "").strip()
                    fallback_name = str(event.get_sender_name() or "").strip()
                    observed.append(
                        {
                            "openid": sender_openid,
                            "username": raw_username
                            or ("" if raw_card else fallback_name),
                            "member_nickname": raw_card,
                            "avatar": raw_avatar,
                            "last_seen_at": msg_ts,
                        }
                    )

                if is_group:
                    raw_mentions = getattr(raw_msg, "mentions", None) or []
                    for mention in raw_mentions:
                        if getattr(mention, "is_you", False) is True:
                            continue
                        m_oid = str(
                            getattr(mention, "member_openid", "")
                            or getattr(mention, "id", "")
                            or ""
                        ).strip()
                        if not m_oid:
                            continue
                        observed.append(
                            {
                                "openid": m_oid,
                                "username": str(
                                    getattr(mention, "username", "") or ""
                                ).strip(),
                                "member_nickname": str(
                                    getattr(mention, "member_nickname", "") or ""
                                ).strip(),
                                "avatar": str(
                                    getattr(mention, "avatar", "") or ""
                                ).strip(),
                            }
                        )

                if observed:
                    await self.store.upsert_observed_members(
                        appid, group_openid, observed, source="event"
                    )
                    seen_openids = {item["openid"] for item in observed}

            if not self._stopping and (refresh_group or seen_openids):
                key = (appid, group_openid)
                batch = self._pending.setdefault(key, _ObservationBatch())
                batch.refresh_group |= refresh_group
                batch.new_group |= is_new_group
                batch.openids.update(seen_openids)
                if self._observer_task is None or self._observer_task.done():
                    self._observer_task = asyncio.create_task(
                        self._process_observations()
                    )
        except Exception as exc:
            logger.debug("Failed to record QQ Official observation: %s", exc)

    async def _process_observations(self) -> None:
        """Drain merged batches in arrival order without holding message events."""
        while self._pending:
            (appid, group_openid), batch = self._pending.popitem(last=False)
            try:
                if batch.refresh_group and self.settings.record_groups_from_events:
                    if self.settings.auto_fetch_group_info:
                        await self.refresh_group_official_metadata(appid, group_openid)
                    if self.settings.auto_pair_groups_on_sync:
                        await self.auto_pair_high_confidence_groups(
                            appid, force=batch.new_group
                        )
                if not self.settings.record_members_from_events:
                    continue
                if self.settings.enrich_from_user_info_api:
                    for oid in batch.openids:
                        await self.enrich_user_profile(appid, oid)
                if not self.settings.auto_match_on_message:
                    continue
                pending = set()
                for oid in batch.openids:
                    existing = await self.store.get_user_mapping(appid, oid)
                    if existing is None or existing.status != "confirmed":
                        pending.add(oid)
                if not pending:
                    continue
                if group_openid:
                    await self.auto_match_group_observed(
                        appid, group_openid, only_openids=pending
                    )
                elif self.settings.enable_avatar_matching:
                    await self.auto_match_unmapped_by_avatar(
                        appid, openids=list(pending)
                    )
            except Exception:
                logger.exception("Failed to process QQ Official observation batch")

    @filter.on_llm_request()
    async def on_llm_request(
        self, event: AstrMessageEvent, req: ProviderRequest
    ) -> None:
        """Inject confirmed QQ identity reminders into LLM requests when enabled."""
        try:
            await inject_verified_qq_into_llm_request(
                self.context,
                self.resolver,
                self.store,
                self.settings,
                event,
                req,
            )
        except Exception as exc:
            logger.warning("Failed to inject QQ identity into LLM request: %s", exc)
