"""Standalone type stub for the qq-official-api service contract."""

from typing import Any, Protocol, TypedDict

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

class QQOfficialService(Protocol):
    """Access QQ Official Bot API v2 and AppID-scoped identity mappings.

    Callers select a bot with its AstrBot platform instance ID or QQ Official AppID.
    Structured results use plain dictionaries with JSON-compatible values.
    """

    async def list_official_bots(self) -> list[BotInstanceData]:
        """List all discovered online and persisted QQ Official bot instances.

        Returns:
            List of instance dictionaries for online and persisted bots.
        """

    async def resolve_appid(self, target: str) -> str | None:
        """Resolve Official Bot AppID from a ``platform_id`` or ``appid``.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.

        Returns:
            AppID string, or None if the target is unrecognized.
        """

    async def resolve_qq(self, target: str, openid: str) -> str | None:
        """Resolve a strictly confirmed numeric QQ number for an OpenID.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            openid: QQ Official user or member OpenID.

        Returns:
            Confirmed numeric QQ string, or None if missing or unconfirmed.
        """

    async def resolve_openid(self, target: str, qq: str) -> str | None:
        """Reverse-resolve a strictly confirmed OpenID from a numeric QQ number.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            qq: Numeric QQ number.

        Returns:
            Confirmed OpenID string, or None if missing or unconfirmed.
        """

    async def batch_resolve_qq(self, target: str, openids: list[str]) -> dict[str, str]:
        """Batch-resolve strictly confirmed QQ numbers for multiple OpenIDs.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            openids: User or member OpenIDs to resolve.

        Returns:
            Dictionary from OpenID to confirmed QQ number. Missing entries are omitted.
        """

    async def resolve_group_qq(self, target: str, group_openid: str) -> str | None:
        """Resolve paired numeric QQ group number from ``group_openid``.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            group_openid: QQ Official group OpenID.

        Returns:
            Paired numeric QQ group string, or None if no pairing is recorded.
        """

    async def resolve_group_openid(self, target: str, group_qq: str) -> str | None:
        """Resolve ``group_openid`` from paired numeric QQ group number.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            group_qq: Numeric QQ group number.

        Returns:
            Paired group OpenID string, or None if no pairing is recorded.
        """

    async def get_mapping(self, target: str, openid: str) -> UserMappingData | None:
        """Fetch full mapping record including candidate status and provenance.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            openid: QQ Official user or member OpenID.

        Returns:
            Mapping dictionary with status and provenance, or None if absent.
        """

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
        """Create or update an OpenID-to-QQ mapping from a trusted plugin.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            openid: QQ Official user or member OpenID.
            qq: Numeric QQ number.
            confirmed: Store a confirmed mapping when true, or a candidate when false.
            source: Provenance label identifying the caller or how it obtained the mapping.
            remark: Optional remark stored with the mapping.
            overwrite_confirmed: Allow replacing an existing confirmed mapping.

        Returns:
            Response envelope with the saved mapping in data on success.
        """

    async def get_bot_info(self, target: str) -> OfficialAPIResponse:
        """Fetch Official Bot profile via ``GET /users/@me``.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def get_bot_guilds(
        self,
        target: str,
        *,
        before: str = "",
        after: str = "",
        limit: int = 100,
    ) -> OfficialAPIResponse:
        """Fetch Official Bot guild list via ``GET /users/@me/guilds``.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            before: Fetch guilds before this guild ID.
            after: Fetch guilds after this guild ID.
            limit: Maximum number of entries requested per page.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def get_user_info(self, target: str, user_openid: str) -> OfficialAPIResponse:
        """Fetch user basic info via ``GET /v2/users/{user_openid}/info``.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            user_openid: QQ Official user OpenID.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def get_group_info(
        self, target: str, group_openid: str
    ) -> OfficialAPIResponse:
        """Fetch group metadata via ``GET /v2/groups/{group_openid}/info``.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            group_openid: QQ Official group OpenID.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def get_group_bot_state(
        self, target: str, group_openid: str
    ) -> OfficialAPIResponse:
        """Fetch bot state in a group via ``GET /v2/groups/{group_openid}/bot_state``.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            group_openid: QQ Official group OpenID.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def get_group_members(
        self,
        target: str,
        group_openid: str,
        *,
        cursor: str = "",
        fetch_all: bool = False,
    ) -> OfficialAPIResponse:
        """Fetch group members via ``GET /v2/groups/{group_openid}/members``.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            group_openid: QQ Official group OpenID.
            cursor: Pagination cursor from the previous response. An empty value starts at the first page.
            fetch_all: Follow available pages and combine their members into one response.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def get_group_member(
        self, target: str, group_openid: str, member_openid: str
    ) -> OfficialAPIResponse:
        """Fetch one member via ``GET /v2/groups/{group_openid}/members/{member_openid}``.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            group_openid: QQ Official group OpenID.
            member_openid: QQ Official group member OpenID.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def get_group_mute_setting(
        self, target: str, group_openid: str
    ) -> OfficialAPIResponse:
        """Query group mute setting.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            group_openid: QQ Official group OpenID.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def set_group_member_mute(
        self,
        target: str,
        group_openid: str,
        members: list[dict[str, Any]],
    ) -> OfficialAPIResponse:
        """Set or remove group member mutes.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            group_openid: QQ Official group OpenID.
            members: Member mute settings in the QQ API request-body format.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def batch_remove_group_members(
        self,
        target: str,
        group_openid: str,
        member_openids: list[str],
    ) -> OfficialAPIResponse:
        """Batch remove up to 20 group members.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            group_openid: QQ Official group OpenID.
            member_openids: QQ Official group member OpenIDs to operate on.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def get_group_blacklist(
        self,
        target: str,
        group_openid: str,
        *,
        cursor: str = "",
        limit: int = 20,
    ) -> OfficialAPIResponse:
        """Query group blacklist.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            group_openid: QQ Official group OpenID.
            cursor: Pagination cursor from the previous response. An empty value starts at the first page.
            limit: Maximum number of entries requested per page.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def modify_group_blacklist(
        self,
        target: str,
        group_openid: str,
        *,
        op: str,
        member_openids: list[str],
    ) -> OfficialAPIResponse:
        """Add or remove members from group blacklist.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            group_openid: QQ Official group OpenID.
            op: Whether to add or remove members in the QQ blacklist.
            member_openids: QQ Official group member OpenIDs to operate on.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def get_join_requests(
        self,
        target: str,
        group_openid: str,
        *,
        cursor: str = "",
        limit: int = 20,
    ) -> OfficialAPIResponse:
        """List pending group join requests.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            group_openid: QQ Official group OpenID.
            cursor: Pagination cursor from the previous response. An empty value starts at the first page.
            limit: Maximum number of entries requested per page.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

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
        """Approve or decline one group join request.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            group_openid: QQ Official group OpenID.
            member_openid: QQ Official group member OpenID.
            op: Whether to approve or decline the join request.
            join_request_id: QQ join-request ID, when available.
            reject_reason: Optional reason sent when declining the request.
            add_to_member_blacklist: Also blacklist the member when declining.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def list_join_strategies(
        self, target: str, *, cursor: str = "", limit: int = 20
    ) -> OfficialAPIResponse:
        """List auto-approval strategies.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            cursor: Pagination cursor from the previous response. An empty value starts at the first page.
            limit: Maximum number of entries requested per page.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def create_join_strategy(
        self, target: str, payload: dict[str, Any]
    ) -> OfficialAPIResponse:
        """Create an auto-approval strategy.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            payload: New auto-approval strategy fields in the QQ API format.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def update_join_strategy(
        self, target: str, strategy_id: str, payload: dict[str, Any]
    ) -> OfficialAPIResponse:
        """Update an auto-approval strategy.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            strategy_id: QQ join-approval strategy ID.
            payload: Auto-approval strategy fields to update.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def delete_join_strategy(
        self, target: str, strategy_id: str
    ) -> OfficialAPIResponse:
        """Delete an auto-approval strategy.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            strategy_id: QQ join-approval strategy ID.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def execute_join_strategy(
        self, target: str, strategy_id: str
    ) -> OfficialAPIResponse:
        """Execute an auto-approval strategy immediately.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            strategy_id: QQ join-approval strategy ID.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def modify_join_strategy_whitelist(
        self,
        target: str,
        strategy_id: str,
        *,
        op: str,
        whitelist_users: list[str],
    ) -> OfficialAPIResponse:
        """Add or remove whitelist QQ numbers on an auto-approval strategy.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            strategy_id: QQ join-approval strategy ID.
            op: Whether to add or remove whitelist QQ numbers.
            whitelist_users: Numeric QQ numbers to add to or remove from the whitelist.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def get_menu(self, target: str) -> OfficialAPIResponse:
        """Fetch global C2C custom menu.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def put_menu(self, target: str, menu: dict[str, Any]) -> OfficialAPIResponse:
        """Replace global C2C custom menu.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            menu: Replacement menu object in the QQ API format.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def list_panels(
        self, target: str, *, scope: str, cursor: str = "", limit: int = 20
    ) -> OfficialAPIResponse:
        """List command panels for one scope.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            scope: QQ command panel scope to list.
            cursor: Pagination cursor from the previous response. An empty value starts at the first page.
            limit: Maximum number of entries requested per page.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def create_panel(
        self, target: str, payload: dict[str, Any]
    ) -> OfficialAPIResponse:
        """Create a command panel.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            payload: New command panel fields in the QQ API format.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def get_panel(self, target: str, panel_id: str) -> OfficialAPIResponse:
        """Fetch command panel detail.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            panel_id: QQ command panel ID.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def update_panel(
        self, target: str, panel_id: str, panel: dict[str, Any]
    ) -> OfficialAPIResponse:
        """Update command panel content.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            panel_id: QQ command panel ID.
            panel: Replacement command panel object in the QQ API format.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def delete_panel(self, target: str, panel_id: str) -> OfficialAPIResponse:
        """Delete a command panel.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            panel_id: QQ command panel ID.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def update_panel_targets(
        self,
        target: str,
        panel_id: str,
        *,
        op: str,
        user_openids: list[str] | None = None,
        group_openids: list[str] | None = None,
    ) -> OfficialAPIResponse:
        """Add or remove panel target openids.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            panel_id: QQ command panel ID.
            op: Whether to add or remove the supplied targets.
            user_openids: User OpenIDs whose panel targets should change.
            group_openids: Group OpenIDs whose panel targets should change.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """

    async def request(
        self,
        target: str,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> OfficialAPIResponse:
        """Send a raw authenticated QQ Official API v2 request.

        Args:
            target: AstrBot platform instance ID or QQ Official Bot AppID.
            method: HTTP method, such as GET, POST, PUT, PATCH, or DELETE.
            path: QQ Official API path beginning with a slash.
            params: Optional URL query parameters.
            json_body: Optional JSON request body.

        Returns:
            Response envelope with the QQ API payload and diagnostic fields.
        """
