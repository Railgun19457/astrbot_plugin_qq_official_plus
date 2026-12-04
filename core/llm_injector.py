"""LLM request hook helper that injects verified QQ numbers into chat context."""

from __future__ import annotations

from typing import Any

from astrbot.api import logger
from astrbot.core.agent.message import TextPart
from astrbot.core.message.components import At, AtAll
from astrbot.core.platform.message_type import MessageType

from .bots import OFFICIAL_ADAPTER_NAMES, OfficialBotResolver
from .models import PluginSettings
from .storage import MappingStore


async def inject_verified_qq_into_llm_request(
    context: Any,
    resolver: OfficialBotResolver,
    store: MappingStore,
    settings: PluginSettings,
    event: Any,
    req: Any,
) -> None:
    """Append verified QQ identity reminders to ``req.extra_user_content_parts``.

    Leaves ``event.message_obj.sender.user_id`` and ``req.system_prompt`` untouched
    so AstrBot session keys, permissions, and LLM prompt caches remain intact.

    Args:
        context: AstrBot plugin context.
        resolver: Official bot resolver.
        store: SQLite mapping store.
        settings: Parsed plugin settings.
        event: Current AstrMessageEvent.
        req: ProviderRequest about to be dispatched to the LLM.
    """
    if settings.llm_inject_mode == "disabled":
        return

    platform_name = str(event.get_platform_name() or "").strip()
    if platform_name not in OFFICIAL_ADAPTER_NAMES:
        return

    if settings.llm_inject_mode == "follow_identifier":
        try:
            umo_cfg = context.get_config(umo=event.unified_msg_origin)
            if (
                not (umo_cfg or {})
                .get("provider_settings", {})
                .get("identifier", False)
            ):
                return
        except Exception as exc:
            logger.debug("Failed to inspect provider_settings.identifier: %s", exc)
            return

    platform_id = str(event.get_platform_id() or "").strip()
    appid = await resolver.resolve_appid(platform_id)
    if not appid:
        return

    is_group = event.get_message_type() == MessageType.GROUP_MESSAGE
    group_openid = str(event.get_group_id() or "").strip() if is_group else ""
    umo = str(getattr(event, "unified_msg_origin", "") or "").strip()
    group_qq: str | None = None
    scope_keys: set[str] = set()
    if umo:
        scope_keys.add(umo)
    if group_openid:
        group_qq = await store.resolve_group_qq(appid, group_openid)
        scope_keys.add(group_openid)
        if group_qq:
            scope_keys.add(group_qq)
    if settings.llm_inject_group_whitelist and not (
        scope_keys & set(settings.llm_inject_group_whitelist)
    ):
        return
    if settings.llm_inject_group_blacklist and (
        scope_keys & set(settings.llm_inject_group_blacklist)
    ):
        return

    sender_openid = str(event.get_sender_id() or "").strip()
    sender_qq = (
        await store.resolve_confirmed_qq(appid, sender_openid)
        if sender_openid
        else None
    )

    lines: list[str] = []
    if sender_qq:
        lines.append(
            f"Sender verified QQ: {sender_qq} "
            "(Platform User ID remains OpenID; use the QQ number only when a real QQ number is required.)"
        )
    if settings.llm_inject_include_group_qq and group_qq:
        lines.append(f"Group QQ: {group_qq}")

    if settings.llm_inject_include_mentions and is_group:
        self_id = str(event.get_self_id() or "")
        mention_openids: list[str] = []
        for comp in event.get_messages() or []:
            if isinstance(comp, At) and not isinstance(comp, AtAll):
                target_id = str(getattr(comp, "qq", "") or "").strip()
                if (
                    target_id
                    and target_id != self_id
                    and target_id not in mention_openids
                ):
                    mention_openids.append(target_id)
        if mention_openids:
            resolved_mentions = await store.batch_resolve_confirmed_qq(
                appid, mention_openids
            )
            if resolved_mentions:
                pairs = ", ".join(
                    f"{oid}={qq}" for oid, qq in resolved_mentions.items()
                )
                lines.append(f"Mentioned verified QQ: {pairs}")

    if not lines:
        return

    reminder = "<system_reminder>" + "\n".join(lines) + "</system_reminder>"
    part = TextPart(text=reminder)
    if settings.llm_inject_temp_only:
        part.mark_as_temp()
    req.extra_user_content_parts.append(part)
