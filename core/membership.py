"""Per-connection QQ v2 membership subscriptions for AstrBot's botpy adapters."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import Any

from astrbot.api import logger

from .bots import OfficialBotResolver

GROUP_MEMBER_EVENT = 1 << 24
GROUP_AND_C2C_EVENT = 1 << 25
MEMBER_EVENTS = ("group_member_add", "group_member_remove")


class MembershipEvents:
    """Keep parser registration local to the bot; restore previous handlers on unload."""

    def __init__(
        self, resolver: OfficialBotResolver, callback: Callable[[str, str], None]
    ):
        self.resolver = resolver
        self.callback = callback
        self._handlers: list[tuple[dict, str, Any, Any]] = []
        self._clients: list[Any] = []
        self._task: asyncio.Task | None = None
        self._wake = asyncio.Event()

    def _handler(self, appid: str, previous):
        def parse(payload):
            data = payload.get("d") if isinstance(payload, dict) else None
            if isinstance(data, dict) and data.get("group_openid"):
                self.callback(appid, str(data["group_openid"]))
            if previous:
                previous(payload)

        return parse

    def _bind(self) -> bool:
        waiting = False
        live = []
        clients = []
        for appid, _, kind, adapter in self.resolver.iter_live_adapters():
            if kind == "qq_official":
                client = getattr(adapter, "client", None)
                intents = getattr(client, "intents", None)
                if not isinstance(intents, int) or not (intents & GROUP_AND_C2C_EVENT):
                    continue
                clients.append(client)
                if not intents & GROUP_MEMBER_EVENT:
                    client.intents |= GROUP_MEMBER_EVENT
                    self._clients.append(client)
                    if getattr(client, "_connection", None) is not None:
                        logger.info(
                            "QQ 官机 %s 的群成员事件订阅将在下次 WebSocket 鉴权时生效，请重启该适配器",
                            appid,
                        )
                owner = client
            else:
                owner = getattr(adapter, "webhook_helper", None)
            connection = getattr(owner, "_connection", None)
            parsers = getattr(connection, "parser", None)
            if not isinstance(parsers, dict):
                waiting = True
                continue
            live.append(parsers)
            for event in MEMBER_EVENTS:
                previous = parsers.get(event)
                if any(
                    table is parsers and key == event
                    for table, key, _, _ in self._handlers
                ):
                    continue
                handler = self._handler(appid, previous)
                parsers[event] = handler
                self._handlers.append((parsers, event, previous, handler))
        self._detach_stale(live, clients)
        return waiting

    def _detach_stale(self, live, clients):
        for entry in self._handlers.copy():
            table, key, previous, handler = entry
            if any(table is current for current in live):
                continue
            if table.get(key) is handler:
                if previous is None:
                    table.pop(key)
                else:
                    table[key] = previous
            self._handlers.remove(entry)
        for client in self._clients.copy():
            if client not in clients:
                client.intents &= ~GROUP_MEMBER_EVENT
                self._clients.remove(client)

    def start(self):
        # Set the WS intent synchronously before botpy builds its shard sessions.
        self._bind()
        self._wake.set()
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._watch(), name="qq-member-events")

    async def _watch(self):
        # Both adapters create their parser tables asynchronously after login.
        while True:
            try:
                waiting = self._bind()
            except Exception:
                logger.exception("QQ 官机群成员事件监听初始化失败")
                waiting = False
            self._wake.clear()
            try:
                await asyncio.wait_for(
                    self._wake.wait(), timeout=0.25 if waiting else 10
                )
            except asyncio.TimeoutError:
                pass

    async def stop(self):
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None
        self._detach_stale([], [])
