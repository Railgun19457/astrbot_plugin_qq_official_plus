"""Pure-HTTPS QQ Group Web (qun.qq.com) QR login and member scraper."""

from __future__ import annotations

import asyncio
import base64
import html
import random
import re
import time
import uuid
from dataclasses import dataclass
from typing import Any

import aiohttp
from yarl import URL

from astrbot.api import logger

from .models import PluginSettings

PTQRSHOW_URL = "https://ssl.ptlogin2.qq.com/ptqrshow"
PTQRLOGIN_URL = "https://ssl.ptlogin2.qq.com/ptqrlogin"
QUN_ORIGIN = "https://qun.qq.com"
QUN_REFERER = "https://qun.qq.com/member.html"
QUN_GROUP_LIST_URL = "https://qun.qq.com/cgi-bin/qun_mgr/get_group_list"
QUN_MEMBERS_URL = "https://qun.qq.com/cgi-bin/qun_mgr/search_group_members"
XLOGIN_REFERER = (
    "https://xui.ptlogin2.qq.com/cgi-bin/xlogin"
    "?appid=715030901&daid=73&pt_no_auth=1"
    "&s_url=https%3A%2F%2Fqun.qq.com%2Fmanage.html"
)
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)
PTUICB_PATTERN = re.compile(r"ptuiCB\((.*)\)", re.S)
PTUICB_ARG_PATTERN = re.compile(r"'((?:\\'|[^'])*)'")


class WebQunError(RuntimeError):
    """Base exception for qun.qq.com web operations."""


class WebQunAuthExpiredError(WebQunError):
    """Raised when the stored qun.qq.com session is missing or expired."""


def _hash33_qrsig(qrsig: str) -> str:
    value = 0
    for ch in qrsig:
        value += (value << 5) + ord(ch)
    return str(2147483647 & value)


def calc_bkn(skey: str) -> int:
    """Calculate QQ web CSRF token ``bkn`` from ``skey`` or ``p_skey``.

    Args:
        skey: Session key cookie value from ``qun.qq.com``.

    Returns:
        Integer ``bkn`` token.
    """
    value = 5381
    for ch in skey:
        value += (value << 5) + ord(ch)
    return value & 2147483647


def _parse_ptuicb(text: str) -> list[str]:
    match = PTUICB_PATTERN.search(text)
    if not match:
        return []
    return [
        item.replace("\\'", "'") for item in PTUICB_ARG_PATTERN.findall(match.group(1))
    ]


def _clean_uin(raw_uin: str) -> str:
    text = str(raw_uin or "").strip()
    if text.startswith("o"):
        text = text[1:]
    text = text.lstrip("0")
    return text if text.isdigit() else ""


def _unescape_text(value: Any) -> str:
    if value is None:
        return ""
    return html.unescape(str(value)).replace("\xa0", " ").strip()


@dataclass
class PendingQRSession:
    """In-flight QR login HTTP session waiting for mobile QQ confirmation."""

    session_id: str
    http: aiohttp.ClientSession
    qrsig: str
    created_at: float
    expires_at: float
    status: str = "waiting"
    message: str = "等待手机 QQ 扫码"


