"""Shared data models and settings for astrbot_plugin_qq_official_plus."""

from __future__ import annotations

import json
from collections.abc import Mapping
from contextlib import suppress
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypedDict


class OfficialAPIResponse(TypedDict):
    """Response envelope for an API operation, including upstream diagnostics."""

    ok: bool
    code: str
    message: str
    data: Any
    http_status: int | None
    qq_code: int | None
    trace_id: str | None


class BotInstanceData(TypedDict):
    """Serializable metadata for a discovered QQ Official bot instance."""

    appid: str
    platform_id: str
    adapter_type: str
    online: bool
    bot_name: str
    bot_avatar: str
    bot_qq: str
    updated_at: int


class UserMappingData(TypedDict):
    """Serializable OpenID-to-QQ mapping with status and provenance."""

    appid: str
    openid: str
    qq: str
    status: str
    source: str
    confidence: float
    nickname: str
    group_card: str
    remark: str
    confirmed_at: int | None
    updated_at: int


@dataclass(slots=True)
class OfficialAPIResult:
    """Standardized response envelope for QQ Official API v2 and public API calls.

    Attributes:
        ok: Whether the operation succeeded.
        code: Normalized plugin status code such as ``ok``, ``no_permission``,
            ``group_permission_disabled``, ``platform_not_found``, or ``api_error``.
        message: Human-readable status or error message.
        data: Parsed payload returned by the operation.
        http_status: Upstream HTTP status code when an HTTP call was made.
        qq_code: Raw Tencent business error code when present.
        trace_id: Upstream Tencent trace ID header when present.
    """

    ok: bool
    code: str
    message: str = ""
    data: Any = None
    http_status: int | None = None
    qq_code: int | None = None
    trace_id: str | None = None

    def to_dict(self) -> OfficialAPIResponse:
        """Serialize the result into a plain JSON-friendly dictionary.

        Returns:
            Dictionary representation of all public result fields.
        """
        return {
            "ok": self.ok,
            "code": self.code,
            "message": self.message,
            "data": self.data,
            "http_status": self.http_status,
            "qq_code": self.qq_code,
            "trace_id": self.trace_id,
        }


@dataclass(slots=True)
class BotInstanceInfo:
    """Runtime and registry summary for one discovered QQ Official bot instance."""

    appid: str
    platform_id: str
    adapter_type: str
    online: bool = False
    bot_name: str = ""
    bot_avatar: str = ""
    bot_qq: str = ""
    updated_at: int = 0

    def to_dict(self) -> BotInstanceData:
        """Serialize instance info to a dictionary.

        Returns:
            Plain dictionary for Page and public API consumers.
        """
        return {
            "appid": self.appid,
            "platform_id": self.platform_id,
            "adapter_type": self.adapter_type,
            "online": self.online,
            "bot_name": self.bot_name,
            "bot_avatar": self.bot_avatar,
            "bot_qq": self.bot_qq,
            "updated_at": self.updated_at,
        }


@dataclass(slots=True)
class UserMappingRecord:
    """Stored OpenID-to-QQ mapping entry scoped by AppID."""

    appid: str
    openid: str
    qq: str
    status: str = "confirmed"
    source: str = "manual"
    confidence: float = 1.0
    nickname: str = ""
    group_card: str = ""
    remark: str = ""
    confirmed_at: int | None = None
    updated_at: int = 0

    def to_dict(self) -> UserMappingData:
        """Serialize mapping record to a dictionary.

        Returns:
            Plain dictionary representation of the user mapping.
        """
        return {
            "appid": self.appid,
            "openid": self.openid,
            "qq": self.qq,
            "status": self.status,
            "source": self.source,
            "confidence": self.confidence,
            "nickname": self.nickname,
            "group_card": self.group_card,
            "remark": self.remark,
            "confirmed_at": self.confirmed_at,
            "updated_at": self.updated_at,
        }


