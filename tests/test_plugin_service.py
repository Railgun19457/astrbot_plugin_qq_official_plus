import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from astrbot.api.star import ServiceUnavailableError
from astrbot.core.star.plugin_service import PluginServiceRegistry
from astrbot.core.star.star import StarMetadata
from astrbot.core.utils.plugin_scope import plugin_scope
from astrbot_plugin_qq_official_plus.core.bots import OfficialBotResolver
from astrbot_plugin_qq_official_plus.core.models import OfficialAPIResult
from astrbot_plugin_qq_official_plus.core.storage import MappingStore
from astrbot_plugin_qq_official_plus.main import QQOfficialPlusPlugin

PLUGIN_ID = "railgun19457/astrbot_plugin_qq_official_plus"
SERVICE_ID = "qq-official-api"


@pytest.mark.asyncio
async def test_service_publishes_serializable_results_and_invalidates_on_unload(
    tmp_path,
):
    registry = PluginServiceRegistry()
    metadata = StarMetadata(
        name="astrbot_plugin_qq_official_plus", author="Railgun19457"
    )
    plugin = object.__new__(QQOfficialPlusPlugin)
    plugin.context = SimpleNamespace(service=registry)
    plugin.store = MappingStore(tmp_path / "mappings.db")
    plugin.resolver = OfficialBotResolver(plugin.context, plugin.store)
    plugin.web_qun = SimpleNamespace(restore_session=AsyncMock(return_value=False))
    upstream_error = OfficialAPIResult(
        ok=False,
        code="no_permission",
        data={"message": "Forbidden"},
        http_status=403,
        qq_code=40184001,
        trace_id="trace",
    )
    plugin.official_client = SimpleNamespace(
        get_group_info=AsyncMock(return_value=upstream_error)
    )

    try:
        with plugin_scope(metadata.plugin_id), registry._lifecycle(metadata):
            await plugin.initialize()
            assert not registry.probe(PLUGIN_ID, SERVICE_ID)
        await plugin.store.upsert_bot("appid", platform_id="platform")
        service = await registry.require(PLUGIN_ID, SERVICE_ID, timeout=0)

        bots = await service.list_official_bots()
        assert bots[0]["appid"] == "appid"
        assert bots[0]["platform_id"] == "platform"
        assert await service.get_mapping("platform", "openid") is None
        saved = await service.upsert_mapping(
            "platform", "openid", "10001", source="manual"
        )
        mapping = await service.get_mapping("appid", "openid")
        assert saved["ok"] and saved["data"] == mapping
        assert mapping["qq"] == "10001"
        assert mapping["status"] == "confirmed"
        assert mapping["source"] == "manual"

        reply = await service.get_group_info("platform", "group")
        assert reply == upstream_error.to_dict()
        plugin.official_client.get_group_info.assert_awaited_once_with(
            "platform", "group"
        )
        assert json.loads(json.dumps([bots, saved, mapping, reply])) == [
            bots,
            saved,
            mapping,
            reply,
        ]

        registry._remove(metadata)
        with pytest.raises(ServiceUnavailableError):
            await service.get_mapping("platform", "openid")
    finally:
        await plugin.store.close()