class WebQunManager:
    """Manage pure-HTTPS QR login sessions and qun.qq.com group scraping."""

    def __init__(self, settings: PluginSettings) -> None:
        self.settings = settings
        self._lock = asyncio.Lock()
        self._pending: dict[str, PendingQRSession] = {}
        self._auth_http: aiohttp.ClientSession | None = None
        self._logged_in: bool = False
        self._account_uin: str = ""
        self._account_nick: str = ""
        self._skey: str = ""
        self._bkn: int = 0
        self._login_at: int = 0
        self._cached_groups: list[dict[str, Any]] = []

    def get_session_status(self) -> dict[str, Any]:
        """Return safe status metadata for the active web login session.

        Returns:
            Dictionary describing login state without exposing raw cookies.
        """
        return {
            "logged_in": self._logged_in
            and self._auth_http is not None
            and not self._auth_http.closed,
            "account_uin": self._account_uin,
            "account_nick": self._account_nick,
            "login_at": self._login_at,
            "cached_group_count": len(self._cached_groups),
        }

    async def close(self) -> None:
        """Close all pending and active aiohttp sessions."""
        async with self._lock:
            for item in list(self._pending.values()):
                if not item.http.closed:
                    await item.http.close()
            self._pending.clear()
            if self._auth_http is not None and not self._auth_http.closed:
                await self._auth_http.close()
            self._auth_http = None
            self._logged_in = False

    async def logout(self) -> None:
        """Clear the active qun.qq.com web session."""
        async with self._lock:
            if self._auth_http is not None and not self._auth_http.closed:
                await self._auth_http.close()
            self._auth_http = None
            self._logged_in = False
            self._account_uin = ""
            self._account_nick = ""
            self._skey = ""
            self._bkn = 0
            self._login_at = 0
            self._cached_groups = []

    async def _cleanup_expired_pending_unlocked(self) -> None:
        now = time.monotonic()
        expired = [sid for sid, item in self._pending.items() if now >= item.expires_at]
        for sid in expired:
            item = self._pending.pop(sid, None)
            if item and not item.http.closed:
                await item.http.close()

    async def create_qr_session(self) -> dict[str, Any]:
        """Fetch a fresh QQ login QR code PNG and open a bound HTTP session.

        Returns:
            Dictionary containing ``session_id``, ``qr_data_url``, and ``expires_in``.

        Raises:
            WebQunError: If Tencent fails to return a valid QR image or ``qrsig``.
        """
        async with self._lock:
            await self._cleanup_expired_pending_unlocked()
            # Keep at most 3 pending QR sessions in memory.
            while len(self._pending) >= 3:
                oldest_sid = min(
                    self._pending, key=lambda key: self._pending[key].created_at
                )
                oldest = self._pending.pop(oldest_sid)
                if not oldest.http.closed:
                    await oldest.http.close()

        jar = aiohttp.CookieJar(unsafe=True)
        timeout = aiohttp.ClientTimeout(total=self.settings.request_timeout_sec)
        http = aiohttp.ClientSession(
            cookie_jar=jar,
            timeout=timeout,
            headers={"User-Agent": USER_AGENT},
        )
        try:
            params = {
                "appid": "715030901",
                "e": "2",
                "l": "M",
                "s": "3",
                "d": "72",
                "v": "4",
                "t": str(random.random()),
                "daid": "73",
                "pt_3rd_aid": "0",
            }
            async with http.get(
                PTQRSHOW_URL,
                params=params,
                headers={"Referer": XLOGIN_REFERER},
            ) as resp:
                if resp.status != 200:
                    raise WebQunError(f"Failed to fetch QR code: HTTP {resp.status}")
                img_bytes = await resp.read()
                if not img_bytes.startswith(b"\x89PNG"):
                    raise WebQunError("Unexpected QR response payload from Tencent.")

            cookies = jar.filter_cookies(URL(PTQRSHOW_URL))
            qrsig_morsel = cookies.get("qrsig")
            qrsig = qrsig_morsel.value if qrsig_morsel is not None else ""
            if not qrsig:
                raise WebQunError("Tencent did not return qrsig cookie for QR login.")

            session_id = uuid.uuid4().hex
            now = time.monotonic()
            ttl = self.settings.qr_poll_timeout_sec
            pending = PendingQRSession(
                session_id=session_id,
                http=http,
                qrsig=qrsig,
                created_at=now,
                expires_at=now + ttl,
            )
            async with self._lock:
                self._pending[session_id] = pending

            b64 = base64.b64encode(img_bytes).decode("ascii")
            return {
                "session_id": session_id,
                "qr_data_url": f"data:image/png;base64,{b64}",
                "expires_in": ttl,
                "status": "waiting",
                "message": "请使用手机 QQ 扫描二维码",
            }
        except Exception:
            if not http.closed:
                await http.close()
            raise

    async def poll_qr_session(self, session_id: str) -> dict[str, Any]:
        """Poll Tencent ``ptqrlogin`` and finalize ``ptlogin2.qun.qq.com`` redirect on success.

        Args:
            session_id: Temporary QR session identifier returned by ``create_qr_session``.

        Returns:
            Dictionary with ``status`` (``waiting``, ``scanned``, ``success``,
            ``expired``, ``error``), ``message``, and session summary when logged in.
        """
        async with self._lock:
            await self._cleanup_expired_pending_unlocked()
            pending = self._pending.get(session_id)
        if pending is None:
            return {
                "status": "expired",
                "message": "扫码会话不存在或已过期，请重新生成二维码。",
            }

        ptqrtoken = _hash33_qrsig(pending.qrsig)
        params = {
            "u1": "https://qun.qq.com/manage.html",
            "ptqrtoken": ptqrtoken,
            "ptredirect": "1",
            "h": "1",
            "t": "1",
            "g": "1",
            "from_ui": "1",
            "ptlang": "2052",
            "action": f"0-0-{int(time.time() * 1000)}",
            "js_ver": "26111016",
            "js_type": "1",
            "login_sig": "",
            "pt_uistyle": "40",
            "aid": "715030901",
            "daid": "73",
        }
        try:
            async with pending.http.get(
                PTQRLOGIN_URL,
                params=params,
                headers={"Referer": XLOGIN_REFERER},
            ) as resp:
                text = await resp.text(errors="replace")
        except Exception as exc:
            return {"status": "error", "message": f"轮询扫码状态失败: {exc}"}

        args = _parse_ptuicb(text)
        if not args:
            return {"status": "error", "message": "无法解析腾讯扫码响应。"}

        code = args[0]
        redirect_url = args[2] if len(args) > 2 else ""
        msg = args[4] if len(args) > 4 else ""
        nick = args[5] if len(args) > 5 else ""

        if code == "66":
            pending.status = "waiting"
            pending.message = msg or "等待手机 QQ 扫码"
            return {"status": "waiting", "message": pending.message}
        if code == "67":
            pending.status = "scanned"
            pending.message = msg or "已扫码，请在手机端确认登录"
            return {"status": "scanned", "message": pending.message}
        if code in {"65", "68"}:
            async with self._lock:
                removed = self._pending.pop(session_id, None)
            if removed and not removed.http.closed:
                await removed.http.close()
            return {
                "status": "expired",
                "message": msg or "二维码已失效或被取消，请重新生成。",
            }
        if code != "0":
            return {"status": "error", "message": msg or f"登录状态异常 (code={code})"}

        # Follow check_sig redirect (including ptlogin2.qun.qq.com) on the same session.
        if not redirect_url:
            return {"status": "error", "message": "登录成功但缺少回跳地址。"}
        try:
            async with pending.http.get(
                redirect_url,
                allow_redirects=True,
                headers={"Referer": XLOGIN_REFERER},
            ) as resp:
                await resp.read()
        except Exception as exc:
            return {"status": "error", "message": f"完成登录回跳失败: {exc}"}

        cookies = pending.http.cookie_jar.filter_cookies(URL(QUN_ORIGIN))
        skey = ""
        for key_name in ("skey", "p_skey"):
            morsel = cookies.get(key_name)
            if morsel is not None and morsel.value:
                skey = morsel.value
                break
        if not skey:
            # Also inspect all cookies in jar in case domain scope differs.
            for cookie in pending.http.cookie_jar:
                if cookie.key in ("skey", "p_skey") and cookie.value:
                    skey = cookie.value
                    break
        if not skey:
            async with self._lock:
                removed = self._pending.pop(session_id, None)
            if removed and not removed.http.closed:
                await removed.http.close()
            return {
                "status": "error",
                "message": "登录回跳完成但未获取到 skey/p_skey Cookie。",
            }

        raw_uin = ""
        for uin_key in ("uin", "p_uin"):
            morsel = cookies.get(uin_key)
            if morsel is not None and morsel.value:
                raw_uin = morsel.value
                break
        account_uin = _clean_uin(raw_uin)
        bkn = calc_bkn(skey)

        async with self._lock:
            self._pending.pop(session_id, None)
            old_http = self._auth_http
            self._auth_http = pending.http
            self._logged_in = True
            self._account_uin = account_uin
            self._account_nick = nick.strip()
            self._skey = skey
            self._bkn = bkn
            self._login_at = int(time.time())
            self._cached_groups = []
        if old_http is not None and not old_http.closed:
            await old_http.close()

        logger.info(
            "QQ Group Web QR login succeeded (uin=%s)", account_uin or "unknown"
        )
        return {
            "status": "success",
            "message": "扫码登录成功",
            "session": self.get_session_status(),
        }

    async def _post_qun_form(self, url: str, form: dict[str, str]) -> dict[str, Any]:
        if not self._logged_in or self._auth_http is None or self._auth_http.closed:
            raise WebQunAuthExpiredError("尚未扫码登录 QQ 群管理网页，或登录态已失效。")
        payload_form = {**form, "bkn": str(self._bkn)}
        try:
            async with self._auth_http.post(
                url,
                data=payload_form,
                headers={
                    "Referer": QUN_REFERER,
                    "Origin": QUN_ORIGIN,
                    "X-Requested-With": "XMLHttpRequest",
                },
            ) as resp:
                if resp.status != 200:
                    raise WebQunError(f"qun.qq.com returned HTTP {resp.status}")
                data = await resp.json(content_type=None)
        except WebQunError:
            raise
        except Exception as exc:
            raise WebQunError(f"请求 qun.qq.com 失败: {exc}") from exc

        if not isinstance(data, dict):
            raise WebQunError("qun.qq.com 返回了非 JSON 对象响应。")
        ec = data.get("ec")
        if ec == 4:
            self._logged_in = False
            raise WebQunAuthExpiredError(
                "QQ 群管理登录态已过期 (ec=4, no login)，请重新扫码。"
            )
        if ec not in (0, None):
            err_msg = str(data.get("em") or data.get("msg") or f"ec={ec}")
            raise WebQunError(f"qun.qq.com 返回错误: {err_msg} (ec={ec})")
        return data

    async def fetch_group_list(self) -> list[dict[str, Any]]:
        """Fetch groups created, managed, and joined by the logged-in QQ account.

        Returns:
            Deduplicated list of dicts containing ``group_qq``, ``group_name``,
            ``owner``, and ``relation``.
        """
        data = await self._post_qun_form(QUN_GROUP_LIST_URL, {})
        groups: list[dict[str, Any]] = []
        seen: set[str] = set()
        for relation in ("create", "manage", "join"):
            raw_list = data.get(relation)
            if not isinstance(raw_list, list):
                continue
            for item in raw_list:
                if not isinstance(item, dict):
                    continue
                gc = str(item.get("gc") or "").strip()
                if not gc or gc in seen:
                    continue
                seen.add(gc)
                groups.append(
                    {
                        "group_qq": gc,
                        "group_name": _unescape_text(item.get("gn")),
                        "owner": str(item.get("owner") or "").strip(),
                        "relation": relation,
                    }
                )
        self._cached_groups = groups
        return groups

    def get_cached_group_list(self) -> list[dict[str, Any]]:
        """Return the last fetched group list from memory.

        Returns:
            Cached list of web group dicts.
        """
        return list(self._cached_groups)

    async def fetch_group_members(
        self, group_qq: str, *, page_size: int = 20
    ) -> dict[str, Any]:
        """Paginate ``search_group_members`` to fetch all members of a numeric QQ group.

        Args:
            group_qq: Numeric QQ group number.
            page_size: Number of items per page (defaults to 20, matching qun.qq.com).

        Returns:
            Dictionary with ``group_qq``, ``count``, ``members``, and ``pages``.
        """
        clean_gc = str(group_qq or "").strip()
        if not clean_gc.isdigit():
            raise WebQunError("群号必须为纯数字。")
        step = max(10, min(40, int(page_size)))
        st = 0
        total_count: int | None = None
        dedup: dict[str, dict[str, Any]] = {}
        pages = 0

        while pages < 300:
            pages += 1
            end = st + step - 1
            data = await self._post_qun_form(
                QUN_MEMBERS_URL,
                {
                    "gc": clean_gc,
                    "st": str(st),
                    "end": str(end),
                    "sort": "0",
                },
            )
            if total_count is None and data.get("count") is not None:
                try:
                    total_count = int(data["count"])
                except (TypeError, ValueError):
                    total_count = None

            raw_mems = data.get("mems")
            if not isinstance(raw_mems, list) or not raw_mems:
                break

            for mem in raw_mems:
                if not isinstance(mem, dict):
                    continue
                uin = str(mem.get("uin") or "").strip()
                if not uin:
                    continue
                dedup[uin] = {
                    "uin": uin,
                    "nick": _unescape_text(mem.get("nick")),
                    "card": _unescape_text(mem.get("card")),
                    "role": int(mem.get("role", 2) or 2),
                    "join_time": int(mem.get("join_time", 0) or 0),
                    "last_speak_time": int(mem.get("last_speak_time", 0) or 0),
                }

            st = end + 1
            if total_count is not None and st >= total_count:
                break
            if len(raw_mems) < step:
                break

        members = list(dedup.values())
        return {
            "group_qq": clean_gc,
            "count": total_count if total_count is not None else len(members),
            "members": members,
            "pages": pages,
        }
