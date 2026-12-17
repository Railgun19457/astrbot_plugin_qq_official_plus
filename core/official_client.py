"""Direct QQ Official API v2 client reusing AstrBot adapter credentials."""

from __future__ import annotations

import datetime
from typing import Any
from urllib.parse import quote

import aiohttp

from astrbot.api import logger

from .bots import OfficialBotResolver
from .models import OfficialAPIResult, PluginSettings

MAX_AUTO_PAGES = 200
TENCENT_NO_PERMISSION_CODES = frozenset({11253, 11254, 11260, 11262})
TENCENT_GROUP_PERMISSION_CODES = frozenset({40103012, 40103013})


def parse_rfc3339_to_unix(value: Any) -> int | None:
    """Parse an RFC3339 timestamp string or numeric epoch into Unix seconds.

    Args:
        value: RFC3339 string (e.g. ``2025-01-01T12:00:00+08:00``) or int/float.

    Returns:
        Integer Unix timestamp in seconds, or None if unparseable.
    """
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        ts = int(value)
        return ts // 1000 if ts > 10_000_000_000 else ts
    text = str(value).strip()
    if not text:
        return None
    if text.isdigit():
        ts = int(text)
        return ts // 1000 if ts > 10_000_000_000 else ts
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.UTC)
        return int(dt.timestamp())
    except ValueError:
        return None


