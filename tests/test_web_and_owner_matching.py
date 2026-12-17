from unittest.mock import AsyncMock

import pytest
from astrbot_plugin_qq_official_plus.core.matcher import match_groups_automatically
from astrbot_plugin_qq_official_plus.core.models import (
    GroupMappingRecord,
    PluginSettings,
)
from astrbot_plugin_qq_official_plus.core.storage import MappingStore
from astrbot_plugin_qq_official_plus.core.web_qun import (
    WebQunError,
    WebQunManager,
    WebQunMemberPermissionError,
)


@pytest.mark.asyncio
async def test_fetch_group_members_uses_qun_info_for_joined_group_and_parses_roles():
    mgr = WebQunManager(PluginSettings())
    mgr._skey = "@testSkey1"
    mgr._auth_http = object()
    mgr._set_group_list(
        [{"group_qq": "123456", "group_name": "Joined", "owner": "10001", "relation": "join"}]
    )
    assert mgr.can_fetch_members("123456")

    mgr._get_qun_info_json = AsyncMock(
        return_value={
            "ec": 0,
            "gMemNum": 3,
            "owner": 10001,
            "adm": [10002],
            "mems": [
                {"u": 10001, "g": 0, "n": "Owner &amp; Co"},
                {"u": 10002, "g": 1, "n": "Admin"},
                {"u": 10003, "g": 0, "n": "Member"},
            ],
            "cards": {"10002": "Card&nbsp;A"},
            "join": {"10001": 1700000001, "10002": 1700000002, "10003": 1700000003},
            "times": {"10001": 1700000100, "10003": 1700000300},
        }
    )

    result = await mgr.fetch_group_members("123456")
    assert result["source"] == "qun_info_members_new"
    assert result["count"] == 3
    assert result["pages"] == 1
    by_uin = {m["uin"]: m for m in result["members"]}
    assert by_uin["10001"]["role"] == 0
    assert by_uin["10001"]["nick"] == "Owner & Co"
    assert by_uin["10001"]["join_time"] == 1700000001
    assert by_uin["10001"]["last_speak_time"] == 1700000100
    assert by_uin["10002"]["role"] == 1
    assert by_uin["10002"]["card"] == "Card A"
    assert by_uin["10003"]["role"] == 2


@pytest.mark.asyncio
async def test_fetch_group_members_falls_back_to_search_and_marks_denied_only_when_both_fail():
    mgr = WebQunManager(PluginSettings())
    mgr._skey = "@testSkey1"
    mgr._auth_http = object()
    mgr._get_qun_info_json = AsyncMock(side_effect=WebQunError("temporary error"))
    mgr._post_qun_form = AsyncMock(side_effect=WebQunMemberPermissionError())

    with pytest.raises(WebQunMemberPermissionError):
        await mgr.fetch_group_members("654321")
    assert not mgr.can_fetch_members("654321")


@pytest.mark.asyncio
async def test_fetch_group_info_all_parses_full_profile_and_tags():
    mgr = WebQunManager(PluginSettings())
    mgr._skey = "@testSkey1"
    mgr._auth_http = type("FakeHttp", (), {"closed": False})()
    mgr._get_qun_info_json = AsyncMock(
        return_value={
            "ec": 0,
            "gc": 123456,
            "gName": "Test&nbsp;Group",
            "gOwner": 10001,
            "gMemNum": 42,
            "gMaxMem": 200,
            "gIntro": "Line1<br>Line2",
            "class": "游戏",
            "tags": [{"tag": "二次元"}, {"tag": "同人"}, "二次元"],
            "gCrtTime": 1600000000,
        }
    )

    res = await mgr.fetch_group_info_all("123456")
    assert res["ok"] is True
    profile = res["profile"]
    assert profile["group_name"] == "Test Group"
    assert profile["owner_qq"] == "10001"
    assert profile["member_count"] == 42
    assert profile["max_member_count"] == 200
    assert profile["intro"] == "Line1\nLine2"
    assert profile["class_text"] == "游戏"
    assert profile["tags"] == ["二次元", "同人"]
    assert profile["create_time"] == 1600000000


@pytest.mark.asyncio
async def test_owner_openid_persists_and_boosts_group_pairing(tmp_path):
    store = MappingStore(tmp_path / "test.db")
    try:
        saved = await store.upsert_group(
            "app1",
            "gid_1",
            group_name="Sample Group",
            owner_openid="owner_oid_1",
            union_group_openid="union_gid_1",
        )
        assert saved.owner_openid == "owner_oid_1"
        assert saved.union_group_openid == "union_gid_1"

        loaded = await store.get_group("app1", "gid_1")
        assert loaded is not None
        assert loaded.owner_openid == "owner_oid_1"
        assert loaded.union_group_openid == "union_gid_1"

        preview = match_groups_automatically(
            [
                GroupMappingRecord(
                    appid="app1",
                    group_openid="gid_1",
                    group_name="Sample Group",
                    owner_openid="owner_oid_1",
                )
            ],
            [
                {
                    "group_qq": "888888",
                    "group_name": "Sample Group",
                    "owner": "10001",
                    "relation": "join",
                }
            ],
            owner_avatar_signals={
                "owner_oid_1": {
                    "10001": {
                        "matched": True,
                        "mismatched": False,
                        "mad": 1.2,
                        "dhash_dist": 0,
                        "is_default": False,
                    }
                }
            },
        )
        assert preview["summary"]["high_confidence"] == 1
        suggestion = preview["suggestions"][0]
        assert suggestion["suggested_group_qq"] == "888888"
        assert suggestion["confidence"] == "verified"
        assert any(c["key"] == "group_owner_avatar" for c in suggestion["checks"])
    finally:
        await store.close()
