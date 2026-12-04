"""Cross-plugin public API facade for astrbot_plugin_qq_official_plus."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .models import BotInstanceInfo, OfficialAPIResult, UserMappingRecord


class QQOfficialPlusPublicAPI:
    """Programmatic API exposed on ``plugin.public_api`` for other AstrBot plugins.

    Consumers should obtain this object dynamically via
    ``context.get_registered_star("astrbot_plugin_qq_official_plus").star_cls.public_api``
    so plugin hot-reloads never leave stale references.
    """

    API_VERSION = "1.0.0"

    def __init__(self, plugin: Any) -> None:
        self._plugin = plugin

    # ------------------------------------------------------ Instance routing

    async def list_official_bots(self) -> list[BotInstanceInfo]:
        """List all discovered online and persisted QQ Official bot instances.

        Returns:
            List of ``BotInstanceInfo`` objects.
        """
        return await self._plugin.resolver.sync_and_list_bots()

    async def resolve_appid(self, target: str) -> str | None:
        """Resolve Official Bot AppID from a ``platform_id`` or ``appid``.

        Args:
            target: AstrBot platform instance ID or Official Bot AppID.

        Returns:
            AppID string, or None when unrecognized.
        """
        return await self._plugin.resolver.resolve_appid(target)

    # ------------------------------------------------------ Identity mapping

    async def resolve_qq(self, target: str, openid: str) -> str | None:
        """Resolve a strictly confirmed numeric QQ number for an OpenID.

        Args:
            target: AstrBot ``platform_id`` or Official Bot ``appid``.
            openid: User ``member_openid`` or ``user_openid``.

        Returns:
            Confirmed numeric QQ string, or None when unmapped or unconfirmed.
        """
        appid = await self._plugin.resolver.resolve_appid(target)
        if not appid or not str(openid or "").strip():
            return None
        return await self._plugin.store.resolve_confirmed_qq(appid, openid)

    async def resolve_openid(self, target: str, qq: str) -> str | None:
        """Reverse-resolve a strictly confirmed OpenID from a numeric QQ number.

        Args:
            target: AstrBot ``platform_id`` or Official Bot ``appid``.
            qq: Numeric QQ string.

        Returns:
            Confirmed OpenID string, or None.
        """
        appid = await self._plugin.resolver.resolve_appid(target)
        if not appid or not str(qq or "").strip():
            return None
        return await self._plugin.store.resolve_confirmed_openid(appid, qq)

    async def batch_resolve_qq(
        self, target: str, openids: Iterable[str]
    ) -> dict[str, str]:
        """Batch-resolve strictly confirmed QQ numbers for multiple OpenIDs.

        Args:
            target: AstrBot ``platform_id`` or Official Bot ``appid``.
            openids: OpenIDs to resolve.

        Returns:
            Dictionary mapping ``openid -> confirmed_qq``.
        """
        appid = await self._plugin.resolver.resolve_appid(target)
        if not appid:
            return {}
        return await self._plugin.store.batch_resolve_confirmed_qq(appid, openids)

    async def resolve_group_qq(self, target: str, group_openid: str) -> str | None:
        """Resolve paired numeric QQ group number from ``group_openid``.

        Args:
            target: AstrBot ``platform_id`` or Official Bot ``appid``.
            group_openid: Target group OpenID.

        Returns:
            Numeric QQ group string, or None.
        """
        appid = await self._plugin.resolver.resolve_appid(target)
        if not appid or not str(group_openid or "").strip():
            return None
        return await self._plugin.store.resolve_group_qq(appid, group_openid)

    async def resolve_group_openid(self, target: str, group_qq: str) -> str | None:
        """Resolve ``group_openid`` from paired numeric QQ group number.

        Args:
            target: AstrBot ``platform_id`` or Official Bot ``appid``.
            group_qq: Numeric QQ group number.

        Returns:
            Group OpenID string, or None.
        """
        appid = await self._plugin.resolver.resolve_appid(target)
        if not appid or not str(group_qq or "").strip():
            return None
        return await self._plugin.store.resolve_group_openid(appid, group_qq)

    async def get_mapping(self, target: str, openid: str) -> UserMappingRecord | None:
        """Fetch full mapping record including candidate status and provenance.

        Args:
            target: AstrBot ``platform_id`` or Official Bot ``appid``.
            openid: Target user OpenID.

        Returns:
            ``UserMappingRecord`` or None.
        """
        appid = await self._plugin.resolver.resolve_appid(target)
        if not appid or not str(openid or "").strip():
            return None
        return await self._plugin.store.get_user_mapping(appid, openid)

    async def upsert_mapping(
        self,
        target: str,
        openid: str,
        qq: str,
        *,
        confirmed: bool = True,
        source: str = "plugin",
        remark: str = "",
        overwrite_confirmed: bool = True,
    ) -> OfficialAPIResult:
        """Create or update an OpenID-to-QQ mapping from a trusted plugin.

        Args:
            target: AstrBot ``platform_id`` or Official Bot ``appid``.
            openid: Target user OpenID.
            qq: Numeric QQ number.
            confirmed: True to mark ``confirmed``, False for ``candidate``.
            source: Provenance label identifying the calling plugin.
            remark: Optional operator remark.
            overwrite_confirmed: Whether to allow updating an existing confirmed entry.

        Returns:
            ``OfficialAPIResult`` containing the saved mapping dict on success.
        """
        appid = await self._plugin.resolver.resolve_appid(target)
        if not appid:
            return OfficialAPIResult(
                ok=False,
                code="platform_not_found",
                message=f"Unknown Official Bot target: {target}",
            )
        clean_openid = str(openid or "").strip()
        clean_qq = str(qq or "").strip()
        if not clean_openid or not clean_qq.isdigit():
            return OfficialAPIResult(
                ok=False,
                code="invalid_param",
                message="Both openid and numeric qq are required.",
            )
        record, changed = await self._plugin.store.upsert_user_mapping(
            appid,
            clean_openid,
            clean_qq,
            status="confirmed" if confirmed else "candidate",
            source=source,
            confidence=1.0 if confirmed else 0.5,
            remark=remark,
            overwrite_confirmed=overwrite_confirmed,
        )
        return OfficialAPIResult(
            ok=True,
            code="ok",
            message="ok" if changed else "unchanged",
            data=record.to_dict(),
        )

    # --------------------------------------------------------- Bot & Profile

    async def get_bot_info(self, target: str) -> OfficialAPIResult:
        """Fetch Official Bot profile via ``GET /users/@me``."""
        return await self._plugin.official_client.get_bot_info(target)

    async def get_bot_guilds(
        self,
        target: str,
        *,
        before: str = "",
        after: str = "",
        limit: int = 100,
    ) -> OfficialAPIResult:
        """Fetch Official Bot guild list via ``GET /users/@me/guilds``."""
        return await self._plugin.official_client.get_bot_guilds(
            target, before=before, after=after, limit=limit
        )

    async def get_user_info(self, target: str, user_openid: str) -> OfficialAPIResult:
        """Fetch user basic info via ``GET /v2/users/{user_openid}/info``."""
        return await self._plugin.official_client.get_user_info(target, user_openid)

    # ------------------------------------------------------ Group management

    async def get_group_info(self, target: str, group_openid: str) -> OfficialAPIResult:
        """Fetch group metadata via ``GET /v2/groups/{group_openid}/info``."""
        return await self._plugin.official_client.get_group_info(target, group_openid)

    async def get_group_bot_state(
        self, target: str, group_openid: str
    ) -> OfficialAPIResult:
        """Fetch bot state in a group via ``GET /v2/groups/{group_openid}/bot_state``."""
        return await self._plugin.official_client.get_group_bot_state(
            target, group_openid
        )

    async def get_group_members(
        self,
        target: str,
        group_openid: str,
        *,
        cursor: str = "",
        fetch_all: bool = False,
    ) -> OfficialAPIResult:
        """Fetch group members via ``GET /v2/groups/{group_openid}/members``."""
        return await self._plugin.official_client.get_group_members(
            target, group_openid, cursor=cursor, fetch_all=fetch_all
        )

    async def get_group_member(
        self, target: str, group_openid: str, member_openid: str
    ) -> OfficialAPIResult:
        """Fetch one member via ``GET /v2/groups/{group_openid}/members/{member_openid}``."""
        return await self._plugin.official_client.get_group_member(
            target, group_openid, member_openid
        )

    async def get_group_mute_setting(
        self, target: str, group_openid: str
    ) -> OfficialAPIResult:
        """Query group mute setting."""
        return await self._plugin.official_client.get_group_mute_setting(
            target, group_openid
        )

    async def set_group_member_mute(
        self,
        target: str,
        group_openid: str,
        members: list[dict[str, Any]],
    ) -> OfficialAPIResult:
        """Set or remove group member mutes."""
        return await self._plugin.official_client.set_group_member_mute(
            target, group_openid, members
        )

    async def batch_remove_group_members(
        self,
        target: str,
        group_openid: str,
        member_openids: list[str],
    ) -> OfficialAPIResult:
        """Batch remove up to 20 group members."""
        return await self._plugin.official_client.batch_remove_group_members(
            target, group_openid, member_openids
        )

    async def get_group_blacklist(
        self,
        target: str,
        group_openid: str,
        *,
        cursor: str = "",
        limit: int = 20,
    ) -> OfficialAPIResult:
        """Query group blacklist."""
        return await self._plugin.official_client.get_group_blacklist(
            target, group_openid, cursor=cursor, limit=limit
        )

    async def modify_group_blacklist(
        self,
        target: str,
        group_openid: str,
        *,
        op: str,
        member_openids: list[str],
    ) -> OfficialAPIResult:
        """Add or remove members from group blacklist."""
        return await self._plugin.official_client.modify_group_blacklist(
            target, group_openid, op=op, member_openids=member_openids
        )

    async def get_join_requests(
        self,
        target: str,
        group_openid: str,
        *,
        cursor: str = "",
        limit: int = 20,
    ) -> OfficialAPIResult:
        """List pending group join requests."""
        return await self._plugin.official_client.get_join_requests(
            target, group_openid, cursor=cursor, limit=limit
        )

    async def approve_join_request(
        self,
        target: str,
        group_openid: str,
        member_openid: str,
        *,
        op: str,
        join_request_id: str = "",
        reject_reason: str = "",
        add_to_member_blacklist: bool = False,
    ) -> OfficialAPIResult:
        """Approve or decline one group join request."""
        return await self._plugin.official_client.approve_join_request(
            target,
            group_openid,
            member_openid,
            op=op,
            join_request_id=join_request_id,
            reject_reason=reject_reason,
            add_to_member_blacklist=add_to_member_blacklist,
        )

    # ---------------------------------------------- Join approval strategies

    async def list_join_strategies(
        self, target: str, *, cursor: str = "", limit: int = 20
    ) -> OfficialAPIResult:
        """List auto-approval strategies."""
        return await self._plugin.official_client.list_join_strategies(
            target, cursor=cursor, limit=limit
        )

    async def create_join_strategy(
        self, target: str, payload: dict[str, Any]
    ) -> OfficialAPIResult:
        """Create an auto-approval strategy."""
        return await self._plugin.official_client.create_join_strategy(target, payload)

    async def update_join_strategy(
        self, target: str, strategy_id: str, payload: dict[str, Any]
    ) -> OfficialAPIResult:
        """Update an auto-approval strategy."""
        return await self._plugin.official_client.update_join_strategy(
            target, strategy_id, payload
        )

    async def delete_join_strategy(
        self, target: str, strategy_id: str
    ) -> OfficialAPIResult:
        """Delete an auto-approval strategy."""
        return await self._plugin.official_client.delete_join_strategy(
            target, strategy_id
        )

    async def execute_join_strategy(
        self, target: str, strategy_id: str
    ) -> OfficialAPIResult:
        """Execute an auto-approval strategy immediately."""
        return await self._plugin.official_client.execute_join_strategy(
            target, strategy_id
        )

    async def modify_join_strategy_whitelist(
        self,
        target: str,
        strategy_id: str,
        *,
        op: str,
        whitelist_users: list[str],
    ) -> OfficialAPIResult:
        """Add or remove whitelist QQ numbers on an auto-approval strategy."""
        return await self._plugin.official_client.modify_join_strategy_whitelist(
            target, strategy_id, op=op, whitelist_users=whitelist_users
        )

    # ---------------------------------------------------------- Menu & Panel

    async def get_menu(self, target: str) -> OfficialAPIResult:
        """Fetch global C2C custom menu."""
        return await self._plugin.official_client.get_menu(target)

    async def put_menu(self, target: str, menu: dict[str, Any]) -> OfficialAPIResult:
        """Replace global C2C custom menu."""
        return await self._plugin.official_client.put_menu(target, menu)

    async def list_panels(
        self, target: str, *, scope: str, cursor: str = "", limit: int = 20
    ) -> OfficialAPIResult:
        """List command panels for one scope."""
        return await self._plugin.official_client.list_panels(
            target, scope=scope, cursor=cursor, limit=limit
        )

    async def create_panel(
        self, target: str, payload: dict[str, Any]
    ) -> OfficialAPIResult:
        """Create a command panel."""
        return await self._plugin.official_client.create_panel(target, payload)

    async def get_panel(self, target: str, panel_id: str) -> OfficialAPIResult:
        """Fetch command panel detail."""
        return await self._plugin.official_client.get_panel(target, panel_id)

    async def update_panel(
        self, target: str, panel_id: str, panel: dict[str, Any]
    ) -> OfficialAPIResult:
        """Update command panel content."""
        return await self._plugin.official_client.update_panel(target, panel_id, panel)

    async def delete_panel(self, target: str, panel_id: str) -> OfficialAPIResult:
        """Delete a command panel."""
        return await self._plugin.official_client.delete_panel(target, panel_id)

    async def update_panel_targets(
        self,
        target: str,
        panel_id: str,
        *,
        op: str,
        user_openids: list[str] | None = None,
        group_openids: list[str] | None = None,
    ) -> OfficialAPIResult:
        """Add or remove panel target openids."""
        return await self._plugin.official_client.update_panel_targets(
            target,
            panel_id,
            op=op,
            user_openids=user_openids,
            group_openids=group_openids,
        )

    # -------------------------------------------------------- Raw passthrough

    async def request(
        self,
        target: str,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> OfficialAPIResult:
        """Send a raw authenticated QQ Official API v2 request."""
        return await self._plugin.official_client.request(
            target, method, path, params=params, json_body=json_body
        )
