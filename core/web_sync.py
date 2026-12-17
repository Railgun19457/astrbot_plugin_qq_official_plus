"""Manage the lifetime of background work for one QQ web login."""

from __future__ import annotations

import asyncio
import time
from typing import TYPE_CHECKING

from astrbot.api import logger
from astrbot.api.event import MessageChain

from .web_qun import WebQunAuthExpiredError, WebQunMemberPermissionError

if TYPE_CHECKING:
    from ..main import QQOfficialPlusPlugin


class WebSync:
    def __init__(self, plugin: QQOfficialPlusPlugin):
        self.plugin = plugin
        self.task: asyncio.Task | None = None
        self.dirty: dict[tuple[str, str], float] = {}
        self.lock = asyncio.Lock()
        self.progress: dict[str, int | bool] = {}

    async def stop(self):
        if self.task:
            self.task.cancel()
            await asyncio.gather(self.task, return_exceptions=True)
            self.task = None
        self.dirty.clear()
        self.progress = {}

    async def start(self):
        await self.stop()
        self.plugin._web_members_synced_at.clear()
        self.plugin._web_friends_synced_at = 0
        if self.plugin.settings.full_sync_hours:
            self.progress = {"running": True, "completed": 0, "total": 0}
        self.task = asyncio.create_task(self._run(), name="qq-web-sync")

    def schedule_group(self, appid: str, group_openid: str):
        if (
            group_openid
            and self.plugin.settings.refresh_on_member_change
            and self.plugin.web_qun.get_session_status()["logged_in"]
        ):
            self.dirty.setdefault((appid, group_openid), time.monotonic() + 10)

    async def sync_group(self, gc: str):
        p = self.plugin
        async with self.lock:
            fetched = await p.web_qun.fetch_group_members(gc)
            saved = await p.store.replace_web_group_members(gc, fetched["members"])
            p._web_members_synced_at[gc] = time.monotonic()
            source = await p.sync_web_group_profile(
                gc,
                member_count=fetched.get("count"),
                max_member_count=fetched.get("max_count"),
            )
            return fetched, saved, source

    async def _full_sync(self):
        p = self.plugin
        groups = await p.web_qun.fetch_group_list()
        targets = [
            g["group_qq"] for g in groups if p.web_qun.can_fetch_members(g["group_qq"])
        ]
        self.progress.update(
            total=len(targets), skipped=len(groups) - len(targets), errors=0
        )
        try:
            friends = await p.web_qun.fetch_friend_list()
            await p.store.replace_web_friends(friends)
            p._web_friends_synced_at = time.monotonic()
        except WebQunAuthExpiredError:
            raise
        except Exception:
            self.progress["friends_failed"] = True
            logger.exception("QQ 好友同步失败，继续同步群列表")
        completed = 0
        for gc in targets:
            if (
                not p.settings.full_sync_hours
                or not p.web_qun.get_session_status()["logged_in"]
            ):
                return
            try:
                await self.sync_group(gc)
                completed += 1
                self.progress["completed"] = completed
            except WebQunAuthExpiredError:
                raise
            except WebQunMemberPermissionError:
                self.progress["skipped"] += 1
                self.progress["total"] -= 1
            except Exception:
                self.progress["errors"] += 1
                logger.exception("QQ 群 %s 同步失败，继续下一群", gc)
            await asyncio.sleep(1)
            if self.dirty:
                await self._refresh_changed()
        logger.info(
            "QQ 网页群成员同步完成，成功 %d，权限不足跳过 %d，失败 %d",
            completed,
            self.progress["skipped"],
            self.progress["errors"],
        )
        if (
            p.settings.auto_pair_groups_on_sync
            and p.web_qun.get_session_status()["logged_in"]
        ):
            for bot in await p.store.list_bots():
                await p.auto_pair_high_confidence_groups(
                    bot.appid, force=True, match_members=False
                )

    async def _refresh_changed(self):
        p = self.plugin
        if not p.settings.refresh_on_member_change:
            self.dirty.clear()
            return
        for key, due in list(self.dirty.items()):
            if time.monotonic() < due:
                continue
            gc = await p.store.resolve_group_qq(*key)
            if not gc or not p.web_qun.can_fetch_members(gc):
                del self.dirty[key]
                continue
            last = p._web_members_synced_at.get(gc, float("-inf"))
            if time.monotonic() < last + 60:
                self.dirty[key] = last + 60
                continue
            del self.dirty[key]
            try:
                await self.sync_group(gc)
                if p.settings.auto_match_on_message:
                    for bot in await p.store.list_bots():
                        gid = await p.store.resolve_group_openid(bot.appid, gc)
                        if gid:
                            await p.auto_match_group_observed(bot.appid, gid)
            except WebQunAuthExpiredError:
                raise
            except WebQunMemberPermissionError:
                continue
            except Exception:
                logger.exception("QQ 群 %s 事件刷新失败", gc)
            await asyncio.sleep(1)

    async def _run(self):
        p = self.plugin
        last_full = last_check = float("-inf")
        retry_after = 0.0
        while p.web_qun.get_session_status()["logged_in"]:
            try:
                now = time.monotonic()
                hours = p.settings.full_sync_hours
                if hours and now >= retry_after and now - last_full >= hours * 3600:
                    retry_after = now + 900
                    self.progress = {"running": True, "completed": 0, "total": 0}
                    try:
                        await self._full_sync()
                    except Exception:
                        self.progress["failed"] = True
                        raise
                    finally:
                        self.progress["running"] = False
                        self.progress["finished_at"] = int(time.time())
                    last_full = last_check = time.monotonic()
                elif now - last_check >= 900:
                    if not hours:
                        self.progress = {}
                    last_check = now
                    await p.web_qun.verify_session()
                if p.web_qun.get_session_status()["logged_in"]:
                    await self._refresh_changed()
            except WebQunAuthExpiredError:
                break
            except Exception:
                logger.exception("QQ 网页同步失败")
            if p.web_qun.get_session_status()["logged_in"]:
                await asyncio.sleep(10)
        if p.web_qun.get_session_status()["auth_expired"]:
            await self._notify()

    async def _notify(self):
        p = self.plugin
        text = "【QQ 官机增强】QQ 群管理网页登录已过期，自动同步已暂停，已有缓存仍可用。请前往 AstrBot 后台的「QQ 官机增强 → 群配对与同步」重新扫码登录。"
        remaining = set(p.settings.admin_sessions)
        for delay in (0, 60, 300):
            if not remaining:
                break
            await asyncio.sleep(delay)
            for umo in list(remaining):
                if not p.web_qun.get_session_status()["auth_expired"] or p._stopping:
                    return
                if umo not in p.settings.admin_sessions:
                    remaining.remove(umo)
                    continue
                try:
                    if await p.context.send_message(umo, MessageChain().message(text)):
                        remaining.remove(umo)
                    else:
                        logger.warning("QQ 登录失效提醒未找到对应平台")
                except Exception:
                    logger.exception("QQ 登录失效提醒发送失败")
