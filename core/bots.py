"""Discovery and routing for AstrBot QQ Official platform adapters."""

from __future__ import annotations

from typing import Any

from .models import BotInstanceInfo
from .storage import MappingStore

OFFICIAL_ADAPTER_NAMES = frozenset({"qq_official", "qq_official_webhook"})


class OfficialBotResolver:
    """Resolve active QQ Official adapters and map between platform_id and AppID."""

    def __init__(self, context: Any, store: MappingStore) -> None:
        self.context = context
        self.store = store

    def iter_live_adapters(self) -> list[tuple[str, str, str, Any]]:
        """Enumerate currently loaded QQ Official platform adapters in AstrBot.

        Returns:
            List of ``(appid, platform_id, adapter_type, adapter_instance)`` tuples.
        """
        platform_mgr = getattr(self.context, "platform_manager", None)
        if platform_mgr is None or not hasattr(platform_mgr, "get_insts"):
            return []
        results: list[tuple[str, str, str, Any]] = []
        for inst in platform_mgr.get_insts() or []:
            meta = (
                inst.meta() if hasattr(inst, "meta") and callable(inst.meta) else None
            )
            adapter_type = str(getattr(meta, "name", "") or "").strip()
            if adapter_type not in OFFICIAL_ADAPTER_NAMES:
                continue
            platform_id = str(getattr(meta, "id", "") or "").strip()
            appid = str(
                getattr(inst, "appid", "")
                or (getattr(inst, "config", {}) or {}).get("appid", "")
                or ""
            ).strip()
            if not appid:
                continue
            results.append((appid, platform_id, adapter_type, inst))
        return results

    def find_adapter(self, target: str) -> tuple[str, str, str, Any] | None:
        """Find a live Official adapter by either ``platform_id`` or ``appid``.

        Args:
            target: AstrBot platform instance ID or Official Bot AppID.

        Returns:
            Tuple of ``(appid, platform_id, adapter_type, adapter_instance)`` or None.
        """
        clean = str(target or "").strip()
        if not clean:
            return None
        live = self.iter_live_adapters()
        for item in live:
            if item[1] == clean:
                return item
        for item in live:
            if item[0] == clean:
                return item
        return None

    async def resolve_appid(self, target: str) -> str | None:
        """Resolve an AppID from a ``platform_id`` or ``appid`` string.

        Checks live adapters first, then falls back to persisted ``bot_registry``
        entries so offline bots can still have their SQLite mappings queried.

        Args:
            target: AstrBot platform instance ID or Official Bot AppID.

        Returns:
            Resolved AppID string, or None when unknown.
        """
        clean = str(target or "").strip()
        if not clean:
            return None
        found = self.find_adapter(clean)
        if found is not None:
            return found[0]
        stored_bots = await self.store.list_bots()
        for bot in stored_bots:
            if bot.appid == clean or bot.platform_id == clean:
                return bot.appid
        return None

    async def sync_and_list_bots(self) -> list[BotInstanceInfo]:
        """Synchronize live adapters into ``bot_registry`` and return merged list.

        Returns:
            Combined list of online and previously registered bots, online first.
        """
        live_by_appid: dict[str, tuple[str, str, Any]] = {}
        for appid, platform_id, adapter_type, inst in self.iter_live_adapters():
            live_by_appid[appid] = (platform_id, adapter_type, inst)
            await self.store.upsert_bot(
                appid,
                platform_id=platform_id,
                adapter_type=adapter_type,
            )

        stored = await self.store.list_bots()
        merged: list[BotInstanceInfo] = []
        for bot in stored:
            live = live_by_appid.get(bot.appid)
            if live is not None:
                bot.online = True
                bot.platform_id = live[0]
                bot.adapter_type = live[1]
            else:
                bot.online = False
            merged.append(bot)

        merged.sort(
            key=lambda item: (0 if item.online else 1, -item.updated_at, item.appid)
        )
        return merged
