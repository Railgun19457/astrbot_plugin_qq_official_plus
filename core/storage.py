"""Single-file SQLite storage layer partitioned by Official Bot AppID."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import aiosqlite

from .models import BotInstanceInfo, GroupMappingRecord, UserMappingRecord

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS bot_registry (
    appid TEXT PRIMARY KEY,
    last_platform_id TEXT NOT NULL DEFAULT '',
    adapter_type TEXT NOT NULL DEFAULT '',
    bot_name TEXT NOT NULL DEFAULT '',
    bot_avatar TEXT NOT NULL DEFAULT '',
    bot_qq TEXT NOT NULL DEFAULT '',
    updated_at INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS group_mappings (
    appid TEXT NOT NULL,
    group_openid TEXT NOT NULL,
    group_qq TEXT NOT NULL DEFAULT '',
    group_name TEXT NOT NULL DEFAULT '',
    member_count INTEGER,
    bot_is_admin INTEGER,
    group_finger_memo TEXT NOT NULL DEFAULT '',
    group_class_text TEXT NOT NULL DEFAULT '',
    group_tags TEXT NOT NULL DEFAULT '[]',
    bot_joined_at INTEGER,
    owner_openid TEXT NOT NULL DEFAULT '',
    union_group_openid TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL DEFAULT 'event',
    last_seen_at INTEGER NOT NULL DEFAULT 0,
    updated_at INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (appid, group_openid)
);

CREATE INDEX IF NOT EXISTS idx_group_mappings_qq
    ON group_mappings (appid, group_qq);

CREATE TABLE IF NOT EXISTS user_mappings (
    appid TEXT NOT NULL,
    openid TEXT NOT NULL,
    qq TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'confirmed',
    source TEXT NOT NULL DEFAULT 'manual',
    confidence REAL NOT NULL DEFAULT 1.0,
    nickname TEXT NOT NULL DEFAULT '',
    group_card TEXT NOT NULL DEFAULT '',
    remark TEXT NOT NULL DEFAULT '',
    confirmed_at INTEGER,
    updated_at INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (appid, openid)
);

CREATE INDEX IF NOT EXISTS idx_user_mappings_qq
    ON user_mappings (appid, qq);

CREATE INDEX IF NOT EXISTS idx_user_mappings_status
    ON user_mappings (appid, status);

CREATE TABLE IF NOT EXISTS web_group_members (
    group_qq TEXT NOT NULL,
    uin TEXT NOT NULL,
    nick TEXT NOT NULL DEFAULT '',
    card TEXT NOT NULL DEFAULT '',
    role INTEGER NOT NULL DEFAULT 2,
    join_time INTEGER NOT NULL DEFAULT 0,
    last_speak_time INTEGER NOT NULL DEFAULT 0,
    synced_at INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (group_qq, uin)
);

CREATE TABLE IF NOT EXISTS observed_members (
    appid TEXT NOT NULL,
    group_openid TEXT NOT NULL,
    openid TEXT NOT NULL,
    username TEXT NOT NULL DEFAULT '',
    member_nickname TEXT NOT NULL DEFAULT '',
    member_role TEXT NOT NULL DEFAULT '',
    avatar TEXT NOT NULL DEFAULT '',
    joined_at INTEGER,
    source TEXT NOT NULL DEFAULT 'event',
    last_seen_at INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (appid, group_openid, openid)
);

CREATE INDEX IF NOT EXISTS idx_observed_members_openid
    ON observed_members (appid, openid);

CREATE TABLE IF NOT EXISTS avatar_fingerprints (
    cache_key TEXT PRIMARY KEY,
    dhash TEXT NOT NULL,
    rgb16 BLOB NOT NULL,
    sha256 TEXT NOT NULL DEFAULT '',
    is_default INTEGER NOT NULL DEFAULT 0,
    fetched_at INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS web_group_profiles (
    group_qq TEXT PRIMARY KEY,
    group_name TEXT NOT NULL DEFAULT '',
    owner_qq TEXT NOT NULL DEFAULT '',
    member_count INTEGER,
    max_member_count INTEGER,
    intro TEXT NOT NULL DEFAULT '',
    class_text TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '[]',
    create_time INTEGER,
    updated_at INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS web_friends (
    uin TEXT PRIMARY KEY,
    nick TEXT NOT NULL DEFAULT '',
    remark TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT '',
    synced_at INTEGER NOT NULL DEFAULT 0
);
"""


def _now_ts() -> int:
    return int(time.time())


