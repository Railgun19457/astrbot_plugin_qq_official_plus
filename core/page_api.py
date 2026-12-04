"""WebUI dashboard API routes registered via AstrBot Plugin View."""

from __future__ import annotations

from typing import Any

from astrbot.api import logger
from astrbot.api.web import error_response, json_response, request

from .matcher import match_group_members, match_groups_automatically
from .official_client import parse_rfc3339_to_unix
from .web_qun import WebQunAuthExpiredError, WebQunError

PLUGIN_NAME = "astrbot_plugin_qq_official_plus"

READONLY_DIAGNOSTIC_PROBES: list[dict[str, Any]] = [
    {
        "id": "bot_me",
        "group": "bot",
        "label": "获取机器人详情",
        "method": "GET",
        "path": "/users/@me",
        "needs_group": False,
    },
    {
        "id": "bot_guilds",
        "group": "bot",
        "label": "获取机器人频道列表",
        "method": "GET",
        "path": "/users/@me/guilds",
        "needs_group": False,
    },
    {
        "id": "menu_get",
        "group": "menu",
        "label": "查询全局自定义菜单",
        "method": "GET",
        "path": "/v2/menu",
        "needs_group": False,
    },
    {
        "id": "panels_group",
        "group": "menu",
        "label": "查询群聊指令面板列表",
        "method": "GET",
        "path": "/v2/panels?scope=group",
        "needs_group": False,
    },
    {
        "id": "group_info",
        "group": "group",
        "label": "获取群基本信息",
        "method": "GET",
        "path": "/v2/groups/{group_openid}/info",
        "needs_group": True,
    },
    {
        "id": "group_bot_state",
        "group": "group",
        "label": "获取机器人群内状态",
        "method": "GET",
        "path": "/v2/groups/{group_openid}/bot_state",
        "needs_group": True,
    },
    {
        "id": "group_members",
        "group": "group",
        "label": "获取群成员列表",
        "method": "GET",
        "path": "/v2/groups/{group_openid}/members",
        "needs_group": True,
    },
    {
        "id": "group_mute",
        "group": "group",
        "label": "查询群禁言状态",
        "method": "GET",
        "path": "/v2/groups/{group_openid}/restrict_chat_setting",
        "needs_group": True,
    },
    {
        "id": "group_blacklist",
        "group": "group",
        "label": "群黑名单查询",
        "method": "GET",
        "path": "/v2/groups/{group_openid}/member_blacklist",
        "needs_group": True,
    },
    {
        "id": "group_join_requests",
        "group": "group",
        "label": "入群申请列表拉取",
        "method": "GET",
        "path": "/v2/groups/{group_openid}/join_request_list",
        "needs_group": True,
    },
    {
        "id": "join_strategies",
        "group": "strategy",
        "label": "查询入群自动审批策略",
        "method": "GET",
        "path": "/v2/groups/join_approval_strategy",
        "needs_group": False,
    },
]


async def _read_json_body() -> dict[str, Any]:
    data = await request.json(default={})
    return data if isinstance(data, dict) else {}


def _parse_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _extract_bot_is_admin(payload: Any) -> bool | None:
    if not isinstance(payload, dict):
        return None
    for key in ("is_admin", "is_group_admin", "admin"):
        if key in payload and isinstance(payload[key], bool):
            return payload[key]
    role = str(payload.get("member_role") or payload.get("role") or "").strip().lower()
    if role in {"1", "admin", "administrator", "manager"}:
        return True
    if role in {"0", "owner", "2", "member", "normal"}:
        return False
    return None