class OfficialAPIClient:
    """HTTP client for QQ Official Bot API v2 preserving structured Tencent errors."""

    def __init__(
        self,
        resolver: OfficialBotResolver,
        settings: PluginSettings,
    ) -> None:
        self.resolver = resolver
        self.settings = settings

    async def request(
        self,
        target: str,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> OfficialAPIResult:
        """Send an authenticated HTTP request to QQ Official API v2.

        Reuses the live adapter's ``bot.api._http`` token and session so token
        refresh stays owned by AstrBot/botpy while retaining Tencent's exact
        HTTP status, business error code, and trace header.

        Args:
            target: AstrBot ``platform_id`` or Official Bot ``appid``.
            method: HTTP verb such as ``GET``, ``POST``, ``PUT``, ``PATCH``, ``DELETE``.
            path: API path beginning with ``/`` (e.g. ``/users/@me``).
            params: Optional query string parameters.
            json_body: Optional JSON request body.

        Returns:
            Structured ``OfficialAPIResult``.
        """
        found = self.resolver.find_adapter(target)
        if found is None:
            return OfficialAPIResult(
                ok=False,
                code="platform_not_found",
                message=f"No active QQ Official adapter found for target: {target}",
            )
        appid, _platform_id, _adapter_type, adapter = found
        if not path.startswith("/"):
            return OfficialAPIResult(
                ok=False,
                code="invalid_param",
                message="API path must start with '/'.",
            )

        client = adapter.get_client() if hasattr(adapter, "get_client") else None
        api_obj = getattr(client, "api", None)
        bot_http = getattr(api_obj, "_http", None)
        if bot_http is None:
            return OfficialAPIResult(
                ok=False,
                code="client_unavailable",
                message=f"Official bot HTTP client is unavailable for appid={appid}",
            )

        try:
            # Ensure botpy's token object exists even if the adapter just started.
            if getattr(bot_http, "_token", None) is None:
                from botpy.http import Token

                secret = str(
                    getattr(adapter, "secret", "")
                    or (getattr(adapter, "config", {}) or {}).get("secret", "")
                    or ""
                )
                bot_http._token = Token(app_id=appid, secret=secret)
            await bot_http.check_session()
            http_session = getattr(bot_http, "_session", None)
            if http_session is None or http_session.closed:
                return OfficialAPIResult(
                    ok=False,
                    code="client_unavailable",
                    message=f"Official bot HTTP session is closed for appid={appid}",
                )

            domain = (
                "sandbox.api.sgroup.qq.com"
                if getattr(bot_http, "is_sandbox", False)
                else "api.sgroup.qq.com"
            )
            url = f"https://{domain}{path}"
            headers = dict(getattr(bot_http, "_headers", None) or {})
            clean_params = (
                {str(k): str(v) for k, v in params.items() if v is not None and v != ""}
                if params
                else None
            )
            timeout = aiohttp.ClientTimeout(total=self.settings.request_timeout_sec)

            async with http_session.request(
                method.upper(),
                url,
                headers=headers,
                params=clean_params,
                json=json_body,
                timeout=timeout,
            ) as response:
                trace_id = (
                    response.headers.get("X-Tps-trace-ID")
                    or response.headers.get("x-tps-trace-id")
                    or None
                )
                status = response.status
                raw_text = ""
                try:
                    payload: Any = await response.json(content_type=None)
                except ValueError:
                    raw_text = await response.text(errors="replace")
                    if status < 400 and not raw_text.strip():
                        payload = {}
                    else:
                        payload = {"raw_text": raw_text[:500]}

                qq_code: int | None = None
                err_msg = ""
                if isinstance(payload, dict):
                    raw_code = payload.get("code")
                    if isinstance(raw_code, int) and not isinstance(raw_code, bool):
                        qq_code = raw_code
                    elif isinstance(raw_code, str) and raw_code.lstrip("-").isdigit():
                        qq_code = int(raw_code)
                    err_msg = str(
                        payload.get("message")
                        or payload.get("msg")
                        or payload.get("err_msg")
                        or ""
                    )

                is_business_error = status >= 400 or (
                    qq_code is not None and qq_code != 0
                )
                if not is_business_error:
                    return OfficialAPIResult(
                        ok=True,
                        code="ok",
                        message="ok",
                        data=payload,
                        http_status=status,
                        qq_code=qq_code,
                        trace_id=trace_id,
                    )

                norm_code = "api_error"
                if qq_code in TENCENT_NO_PERMISSION_CODES or status in (401, 403):
                    norm_code = "no_permission"
                elif qq_code in TENCENT_GROUP_PERMISSION_CODES:
                    norm_code = "group_permission_disabled"
                elif status == 404:
                    norm_code = "not_found"
                elif status == 429:
                    norm_code = "rate_limited"

                if not err_msg:
                    err_msg = f"HTTP {status}" + (
                        f" (qq_code={qq_code})" if qq_code is not None else ""
                    )

                return OfficialAPIResult(
                    ok=False,
                    code=norm_code,
                    message=err_msg,
                    data=payload,
                    http_status=status,
                    qq_code=qq_code,
                    trace_id=trace_id,
                )
        except aiohttp.ClientError as exc:
            logger.warning(
                "QQ Official API transport error (%s %s, appid=%s): %s",
                method,
                path,
                appid,
                exc,
            )
            return OfficialAPIResult(
                ok=False,
                code="network_error",
                message=f"Network error calling QQ Official API: {exc}",
            )
        except Exception as exc:
            logger.warning(
                "QQ Official API unexpected error (%s %s, appid=%s): %s",
                method,
                path,
                appid,
                exc,
            )
            return OfficialAPIResult(
                ok=False,
                code="internal_error",
                message=str(exc),
            )

    # ------------------------------------------------------------ Bot & User

    async def get_bot_info(self, target: str) -> OfficialAPIResult:
        """Fetch current bot profile via ``GET /users/@me``."""
        return await self.request(target, "GET", "/users/@me")

    async def get_bot_guilds(
        self,
        target: str,
        *,
        before: str = "",
        after: str = "",
        limit: int = 100,
    ) -> OfficialAPIResult:
        """Fetch bot guild list via ``GET /users/@me/guilds``."""
        params: dict[str, Any] = {"limit": max(1, min(100, int(limit)))}
        if before:
            params["before"] = before
        elif after:
            params["after"] = after
        return await self.request(target, "GET", "/users/@me/guilds", params=params)

    async def get_user_info(self, target: str, user_openid: str) -> OfficialAPIResult:
        """Fetch basic user info via ``GET /v2/users/{user_openid}/info``."""
        oid = quote(user_openid.strip(), safe="")
        return await self.request(target, "GET", f"/v2/users/{oid}/info")

    async def generate_url_link(
        self, target: str, *, callback_data: str = ""
    ) -> OfficialAPIResult:
        """Generate a bot friend-share URL via ``POST /v2/generate_url_link``."""
        body: dict[str, Any] = {}
        clean_cb = str(callback_data or "").strip()
        if clean_cb:
            body["callback_data"] = clean_cb
        return await self.request(
            target, "POST", "/v2/generate_url_link", json_body=body
        )

    async def recall_c2c_message(
        self, target: str, user_openid: str, message_id: str
    ) -> OfficialAPIResult:
        """Recall a C2C message via ``DELETE /v2/users/{user_openid}/messages/{message_id}``."""
        oid = quote(user_openid.strip(), safe="")
        mid = quote(message_id.strip(), safe="")
        return await self.request(target, "DELETE", f"/v2/users/{oid}/messages/{mid}")

    async def send_c2c_stream_message(
        self, target: str, user_openid: str, payload: dict[str, Any]
    ) -> OfficialAPIResult:
        """Send a streaming C2C message via ``POST /v2/users/{user_openid}/stream_messages``."""
        oid = quote(user_openid.strip(), safe="")
        return await self.request(
            target, "POST", f"/v2/users/{oid}/stream_messages", json_body=payload
        )

    # --------------------------------------------------------- Media Images

    async def list_media_images(
        self, target: str, *, cursor: str = "", limit: int = 20
    ) -> OfficialAPIResult:
        """List uploaded Markdown media images via ``GET /v2/media-images``."""
        params: dict[str, Any] = {"limit": max(1, min(50, int(limit)))}
        if cursor:
            params["cursor"] = cursor
        return await self.request(target, "GET", "/v2/media-images", params=params)

    async def prepare_media_image(
        self, target: str, payload: dict[str, Any]
    ) -> OfficialAPIResult:
        """Request a presigned upload URL via ``POST /v2/media-images/prepare``."""
        return await self.request(
            target, "POST", "/v2/media-images/prepare", json_body=payload
        )

    async def complete_media_image(
        self, target: str, payload: dict[str, Any]
    ) -> OfficialAPIResult:
        """Finalize a media image upload via ``POST /v2/media-images/complete``."""
        return await self.request(
            target, "POST", "/v2/media-images/complete", json_body=payload
        )

    async def delete_media_image(self, target: str, image_id: str) -> OfficialAPIResult:
        """Delete an uploaded media image via ``DELETE /v2/media-images/{image_id}/delete``."""
        iid = quote(image_id.strip(), safe="")
        return await self.request(target, "DELETE", f"/v2/media-images/{iid}/delete")

    # ---------------------------------------------------------- Menu & Panel

    async def get_menu(self, target: str) -> OfficialAPIResult:
        """Fetch global C2C custom menu via ``GET /v2/menu``."""
        return await self.request(target, "GET", "/v2/menu")

    async def put_menu(self, target: str, menu: dict[str, Any]) -> OfficialAPIResult:
        """Replace global C2C custom menu via ``PUT /v2/menu``."""
        inner = menu.get("menu") if isinstance(menu.get("menu"), dict) else menu
        return await self.request(target, "PUT", "/v2/menu", json_body={"menu": inner})

    async def list_panels(
        self,
        target: str,
        *,
        scope: str,
        cursor: str = "",
        limit: int = 20,
    ) -> OfficialAPIResult:
        """List command panels via ``GET /v2/panels``."""
        params: dict[str, Any] = {
            "scope": scope,
            "limit": max(1, min(50, int(limit))),
        }
        if cursor:
            params["cursor"] = cursor
        return await self.request(target, "GET", "/v2/panels", params=params)

    async def create_panel(
        self, target: str, payload: dict[str, Any]
    ) -> OfficialAPIResult:
        """Create a command panel via ``POST /v2/panels``."""
        return await self.request(target, "POST", "/v2/panels", json_body=payload)

    async def get_panel(self, target: str, panel_id: str) -> OfficialAPIResult:
        """Fetch command panel detail via ``GET /v2/panels/{panel_id}``."""
        pid = quote(panel_id.strip(), safe="")
        return await self.request(target, "GET", f"/v2/panels/{pid}")

    async def update_panel(
        self, target: str, panel_id: str, panel: dict[str, Any]
    ) -> OfficialAPIResult:
        """Update command panel content via ``PUT /v2/panels/{panel_id}``."""
        pid = quote(panel_id.strip(), safe="")
        inner = panel.get("panel") if isinstance(panel.get("panel"), dict) else panel
        return await self.request(
            target, "PUT", f"/v2/panels/{pid}", json_body={"panel": inner}
        )

    async def delete_panel(self, target: str, panel_id: str) -> OfficialAPIResult:
        """Delete a command panel via ``DELETE /v2/panels/{panel_id}``."""
        pid = quote(panel_id.strip(), safe="")
        return await self.request(target, "DELETE", f"/v2/panels/{pid}")

    async def update_panel_targets(
        self,
        target: str,
        panel_id: str,
        *,
        op: str,
        user_openids: list[str] | None = None,
        group_openids: list[str] | None = None,
    ) -> OfficialAPIResult:
        """Add or remove panel targets via ``PUT /v2/panels/{panel_id}/target``."""
        pid = quote(panel_id.strip(), safe="")
        body: dict[str, Any] = {"op": op}
        if user_openids:
            body["user_openids"] = list(user_openids)
        if group_openids:
            body["group_openids"] = list(group_openids)
        return await self.request(
            target, "PUT", f"/v2/panels/{pid}/target", json_body=body
        )

    # --------------------------------------------------------------- Groups

    async def get_group_info(self, target: str, group_openid: str) -> OfficialAPIResult:
        """Fetch group metadata via ``GET /v2/groups/{group_openid}/info``."""
        gid = quote(group_openid.strip(), safe="")
        return await self.request(target, "GET", f"/v2/groups/{gid}/info")

    async def get_group_bot_state(
        self, target: str, group_openid: str
    ) -> OfficialAPIResult:
        """Fetch bot state in a group via ``GET /v2/groups/{group_openid}/bot_state``."""
        gid = quote(group_openid.strip(), safe="")
        return await self.request(target, "GET", f"/v2/groups/{gid}/bot_state")

    async def get_group_announces(
        self,
        target: str,
        group_openid: str,
        *,
        cursor: str = "",
        limit: int = 10,
    ) -> OfficialAPIResult:
        """List group announcements via ``GET /v2/groups/{group_openid}/announces``."""
        gid = quote(group_openid.strip(), safe="")
        params: dict[str, Any] = {"limit": max(1, min(50, int(limit)))}
        if cursor:
            params["cursor"] = cursor
        return await self.request(
            target, "GET", f"/v2/groups/{gid}/announces", params=params
        )

    async def recall_group_message(
        self, target: str, group_openid: str, message_id: str
    ) -> OfficialAPIResult:
        """Recall a group message via ``DELETE /v2/groups/{group_openid}/messages/{message_id}``."""
        gid = quote(group_openid.strip(), safe="")
        mid = quote(message_id.strip(), safe="")
        return await self.request(target, "DELETE", f"/v2/groups/{gid}/messages/{mid}")

    async def get_group_members(
        self,
        target: str,
        group_openid: str,
        *,
        cursor: str = "",
        fetch_all: bool = False,
    ) -> OfficialAPIResult:
        """Fetch group member list via ``GET /v2/groups/{group_openid}/members``.

        Passes ``cursor`` in the query string to match real Tencent behavior
        rather than the doc typo that placed it under request body.

        Args:
            target: AstrBot ``platform_id`` or Official Bot ``appid``.
            group_openid: Target group OpenID.
            cursor: Starting pagination cursor.
            fetch_all: When True, automatically follow ``next_cursor`` until exhausted.

        Returns:
            ``OfficialAPIResult`` whose ``data`` is the raw page dict when
            ``fetch_all=False``, or ``{"members": [...], "pages": N, "truncated": bool}``
            when ``fetch_all=True``.
        """
        gid = quote(group_openid.strip(), safe="")
        path = f"/v2/groups/{gid}/members"
        if not fetch_all:
            params = {"cursor": cursor} if cursor else None
            return await self.request(target, "GET", path, params=params)

        all_members: list[dict[str, Any]] = []
        seen_openids: set[str] = set()
        next_cursor = cursor
        pages = 0
        truncated = False
        last_result: OfficialAPIResult | None = None

        while pages < MAX_AUTO_PAGES:
            pages += 1
            params = {"cursor": next_cursor} if next_cursor else None
            res = await self.request(target, "GET", path, params=params)
            last_result = res
            if not res.ok:
                return res
            payload = res.data if isinstance(res.data, dict) else {}
            page_items = (
                payload.get("members")
                or payload.get("items")
                or payload.get("list")
                or []
            )
            if isinstance(page_items, list):
                for item in page_items:
                    if not isinstance(item, dict):
                        continue
                    oid = str(
                        item.get("member_openid") or item.get("openid") or ""
                    ).strip()
                    if oid and oid in seen_openids:
                        continue
                    if oid:
                        seen_openids.add(oid)
                    all_members.append(item)

            new_cursor = str(payload.get("next_cursor") or "").strip()
            has_more = payload.get("has_more")
            if not new_cursor or new_cursor == next_cursor or has_more is False:
                break
            next_cursor = new_cursor
        else:
            truncated = True

        return OfficialAPIResult(
            ok=True,
            code="ok",
            message="ok",
            data={
                "members": all_members,
                "pages": pages,
                "truncated": truncated,
            },
            http_status=last_result.http_status if last_result else 200,
            qq_code=last_result.qq_code if last_result else None,
            trace_id=last_result.trace_id if last_result else None,
        )

    async def get_group_member(
        self, target: str, group_openid: str, member_openid: str
    ) -> OfficialAPIResult:
        """Fetch one member via ``GET /v2/groups/{group_openid}/members/{member_openid}``."""
        gid = quote(group_openid.strip(), safe="")
        mid = quote(member_openid.strip(), safe="")
        return await self.request(target, "GET", f"/v2/groups/{gid}/members/{mid}")

    async def get_group_mute_setting(
        self, target: str, group_openid: str
    ) -> OfficialAPIResult:
        """Query group mute setting via ``GET /v2/groups/{group_openid}/restrict_chat_setting``."""
        gid = quote(group_openid.strip(), safe="")
        return await self.request(
            target, "GET", f"/v2/groups/{gid}/restrict_chat_setting"
        )

    async def set_group_member_mute(
        self,
        target: str,
        group_openid: str,
        members: list[dict[str, Any]],
    ) -> OfficialAPIResult:
        """Set or remove member mutes via ``POST /v2/groups/{group_openid}/restrict_chat_setting``."""
        gid = quote(group_openid.strip(), safe="")
        return await self.request(
            target,
            "POST",
            f"/v2/groups/{gid}/restrict_chat_setting",
            json_body={"members": list(members)},
        )

    async def batch_remove_group_members(
        self,
        target: str,
        group_openid: str,
        member_openids: list[str],
    ) -> OfficialAPIResult:
        """Remove up to 20 members via ``POST /v2/groups/{group_openid}/batch_remove_members``."""
        gid = quote(group_openid.strip(), safe="")
        return await self.request(
            target,
            "POST",
            f"/v2/groups/{gid}/batch_remove_members",
            json_body={"member_openids": list(member_openids)},
        )

    async def get_group_blacklist(
        self,
        target: str,
        group_openid: str,
        *,
        cursor: str = "",
        limit: int = 20,
    ) -> OfficialAPIResult:
        """Query group blacklist via ``GET /v2/groups/{group_openid}/member_blacklist``."""
        gid = quote(group_openid.strip(), safe="")
        params: dict[str, Any] = {"limit": max(1, min(100, int(limit)))}
        if cursor:
            params["cursor"] = cursor
        return await self.request(
            target, "GET", f"/v2/groups/{gid}/member_blacklist", params=params
        )

    async def modify_group_blacklist(
        self,
        target: str,
        group_openid: str,
        *,
        op: str,
        member_openids: list[str],
    ) -> OfficialAPIResult:
        """Add or remove blacklisted members via ``POST /v2/groups/{group_openid}/member_blacklist``."""
        gid = quote(group_openid.strip(), safe="")
        return await self.request(
            target,
            "POST",
            f"/v2/groups/{gid}/member_blacklist",
            json_body={"op": op, "member_openids": list(member_openids)},
        )

    async def get_join_requests(
        self,
        target: str,
        group_openid: str,
        *,
        cursor: str = "",
        limit: int = 20,
    ) -> OfficialAPIResult:
        """List pending join requests via ``GET /v2/groups/{group_openid}/join_request_list``."""
        gid = quote(group_openid.strip(), safe="")
        params: dict[str, Any] = {"limit": max(1, min(50, int(limit)))}
        if cursor:
            params["cursor"] = cursor
        return await self.request(
            target, "GET", f"/v2/groups/{gid}/join_request_list", params=params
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
        """Approve or decline a join request via ``POST .../approval_join_request/{member_openid}``."""
        gid = quote(group_openid.strip(), safe="")
        mid = quote(member_openid.strip(), safe="")
        body: dict[str, Any] = {"op": op}
        if join_request_id:
            body["join_request_id"] = join_request_id
        if reject_reason:
            body["reject_reason"] = reject_reason
        if add_to_member_blacklist:
            body["add_to_member_blacklist"] = True
        return await self.request(
            target,
            "POST",
            f"/v2/groups/{gid}/approval_join_request/{mid}",
            json_body=body,
        )

    # ---------------------------------------------- Join Approval Strategies

    async def list_join_strategies(
        self,
        target: str,
        *,
        cursor: str = "",
        limit: int = 20,
    ) -> OfficialAPIResult:
        """List auto-approval strategies via ``GET /v2/groups/join_approval_strategy``."""
        params: dict[str, Any] = {"limit": max(1, min(50, int(limit)))}
        if cursor:
            params["cursor"] = cursor
        return await self.request(
            target, "GET", "/v2/groups/join_approval_strategy", params=params
        )

    async def create_join_strategy(
        self, target: str, payload: dict[str, Any]
    ) -> OfficialAPIResult:
        """Create an auto-approval strategy via ``POST /v2/groups/join_approval_strategy``."""
        return await self.request(
            target, "POST", "/v2/groups/join_approval_strategy", json_body=payload
        )

    async def update_join_strategy(
        self, target: str, strategy_id: str, payload: dict[str, Any]
    ) -> OfficialAPIResult:
        """Update an auto-approval strategy via ``PATCH .../join_approval_strategy/{strategy_id}``."""
        sid = quote(strategy_id.strip(), safe="")
        return await self.request(
            target,
            "PATCH",
            f"/v2/groups/join_approval_strategy/{sid}",
            json_body=payload,
        )

    async def delete_join_strategy(
        self, target: str, strategy_id: str
    ) -> OfficialAPIResult:
        """Delete an auto-approval strategy via ``DELETE .../join_approval_strategy/{strategy_id}``."""
        sid = quote(strategy_id.strip(), safe="")
        return await self.request(
            target, "DELETE", f"/v2/groups/join_approval_strategy/{sid}"
        )

    async def execute_join_strategy(
        self, target: str, strategy_id: str
    ) -> OfficialAPIResult:
        """Execute an auto-approval strategy via ``POST .../{strategy_id}/execute``."""
        sid = quote(strategy_id.strip(), safe="")
        return await self.request(
            target, "POST", f"/v2/groups/join_approval_strategy/{sid}/execute"
        )

    async def modify_join_strategy_whitelist(
        self,
        target: str,
        strategy_id: str,
        *,
        op: str,
        whitelist_users: list[str],
    ) -> OfficialAPIResult:
        """Add or remove whitelist QQ numbers via ``POST .../{strategy_id}/whitelist_users``."""
        sid = quote(strategy_id.strip(), safe="")
        return await self.request(
            target,
            "POST",
            f"/v2/groups/join_approval_strategy/{sid}/whitelist_users",
            json_body={"op": op, "whitelist_users": [str(u) for u in whitelist_users]},
        )
