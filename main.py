"""AstrBot QQ Official Plus plugin entry point.

Provides:
1. Full QQ Official Bot API v2 client wrapper and cross-plugin ``public_api``;
2. Single-SQLite AppID-isolated OpenID <-> QQ identity mapping and group pairing;
3. Pure-HTTPS qun.qq.com QR login, web member scraping, and automatic group/member matching;
4. Optional verified QQ injection into LLM chat context;
5. AstrBot Plugin View (dashboard) for visual management and API diagnostics.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.platform import MessageType
from astrbot.api.provider import ProviderRequest
from astrbot.api.star import Context, Star, register
from astrbot.core.star.star_tools import StarTools

from .core.bots import OFFICIAL_ADAPTER_NAMES, OfficialBotResolver
from .core.llm_injector import inject_verified_qq_into_llm_request
from .core.models import PluginSettings, load_settings
from .core.official_client import OfficialAPIClient
from .core.page_api import PLUGIN_NAME, QQOfficialPlusPageAPI
from .core.public_api import QQOfficialPlusPublicAPI
from .core.storage import MappingStore
from .core.web_qun import WebQunManager


def _read_plugin_version() -> str:
    """Read plugin version from sibling ``metadata.yaml``."""
    path = Path(__file__).parent / "metadata.yaml"
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("version:"):
                return line.partition(":")[2].strip()
    except OSError:
        pass
    return "0.1.0"


@register(
    PLUGIN_NAME,
    "Railgun19457",
    "QQ 官方机器人 v2 接口封装、身份映射（OpenID ↔ QQ 号）与可视化管理台",
    "0.1.0",
    "https://github.com/Railgun19457/astrbot_plugin_qq_official_plus",
)
class QQOfficialPlusPlugin(Star):
    """QQ Official Bot enhancement and identity mapping plugin."""

    def __init__(self, context: Context, config: AstrBotConfig | None = None) -> None:
        super().__init__(context)
        self.context = context
        self.raw_config = config or {}
        self.settings: PluginSettings = load_settings(self.raw_config)
        self.plugin_version = _read_plugin_version()
        self.data_dir = Path(StarTools.get_data_dir(PLUGIN_NAME))
        self.store = MappingStore(self.data_dir / "qq_official_plus.db")
        self.resolver = OfficialBotResolver(context, self.store)
        self.official_client = OfficialAPIClient(self.resolver, self.settings)
        self.web_qun = WebQunManager(self.settings)
        self.public_api = QQOfficialPlusPublicAPI(self)
        self.page_api = QQOfficialPlusPageAPI(self)
        self.page_api.register()

    async def initialize(self) -> None:
        """Initialize SQLite schema and sync active QQ Official adapters."""
        await self.store.initialize()
        bots = await self.resolver.sync_and_list_bots()
        logger.info(
            "astrbot_plugin_qq_official_plus initialized (db=%s, discovered_bots=%d)",
            self.store.db_path,
            len(bots),
        )

    async def terminate(self) -> None:
        """Release HTTP sessions and SQLite connection on plugin unload."""
        await self.web_qun.close()
        await self.store.close()

    @filter.platform_adapter_type(
        filter.PlatformAdapterType.QQOFFICIAL
        | filter.PlatformAdapterType.QQOFFICIAL_WEBHOOK,
        priority=-100,
    )
    async def observe_official_event(self, event: AstrMessageEvent) -> None:
        """Passively record seen QQ Official groups and member names without replying.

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
        if event.get_message_type() != MessageType.GROUP_MESSAGE:
            return

        platform_id = str(event.get_platform_id() or "").strip()
        appid = await self.resolver.resolve_appid(platform_id)
        if not appid:
            return

        group_openid = str(event.get_group_id() or "").strip()
        if not group_openid:
            return

        try:
            if self.settings.record_groups_from_events:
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
                sender_openid = str(event.get_sender_id() or "").strip()
                if sender_openid:
                    # Prefer separate username and member_nickname from raw botpy payload.
                    raw_username = str(getattr(author, "username", "") or "").strip()
                    raw_card = str(getattr(author, "member_nickname", "") or "").strip()
                    fallback_name = str(event.get_sender_name() or "").strip()
                    observed.append(
                        {
                            "openid": sender_openid,
                            "username": raw_username
                            or ("" if raw_card else fallback_name),
                            "member_nickname": raw_card,
                        }
                    )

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
                        }
                    )

                if observed:
                    await self.store.upsert_observed_members(
                        appid, group_openid, observed, source="event"
                    )
        except Exception as exc:
            logger.debug("Failed to record QQ Official observation: %s", exc)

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