class MappingStore:
    """Async SQLite repository for bots, group pairings, user mappings, and snapshots."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self._conn: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()

    async def initialize(self) -> None:
        """Open the SQLite database and ensure schema tables and indexes exist."""
        async with self._lock:
            if self._conn is not None:
                return
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = await aiosqlite.connect(self.db_path)
            conn.row_factory = aiosqlite.Row
            await conn.execute("PRAGMA journal_mode=WAL;")
            await conn.execute("PRAGMA synchronous=NORMAL;")
            await conn.executescript(SCHEMA_SQL)
            # Lightweight schema migrations for existing databases.
            async with conn.execute("PRAGMA table_info(observed_members)") as cur:
                obs_cols = {row["name"] for row in await cur.fetchall()}
            if "avatar" not in obs_cols:
                await conn.execute(
                    "ALTER TABLE observed_members ADD COLUMN avatar TEXT NOT NULL DEFAULT ''"
                )
            async with conn.execute("PRAGMA table_info(group_mappings)") as cur:
                grp_cols = {row["name"] for row in await cur.fetchall()}
            if "group_finger_memo" not in grp_cols:
                await conn.execute(
                    "ALTER TABLE group_mappings ADD COLUMN group_finger_memo TEXT NOT NULL DEFAULT ''"
                )
            if "group_class_text" not in grp_cols:
                await conn.execute(
                    "ALTER TABLE group_mappings ADD COLUMN group_class_text TEXT NOT NULL DEFAULT ''"
                )
            if "group_tags" not in grp_cols:
                await conn.execute(
                    "ALTER TABLE group_mappings ADD COLUMN group_tags TEXT NOT NULL DEFAULT '[]'"
                )
            if "bot_joined_at" not in grp_cols:
                await conn.execute(
                    "ALTER TABLE group_mappings ADD COLUMN bot_joined_at INTEGER"
                )
            if "owner_openid" not in grp_cols:
                await conn.execute(
                    "ALTER TABLE group_mappings ADD COLUMN owner_openid TEXT NOT NULL DEFAULT ''"
                )
            if "union_group_openid" not in grp_cols:
                await conn.execute(
                    "ALTER TABLE group_mappings ADD COLUMN union_group_openid TEXT NOT NULL DEFAULT ''"
                )
            await conn.commit()
            self._conn = conn

    async def close(self) -> None:
        """Close the active SQLite connection if open."""
        async with self._lock:
            if self._conn is not None:
                await self._conn.close()
                self._conn = None

    async def _db(self) -> aiosqlite.Connection:
        if self._conn is None:
            await self.initialize()
        assert self._conn is not None
        return self._conn

    # ------------------------------------------------------------------ Bots

    async def upsert_bot(
        self,
        appid: str,
        *,
        platform_id: str | None = None,
        adapter_type: str | None = None,
        bot_name: str | None = None,
        bot_avatar: str | None = None,
        bot_qq: str | None = None,
    ) -> BotInstanceInfo:
        """Insert or update metadata for an Official Bot AppID.

        Args:
            appid: Official Bot AppID.
            platform_id: Latest AstrBot platform instance ID.
            adapter_type: Adapter type name (``qq_official`` or ``qq_official_webhook``).
            bot_name: Cached bot display name from ``/users/@me``.
            bot_avatar: Cached bot avatar URL.
            bot_qq: Optional numeric QQ number of the bot for auto group matching.

        Returns:
            Updated ``BotInstanceInfo`` record.
        """
        db = await self._db()
        now = _now_ts()
        async with self._lock:
            existing = await self._fetch_bot_unlocked(db, appid)
            next_platform_id = (
                platform_id
                if platform_id is not None
                else (existing.platform_id if existing else "")
            )
            next_adapter_type = (
                adapter_type
                if adapter_type is not None
                else (existing.adapter_type if existing else "")
            )
            next_bot_name = (
                bot_name
                if bot_name is not None
                else (existing.bot_name if existing else "")
            )
            next_bot_avatar = (
                bot_avatar
                if bot_avatar is not None
                else (existing.bot_avatar if existing else "")
            )
            next_bot_qq = (
                bot_qq if bot_qq is not None else (existing.bot_qq if existing else "")
            )
            await db.execute(
                """
                INSERT INTO bot_registry
                    (appid, last_platform_id, adapter_type, bot_name, bot_avatar, bot_qq, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(appid) DO UPDATE SET
                    last_platform_id = excluded.last_platform_id,
                    adapter_type = excluded.adapter_type,
                    bot_name = excluded.bot_name,
                    bot_avatar = excluded.bot_avatar,
                    bot_qq = excluded.bot_qq,
                    updated_at = excluded.updated_at
                """,
                (
                    appid,
                    next_platform_id,
                    next_adapter_type,
                    next_bot_name,
                    next_bot_avatar,
                    next_bot_qq,
                    now,
                ),
            )
            await db.commit()
            return BotInstanceInfo(
                appid=appid,
                platform_id=next_platform_id,
                adapter_type=next_adapter_type,
                online=False,
                bot_name=next_bot_name,
                bot_avatar=next_bot_avatar,
                bot_qq=next_bot_qq,
                updated_at=now,
            )

    async def get_bot(self, appid: str) -> BotInstanceInfo | None:
        """Fetch one persisted bot registry entry by AppID.

        Args:
            appid: Official Bot AppID.

        Returns:
            Matching ``BotInstanceInfo`` or None.
        """
        db = await self._db()
        return await self._fetch_bot_unlocked(db, appid)

    async def list_bots(self) -> list[BotInstanceInfo]:
        """List all persisted bot registry entries.

        Returns:
            List of stored ``BotInstanceInfo`` records ordered by update time.
        """
        db = await self._db()
        async with db.execute(
            "SELECT * FROM bot_registry ORDER BY updated_at DESC, appid ASC"
        ) as cursor:
            rows = await cursor.fetchall()
        return [
            BotInstanceInfo(
                appid=row["appid"],
                platform_id=row["last_platform_id"],
                adapter_type=row["adapter_type"],
                online=False,
                bot_name=row["bot_name"],
                bot_avatar=row["bot_avatar"],
                bot_qq=row["bot_qq"],
                updated_at=row["updated_at"],
            )
            for row in rows
        ]

    async def _fetch_bot_unlocked(
        self, db: aiosqlite.Connection, appid: str
    ) -> BotInstanceInfo | None:
        async with db.execute(
            "SELECT * FROM bot_registry WHERE appid = ?", (appid,)
        ) as cursor:
            row = await cursor.fetchone()
        if row is None:
            return None
        return BotInstanceInfo(
            appid=row["appid"],
            platform_id=row["last_platform_id"],
            adapter_type=row["adapter_type"],
            online=False,
            bot_name=row["bot_name"],
            bot_avatar=row["bot_avatar"],
            bot_qq=row["bot_qq"],
            updated_at=row["updated_at"],
        )

    # ---------------------------------------------------------------- Groups

    async def upsert_group(
        self,
        appid: str,
        group_openid: str,
        *,
        group_qq: str | None = None,
        group_name: str | None = None,
        member_count: int | None = None,
        bot_is_admin: bool | None = None,
        group_finger_memo: str | None = None,
        group_class_text: str | None = None,
        group_tags: Sequence[str] | None = None,
        bot_joined_at: int | None = None,
        owner_openid: str | None = None,
        union_group_openid: str | None = None,
        source: str | None = None,
        touch_seen: bool = False,
    ) -> GroupMappingRecord:
        """Create or update a group_openid record for an AppID.

        Args:
            appid: Official Bot AppID.
            group_openid: Official group OpenID.
            group_qq: Optional numeric QQ group number.
            group_name: Optional group display name.
            member_count: Optional member count from official group info API.
            bot_is_admin: Optional admin status from official bot_state API.
            group_finger_memo: Optional group description from official ``/info``.
            group_class_text: Optional group category text from official ``/info``.
            group_tags: Optional group tag list from official ``/info``.
            bot_joined_at: Optional Unix timestamp when bot joined this group.
            source: Origin label such as ``event``, ``manual``, or ``auto_match``.
            touch_seen: Whether to refresh ``last_seen_at`` to now.

        Returns:
            Updated ``GroupMappingRecord``.
        """
        db = await self._db()
        now = _now_ts()
        async with self._lock:
            existing = await self._fetch_group_unlocked(db, appid, group_openid)
            next_qq = (
                group_qq.strip()
                if group_qq is not None
                else (existing.group_qq if existing else "")
            )
            next_name = (
                group_name.strip()
                if group_name is not None and group_name.strip()
                else (existing.group_name if existing else "")
            )
            next_count = (
                member_count
                if member_count is not None
                else (existing.member_count if existing else None)
            )
            next_admin = (
                bot_is_admin
                if bot_is_admin is not None
                else (existing.bot_is_admin if existing else None)
            )
            next_memo = (
                group_finger_memo.strip()
                if group_finger_memo is not None
                else (existing.group_finger_memo if existing else "")
            )
            next_class = (
                group_class_text.strip()
                if group_class_text is not None
                else (existing.group_class_text if existing else "")
            )
            next_tags = (
                [str(t).strip() for t in group_tags if str(t).strip()]
                if group_tags is not None
                else (list(existing.group_tags) if existing else [])
            )
            next_bot_joined = (
                int(bot_joined_at)
                if bot_joined_at is not None
                else (existing.bot_joined_at if existing else None)
            )
            next_owner_openid = (
                owner_openid.strip()
                if owner_openid is not None and owner_openid.strip()
                else (existing.owner_openid if existing else "")
            )
            next_union_group_openid = (
                union_group_openid.strip()
                if union_group_openid is not None and union_group_openid.strip()
                else (existing.union_group_openid if existing else "")
            )
            next_source = (
                source
                if source is not None
                else (existing.source if existing else "event")
            )
            next_seen = (
                now if touch_seen else (existing.last_seen_at if existing else now)
            )
            admin_int = None if next_admin is None else (1 if next_admin else 0)
            tags_json = json.dumps(next_tags, ensure_ascii=False)
            await db.execute(
                """
                INSERT INTO group_mappings
                    (appid, group_openid, group_qq, group_name, member_count,
                     bot_is_admin, group_finger_memo, group_class_text, group_tags,
                     bot_joined_at, owner_openid, union_group_openid,
                     source, last_seen_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(appid, group_openid) DO UPDATE SET
                    group_qq = excluded.group_qq,
                    group_name = excluded.group_name,
                    member_count = excluded.member_count,
                    bot_is_admin = excluded.bot_is_admin,
                    group_finger_memo = excluded.group_finger_memo,
                    group_class_text = excluded.group_class_text,
                    group_tags = excluded.group_tags,
                    bot_joined_at = excluded.bot_joined_at,
                    owner_openid = excluded.owner_openid,
                    union_group_openid = excluded.union_group_openid,
                    source = excluded.source,
                    last_seen_at = excluded.last_seen_at,
                    updated_at = excluded.updated_at
                """,
                (
                    appid,
                    group_openid,
                    next_qq,
                    next_name,
                    next_count,
                    admin_int,
                    next_memo,
                    next_class,
                    tags_json,
                    next_bot_joined,
                    next_owner_openid,
                    next_union_group_openid,
                    next_source,
                    next_seen,
                    now,
                ),
            )
            await db.commit()
            return GroupMappingRecord(
                appid=appid,
                group_openid=group_openid,
                group_qq=next_qq,
                group_name=next_name,
                member_count=next_count,
                bot_is_admin=next_admin,
                group_finger_memo=next_memo,
                group_class_text=next_class,
                group_tags=next_tags,
                bot_joined_at=next_bot_joined,
                owner_openid=next_owner_openid,
                union_group_openid=next_union_group_openid,
                source=next_source,
                last_seen_at=next_seen,
                updated_at=now,
            )

    async def delete_group(self, appid: str, group_openid: str) -> bool:
        """Delete a group mapping entry and its observed member cache.

        Args:
            appid: Official Bot AppID.
            group_openid: Target group OpenID.

        Returns:
            True if a group row was removed.
        """
        db = await self._db()
        async with self._lock:
            cur = await db.execute(
                "DELETE FROM group_mappings WHERE appid = ? AND group_openid = ?",
                (appid, group_openid),
            )
            await db.execute(
                "DELETE FROM observed_members WHERE appid = ? AND group_openid = ?",
                (appid, group_openid),
            )
            await db.commit()
            return cur.rowcount > 0

    async def get_group(
        self, appid: str, group_openid: str
    ) -> GroupMappingRecord | None:
        """Fetch one group record by AppID and group_openid.

        Args:
            appid: Official Bot AppID.
            group_openid: Target group OpenID.

        Returns:
            Matching ``GroupMappingRecord`` or None.
        """
        db = await self._db()
        return await self._fetch_group_unlocked(db, appid, group_openid)

    async def resolve_group_qq(self, appid: str, group_openid: str) -> str | None:
        """Resolve paired numeric QQ group number from group_openid.

        Args:
            appid: Official Bot AppID.
            group_openid: Target group OpenID.

        Returns:
            Numeric QQ group string, or None when unpaired.
        """
        record = await self.get_group(appid, group_openid)
        if record and record.group_qq:
            return record.group_qq
        return None

    async def resolve_group_openid(self, appid: str, group_qq: str) -> str | None:
        """Resolve group_openid from paired numeric QQ group number.

        Args:
            appid: Official Bot AppID.
            group_qq: Numeric QQ group number.

        Returns:
            Group OpenID string, or None when unpaired.
        """
        db = await self._db()
        async with db.execute(
            """
            SELECT group_openid FROM group_mappings
            WHERE appid = ? AND group_qq = ?
            ORDER BY updated_at DESC LIMIT 1
            """,
            (appid, str(group_qq).strip()),
        ) as cursor:
            row = await cursor.fetchone()
        return str(row["group_openid"]) if row else None

    async def list_groups(self, appid: str) -> list[GroupMappingRecord]:
        """List all registered groups for one Official Bot AppID.

        Args:
            appid: Official Bot AppID.

        Returns:
            List of ``GroupMappingRecord`` sorted by activity.
        """
        db = await self._db()
        async with db.execute(
            """
            SELECT * FROM group_mappings
            WHERE appid = ?
            ORDER BY last_seen_at DESC, updated_at DESC
            """,
            (appid,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [self._row_to_group(row) for row in rows]

    async def _fetch_group_unlocked(
        self, db: aiosqlite.Connection, appid: str, group_openid: str
    ) -> GroupMappingRecord | None:
        async with db.execute(
            "SELECT * FROM group_mappings WHERE appid = ? AND group_openid = ?",
            (appid, group_openid),
        ) as cursor:
            row = await cursor.fetchone()
        return self._row_to_group(row) if row else None

    @staticmethod
    def _row_to_group(row: aiosqlite.Row) -> GroupMappingRecord:
        row_keys = set(row.keys())
        raw_admin = row["bot_is_admin"]
        raw_tags = row["group_tags"] if "group_tags" in row_keys else "[]"
        try:
            parsed_tags = json.loads(raw_tags or "[]")
            tags = (
                [str(t).strip() for t in parsed_tags if str(t).strip()]
                if isinstance(parsed_tags, list)
                else []
            )
        except ValueError:
            tags = []
        return GroupMappingRecord(
            appid=row["appid"],
            group_openid=row["group_openid"],
            group_qq=row["group_qq"],
            group_name=row["group_name"],
            member_count=row["member_count"],
            bot_is_admin=None if raw_admin is None else bool(raw_admin),
            group_finger_memo=row["group_finger_memo"]
            if "group_finger_memo" in row_keys
            else "",
            group_class_text=row["group_class_text"]
            if "group_class_text" in row_keys
            else "",
            group_tags=tags,
            bot_joined_at=row["bot_joined_at"] if "bot_joined_at" in row_keys else None,
            owner_openid=row["owner_openid"] if "owner_openid" in row_keys else "",
            union_group_openid=row["union_group_openid"]
            if "union_group_openid" in row_keys
            else "",
            source=row["source"],
            last_seen_at=row["last_seen_at"],
            updated_at=row["updated_at"],
        )

    # --------------------------------------------------------- User mappings

    async def upsert_user_mapping(
        self,
        appid: str,
        openid: str,
        qq: str,
        *,
        status: str = "confirmed",
        source: str = "manual",
        confidence: float = 1.0,
        nickname: str | None = None,
        group_card: str | None = None,
        remark: str | None = None,
        overwrite_confirmed: bool = True,
    ) -> tuple[UserMappingRecord, bool]:
        """Insert or update an OpenID-to-QQ mapping for an AppID.

        Args:
            appid: Official Bot AppID.
            openid: User OpenID (``member_openid`` or ``user_openid``).
            qq: Numeric QQ number.
            status: ``confirmed`` or ``candidate``.
            source: Provenance string such as ``manual`` or ``official_members_sync``.
            confidence: Match confidence in ``[0.0, 1.0]``.
            nickname: Optional QQ nickname snapshot.
            group_card: Optional group card snapshot.
            remark: Optional operator remark.
            overwrite_confirmed: When False, an existing ``confirmed`` mapping will
                not be overwritten by a lower-trust candidate update.

        Returns:
            Tuple of ``(record, changed)``.
        """
        db = await self._db()
        now = _now_ts()
        clean_openid = openid.strip()
        clean_qq = str(qq).strip()
        clean_status = "confirmed" if status == "confirmed" else "candidate"
        async with self._lock:
            existing = await self._fetch_mapping_unlocked(db, appid, clean_openid)
            if (
                existing is not None
                and existing.status == "confirmed"
                and not overwrite_confirmed
            ):
                return existing, False

            next_nick = (
                nickname.strip()
                if nickname is not None
                else (existing.nickname if existing else "")
            )
            next_card = (
                group_card.strip()
                if group_card is not None
                else (existing.group_card if existing else "")
            )
            next_remark = (
                remark.strip()
                if remark is not None
                else (existing.remark if existing else "")
            )
            confirmed_at = (
                now
                if clean_status == "confirmed"
                else (
                    existing.confirmed_at
                    if existing and existing.status == "confirmed"
                    else None
                )
            )
            await db.execute(
                """
                INSERT INTO user_mappings
                    (appid, openid, qq, status, source, confidence, nickname,
                     group_card, remark, confirmed_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(appid, openid) DO UPDATE SET
                    qq = excluded.qq,
                    status = excluded.status,
                    source = excluded.source,
                    confidence = excluded.confidence,
                    nickname = excluded.nickname,
                    group_card = excluded.group_card,
                    remark = excluded.remark,
                    confirmed_at = excluded.confirmed_at,
                    updated_at = excluded.updated_at
                """,
                (
                    appid,
                    clean_openid,
                    clean_qq,
                    clean_status,
                    source,
                    float(confidence),
                    next_nick,
                    next_card,
                    next_remark,
                    confirmed_at,
                    now,
                ),
            )
            await db.commit()
            return (
                UserMappingRecord(
                    appid=appid,
                    openid=clean_openid,
                    qq=clean_qq,
                    status=clean_status,
                    source=source,
                    confidence=float(confidence),
                    nickname=next_nick,
                    group_card=next_card,
                    remark=next_remark,
                    confirmed_at=confirmed_at,
                    updated_at=now,
                ),
                True,
            )

    async def confirm_mapping(
        self, appid: str, openid: str
    ) -> UserMappingRecord | None:
        """Promote an existing candidate mapping to ``confirmed``.

        Args:
            appid: Official Bot AppID.
            openid: Target user OpenID.

        Returns:
            Updated record or None if not found.
        """
        db = await self._db()
        now = _now_ts()
        async with self._lock:
            cur = await db.execute(
                """
                UPDATE user_mappings
                SET status = 'confirmed', confidence = 1.0, confirmed_at = ?, updated_at = ?
                WHERE appid = ? AND openid = ?
                """,
                (now, now, appid, openid.strip()),
            )
            await db.commit()
            if cur.rowcount == 0:
                return None
            return await self._fetch_mapping_unlocked(db, appid, openid.strip())

    async def confirm_high_confidence_candidates(
        self, appid: str, *, min_confidence: float = 0.80
    ) -> int:
        """Batch-confirm candidate mappings whose confidence meets the threshold.

        Args:
            appid: Official Bot AppID.
            min_confidence: Minimum confidence required to confirm.

        Returns:
            Number of confirmed records.
        """
        db = await self._db()
        now = _now_ts()
        async with self._lock:
            cur = await db.execute(
                """
                UPDATE user_mappings
                SET status = 'confirmed', confirmed_at = ?, updated_at = ?
                WHERE appid = ? AND status = 'candidate' AND confidence >= ?
                """,
                (now, now, appid, float(min_confidence)),
            )
            await db.commit()
            return cur.rowcount

    async def delete_user_mapping(self, appid: str, openid: str) -> bool:
        """Delete one user mapping by AppID and OpenID.

        Args:
            appid: Official Bot AppID.
            openid: Target user OpenID.

        Returns:
            True if a row was deleted.
        """
        db = await self._db()
        async with self._lock:
            cur = await db.execute(
                "DELETE FROM user_mappings WHERE appid = ? AND openid = ?",
                (appid, openid.strip()),
            )
            await db.commit()
            return cur.rowcount > 0

    async def get_user_mapping(
        self, appid: str, openid: str
    ) -> UserMappingRecord | None:
        """Fetch one user mapping record regardless of status.

        Args:
            appid: Official Bot AppID.
            openid: Target user OpenID.

        Returns:
            Matching ``UserMappingRecord`` or None.
        """
        db = await self._db()
        return await self._fetch_mapping_unlocked(db, appid, openid.strip())

    async def resolve_confirmed_qq(self, appid: str, openid: str) -> str | None:
        """Resolve a strictly confirmed QQ number for one OpenID.

        Args:
            appid: Official Bot AppID.
            openid: Target user OpenID.

        Returns:
            Confirmed numeric QQ string, or None.
        """
        db = await self._db()
        async with db.execute(
            """
            SELECT qq FROM user_mappings
            WHERE appid = ? AND openid = ? AND status = 'confirmed'
            LIMIT 1
            """,
            (appid, openid.strip()),
        ) as cursor:
            row = await cursor.fetchone()
        return str(row["qq"]) if row and row["qq"] else None

    async def resolve_confirmed_openid(self, appid: str, qq: str) -> str | None:
        """Reverse-resolve a strictly confirmed OpenID from a numeric QQ number.

        Args:
            appid: Official Bot AppID.
            qq: Numeric QQ number.

        Returns:
            Confirmed OpenID string, or None.
        """
        db = await self._db()
        async with db.execute(
            """
            SELECT openid FROM user_mappings
            WHERE appid = ? AND qq = ? AND status = 'confirmed'
            ORDER BY confirmed_at DESC, updated_at DESC
            LIMIT 1
            """,
            (appid, str(qq).strip()),
        ) as cursor:
            row = await cursor.fetchone()
        return str(row["openid"]) if row else None

    async def batch_resolve_confirmed_qq(
        self, appid: str, openids: Iterable[str]
    ) -> dict[str, str]:
        """Batch-resolve confirmed QQ numbers for multiple OpenIDs.

        Args:
            appid: Official Bot AppID.
            openids: OpenIDs to look up.

        Returns:
            Mapping of ``openid -> qq`` for confirmed records only.
        """
        cleaned = [oid.strip() for oid in openids if str(oid or "").strip()]
        if not cleaned:
            return {}
        db = await self._db()
        placeholders = ",".join("?" for _ in cleaned)
        async with db.execute(
            f"""
            SELECT openid, qq FROM user_mappings
            WHERE appid = ? AND status = 'confirmed' AND openid IN ({placeholders})
            """,
            (appid, *cleaned),
        ) as cursor:
            rows = await cursor.fetchall()
        return {str(row["openid"]): str(row["qq"]) for row in rows if row["qq"]}

    async def list_user_mappings(
        self,
        appid: str,
        *,
        status: str = "all",
        keyword: str = "",
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[UserMappingRecord], int]:
        """Query paginated user mappings with status and keyword filters.

        Args:
            appid: Official Bot AppID.
            status: ``all``, ``confirmed``, or ``candidate``.
            keyword: Optional substring matched against openid, qq, nickname, card, remark.
            page: 1-based page number.
            page_size: Page size (capped between 1 and 200).

        Returns:
            Tuple of ``(items, total_count)``.
        """
        db = await self._db()
        page = max(1, page)
        page_size = max(1, min(200, page_size))
        clauses = ["appid = ?"]
        params: list[Any] = [appid]
        if status in {"confirmed", "candidate"}:
            clauses.append("status = ?")
            params.append(status)
        kw = keyword.strip()
        if kw:
            like = f"%{kw}%"
            clauses.append(
                "(openid LIKE ? OR qq LIKE ? OR nickname LIKE ? OR group_card LIKE ? OR remark LIKE ?)"
            )
            params.extend([like, like, like, like, like])
        where = " AND ".join(clauses)

        async with db.execute(
            f"SELECT COUNT(*) AS cnt FROM user_mappings WHERE {where}",
            params,
        ) as cursor:
            count_row = await cursor.fetchone()
        total = int(count_row["cnt"]) if count_row else 0

        offset = (page - 1) * page_size
        async with db.execute(
            f"""
            SELECT * FROM user_mappings
            WHERE {where}
            ORDER BY CASE status WHEN 'candidate' THEN 0 ELSE 1 END,
                     updated_at DESC, openid ASC
            LIMIT ? OFFSET ?
            """,
            (*params, page_size, offset),
        ) as cursor:
            rows = await cursor.fetchall()
        return [self._row_to_mapping(row) for row in rows], total

    async def export_user_mappings(self, appid: str) -> list[UserMappingRecord]:
        """Export all user mappings for one Official Bot AppID.

        Args:
            appid: Official Bot AppID.

        Returns:
            All stored ``UserMappingRecord`` rows for the AppID.
        """
        db = await self._db()
        async with db.execute(
            "SELECT * FROM user_mappings WHERE appid = ? ORDER BY updated_at DESC",
            (appid,),
        ) as cursor:
            rows = await cursor.fetchall()
        return [self._row_to_mapping(row) for row in rows]

    async def get_stats(self, appid: str) -> dict[str, int]:
        """Return aggregate counts for one Official Bot AppID.

        Args:
            appid: Official Bot AppID.

        Returns:
            Dictionary with confirmed, candidate, group, paired_group, and web_group counts.
        """
        db = await self._db()
        async with db.execute(
            """
            SELECT
                SUM(CASE WHEN status = 'confirmed' THEN 1 ELSE 0 END) AS confirmed,
                SUM(CASE WHEN status = 'candidate' THEN 1 ELSE 0 END) AS candidate
            FROM user_mappings WHERE appid = ?
            """,
            (appid,),
        ) as cur:
            u_row = await cur.fetchone()
        async with db.execute(
            """
            SELECT
                COUNT(*) AS total_groups,
                SUM(CASE WHEN group_qq != '' THEN 1 ELSE 0 END) AS paired_groups
            FROM group_mappings WHERE appid = ?
            """,
            (appid,),
        ) as cur:
            g_row = await cur.fetchone()
        async with db.execute(
            "SELECT COUNT(DISTINCT group_qq) AS web_groups FROM web_group_members"
        ) as cur:
            w_row = await cur.fetchone()
        async with db.execute(
            """
            SELECT COUNT(DISTINCT om.openid) AS unmapped_observed
            FROM observed_members om
            LEFT JOIN user_mappings um
                ON om.appid = um.appid AND om.openid = um.openid
            WHERE om.appid = ? AND um.openid IS NULL
            """,
            (appid,),
        ) as cur:
            o_row = await cur.fetchone()
        async with db.execute("SELECT COUNT(*) AS cnt FROM web_friends") as cur:
            f_row = await cur.fetchone()
        return {
            "confirmed_mappings": int((u_row["confirmed"] if u_row else 0) or 0),
            "candidate_mappings": int((u_row["candidate"] if u_row else 0) or 0),
            "total_groups": int((g_row["total_groups"] if g_row else 0) or 0),
            "paired_groups": int((g_row["paired_groups"] if g_row else 0) or 0),
            "web_synced_groups": int((w_row["web_groups"] if w_row else 0) or 0),
            "web_friends": int((f_row["cnt"] if f_row else 0) or 0),
            "unmapped_observed": int((o_row["unmapped_observed"] if o_row else 0) or 0),
        }

    async def _fetch_mapping_unlocked(
        self, db: aiosqlite.Connection, appid: str, openid: str
    ) -> UserMappingRecord | None:
        async with db.execute(
            "SELECT * FROM user_mappings WHERE appid = ? AND openid = ?",
            (appid, openid),
        ) as cursor:
            row = await cursor.fetchone()
        return self._row_to_mapping(row) if row else None

    @staticmethod
    def _row_to_mapping(row: aiosqlite.Row) -> UserMappingRecord:
        return UserMappingRecord(
            appid=row["appid"],
            openid=row["openid"],
            qq=row["qq"],
            status=row["status"],
            source=row["source"],
            confidence=float(row["confidence"]),
            nickname=row["nickname"],
            group_card=row["group_card"],
            remark=row["remark"],
            confirmed_at=row["confirmed_at"],
            updated_at=row["updated_at"],
        )

    # ------------------------------------------ Web snapshots & observations

    async def replace_web_group_members(
        self, group_qq: str, members: Sequence[dict[str, Any]]
    ) -> int:
        """Atomically replace the cached web member snapshot for one numeric QQ group.

        Args:
            group_qq: Numeric QQ group number.
            members: Complete deduplicated member dicts from ``qun.qq.com``.

        Returns:
            Number of rows written.
        """
        db = await self._db()
        now = _now_ts()
        clean_group_qq = str(group_qq).strip()
        rows = [
            (
                clean_group_qq,
                str(item.get("uin", "")).strip(),
                str(item.get("nick", "") or ""),
                str(item.get("card", "") or ""),
                int(item.get("role", 2)),
                int(item.get("join_time", 0) or 0),
                int(item.get("last_speak_time", 0) or 0),
                now,
            )
            for item in members
            if str(item.get("uin", "")).strip()
        ]
        async with self._lock:
            try:
                await db.execute(
                    "DELETE FROM web_group_members WHERE group_qq = ?",
                    (clean_group_qq,),
                )
                if rows:
                    await db.executemany(
                        """
                        INSERT INTO web_group_members
                            (group_qq, uin, nick, card, role, join_time, last_speak_time, synced_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        rows,
                    )
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
        return len(rows)

    async def list_web_group_members(self, group_qq: str) -> list[dict[str, Any]]:
        """Load cached web member records for one numeric QQ group.

        Args:
            group_qq: Numeric QQ group number.

        Returns:
            List of member dictionaries.
        """
        db = await self._db()
        async with db.execute(
            "SELECT * FROM web_group_members WHERE group_qq = ? ORDER BY role ASC, join_time ASC",
            (str(group_qq).strip(),),
        ) as cursor:
            rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def list_all_web_group_members(self) -> list[dict[str, Any]]:
        """Load deduplicated cached web member records across all synced QQ groups.

        Returns:
            Deduplicated list of web member dictionaries keyed by ``uin``.
        """
        db = await self._db()
        async with db.execute(
            "SELECT * FROM web_group_members ORDER BY synced_at DESC"
        ) as cursor:
            rows = await cursor.fetchall()
        seen: set[str] = set()
        result: list[dict[str, Any]] = []
        for row in rows:
            uin = str(row["uin"])
            if uin in seen:
                continue
            seen.add(uin)
            result.append(dict(row))
        return result

    async def get_avatar_fingerprints(
        self, cache_keys: Sequence[str], *, max_age_sec: int = 86400
    ) -> dict[str, dict[str, Any]]:
        """Load non-expired cached avatar fingerprints by key.

        Args:
            cache_keys: Keys such as ``oid:{appid}:{openid}`` or ``qq:{uin}``.
            max_age_sec: Maximum age in seconds before a cached fingerprint expires.

        Returns:
            Mapping of ``cache_key -> row dict``.
        """
        keys = [str(k).strip() for k in cache_keys if str(k).strip()]
        if not keys:
            return {}
        db = await self._db()
        cutoff = _now_ts() - max(0, int(max_age_sec))
        result: dict[str, dict[str, Any]] = {}
        # Chunk IN queries to stay well below SQLite's variable limit.
        for start in range(0, len(keys), 400):
            chunk = keys[start : start + 400]
            placeholders = ",".join("?" for _ in chunk)
            async with db.execute(
                f"""
                SELECT * FROM avatar_fingerprints
                WHERE fetched_at >= ? AND cache_key IN ({placeholders})
                """,
                (cutoff, *chunk),
            ) as cursor:
                rows = await cursor.fetchall()
            for row in rows:
                result[str(row["cache_key"])] = dict(row)
        return result

    async def upsert_avatar_fingerprints(self, items: Sequence[dict[str, Any]]) -> int:
        """Persist computed avatar fingerprints into SQLite cache.

        Args:
            items: Sequence of fingerprint dicts with ``cache_key``, ``dhash``,
                ``rgb16``, ``sha256``, ``is_default``, and ``fetched_at``.

        Returns:
            Number of rows written.
        """
        rows = [
            (
                str(item["cache_key"]),
                str(item["dhash"]),
                bytes(item["rgb16"]),
                str(item.get("sha256") or ""),
                1 if item.get("is_default") else 0,
                int(item.get("fetched_at") or _now_ts()),
            )
            for item in items
            if item.get("cache_key")
        ]
        if not rows:
            return 0
        db = await self._db()
        async with self._lock:
            await db.executemany(
                """
                INSERT INTO avatar_fingerprints
                    (cache_key, dhash, rgb16, sha256, is_default, fetched_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    dhash = excluded.dhash,
                    rgb16 = excluded.rgb16,
                    sha256 = excluded.sha256,
                    is_default = excluded.is_default,
                    fetched_at = excluded.fetched_at
                """,
                rows,
            )
            await db.commit()
        return len(rows)

    async def list_web_snapshot_summaries(self) -> list[dict[str, Any]]:
        """Summarize all numeric QQ groups that have a cached web member snapshot.

        Returns:
            List of dicts with ``group_qq``, ``member_count``, and ``synced_at``.
        """
        db = await self._db()
        async with db.execute(
            """
            SELECT group_qq, COUNT(*) AS member_count, MAX(synced_at) AS synced_at
            FROM web_group_members
            GROUP BY group_qq
            ORDER BY synced_at DESC
            """
        ) as cursor:
            rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    async def upsert_web_group_profile(
        self,
        group_qq: str,
        *,
        group_name: str | None = None,
        owner_qq: str | None = None,
        member_count: int | None = None,
        max_member_count: int | None = None,
        intro: str | None = None,
        class_text: str | None = None,
        tags: Sequence[str] | None = None,
        create_time: int | None = None,
    ) -> None:
        """Persist rich web-side metadata for one numeric QQ group.

        Args:
            group_qq: Numeric QQ group number.
            group_name: Optional group name.
            owner_qq: Optional owner QQ number.
            member_count: Optional member count.
            max_member_count: Optional max capacity.
            intro: Optional group introduction.
            class_text: Optional group category text.
            tags: Optional group tags list.
            create_time: Optional group creation Unix timestamp.
        """
        clean_gc = str(group_qq or "").strip()
        if not clean_gc:
            return
        db = await self._db()
        now = _now_ts()
        async with self._lock:
            async with db.execute(
                "SELECT * FROM web_group_profiles WHERE group_qq = ?", (clean_gc,)
            ) as cur:
                existing = await cur.fetchone()
            next_name = (
                group_name.strip()
                if group_name is not None and group_name.strip()
                else (existing["group_name"] if existing else "")
            )
            next_owner = (
                owner_qq.strip()
                if owner_qq is not None and owner_qq.strip()
                else (existing["owner_qq"] if existing else "")
            )
            next_count = (
                member_count
                if member_count is not None
                else (existing["member_count"] if existing else None)
            )
            next_max = (
                max_member_count
                if max_member_count is not None
                else (existing["max_member_count"] if existing else None)
            )
            next_intro = (
                intro.strip()
                if intro is not None
                else (existing["intro"] if existing else "")
            )
            next_class = (
                class_text.strip()
                if class_text is not None
                else (existing["class_text"] if existing else "")
            )
            if tags is not None:
                next_tags_json = json.dumps(
                    [str(t).strip() for t in tags if str(t).strip()],
                    ensure_ascii=False,
                )
            else:
                next_tags_json = existing["tags"] if existing else "[]"
            next_create = (
                create_time
                if create_time is not None
                else (existing["create_time"] if existing else None)
            )
            await db.execute(
                """
                INSERT INTO web_group_profiles
                    (group_qq, group_name, owner_qq, member_count, max_member_count,
                     intro, class_text, tags, create_time, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(group_qq) DO UPDATE SET
                    group_name = excluded.group_name,
                    owner_qq = excluded.owner_qq,
                    member_count = excluded.member_count,
                    max_member_count = excluded.max_member_count,
                    intro = excluded.intro,
                    class_text = excluded.class_text,
                    tags = excluded.tags,
                    create_time = excluded.create_time,
                    updated_at = excluded.updated_at
                """,
                (
                    clean_gc,
                    next_name,
                    next_owner,
                    next_count,
                    next_max,
                    next_intro,
                    next_class,
                    next_tags_json,
                    next_create,
                    now,
                ),
            )
            await db.commit()

    async def list_web_group_profiles(self) -> dict[str, dict[str, Any]]:
        """Load all cached web group metadata keyed by ``group_qq``.

        Returns:
            Mapping of ``group_qq -> profile dict`` (with decoded ``tags`` list).
        """
        db = await self._db()
        async with db.execute("SELECT * FROM web_group_profiles") as cursor:
            rows = await cursor.fetchall()
        profiles: dict[str, dict[str, Any]] = {}
        for row in rows:
            item = dict(row)
            try:
                parsed = json.loads(item.get("tags") or "[]")
                item["tags"] = parsed if isinstance(parsed, list) else []
            except ValueError:
                item["tags"] = []
            profiles[str(item["group_qq"])] = item
        return profiles

    async def replace_web_friends(self, friends: Sequence[dict[str, Any]]) -> int:
        """Replace cached QQ friend list scraped from ``qun_mgr/get_friend_list``.

        Args:
            friends: List of friend dicts with ``uin``, ``nick``, ``remark``, ``category``.

        Returns:
            Number of rows written.
        """
        db = await self._db()
        now = _now_ts()
        rows = [
            (
                str(item.get("uin") or "").strip(),
                str(item.get("nick") or "").strip(),
                str(item.get("remark") or "").strip(),
                str(item.get("category") or "").strip(),
                now,
            )
            for item in friends
            if str(item.get("uin") or "").strip().isdigit()
        ]
        async with self._lock:
            try:
                await db.execute("DELETE FROM web_friends")
                if rows:
                    await db.executemany(
                        """
                        INSERT INTO web_friends (uin, nick, remark, category, synced_at)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        rows,
                    )
                await db.commit()
            except BaseException:
                await db.rollback()
                raise
        return len(rows)

    async def list_web_friends(self) -> list[dict[str, Any]]:
        """Return cached QQ friends formatted compatibly with web member dicts.

        Returns:
            List of dicts with ``uin``, ``nick``, ``card`` (remark), ``role``, ``join_time``.
        """
        db = await self._db()
        async with db.execute(
            "SELECT * FROM web_friends ORDER BY synced_at DESC, uin ASC"
        ) as cursor:
            rows = await cursor.fetchall()
        return [
            {
                "uin": str(row["uin"]),
                "nick": str(row["nick"] or ""),
                "card": str(row["remark"] or ""),
                "category": str(row["category"] or ""),
                "role": 2,
                "join_time": 0,
                "last_speak_time": 0,
            }
            for row in rows
        ]

    async def upsert_observed_members(
        self,
        appid: str,
        group_openid: str,
        members: Sequence[dict[str, Any]],
        *,
        source: str = "event",
        replace_official: bool = False,
    ) -> int:
        """Persist members seen via Official Bot events or the official members API.

        Args:
            appid: Official Bot AppID.
            group_openid: Target group OpenID.
            members: Member dicts containing ``openid`` and optional profile fields.
            source: ``event`` or ``official_api``.
            replace_official: When True, remove previous ``official_api`` rows for
                this group before inserting fresh full-list results.

        Returns:
            Number of rows upserted.
        """
        db = await self._db()
        now = _now_ts()
        async with self._lock:
            if replace_official:
                await db.execute(
                    """
                    DELETE FROM observed_members
                    WHERE appid = ? AND group_openid = ? AND source = 'official_api'
                    """,
                    (appid, group_openid),
                )
            count = 0
            for item in members:
                openid = str(
                    item.get("openid") or item.get("member_openid") or ""
                ).strip()
                if not openid:
                    continue
                username = str(item.get("username") or "").strip()
                member_nickname = str(item.get("member_nickname") or "").strip()
                member_role = str(item.get("member_role") or "").strip()
                avatar = str(item.get("avatar") or "").strip()
                joined_at = item.get("joined_at")
                joined_int = int(joined_at) if joined_at is not None else None
                raw_seen = item.get("last_seen_at")
                seen_int = (
                    int(raw_seen) if raw_seen is not None and int(raw_seen) > 0 else now
                )
                await db.execute(
                    """
                    INSERT INTO observed_members
                        (appid, group_openid, openid, username, member_nickname,
                         member_role, avatar, joined_at, source, last_seen_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(appid, group_openid, openid) DO UPDATE SET
                        username = CASE WHEN excluded.username != '' THEN excluded.username ELSE observed_members.username END,
                        member_nickname = CASE WHEN excluded.member_nickname != '' THEN excluded.member_nickname ELSE observed_members.member_nickname END,
                        member_role = CASE WHEN excluded.member_role != '' THEN excluded.member_role ELSE observed_members.member_role END,
                        avatar = CASE WHEN excluded.avatar != '' THEN excluded.avatar ELSE observed_members.avatar END,
                        joined_at = COALESCE(excluded.joined_at, observed_members.joined_at),
                        source = CASE WHEN excluded.source = 'official_api' THEN 'official_api' ELSE observed_members.source END,
                        last_seen_at = MAX(observed_members.last_seen_at, excluded.last_seen_at)
                    """,
                    (
                        appid,
                        group_openid,
                        openid,
                        username,
                        member_nickname,
                        member_role,
                        avatar,
                        joined_int,
                        source,
                        seen_int,
                    ),
                )
                count += 1
            await db.commit()
        return count

    async def update_observed_user_profile(
        self,
        appid: str,
        openid: str,
        *,
        username: str = "",
        avatar: str = "",
    ) -> int:
        """Update username and avatar across all observed rows for one OpenID.

        Args:
            appid: Official Bot AppID.
            openid: Target user OpenID.
            username: Official QQ username from ``/v2/users/{user_openid}/info``.
            avatar: Official avatar URL.

        Returns:
            Number of updated rows.
        """
        clean_oid = openid.strip()
        clean_user = username.strip()
        clean_avatar = avatar.strip()
        if not clean_oid or (not clean_user and not clean_avatar):
            return 0
        db = await self._db()
        async with self._lock:
            cur = await db.execute(
                """
                UPDATE observed_members
                SET username = CASE WHEN ? != '' THEN ? ELSE username END,
                    avatar = CASE WHEN ? != '' THEN ? ELSE avatar END
                WHERE appid = ? AND openid = ?
                """,
                (clean_user, clean_user, clean_avatar, clean_avatar, appid, clean_oid),
            )
            await db.commit()
            return cur.rowcount

    async def list_unmapped_observed_members(
        self, appid: str, *, keyword: str = ""
    ) -> list[dict[str, Any]]:
        """List observed OpenIDs for one AppID that do not yet exist in ``user_mappings``.

        Args:
            appid: Official Bot AppID.
            keyword: Optional substring matched against openid, username, card, or group name.

        Returns:
            Deduplicated list of observed user dicts ordered by ``last_seen_at`` desc.
        """
        db = await self._db()
        clauses = ["om.appid = ?", "um.openid IS NULL"]
        params: list[Any] = [appid]
        kw = keyword.strip()
        if kw:
            like = f"%{kw}%"
            clauses.append(
                "(om.openid LIKE ? OR om.username LIKE ? OR om.member_nickname LIKE ? OR COALESCE(gm.group_name, '') LIKE ?)"
            )
            params.extend([like, like, like, like])
        where = " AND ".join(clauses)
        async with db.execute(
            f"""
            SELECT om.*, COALESCE(gm.group_name, '') AS group_name,
                   COALESCE(gm.group_qq, '') AS group_qq
            FROM observed_members om
            LEFT JOIN user_mappings um
                ON om.appid = um.appid AND om.openid = um.openid
            LEFT JOIN group_mappings gm
                ON om.appid = gm.appid AND om.group_openid = gm.group_openid
            WHERE {where}
            ORDER BY om.last_seen_at DESC
            """,
            params,
        ) as cursor:
            rows = await cursor.fetchall()

        seen: set[str] = set()
        result: list[dict[str, Any]] = []
        for row in rows:
            oid = str(row["openid"])
            if oid in seen:
                continue
            seen.add(oid)
            result.append(dict(row))
        return result

    async def list_observed_members(
        self, appid: str, group_openid: str, *, openid: str = ""
    ) -> list[dict[str, Any]]:
        """List official-side observed members for one group.

        Args:
            appid: Official Bot AppID.
            group_openid: Target group OpenID.
            openid: Optional exact member OpenID to look up.

        Returns:
            List of observed member dictionaries.
        """
        db = await self._db()
        query = """
            SELECT * FROM observed_members
            WHERE appid = ? AND group_openid = ?
        """
        params = (appid, group_openid)
        if openid:
            query += " AND openid = ?"
            params += (openid,)
        query += " ORDER BY last_seen_at DESC"
        async with db.execute(query, params) as cursor:
            rows = await cursor.fetchall()
        return [dict(row) for row in rows]
