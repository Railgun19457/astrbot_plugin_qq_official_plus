"""Implement the QQ Official Plus plugin service using the existing bot client and store."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..service_protocol import QQOfficialService
from .models import (
    BotInstanceData,
    OfficialAPIResponse,
    OfficialAPIResult,
    UserMappingData,
)

if TYPE_CHECKING:
    from .bots import OfficialBotResolver
    from .official_client import OfficialAPIClient
    from .storage import MappingStore


class QQOfficialServiceImpl(QQOfficialService):
    def __init__(
        self,
        resolver: OfficialBotResolver,
        store: MappingStore,
        client: OfficialAPIClient,
    ) -> None:
        self._resolver = resolver
        self._store = store
        self._client = client

    async def list_official_bots(self) -> list[BotInstanceData]:
        bots = await self._resolver.sync_and_list_bots()
        return [bot.to_dict() for bot in bots]

    async def resolve_appid(self, target: str) -> str | None:
        return await self._resolver.resolve_appid(target)

    async def resolve_qq(self, target: str, openid: str) -> str | None:
        appid = await self._resolver.resolve_appid(target)
        if not appid or not str(openid or "").strip():
            return None
        return await self._store.resolve_confirmed_qq(appid, openid)

    async def resolve_openid(self, target: str, qq: str) -> str | None:
        appid = await self._resolver.resolve_appid(target)
        if not appid or not str(qq or "").strip():
            return None
        return await self._store.resolve_confirmed_openid(appid, qq)

    async def batch_resolve_qq(self, target: str, openids: list[str]) -> dict[str, str]:
        appid = await self._resolver.resolve_appid(target)
        if not appid:
            return {}
        return await self._store.batch_resolve_confirmed_qq(appid, openids)

    async def resolve_group_qq(self, target: str, group_openid: str) -> str | None:
        appid = await self._resolver.resolve_appid(target)
        if not appid or not str(group_openid or "").strip():
            return None
        return await self._store.resolve_group_qq(appid, group_openid)

    async def resolve_group_openid(self, target: str, group_qq: str) -> str | None:
        appid = await self._resolver.resolve_appid(target)
        if not appid or not str(group_qq or "").strip():
            return None
        return await self._store.resolve_group_openid(appid, group_qq)

    async def get_mapping(self, target: str, openid: str) -> UserMappingData | None:
        appid = await self._resolver.resolve_appid(target)
        if not appid or not str(openid or "").strip():
            return None
        record = await self._store.get_user_mapping(appid, openid)
        return record.to_dict() if record is not None else None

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
    ) -> OfficialAPIResponse:
        appid = await self._resolver.resolve_appid(target)
        if not appid:
            return OfficialAPIResult(
                ok=False,
                code="platform_not_found",
                message=f"Unknown Official Bot target: {target}",
            ).to_dict()
        clean_openid = str(openid or "").strip()
        clean_qq = str(qq or "").strip()
        if not clean_openid or not clean_qq.isdigit():
            return OfficialAPIResult(
                ok=False,
                code="invalid_param",
                message="Both openid and numeric qq are required.",
            ).to_dict()
        record, changed = await self._store.upsert_user_mapping(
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
        ).to_dict()

    async def get_bot_info(self, target: str) -> OfficialAPIResponse:
        result = await self._client.get_bot_info(target)
        return result.to_dict()

    async def get_bot_guilds(
        self,
        target: str,
        *,
        before: str = "",
        after: str = "",
        limit: int = 100,
    ) -> OfficialAPIResponse:
        result = await self._client.get_bot_guilds(
            target, before=before, after=after, limit=limit
        )
        return result.to_dict()

    async def get_user_info(self, target: str, user_openid: str) -> OfficialAPIResponse:
        result = await self._client.get_user_info(target, user_openid)
        return result.to_dict()

    async def get_group_info(
        self, target: str, group_openid: str
    ) -> OfficialAPIResponse:
        result = await self._client.get_group_info(target, group_openid)
        return result.to_dict()

    async def get_group_bot_state(
        self, target: str, group_openid: str
    ) -> OfficialAPIResponse:
        result = await self._client.get_group_bot_state(target, group_openid)
        return result.to_dict()

    async def get_group_members(
        self,
        target: str,
        group_openid: str,
        *,
        cursor: str = "",
        fetch_all: bool = False,
    ) -> OfficialAPIResponse:
        result = await self._client.get_group_members(
            target, group_openid, cursor=cursor, fetch_all=fetch_all
        )
        return result.to_dict()

    async def get_group_member(
        self, target: str, group_openid: str, member_openid: str
    ) -> OfficialAPIResponse:
        result = await self._client.get_group_member(
            target, group_openid, member_openid
        )
        return result.to_dict()

    async def get_group_mute_setting(
        self, target: str, group_openid: str
    ) -> OfficialAPIResponse:
        result = await self._client.get_group_mute_setting(target, group_openid)
        return result.to_dict()

    async def set_group_member_mute(
        self,
        target: str,
        group_openid: str,
        members: list[dict[str, Any]],
    ) -> OfficialAPIResponse:
        result = await self._client.set_group_member_mute(target, group_openid, members)
        return result.to_dict()

    async def batch_remove_group_members(
        self,
        target: str,
        group_openid: str,
        member_openids: list[str],
    ) -> OfficialAPIResponse:
        result = await self._client.batch_remove_group_members(
            target, group_openid, member_openids
        )
        return result.to_dict()

    async def get_group_blacklist(
        self,
        target: str,
        group_openid: str,
        *,
        cursor: str = "",
        limit: int = 20,
    ) -> OfficialAPIResponse:
        result = await self._client.get_group_blacklist(
            target, group_openid, cursor=cursor, limit=limit
        )
        return result.to_dict()

    async def modify_group_blacklist(
        self,
        target: str,
        group_openid: str,
        *,
        op: str,
        member_openids: list[str],
    ) -> OfficialAPIResponse:
        result = await self._client.modify_group_blacklist(
            target, group_openid, op=op, member_openids=member_openids
        )
        return result.to_dict()

    async def get_join_requests(
        self,
        target: str,
        group_openid: str,
        *,
        cursor: str = "",
        limit: int = 20,
    ) -> OfficialAPIResponse:
        result = await self._client.get_join_requests(
            target, group_openid, cursor=cursor, limit=limit
        )
        return result.to_dict()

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
    ) -> OfficialAPIResponse:
        result = await self._client.approve_join_request(
            target,
            group_openid,
            member_openid,
            op=op,
            join_request_id=join_request_id,
            reject_reason=reject_reason,
            add_to_member_blacklist=add_to_member_blacklist,
        )
        return result.to_dict()

    async def list_join_strategies(
        self, target: str, *, cursor: str = "", limit: int = 20
    ) -> OfficialAPIResponse:
        result = await self._client.list_join_strategies(
            target, cursor=cursor, limit=limit
        )
        return result.to_dict()

    async def create_join_strategy(
        self, target: str, payload: dict[str, Any]
    ) -> OfficialAPIResponse:
        result = await self._client.create_join_strategy(target, payload)
        return result.to_dict()

    async def update_join_strategy(
        self, target: str, strategy_id: str, payload: dict[str, Any]
    ) -> OfficialAPIResponse:
        result = await self._client.update_join_strategy(target, strategy_id, payload)
        return result.to_dict()

    async def delete_join_strategy(
        self, target: str, strategy_id: str
    ) -> OfficialAPIResponse:
        result = await self._client.delete_join_strategy(target, strategy_id)
        return result.to_dict()

    async def execute_join_strategy(
        self, target: str, strategy_id: str
    ) -> OfficialAPIResponse:
        result = await self._client.execute_join_strategy(target, strategy_id)
        return result.to_dict()

    async def modify_join_strategy_whitelist(
        self,
        target: str,
        strategy_id: str,
        *,
        op: str,
        whitelist_users: list[str],
    ) -> OfficialAPIResponse:
        result = await self._client.modify_join_strategy_whitelist(
            target, strategy_id, op=op, whitelist_users=whitelist_users
        )
        return result.to_dict()

    async def get_menu(self, target: str) -> OfficialAPIResponse:
        result = await self._client.get_menu(target)
        return result.to_dict()

    async def put_menu(self, target: str, menu: dict[str, Any]) -> OfficialAPIResponse:
        result = await self._client.put_menu(target, menu)
        return result.to_dict()

    async def list_panels(
        self, target: str, *, scope: str, cursor: str = "", limit: int = 20
    ) -> OfficialAPIResponse:
        result = await self._client.list_panels(
            target, scope=scope, cursor=cursor, limit=limit
        )
        return result.to_dict()

    async def create_panel(
        self, target: str, payload: dict[str, Any]
    ) -> OfficialAPIResponse:
        result = await self._client.create_panel(target, payload)
        return result.to_dict()

    async def get_panel(self, target: str, panel_id: str) -> OfficialAPIResponse:
        result = await self._client.get_panel(target, panel_id)
        return result.to_dict()

    async def update_panel(
        self, target: str, panel_id: str, panel: dict[str, Any]
    ) -> OfficialAPIResponse:
        result = await self._client.update_panel(target, panel_id, panel)
        return result.to_dict()

    async def delete_panel(self, target: str, panel_id: str) -> OfficialAPIResponse:
        result = await self._client.delete_panel(target, panel_id)
        return result.to_dict()

    async def update_panel_targets(
        self,
        target: str,
        panel_id: str,
        *,
        op: str,
        user_openids: list[str] | None = None,
        group_openids: list[str] | None = None,
    ) -> OfficialAPIResponse:
        result = await self._client.update_panel_targets(
            target,
            panel_id,
            op=op,
            user_openids=user_openids,
            group_openids=group_openids,
        )
        return result.to_dict()

    async def get_group_announces(
        self,
        target: str,
        group_openid: str,
        *,
        cursor: str = "",
        limit: int = 10,
    ) -> OfficialAPIResponse:
        result = await self._client.get_group_announces(
            target, group_openid, cursor=cursor, limit=limit
        )
        return result.to_dict()

    async def recall_group_message(
        self, target: str, group_openid: str, message_id: str
    ) -> OfficialAPIResponse:
        result = await self._client.recall_group_message(
            target, group_openid, message_id
        )
        return result.to_dict()

    async def recall_c2c_message(
        self, target: str, user_openid: str, message_id: str
    ) -> OfficialAPIResponse:
        result = await self._client.recall_c2c_message(target, user_openid, message_id)
        return result.to_dict()

    async def send_c2c_stream_message(
        self, target: str, user_openid: str, payload: dict[str, Any]
    ) -> OfficialAPIResponse:
        result = await self._client.send_c2c_stream_message(
            target, user_openid, payload
        )
        return result.to_dict()

    async def generate_url_link(
        self, target: str, *, callback_data: str = ""
    ) -> OfficialAPIResponse:
        result = await self._client.generate_url_link(
            target, callback_data=callback_data
        )
        return result.to_dict()

    async def list_media_images(
        self, target: str, *, cursor: str = "", limit: int = 20
    ) -> OfficialAPIResponse:
        result = await self._client.list_media_images(
            target, cursor=cursor, limit=limit
        )
        return result.to_dict()

    async def prepare_media_image(
        self, target: str, payload: dict[str, Any]
    ) -> OfficialAPIResponse:
        result = await self._client.prepare_media_image(target, payload)
        return result.to_dict()

    async def complete_media_image(
        self, target: str, payload: dict[str, Any]
    ) -> OfficialAPIResponse:
        result = await self._client.complete_media_image(target, payload)
        return result.to_dict()

    async def delete_media_image(
        self, target: str, image_id: str
    ) -> OfficialAPIResponse:
        result = await self._client.delete_media_image(target, image_id)
        return result.to_dict()

    async def request(
        self,
        target: str,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> OfficialAPIResponse:
        result = await self._client.request(
            target, method, path, params=params, json_body=json_body
        )
        return result.to_dict()