@dataclass(slots=True)
class GroupMappingRecord:
    """Stored group_openid-to-group_qq pairing entry scoped by AppID."""

    appid: str
    group_openid: str
    group_qq: str = ""
    group_name: str = ""
    member_count: int | None = None
    bot_is_admin: bool | None = None
    group_finger_memo: str = ""
    group_class_text: str = ""
    group_tags: list[str] = field(default_factory=list)
    bot_joined_at: int | None = None
    owner_openid: str = ""
    union_group_openid: str = ""
    source: str = "event"
    last_seen_at: int = 0
    updated_at: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Serialize group mapping record to a dictionary.

        Returns:
            Plain dictionary representation of the group mapping.
        """
        return {
            "appid": self.appid,
            "group_openid": self.group_openid,
            "group_qq": self.group_qq,
            "group_name": self.group_name,
            "member_count": self.member_count,
            "bot_is_admin": self.bot_is_admin,
            "group_finger_memo": self.group_finger_memo,
            "group_class_text": self.group_class_text,
            "group_tags": list(self.group_tags),
            "bot_joined_at": self.bot_joined_at,
            "owner_openid": self.owner_openid,
            "union_group_openid": self.union_group_openid,
            "source": self.source,
            "last_seen_at": self.last_seen_at,
            "updated_at": self.updated_at,
        }


@dataclass(slots=True)
class PluginSettings:
    """Parsed plugin settings loaded from AstrBot configuration."""

    llm_inject_mode: str = "follow_identifier"
    llm_inject_temp_only: bool = False
    llm_inject_include_group_qq: bool = True
    llm_inject_include_mentions: bool = False
    llm_inject_group_whitelist: list[str] = field(default_factory=list)
    llm_inject_group_blacklist: list[str] = field(default_factory=list)
    record_groups_from_events: bool = True
    record_members_from_events: bool = True
    enrich_from_user_info_api: bool = True
    auto_fetch_group_info: bool = True
    auto_match_on_message: bool = True
    auto_pair_groups_on_sync: bool = True
    join_time_tolerance_seconds: int = 5
    speak_time_tolerance_seconds: int = 15
    auto_confirm_enabled: bool = True
    auto_confirm_threshold: float = 0.80
    enable_avatar_matching: bool = True
    request_timeout_sec: int = 15
    qr_poll_timeout_sec: int = 180
    full_sync_hours: int = 12
    refresh_on_member_change: bool = True
    admin_sessions: list[str] = field(default_factory=list)


def load_settings(raw: Mapping[str, Any] | None) -> PluginSettings:
    """Parse raw AstrBot plugin configuration into strongly typed settings.

    Args:
        raw: Raw configuration mapping provided by AstrBot, or None.

    Returns:
        Normalized ``PluginSettings`` instance with safe fallback defaults.
    """
    cfg = raw if isinstance(raw, Mapping) else {}
    llm = cfg.get("llm_inject") if isinstance(cfg.get("llm_inject"), Mapping) else {}
    obs = cfg.get("observer") if isinstance(cfg.get("observer"), Mapping) else {}
    match = cfg.get("matching") if isinstance(cfg.get("matching"), Mapping) else {}
    web = cfg.get("web_login") if isinstance(cfg.get("web_login"), Mapping) else {}

    mode = str(llm.get("mode") or "follow_identifier").strip()
    if mode not in {"follow_identifier", "always", "disabled"}:
        mode = "follow_identifier"

    def _str_list(value: Any) -> list[str]:
        if not isinstance(value, list):
            return []
        return [str(item).strip() for item in value if str(item).strip()]

    def _bounded_int(value: Any, default: int, low: int, high: int) -> int:
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return default
        return max(low, min(high, parsed))

    def _bounded_float(value: Any, default: float, low: float, high: float) -> float:
        try:
            parsed = float(value)
        except (TypeError, ValueError):
            return default
        return round(max(low, min(high, parsed)), 2)

    if "auto_confirm_enabled" in match:
        auto_confirm_enabled = bool(match.get("auto_confirm_enabled", True))
    elif "auto_confirm_exact_join_time" in match:
        auto_confirm_enabled = bool(match.get("auto_confirm_exact_join_time", False))
    else:
        auto_confirm_enabled = True

    return PluginSettings(
        llm_inject_mode=mode,
        llm_inject_temp_only=bool(llm.get("temp_only", False)),
        llm_inject_include_group_qq=bool(llm.get("include_group_qq", True)),
        llm_inject_include_mentions=bool(llm.get("include_mentions", False)),
        llm_inject_group_whitelist=_str_list(llm.get("group_whitelist")),
        llm_inject_group_blacklist=_str_list(llm.get("group_blacklist")),
        record_groups_from_events=bool(obs.get("record_groups_from_events", True)),
        record_members_from_events=bool(obs.get("record_members_from_events", True)),
        enrich_from_user_info_api=bool(obs.get("enrich_from_user_info_api", True)),
        auto_fetch_group_info=bool(obs.get("auto_fetch_group_info", True)),
        auto_match_on_message=bool(obs.get("auto_match_on_message", True)),
        auto_pair_groups_on_sync=bool(obs.get("auto_pair_groups_on_sync", True)),
        join_time_tolerance_seconds=_bounded_int(
            match.get("join_time_tolerance_seconds", 5), 5, 0, 3600
        ),
        speak_time_tolerance_seconds=_bounded_int(
            match.get("speak_time_tolerance_seconds", 15), 15, 0, 3600
        ),
        auto_confirm_enabled=auto_confirm_enabled,
        auto_confirm_threshold=_bounded_float(
            match.get("auto_confirm_threshold", 0.80), 0.80, 0.50, 1.0
        ),
        enable_avatar_matching=bool(match.get("enable_avatar_matching", True)),
        request_timeout_sec=_bounded_int(
            web.get("request_timeout_sec", 15), 15, 3, 120
        ),
        full_sync_hours=_bounded_int(web.get("full_sync_hours", 12), 12, 0, 168),
        refresh_on_member_change=bool(web.get("refresh_on_member_change", True)),
        admin_sessions=list(dict.fromkeys(_str_list(web.get("admin_sessions")))),
        qr_poll_timeout_sec=_bounded_int(
            web.get("qr_poll_timeout_sec", 180), 180, 30, 600
        ),
    )


def settings_to_dict(settings: PluginSettings) -> dict[str, Any]:
    """Serialize ``PluginSettings`` into the 4-section JSON schema used by the Page UI.

    Args:
        settings: Active ``PluginSettings`` instance.

    Returns:
        Nested dictionary with ``llm_inject``, ``observer``, ``matching``, and ``web_login``.
    """
    return {
        "llm_inject": {
            "mode": settings.llm_inject_mode,
            "temp_only": settings.llm_inject_temp_only,
            "include_group_qq": settings.llm_inject_include_group_qq,
            "include_mentions": settings.llm_inject_include_mentions,
            "group_whitelist": list(settings.llm_inject_group_whitelist),
            "group_blacklist": list(settings.llm_inject_group_blacklist),
        },
        "observer": {
            "record_groups_from_events": settings.record_groups_from_events,
            "record_members_from_events": settings.record_members_from_events,
            "enrich_from_user_info_api": settings.enrich_from_user_info_api,
            "auto_fetch_group_info": settings.auto_fetch_group_info,
            "auto_match_on_message": settings.auto_match_on_message,
            "auto_pair_groups_on_sync": settings.auto_pair_groups_on_sync,
        },
        "matching": {
            "join_time_tolerance_seconds": settings.join_time_tolerance_seconds,
            "speak_time_tolerance_seconds": settings.speak_time_tolerance_seconds,
            "auto_confirm_enabled": settings.auto_confirm_enabled,
            "auto_confirm_threshold": settings.auto_confirm_threshold,
            "enable_avatar_matching": settings.enable_avatar_matching,
        },
        "web_login": {
            "full_sync_hours": settings.full_sync_hours,
            "refresh_on_member_change": settings.refresh_on_member_change,
            "admin_sessions": list(settings.admin_sessions),
            "request_timeout_sec": settings.request_timeout_sec,
            "qr_poll_timeout_sec": settings.qr_poll_timeout_sec,
        },
    }


def save_settings_file(settings_file: Path, settings: PluginSettings) -> None:
    """Atomically write plugin settings JSON to ``settings_file``.

    Args:
        settings_file: Destination path inside plugin data directory.
        settings: Normalized ``PluginSettings`` to persist.
    """
    path = Path(settings_file)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(
        json.dumps(settings_to_dict(settings), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    tmp_path.replace(path)


def load_or_migrate_settings_file(
    settings_file: Path, legacy_raw: Mapping[str, Any] | None = None
) -> PluginSettings:
    """Load settings from ``settings.json``, migrating once from legacy AstrBot config.

    Args:
        settings_file: Standalone JSON settings file path inside plugin data dir.
        legacy_raw: Optional legacy ``AstrBotConfig`` mapping for one-time migration.

    Returns:
        Normalized ``PluginSettings`` instance.
    """
    path = Path(settings_file)
    if path.exists():
        try:
            parsed = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(parsed, Mapping):
                return load_settings(parsed)
        except (OSError, ValueError):
            pass

    migrated = load_settings(legacy_raw)
    with suppress(OSError):
        save_settings_file(path, migrated)
    return migrated
