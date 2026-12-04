"""Single-file SQLite storage layer partitioned by Official Bot AppID."""

from __future__ import annotations

import asyncio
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
    joined_at INTEGER,
    source TEXT NOT NULL DEFAULT 'event',
    last_seen_at INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (appid, group_openid, openid)
);

CREATE INDEX IF NOT EXISTS idx_observed_members_openid
    ON observed_members (appid, openid);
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
            next_source = (
                source
                if source is not None
                else (existing.source if existing else "event")
            )
            next_seen = (
                now if touch_seen else (existing.last_seen_at if existing else now)
            )
            admin_int = None if next_admin is None else (1 if next_admin else 0)
            await db.execute(
                """
                INSERT INTO group_mappings
                    (appid, group_openid, group_qq, group_name, member_count,
                     bot_is_admin, source, last_seen_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(appid, group_openid) DO UPDATE SET
                    group_qq = excluded.group_qq,
                    group_name = excluded.group_name,
                    member_count = excluded.member_count,
                    bot_is_admin = excluded.bot_is_admin,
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
        raw_admin = row["bot_is_admin"]
        return GroupMappingRecord(
            appid=row["appid"],
            group_openid=row["group_openid"],
            group_qq=row["group_qq"],
            group_name=row["group_name"],
            member_count=row["member_count"],
            bot_is_admin=None if raw_admin is None else bool(raw_admin),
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
        self, appid: str, *, min_confidence: float = 0.9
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
        return {
            "confirmed_mappings": int((u_row["confirmed"] if u_row else 0) or 0),
            "candidate_mappings": int((u_row["candidate"] if u_row else 0) or 0),
            "total_groups": int((g_row["total_groups"] if g_row else 0) or 0),
            "paired_groups": int((g_row["paired_groups"] if g_row else 0) or 0),
            "web_synced_groups": int((w_row["web_groups"] if w_row else 0) or 0),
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
                joined_at = item.get("joined_at")
                joined_int = int(joined_at) if joined_at is not None else None
                await db.execute(
                    """
                    INSERT INTO observed_members
                        (appid, group_openid, openid, username, member_nickname,
                         member_role, joined_at, source, last_seen_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(appid, group_openid, openid) DO UPDATE SET
                        username = CASE WHEN excluded.username != '' THEN excluded.username ELSE observed_members.username END,
                        member_nickname = CASE WHEN excluded.member_nickname != '' THEN excluded.member_nickname ELSE observed_members.member_nickname END,
                        member_role = CASE WHEN excluded.member_role != '' THEN excluded.member_role ELSE observed_members.member_role END,
                        joined_at = COALESCE(excluded.joined_at, observed_members.joined_at),
                        source = CASE WHEN excluded.source = 'official_api' THEN 'official_api' ELSE observed_members.source END,
                        last_seen_at = excluded.last_seen_at
                    """,
                    (
                        appid,
                        group_openid,
                        openid,
                        username,
                        member_nickname,
                        member_role,
                        joined_int,
                        source,
                        now,
                    ),
                )
                count += 1
            await db.commit()
        return count

    async def list_observed_members(
        self, appid: str, group_openid: str
    ) -> list[dict[str, Any]]:
        """List official-side observed members for one group.

        Args:
            appid: Official Bot AppID.
            group_openid: Target group OpenID.

        Returns:
            List of observed member dictionaries.
        """
        db = await self._db()
        async with db.execute(
            """
            SELECT * FROM observed_members
            WHERE appid = ? AND group_openid = ?
            ORDER BY last_seen_at DESC
            """,
            (appid, group_openid),
        ) as cursor:
            rows = await cursor.fetchall()
        return [dict(row) for row in rows]