class QQOfficialPlusPageAPI:
    """Backend handlers for the QQ Official Plus management dashboard."""

    def __init__(self, plugin: Any) -> None:
        self.plugin = plugin

    def register(self) -> None:
        """Register all ``/page/*`` endpoints under the plugin namespace."""
        routes: list[tuple[str, Any, list[str], str]] = [
            ("/page/state", self.page_state, ["GET"], "Plugin state and official bots"),
            (
                "/page/bot/overview",
                self.page_bot_overview,
                ["GET"],
                "Bot profile and stats",
            ),
            (
                "/page/bot/update",
                self.page_bot_update,
                ["POST"],
                "Update stored bot metadata",
            ),
            ("/page/mappings", self.page_mappings, ["GET"], "List user mappings"),
            (
                "/page/mappings/upsert",
                self.page_mapping_upsert,
                ["POST"],
                "Create or edit mapping",
            ),
            (
                "/page/mappings/confirm",
                self.page_mapping_confirm,
                ["POST"],
                "Confirm candidate mapping",
            ),
            (
                "/page/mappings/confirm-high",
                self.page_mapping_confirm_high,
                ["POST"],
                "Batch confirm high-confidence mappings",
            ),
            (
                "/page/mappings/delete",
                self.page_mapping_delete,
                ["POST"],
                "Delete user mapping",
            ),
            (
                "/page/mappings/import",
                self.page_mapping_import,
                ["POST"],
                "Batch import mappings",
            ),
            (
                "/page/mappings/export",
                self.page_mapping_export,
                ["GET"],
                "Export mappings JSON",
            ),
            (
                "/page/groups",
                self.page_groups,
                ["GET"],
                "List official groups and web snapshots",
            ),
            (
                "/page/groups/upsert",
                self.page_group_upsert,
                ["POST"],
                "Add or edit group pairing",
            ),
            (
                "/page/groups/delete",
                self.page_group_delete,
                ["POST"],
                "Delete group pairing",
            ),
            (
                "/page/groups/refresh-official",
                self.page_group_refresh_official,
                ["POST"],
                "Fetch official group info, bot_state, and members",
            ),
            (
                "/page/groups/auto-match",
                self.page_groups_auto_match,
                ["POST"],
                "Suggest automatic group_openid to group_qq pairings",
            ),
            (
                "/page/groups/apply-match",
                self.page_groups_apply_match,
                ["POST"],
                "Apply selected group pairings",
            ),
            (
                "/page/groups/member-match-preview",
                self.page_member_match_preview,
                ["POST"],
                "Preview member cross-matching for one group",
            ),
            (
                "/page/groups/member-match-apply",
                self.page_member_match_apply,
                ["POST"],
                "Apply selected member matches",
            ),
            (
                "/page/web/qr/create",
                self.page_web_qr_create,
                ["POST"],
                "Create qun.qq.com QR code",
            ),
            (
                "/page/web/qr/poll",
                self.page_web_qr_poll,
                ["GET"],
                "Poll qun.qq.com QR status",
            ),
            (
                "/page/web/logout",
                self.page_web_logout,
                ["POST"],
                "Logout active qun.qq.com session",
            ),
            (
                "/page/web/groups",
                self.page_web_groups,
                ["GET"],
                "Fetch qun.qq.com group list",
            ),
            (
                "/page/web/sync-members",
                self.page_web_sync_members,
                ["POST"],
                "Scrape web members for one or more groups",
            ),
            ("/page/menu", self.page_menu_get, ["GET"], "Fetch official C2C menu"),
            (
                "/page/menu/save",
                self.page_menu_save,
                ["POST"],
                "Save official C2C menu",
            ),
            (
                "/page/panels",
                self.page_panels_list,
                ["GET"],
                "List official command panels",
            ),
            (
                "/page/panels/create",
                self.page_panel_create,
                ["POST"],
                "Create official command panel",
            ),
            (
                "/page/panels/update",
                self.page_panel_update,
                ["POST"],
                "Update official command panel",
            ),
            (
                "/page/panels/delete",
                self.page_panel_delete,
                ["POST"],
                "Delete official command panel",
            ),
            (
                "/page/panels/target",
                self.page_panel_target,
                ["POST"],
                "Update official panel targets",
            ),
            (
                "/page/diagnostics/catalog",
                self.page_diagnostics_catalog,
                ["GET"],
                "List readonly probe definitions",
            ),
            (
                "/page/diagnostics/probe",
                self.page_diagnostics_probe,
                ["POST"],
                "Run official API diagnostics probe",
            ),
        ]
        for route, handler, methods, description in routes:
            self.plugin.context.register_web_api(
                f"/{PLUGIN_NAME}{route}",
                handler,
                methods,
                description,
            )

    # --------------------------------------------------------- State & Bot

    async def page_state(self):
        bots = await self.plugin.resolver.sync_and_list_bots()
        default_appid = bots[0].appid if bots else ""
        return json_response(
            {
                "plugin_name": PLUGIN_NAME,
                "plugin_version": self.plugin.plugin_version,
                "api_version": self.plugin.public_api.API_VERSION,
                "bots": [bot.to_dict() for bot in bots],
                "default_appid": default_appid,
                "web_session": self.plugin.web_qun.get_session_status(),
                "settings": {
                    "llm_inject_mode": self.plugin.settings.llm_inject_mode,
                    "llm_inject_temp_only": self.plugin.settings.llm_inject_temp_only,
                    "auto_confirm_exact_join_time": self.plugin.settings.auto_confirm_exact_join_time,
                    "join_time_tolerance_seconds": self.plugin.settings.join_time_tolerance_seconds,
                },
            }
        )

    async def page_bot_overview(self):
        appid = str(request.query.get("appid", "")).strip()
        if not appid:
            return error_response("缺少 appid 参数", status_code=400)
        refresh = str(request.query.get("refresh", "")).strip() in {"1", "true", "yes"}
        bot = await self.plugin.store.get_bot(appid)
        live = self.plugin.resolver.find_adapter(appid)
        stats = await self.plugin.store.get_stats(appid)

        live_profile: dict[str, Any] | None = None
        live_guilds: dict[str, Any] | None = None
        if refresh and live is not None:
            me_res = await self.plugin.official_client.get_bot_info(appid)
            live_profile = me_res.to_dict()
            if me_res.ok and isinstance(me_res.data, dict):
                username = str(me_res.data.get("username") or "").strip()
                avatar = str(me_res.data.get("avatar") or "").strip()
                bot = await self.plugin.store.upsert_bot(
                    appid,
                    bot_name=username or None,
                    bot_avatar=avatar or None,
                )
            guilds_res = await self.plugin.official_client.get_bot_guilds(appid)
            live_guilds = guilds_res.to_dict()

        bot_dict = bot.to_dict() if bot else {"appid": appid, "online": False}
        bot_dict["online"] = live is not None
        if live is not None:
            bot_dict["platform_id"] = live[1]
            bot_dict["adapter_type"] = live[2]
        return json_response(
            {
                "bot": bot_dict,
                "stats": stats,
                "live_profile": live_profile,
                "live_guilds": live_guilds,
                "web_session": self.plugin.web_qun.get_session_status(),
            }
        )

    async def page_bot_update(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        if not appid:
            return error_response("缺少 appid 参数", status_code=400)
        bot_qq = str(body.get("bot_qq") or "").strip()
        if bot_qq and not bot_qq.isdigit():
            return error_response("Bot QQ 号必须为纯数字", status_code=400)
        updated = await self.plugin.store.upsert_bot(appid, bot_qq=bot_qq)
        return json_response({"bot": updated.to_dict()})

    # ------------------------------------------------------------ Mappings

    async def page_mappings(self):
        appid = str(request.query.get("appid", "")).strip()
        if not appid:
            return error_response("缺少 appid 参数", status_code=400)
        status = str(request.query.get("status", "all")).strip() or "all"
        keyword = str(request.query.get("keyword", "")).strip()
        page = _parse_int(request.query.get("page", 1), 1)
        page_size = _parse_int(request.query.get("page_size", 20), 20)
        items, total = await self.plugin.store.list_user_mappings(
            appid,
            status=status,
            keyword=keyword,
            page=page,
            page_size=page_size,
        )
        stats = await self.plugin.store.get_stats(appid)
        return json_response(
            {
                "items": [item.to_dict() for item in items],
                "total": total,
                "page": max(1, page),
                "page_size": max(1, min(200, page_size)),
                "stats": stats,
            }
        )

    async def page_mapping_upsert(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        openid = str(body.get("openid") or "").strip()
        qq = str(body.get("qq") or "").strip()
        if not appid or not openid or not qq.isdigit():
            return error_response(
                "appid、openid 和纯数字 qq 均为必填项", status_code=400
            )
        status = "candidate" if body.get("status") == "candidate" else "confirmed"
        record, _ = await self.plugin.store.upsert_user_mapping(
            appid,
            openid,
            qq,
            status=status,
            source=str(body.get("source") or "manual").strip() or "manual",
            confidence=1.0
            if status == "confirmed"
            else float(body.get("confidence", 0.5)),
            nickname=str(body.get("nickname") or "") if "nickname" in body else None,
            group_card=str(body.get("group_card") or "")
            if "group_card" in body
            else None,
            remark=str(body.get("remark") or "") if "remark" in body else None,
            overwrite_confirmed=True,
        )
        return json_response({"item": record.to_dict()})

    async def page_mapping_confirm(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        openid = str(body.get("openid") or "").strip()
        if not appid or not openid:
            return error_response("缺少 appid 或 openid", status_code=400)
        record = await self.plugin.store.confirm_mapping(appid, openid)
        if record is None:
            return error_response("未找到对应的映射记录", status_code=404)
        return json_response({"item": record.to_dict()})

    async def page_mapping_confirm_high(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        if not appid:
            return error_response("缺少 appid", status_code=400)
        min_conf = float(body.get("min_confidence", 0.9))
        confirmed_count = await self.plugin.store.confirm_high_confidence_candidates(
            appid, min_confidence=min_conf
        )
        return json_response({"confirmed_count": confirmed_count})

    async def page_mapping_delete(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        openid = str(body.get("openid") or "").strip()
        if not appid or not openid:
            return error_response("缺少 appid 或 openid", status_code=400)
        deleted = await self.plugin.store.delete_user_mapping(appid, openid)
        return json_response({"deleted": deleted})

    async def page_mapping_import(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        items = body.get("items")
        overwrite_confirmed = bool(body.get("overwrite_confirmed", False))
        if not appid or not isinstance(items, list):
            return error_response("缺少 appid 或 items 列表", status_code=400)
        imported = 0
        skipped = 0
        for row in items:
            if not isinstance(row, dict):
                skipped += 1
                continue
            openid = str(row.get("openid") or "").strip()
            qq = str(row.get("qq") or "").strip()
            if not openid or not qq.isdigit():
                skipped += 1
                continue
            status = "candidate" if row.get("status") == "candidate" else "confirmed"
            _, changed = await self.plugin.store.upsert_user_mapping(
                appid,
                openid,
                qq,
                status=status,
                source=str(row.get("source") or "import").strip() or "import",
                confidence=1.0
                if status == "confirmed"
                else float(row.get("confidence", 0.6)),
                nickname=str(row.get("nickname") or ""),
                group_card=str(row.get("group_card") or ""),
                remark=str(row.get("remark") or ""),
                overwrite_confirmed=overwrite_confirmed,
            )
            if changed:
                imported += 1
            else:
                skipped += 1
        return json_response({"imported": imported, "skipped": skipped})

    async def page_mapping_export(self):
        appid = str(request.query.get("appid", "")).strip()
        if not appid:
            return error_response("缺少 appid 参数", status_code=400)
        items = await self.plugin.store.export_user_mappings(appid)
        return json_response(
            {
                "appid": appid,
                "count": len(items),
                "items": [item.to_dict() for item in items],
            }
        )

    # ---------------------------------------------------- Groups & Matching

    async def page_groups(self):
        appid = str(request.query.get("appid", "")).strip()
        if not appid:
            return error_response("缺少 appid 参数", status_code=400)
        groups = await self.plugin.store.list_groups(appid)
        snapshots = await self.plugin.store.list_web_snapshot_summaries()
        snap_by_qq = {item["group_qq"]: item for item in snapshots}

        enriched_groups: list[dict[str, Any]] = []
        for grp in groups:
            observed = await self.plugin.store.list_observed_members(
                appid, grp.group_openid
            )
            item = grp.to_dict()
            item["observed_count"] = len(observed)
            item["official_api_count"] = sum(
                1 for row in observed if row.get("source") == "official_api"
            )
            snap = snap_by_qq.get(grp.group_qq) if grp.group_qq else None
            item["web_member_count"] = snap["member_count"] if snap else 0
            item["web_synced_at"] = snap["synced_at"] if snap else 0
            enriched_groups.append(item)

        return json_response(
            {
                "groups": enriched_groups,
                "web_snapshots": snapshots,
                "web_groups": self.plugin.web_qun.get_cached_group_list(),
                "web_session": self.plugin.web_qun.get_session_status(),
            }
        )

    async def page_group_upsert(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        group_openid = str(body.get("group_openid") or "").strip()
        group_qq = str(body.get("group_qq") or "").strip()
        group_name = str(body.get("group_name") or "").strip()
        if not appid or not group_openid:
            return error_response("appid 和 group_openid 为必填项", status_code=400)
        if group_qq and not group_qq.isdigit():
            return error_response("真实群号必须为纯数字", status_code=400)
        record = await self.plugin.store.upsert_group(
            appid,
            group_openid,
            group_qq=group_qq,
            group_name=group_name or None,
            source="manual",
        )
        return json_response({"group": record.to_dict()})

    async def page_group_delete(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        group_openid = str(body.get("group_openid") or "").strip()
        if not appid or not group_openid:
            return error_response("缺少 appid 或 group_openid", status_code=400)
        deleted = await self.plugin.store.delete_group(appid, group_openid)
        return json_response({"deleted": deleted})

    async def page_group_refresh_official(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        group_openid = str(body.get("group_openid") or "").strip()
        fetch_members = bool(body.get("fetch_members", True))
        if not appid or not group_openid:
            return error_response("缺少 appid 或 group_openid", status_code=400)

        info_res = await self.plugin.official_client.get_group_info(appid, group_openid)
        state_res = await self.plugin.official_client.get_group_bot_state(
            appid, group_openid
        )

        group_name: str | None = None
        member_count: int | None = None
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

        bot_is_admin = _extract_bot_is_admin(state_res.data) if state_res.ok else None
        updated_group = await self.plugin.store.upsert_group(
            appid,
            group_openid,
            group_name=group_name,
            member_count=member_count,
            bot_is_admin=bot_is_admin,
        )

        members_result: dict[str, Any] | None = None
        saved_members = 0
        if fetch_members:
            mem_res = await self.plugin.official_client.get_group_members(
                appid, group_openid, fetch_all=True
            )
            members_result = mem_res.to_dict()
            if mem_res.ok and isinstance(mem_res.data, dict):
                raw_members = mem_res.data.get("members") or []
                normalized: list[dict[str, Any]] = []
                for item in raw_members:
                    if not isinstance(item, dict):
                        continue
                    oid = str(
                        item.get("member_openid") or item.get("openid") or ""
                    ).strip()
                    if not oid:
                        continue
                    normalized.append(
                        {
                            "openid": oid,
                            "username": str(
                                item.get("username") or item.get("nick") or ""
                            ).strip(),
                            "member_nickname": str(
                                item.get("member_nickname") or item.get("card") or ""
                            ).strip(),
                            "member_role": str(
                                item.get("member_role") or item.get("role") or ""
                            ).strip(),
                            "joined_at": parse_rfc3339_to_unix(
                                item.get("joined_at") or item.get("join_time")
                            ),
                        }
                    )
                saved_members = await self.plugin.store.upsert_observed_members(
                    appid,
                    group_openid,
                    normalized,
                    source="official_api",
                    replace_official=True,
                )

        return json_response(
            {
                "group": updated_group.to_dict(),
                "info_result": info_res.to_dict(),
                "bot_state_result": state_res.to_dict(),
                "members_result": members_result,
                "saved_members": saved_members,
            }
        )

    async def page_groups_auto_match(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        refresh_official = bool(body.get("refresh_official", False))
        if not appid:
            return error_response("缺少 appid", status_code=400)

        bot = await self.plugin.store.get_bot(appid)
        groups = await self.plugin.store.list_groups(appid)

        # Optionally refresh live group info & bot_state for groups missing metadata.
        if refresh_official and self.plugin.resolver.find_adapter(appid) is not None:
            refreshed: list[Any] = []
            for grp in groups:
                info_res = await self.plugin.official_client.get_group_info(
                    appid, grp.group_openid
                )
                state_res = await self.plugin.official_client.get_group_bot_state(
                    appid, grp.group_openid
                )
                g_name = (
                    str(info_res.data.get("group_name") or "").strip()
                    if info_res.ok and isinstance(info_res.data, dict)
                    else None
                )
                raw_cnt = (
                    info_res.data.get(
                        "group_member_num", info_res.data.get("member_count")
                    )
                    if info_res.ok and isinstance(info_res.data, dict)
                    else None
                )
                g_cnt = _parse_int(raw_cnt, -1) if raw_cnt is not None else None
                if g_cnt == -1:
                    g_cnt = None
                is_admin = (
                    _extract_bot_is_admin(state_res.data) if state_res.ok else None
                )
                refreshed.append(
                    await self.plugin.store.upsert_group(
                        appid,
                        grp.group_openid,
                        group_name=g_name or None,
                        member_count=g_cnt,
                        bot_is_admin=is_admin,
                    )
                )
            groups = refreshed

        web_groups = self.plugin.web_qun.get_cached_group_list()
        if not web_groups and self.plugin.web_qun.get_session_status()["logged_in"]:
            try:
                web_groups = await self.plugin.web_qun.fetch_group_list()
            except WebQunError as exc:
                logger.warning(
                    "Failed to refresh web group list for auto-match: %s", exc
                )

        snapshots = await self.plugin.store.list_web_snapshot_summaries()
        web_members_by_group: dict[str, list[dict[str, Any]]] = {}
        for snap in snapshots:
            gc = snap["group_qq"]
            web_members_by_group[gc] = await self.plugin.store.list_web_group_members(
                gc
            )

        observed_by_group: dict[str, list[dict[str, Any]]] = {}
        for grp in groups:
            observed_by_group[
                grp.group_openid
            ] = await self.plugin.store.list_observed_members(appid, grp.group_openid)

        preview = match_groups_automatically(
            groups,
            web_groups,
            bot_qq=bot.bot_qq if bot else "",
            bot_name=bot.bot_name if bot else "",
            web_members_by_group=web_members_by_group,
            observed_by_group=observed_by_group,
        )
        return json_response(preview)

    async def page_groups_apply_match(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        pairings = body.get("pairings")
        bot_qq = str(body.get("bot_qq") or "").strip()
        if not appid or not isinstance(pairings, list):
            return error_response("缺少 appid 或 pairings 列表", status_code=400)
        if bot_qq and bot_qq.isdigit():
            await self.plugin.store.upsert_bot(appid, bot_qq=bot_qq)
        applied = 0
        for row in pairings:
            if not isinstance(row, dict):
                continue
            g_oid = str(row.get("group_openid") or "").strip()
            g_qq = str(row.get("group_qq") or "").strip()
            g_name = str(row.get("group_name") or "").strip()
            if not g_oid or not g_qq.isdigit():
                continue
            await self.plugin.store.upsert_group(
                appid,
                g_oid,
                group_qq=g_qq,
                group_name=g_name or None,
                source="auto_match",
            )
            applied += 1
        return json_response({"applied": applied})

    async def page_member_match_preview(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        group_openid = str(body.get("group_openid") or "").strip()
        group_qq = str(body.get("group_qq") or "").strip()
        if not appid or not group_openid:
            return error_response("缺少 appid 或 group_openid", status_code=400)
        if not group_qq:
            group_qq = (
                await self.plugin.store.resolve_group_qq(appid, group_openid)
            ) or ""
        if not group_qq:
            return error_response(
                "该群尚未配对真实 QQ 群号，请先配对群号。", status_code=400
            )

        observed = await self.plugin.store.list_observed_members(appid, group_openid)
        web_members = await self.plugin.store.list_web_group_members(group_qq)
        existing = await self.plugin.store.export_user_mappings(appid)
        preview = match_group_members(
            observed,
            web_members,
            existing,
            tolerance_seconds=self.plugin.settings.join_time_tolerance_seconds,
            auto_confirm_exact_join_time=self.plugin.settings.auto_confirm_exact_join_time,
        )
        preview["group_openid"] = group_openid
        preview["group_qq"] = group_qq
        return json_response(preview)

    async def page_member_match_apply(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        items = body.get("items")
        if not appid or not isinstance(items, list):
            return error_response("缺少 appid 或 items 列表", status_code=400)
        written = 0
        skipped = 0
        for row in items:
            if not isinstance(row, dict):
                skipped += 1
                continue
            openid = str(row.get("openid") or "").strip()
            qq = str(row.get("qq") or "").strip()
            if not openid or not qq.isdigit():
                skipped += 1
                continue
            status = "confirmed" if row.get("status") == "confirmed" else "candidate"
            _, changed = await self.plugin.store.upsert_user_mapping(
                appid,
                openid,
                qq,
                status=status,
                source=str(row.get("source") or "official_members_sync"),
                confidence=float(row.get("confidence", 0.6)),
                nickname=str(row.get("nickname") or ""),
                group_card=str(row.get("group_card") or ""),
                overwrite_confirmed=False,
            )
            if changed:
                written += 1
            else:
                skipped += 1
        return json_response({"written": written, "skipped": skipped})

    # ------------------------------------------------------- Web QR & Sync

    async def page_web_qr_create(self):
        try:
            qr = await self.plugin.web_qun.create_qr_session()
            return json_response(qr)
        except WebQunError as exc:
            return error_response(str(exc), status_code=502)

    async def page_web_qr_poll(self):
        session_id = str(request.query.get("session_id", "")).strip()
        if not session_id:
            return error_response("缺少 session_id", status_code=400)
        result = await self.plugin.web_qun.poll_qr_session(session_id)
        return json_response(result)

    async def page_web_logout(self):
        await self.plugin.web_qun.logout()
        return json_response({"web_session": self.plugin.web_qun.get_session_status()})

    async def page_web_groups(self):
        refresh = str(request.query.get("refresh", "1")).strip() not in {
            "0",
            "false",
            "no",
        }
        if not refresh:
            return json_response(
                {
                    "groups": self.plugin.web_qun.get_cached_group_list(),
                    "web_session": self.plugin.web_qun.get_session_status(),
                }
            )
        try:
            groups = await self.plugin.web_qun.fetch_group_list()
            return json_response(
                {
                    "groups": groups,
                    "web_session": self.plugin.web_qun.get_session_status(),
                }
            )
        except WebQunAuthExpiredError as exc:
            return error_response(str(exc), status_code=401)
        except WebQunError as exc:
            return error_response(str(exc), status_code=502)

    async def page_web_sync_members(self):
        body = await _read_json_body()
        raw_groups = body.get("group_qqs")
        if not isinstance(raw_groups, list):
            single = str(body.get("group_qq") or "").strip()
            raw_groups = [single] if single else []
        group_qqs = [str(g).strip() for g in raw_groups if str(g).strip().isdigit()]
        if not group_qqs:
            return error_response("请提供至少一个有效的纯数字群号", status_code=400)

        results: list[dict[str, Any]] = []
        for gc in group_qqs[:30]:
            try:
                fetched = await self.plugin.web_qun.fetch_group_members(gc)
                saved = await self.plugin.store.replace_web_group_members(
                    gc, fetched["members"]
                )
                results.append(
                    {
                        "group_qq": gc,
                        "ok": True,
                        "count": fetched["count"],
                        "saved": saved,
                        "pages": fetched["pages"],
                    }
                )
            except WebQunAuthExpiredError as exc:
                return error_response(str(exc), status_code=401)
            except WebQunError as exc:
                results.append(
                    {
                        "group_qq": gc,
                        "ok": False,
                        "error": str(exc),
                    }
                )
        return json_response(
            {
                "results": results,
                "web_session": self.plugin.web_qun.get_session_status(),
            }
        )

    # ------------------------------------------------------- Menu & Panels

    async def page_menu_get(self):
        appid = str(request.query.get("appid", "")).strip()
        if not appid:
            return error_response("缺少 appid", status_code=400)
        res = await self.plugin.official_client.get_menu(appid)
        return json_response(res.to_dict())

    async def page_menu_save(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        menu = body.get("menu")
        if not appid or not isinstance(menu, dict):
            return error_response("缺少 appid 或合法的 menu JSON 对象", status_code=400)
        res = await self.plugin.official_client.put_menu(appid, menu)
        return json_response(res.to_dict())

    async def page_panels_list(self):
        appid = str(request.query.get("appid", "")).strip()
        scope = str(request.query.get("scope", "group")).strip() or "group"
        cursor = str(request.query.get("cursor", "")).strip()
        limit = _parse_int(request.query.get("limit", 20), 20)
        if not appid:
            return error_response("缺少 appid", status_code=400)
        res = await self.plugin.official_client.list_panels(
            appid, scope=scope, cursor=cursor, limit=limit
        )
        return json_response(res.to_dict())

    async def page_panel_create(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        payload = body.get("payload")
        if not appid or not isinstance(payload, dict):
            return error_response("缺少 appid 或 payload", status_code=400)
        res = await self.plugin.official_client.create_panel(appid, payload)
        return json_response(res.to_dict())

    async def page_panel_update(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        panel_id = str(body.get("panel_id") or "").strip()
        panel = body.get("panel")
        if not appid or not panel_id or not isinstance(panel, dict):
            return error_response("缺少 appid、panel_id 或 panel", status_code=400)
        res = await self.plugin.official_client.update_panel(appid, panel_id, panel)
        return json_response(res.to_dict())

    async def page_panel_delete(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        panel_id = str(body.get("panel_id") or "").strip()
        if not appid or not panel_id:
            return error_response("缺少 appid 或 panel_id", status_code=400)
        res = await self.plugin.official_client.delete_panel(appid, panel_id)
        return json_response(res.to_dict())

    async def page_panel_target(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        panel_id = str(body.get("panel_id") or "").strip()
        op = str(body.get("op") or "").strip()
        if not appid or not panel_id or op not in {"add", "del"}:
            return error_response(
                "参数错误：需要 appid、panel_id 及 op(add/del)", status_code=400
            )
        user_openids = body.get("user_openids")
        group_openids = body.get("group_openids")
        res = await self.plugin.official_client.update_panel_targets(
            appid,
            panel_id,
            op=op,
            user_openids=user_openids if isinstance(user_openids, list) else None,
            group_openids=group_openids if isinstance(group_openids, list) else None,
        )
        return json_response(res.to_dict())

    # --------------------------------------------------------- Diagnostics

    async def page_diagnostics_catalog(self):
        return json_response({"probes": READONLY_DIAGNOSTIC_PROBES})

    async def page_diagnostics_probe(self):
        body = await _read_json_body()
        appid = str(body.get("appid") or "").strip()
        group_openid = str(body.get("group_openid") or "").strip()
        probe_ids = body.get("probe_ids")
        if not appid:
            return error_response("缺少 appid", status_code=400)

        selected = (
            [p for p in READONLY_DIAGNOSTIC_PROBES if p["id"] in set(probe_ids)]
            if isinstance(probe_ids, list) and probe_ids
            else list(READONLY_DIAGNOSTIC_PROBES)
        )
        results: list[dict[str, Any]] = []
        for probe in selected:
            pid = probe["id"]
            if probe["needs_group"] and not group_openid:
                results.append(
                    {
                        "id": pid,
                        "label": probe["label"],
                        "path": probe["path"],
                        "skipped": True,
                        "reason": "未选择目标群 group_openid",
                    }
                )
                continue
            if pid == "bot_me":
                res = await self.plugin.official_client.get_bot_info(appid)
            elif pid == "bot_guilds":
                res = await self.plugin.official_client.get_bot_guilds(appid)
            elif pid == "menu_get":
                res = await self.plugin.official_client.get_menu(appid)
            elif pid == "panels_group":
                res = await self.plugin.official_client.list_panels(
                    appid, scope="group"
                )
            elif pid == "group_info":
                res = await self.plugin.official_client.get_group_info(
                    appid, group_openid
                )
            elif pid == "group_bot_state":
                res = await self.plugin.official_client.get_group_bot_state(
                    appid, group_openid
                )
            elif pid == "group_members":
                res = await self.plugin.official_client.get_group_members(
                    appid, group_openid, fetch_all=False
                )
            elif pid == "group_mute":
                res = await self.plugin.official_client.get_group_mute_setting(
                    appid, group_openid
                )
            elif pid == "group_blacklist":
                res = await self.plugin.official_client.get_group_blacklist(
                    appid, group_openid
                )
            elif pid == "group_join_requests":
                res = await self.plugin.official_client.get_join_requests(
                    appid, group_openid
                )
            elif pid == "join_strategies":
                res = await self.plugin.official_client.list_join_strategies(appid)
            else:
                continue

            results.append(
                {
                    "id": pid,
                    "label": probe["label"],
                    "path": probe["path"],
                    "skipped": False,
                    **res.to_dict(),
                }
            )
        return json_response({"results": results})
