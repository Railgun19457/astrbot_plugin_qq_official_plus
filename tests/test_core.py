"""Unit tests for astrbot_plugin_qq_official_plus core logic."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from astrbot.core.message.components import At, Plain
from astrbot.core.platform.message_type import MessageType

from astrbot_plugin_qq_official_plus.core.bots import OfficialBotResolver
from astrbot_plugin_qq_official_plus.core.llm_injector import (
    inject_verified_qq_into_llm_request,
)
from astrbot_plugin_qq_official_plus.core.matcher import (
    match_group_members,
    match_groups_automatically,
)
from astrbot_plugin_qq_official_plus.core.models import (
    GroupMappingRecord,
    PluginSettings,
    load_settings,
)
from astrbot_plugin_qq_official_plus.core.official_client import parse_rfc3339_to_unix
from astrbot_plugin_qq_official_plus.core.storage import MappingStore
from astrbot_plugin_qq_official_plus.core.web_qun import (
    _clean_uin,
    _hash33_qrsig,
    _parse_ptuicb,
    calc_bkn,
)


def test_web_qun_helpers() -> None:
    assert calc_bkn("@123456789") == (
        5381 * (33**10)
        + sum(ord(ch) * (33 ** (9 - i)) for i, ch in enumerate("@123456789"))
    ) & 2147483647
    assert _hash33_qrsig("abc").isdigit()
    assert _clean_uin("o001655889660") == "1655889660"
    assert _clean_uin("invalid") == ""
    parsed = _parse_ptuicb("ptuiCB('66','0','','0','二维码未失效。', '')")
    assert parsed[:2] == ["66", "0"]
    assert parse_rfc3339_to_unix("2025-01-01T00:00:00Z") == 1735689600
    assert parse_rfc3339_to_unix("1735689600000") == 1735689600


def test_storage_isolation_and_confirmed_protection(tmp_path: Path) -> None:
    async def run() -> None:
        store = MappingStore(tmp_path / "test.db")
        await store.initialize()
        try:
            await store.upsert_bot("102796956", platform_id="qq_bot_1", adapter_type="qq_official")
            await store.upsert_bot("1906610449", platform_id="qq_bot_2", adapter_type="qq_official_webhook")

            # Same QQ across two AppIDs has different OpenIDs and must stay isolated.
            await store.upsert_user_mapping(
                "102796956", "OPENID_A1", "1655889660", status="confirmed", source="manual"
            )
            await store.upsert_user_mapping(
                "1906610449", "OPENID_B1", "1655889660", status="confirmed", source="manual"
            )
            await store.upsert_user_mapping(
                "102796956", "OPENID_CAND", "1252196807", status="candidate", source="event_match", confidence=0.96
            )

            assert await store.resolve_confirmed_qq("102796956", "OPENID_A1") == "1655889660"
            assert await store.resolve_confirmed_qq("102796956", "OPENID_CAND") is None
            assert await store.resolve_confirmed_openid("1906610449", "1655889660") == "OPENID_B1"

            # Lower-trust candidate upsert must NOT overwrite confirmed record.
            rec, changed = await store.upsert_user_mapping(
                "102796956",
                "OPENID_A1",
                "999999999",
                status="candidate",
                overwrite_confirmed=False,
            )
            assert not changed
            assert rec.qq == "1655889660"
            assert rec.status == "confirmed"

            # Batch confirm high confidence candidates.
            confirmed_n = await store.confirm_high_confidence_candidates("102796956", min_confidence=0.9)
            assert confirmed_n == 1
            assert await store.resolve_confirmed_qq("102796956", "OPENID_CAND") == "1252196807"
        finally:
            await store.close()

    asyncio.run(run())


def test_member_and_group_matching() -> None:
    observed = [
        {"openid": "OID_1", "username": "Alice", "member_nickname": "A-Card", "joined_at": 1700000000, "member_role": "admin", "source": "official_api"},
        {"openid": "OID_2", "username": "DupName", "member_nickname": "", "joined_at": None, "source": "event"},
        {"openid": "OID_3", "username": "Bob", "member_nickname": "", "joined_at": None, "source": "event"},
    ]
    web = [
        {"uin": "10001", "nick": "Alice", "card": "A-Card", "role": 1, "join_time": 1700000002},
        {"uin": "10002", "nick": "DupName", "card": "", "role": 2, "join_time": 1700000100},
        {"uin": "10003", "nick": "DupName", "card": "", "role": 2, "join_time": 1700000200},
        {"uin": "10004", "nick": "Bob", "card": "", "role": 2, "join_time": 1700000300},
    ]
    preview = match_group_members(
        observed,
        web,
        [],
        tolerance_seconds=5,
        auto_confirm_exact_join_time=True,
    )
    assert preview["summary"]["matched"] == 2
    assert preview["summary"]["conflicts"] == 1
    by_oid = {m["openid"]: m for m in preview["matches"]}
    assert by_oid["OID_1"]["qq"] == "10001"
    assert by_oid["OID_1"]["suggested_status"] == "confirmed"
    assert by_oid["OID_3"]["qq"] == "10004"
    assert by_oid["OID_3"]["suggested_status"] == "candidate"

    # Automatic group matching using bot QQ presence + admin role + group name.
    official_groups = [
        GroupMappingRecord(
            appid="102796956",
            group_openid="G_OID_1",
            group_name="测试主群",
            member_count=3,
            bot_is_admin=True,
        )
    ]
    web_groups = [
        {"group_qq": "223979069", "group_name": "测试主群", "relation": "manage"},
        {"group_qq": "999888777", "group_name": "无关群", "relation": "join"},
    ]
    web_members_by_group = {
        "223979069": [
            {"uin": "3889702509", "nick": "MyOfficialBot", "card": "", "role": 1, "join_time": 1700000000},
            {"uin": "10001", "nick": "Alice", "card": "", "role": 2, "join_time": 1700000002},
            {"uin": "10004", "nick": "Bob", "card": "", "role": 2, "join_time": 1700000300},
        ],
        "999888777": [
            {"uin": "55555", "nick": "Other", "card": "", "role": 2, "join_time": 1700000000},
        ],
    }
    grp_preview = match_groups_automatically(
        official_groups,
        web_groups,
        bot_qq="3889702509",
        bot_name="MyOfficialBot",
        web_members_by_group=web_members_by_group,
        observed_by_group={"G_OID_1": observed},
    )
    assert len(grp_preview["suggestions"]) == 1
    top = grp_preview["suggestions"][0]
    assert top["suggested_group_qq"] == "223979069"
    assert top["confidence"] == "high"
    assert any("Bot QQ" in reason for reason in top["reasons"])
    assert any("管理员身份一致" in reason for reason in top["reasons"])


def test_llm_injection_and_temp_flag(tmp_path: Path) -> None:
    async def run() -> None:
        store = MappingStore(tmp_path / "llm.db")
        await store.initialize()
        try:
            await store.upsert_bot("102796956", platform_id="qq_main", adapter_type="qq_official")
            await store.upsert_group("102796956", "G_OID_1", group_qq="223979069", group_name="Test")
            await store.upsert_user_mapping("102796956", "U_CONFIRMED", "1655889660", status="confirmed")
            await store.upsert_user_mapping("102796956", "U_CAND", "1252196807", status="candidate")
            await store.upsert_user_mapping("102796956", "U_MENTION", "88888888", status="confirmed")

            fake_ctx = SimpleNamespace(
                platform_manager=SimpleNamespace(get_insts=lambda: []),
                get_config=lambda umo=None: {"provider_settings": {"identifier": True}},
            )
            resolver = OfficialBotResolver(fake_ctx, store)
            settings: PluginSettings = load_settings(
                {
                    "llm_inject": {
                        "mode": "follow_identifier",
                        "temp_only": True,
                        "include_group_qq": True,
                        "include_mentions": True,
                    }
                }
            )

            class FakeEvent:
                unified_msg_origin = "qq_main:GroupMessage:G_OID_1"

                def get_platform_name(self) -> str:
                    return "qq_official"

                def get_platform_id(self) -> str:
                    return "qq_main"

                def get_message_type(self) -> MessageType:
                    return MessageType.GROUP_MESSAGE

                def get_group_id(self) -> str:
                    return "G_OID_1"

                def get_sender_id(self) -> str:
                    return "U_CONFIRMED"

                def get_self_id(self) -> str:
                    return "BOT_SELF"

                def get_messages(self) -> list[Any]:
                    return [At(qq="U_MENTION", name="Friend"), Plain("hello")]

            req = SimpleNamespace(extra_user_content_parts=[])
            await inject_verified_qq_into_llm_request(
                fake_ctx, resolver, store, settings, FakeEvent(), req
            )
            assert len(req.extra_user_content_parts) == 1
            part = req.extra_user_content_parts[0]
            assert "1655889660" in part.text
            assert "223979069" in part.text
            assert "88888888" in part.text
            assert part._no_save is True
        finally:
            await store.close()

    asyncio.run(run())


def test_page_api_with_real_plugin_request(tmp_path: Path) -> None:
    import json

    from starlette.datastructures import Headers, QueryParams

    from astrbot.api.web import PluginRequest, bind_request_context
    from astrbot_plugin_qq_official_plus.core.official_client import OfficialAPIClient
    from astrbot_plugin_qq_official_plus.core.page_api import QQOfficialPlusPageAPI
    from astrbot_plugin_qq_official_plus.core.public_api import QQOfficialPlusPublicAPI
    from astrbot_plugin_qq_official_plus.core.web_qun import WebQunManager

    class FakeStarletteRequest:
        def __init__(
            self,
            method: str = "GET",
            query: dict[str, str] | None = None,
            body_json: dict[str, Any] | None = None,
        ) -> None:
            self.method = method
            self.url = SimpleNamespace(path="/api/plug/test")
            self.headers = Headers({})
            self.cookies: dict[str, str] = {}
            self.client = SimpleNamespace(host="127.0.0.1")
            self.query_params = QueryParams(query or {})
            self._body_json = body_json

        async def json(self) -> Any:
            return self._body_json

    async def run() -> None:
        store = MappingStore(tmp_path / "page.db")
        await store.initialize()
        settings = load_settings({})
        fake_adapter = SimpleNamespace(
            appid="102796956",
            meta=lambda: SimpleNamespace(name="qq_official", id="qq_main"),
        )
        fake_ctx = SimpleNamespace(
            platform_manager=SimpleNamespace(get_insts=lambda: [fake_adapter])
        )
        resolver = OfficialBotResolver(fake_ctx, store)
        web_qun = WebQunManager(settings)
        plugin = SimpleNamespace(
            plugin_version="0.1.0",
            settings=settings,
            store=store,
            resolver=resolver,
            official_client=OfficialAPIClient(resolver, settings),
            web_qun=web_qun,
        )
        plugin.public_api = QQOfficialPlusPublicAPI(plugin)
        api = QQOfficialPlusPageAPI(plugin)

        try:
            with bind_request_context(PluginRequest(FakeStarletteRequest("GET"))):
                resp = await api.page_state()
                assert resp.status_code == 200
                state = json.loads(resp.body)
                assert state["default_appid"] == "102796956"

            with bind_request_context(
                PluginRequest(
                    FakeStarletteRequest(
                        "GET", {"appid": "102796956", "status": "all", "page": "1"}
                    )
                )
            ):
                resp = await api.page_mappings()
                assert resp.status_code == 200
                assert json.loads(resp.body)["total"] == 0

            # Missing appid must cleanly return 400 via error_response(..., status_code=400).
            with bind_request_context(PluginRequest(FakeStarletteRequest("GET"))):
                resp = await api.page_mappings()
                assert resp.status_code == 400

            with bind_request_context(
                PluginRequest(
                    FakeStarletteRequest(
                        "POST",
                        body_json={
                            "appid": "102796956",
                            "openid": "OID_TEST",
                            "qq": "1655889660",
                        },
                    )
                )
            ):
                resp = await api.page_mapping_upsert()
                assert resp.status_code == 200
                assert json.loads(resp.body)["item"]["qq"] == "1655889660"

            with bind_request_context(
                PluginRequest(FakeStarletteRequest("GET", {"appid": "102796956"}))
            ):
                resp = await api.page_groups()
                assert resp.status_code == 200
                resp2 = await api.page_bot_overview()
                assert resp2.status_code == 200
        finally:
            await web_qun.close()
            await store.close()

    asyncio.run(run())
