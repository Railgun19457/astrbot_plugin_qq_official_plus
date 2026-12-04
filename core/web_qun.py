"""Pure-HTTPS QQ Group Web (qun.qq.com) QR login and member scraper."""

from __future__ import annotations

import asyncio
import base64
import html
import json
import os
import random
import re
import time
import uuid
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import aiohttp
from yarl import URL

from astrbot.api import logger

from .models import PluginSettings

PTQRSHOW_URL = "https://ssl.ptlogin2.qq.com/ptqrshow"
PTQRLOGIN_URL = "https://ssl.ptlogin2.qq.com/ptqrlogin"
QUN_ORIGIN = "https://qun.qq.com"
QUN_LOGIN_TARGET_URL = "https://qun.qq.com/"
QUN_REFERER = "https://qun.qq.com/"
QUN_GROUP_LIST_URL = "https://qun.qq.com/cgi-bin/qun_mgr/get_group_list"
QUN_MEMBERS_URL = "https://qun.qq.com/cgi-bin/qun_mgr/search_group_members"
QUN_FRIEND_LIST_URL = "https://qun.qq.com/cgi-bin/qun_mgr/get_friend_list"
QINFO_GROUP_INFO_URL = "https://qinfo.clt.qq.com/cgi-bin/qun_info/get_group_info_all"
QINFO_REFERER = "https://qinfo.clt.qq.com/"
XLOGIN_REFERER = (
    "https://xui.ptlogin2.qq.com/cgi-bin/xlogin"
    "?appid=715030901&daid=73&style=20&hide_title_bar=1&low_login=0"
    "&qlogin_auto_login=1&no_verifyimg=1&link_target=blank&proj_self_def=1"
    "&s_url=https%3A%2F%2Fqun.qq.com%2F"
)
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/142.0.0.0 Safari/537.36 Edg/142.0.0.0"
)
# qun.qq.com qun_mgr CGI endpoints expect a minimal User-Agent.
API_USER_AGENT = "Mozilla/5.0"
PTUICB_PATTERN = re.compile(r"ptuiCB\((.*)\)", re.S)
PTUICB_ARG_PATTERN = re.compile(r"'((?:\\'|[^'])*)'")
SET_COOKIE_PAIR_PATTERN = re.compile(r"^\s*([^=;\s]+)=([^;]*)")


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
    login_sig: str
    created_at: float
    expires_at: float
    status: str = "waiting"
    message: str = "等待手机 QQ 扫码"


class WebQunManager:
    """Manage pure-HTTPS QR login sessions and qun.qq.com group scraping."""

    def __init__(
        self, settings: PluginSettings, *, session_file: Path | None = None
    ) -> None:
        self.settings = settings
        self.session_file = Path(session_file) if session_file is not None else None
        self._lock = asyncio.Lock()
        self._pending: dict[str, PendingQRSession] = {}
        self._auth_http: aiohttp.ClientSession | None = None
        self._logged_in: bool = False
        self._account_uin: str = ""
        self._account_nick: str = ""
        self._skey: str = ""
        self._p_skey: str = ""
        self._bkn: int = 0
        self._login_at: int = 0
        self._cached_groups: list[dict[str, Any]] = []

    def _save_session_file(self) -> None:
        if self.session_file is None or not self._logged_in:
            return
        if not self._skey and not self._p_skey:
            return
        payload = {
            "account_uin": self._account_uin,
            "account_nick": self._account_nick,
            "skey": self._skey,
            "p_skey": self._p_skey,
            "bkn": self._bkn,
            "login_at": self._login_at,
        }
        try:
            self.session_file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.session_file.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            with suppress(OSError):
                os.chmod(tmp, 0o600)
            tmp.replace(self.session_file)
        except OSError as exc:
            logger.warning("Failed to persist qun.qq.com session file: %s", exc)

    def _clear_session_file(self) -> None:
        if self.session_file is None:
            return
        try:
            if self.session_file.exists():
                self.session_file.unlink()
        except OSError as exc:
            logger.debug("Failed to remove qun.qq.com session file: %s", exc)

    async def restore_session(self) -> bool:
        """Restore a previously persisted ``qun.qq.com`` cookie session on startup.

        Returns:
            True if a stored session was loaded into memory.
        """
        if self.session_file is None or not self.session_file.exists():
            return False
        try:
            data = json.loads(self.session_file.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            logger.warning("Failed to read persisted qun.qq.com session: %s", exc)
            return False
        if not isinstance(data, dict):
            return False

        skey = str(data.get("skey") or "").strip()
        p_skey = str(data.get("p_skey") or "").strip()
        account_uin = _clean_uin(str(data.get("account_uin") or ""))
        if not account_uin or (not skey and not p_skey):
            return False

        primary_key = skey or p_skey
        try:
            bkn = int(data.get("bkn") or 0) or calc_bkn(primary_key)
        except (TypeError, ValueError):
            bkn = calc_bkn(primary_key)

        api_http = aiohttp.ClientSession(
            cookie_jar=aiohttp.DummyCookieJar(),
            timeout=aiohttp.ClientTimeout(total=self.settings.request_timeout_sec),
            headers={"User-Agent": API_USER_AGENT},
        )
        async with self._lock:
            old_http = self._auth_http
            self._auth_http = api_http
            self._logged_in = True
            self._account_uin = account_uin
            self._account_nick = str(data.get("account_nick") or "").strip()
            self._skey = skey
            self._p_skey = p_skey
            self._bkn = bkn
            self._login_at = int(data.get("login_at") or int(time.time()))
        if old_http is not None and not old_http.closed:
            await old_http.close()

        logger.info(
            "Restored persisted QQ Group Web session (uin=%s, skey_len=%d, pskey_len=%d)",
            account_uin,
            len(skey),
            len(p_skey),
        )
        return True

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
        """Close all pending and active aiohttp sessions without deleting persisted cookies."""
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
        """Clear the active qun.qq.com web session and remove persisted cookies."""
        async with self._lock:
            if self._auth_http is not None and not self._auth_http.closed:
                await self._auth_http.close()
            self._auth_http = None
            self._logged_in = False
            self._account_uin = ""
            self._account_nick = ""
            self._skey = ""
            self._p_skey = ""
            self._bkn = 0
            self._login_at = 0
            self._cached_groups = []
            self._clear_session_file()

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
            # Initialize xlogin cookies (pt_login_sig, pt_guid_sig, etc.) just like browser login.
            login_sig = ""
            async with http.get(
                XLOGIN_REFERER,
                headers={"Referer": QUN_REFERER},
            ) as xresp:
                await xresp.read()
            x_cookies = jar.filter_cookies(URL(XLOGIN_REFERER))
            sig_morsel = x_cookies.get("pt_login_sig")
            if sig_morsel is not None and sig_morsel.value:
                login_sig = sig_morsel.value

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
                "u1": QUN_LOGIN_TARGET_URL,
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
                login_sig=login_sig,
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
            "u1": QUN_LOGIN_TARGET_URL,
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
            "login_sig": pending.login_sig,
            "pt_uistyle": "40",
            "aid": "715030901",
            "daid": "73",
            "has_onekey": "1",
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

        # Exchange check_sig directly without following into landing pages so
        # we extract clean uin/skey/p_skey cookies without p_skey_forbid pollution.
        if not redirect_url:
            return {"status": "error", "message": "登录成功但缺少回跳地址。"}
        extracted: dict[str, str] = {}
        check_status = 0
        try:
            async with pending.http.get(
                redirect_url,
                allow_redirects=False,
                headers={"Referer": "https://xui.ptlogin2.qq.com/"},
            ) as resp:
                check_status = resp.status
                for raw_sc in resp.headers.getall("Set-Cookie", []):
                    matched = SET_COOKIE_PAIR_PATTERN.match(raw_sc)
                    if matched and matched.group(2):
                        extracted[matched.group(1)] = matched.group(2)
                await resp.read()
        except Exception as exc:
            return {"status": "error", "message": f"完成登录回跳失败: {exc}"}

        jar_cookies = pending.http.cookie_jar.filter_cookies(URL(QUN_GROUP_LIST_URL))
        for key_name in ("skey", "p_skey", "uin", "p_uin"):
            if not extracted.get(key_name):
                morsel = jar_cookies.get(key_name)
                if morsel is not None and morsel.value:
                    extracted[key_name] = morsel.value

        skey = extracted.get("skey", "")
        p_skey = extracted.get("p_skey", "")
        if not skey and not p_skey:
            async with self._lock:
                removed = self._pending.pop(session_id, None)
            if removed and not removed.http.closed:
                await removed.http.close()
            logger.warning(
                "QQ Group Web check_sig finished without skey/p_skey "
                "(status=%s, extracted_keys=%s)",
                check_status,
                sorted(extracted.keys()),
            )
            return {
                "status": "error",
                "message": "登录回跳完成但未获取到 skey/p_skey Cookie。",
            }

        account_uin = _clean_uin(extracted.get("uin") or extracted.get("p_uin") or "")
        primary_key = skey or p_skey
        bkn = calc_bkn(primary_key)

        # Use a clean DummyCookieJar session for qun_mgr calls so only explicit
        # auth cookies (uin/skey/p_uin/p_skey) are sent without p_skey_forbid.
        api_http = aiohttp.ClientSession(
            cookie_jar=aiohttp.DummyCookieJar(),
            timeout=aiohttp.ClientTimeout(total=self.settings.request_timeout_sec),
            headers={"User-Agent": API_USER_AGENT},
        )
        async with self._lock:
            self._pending.pop(session_id, None)
            old_http = self._auth_http
            self._auth_http = api_http
            self._logged_in = True
            self._account_uin = account_uin
            self._account_nick = nick.strip()
            self._skey = skey
            self._p_skey = p_skey
            self._bkn = bkn
            self._login_at = int(time.time())
            self._cached_groups = []
            self._save_session_file()
        if not pending.http.closed:
            await pending.http.close()
        if old_http is not None and not old_http.closed:
            await old_http.close()

        logger.info(
            "QQ Group Web QR login succeeded (uin=%s, check_status=%s, skey_len=%d, pskey_len=%d)",
            account_uin or "unknown",
            check_status,
            len(skey),
            len(p_skey),
        )
        return {
            "status": "success",
            "message": "扫码登录成功",
            "session": self.get_session_status(),
        }

    def _build_auth_cookie_header(self) -> str:
        parts: list[str] = []
        if self._account_uin:
            parts.append(f"uin=o{self._account_uin}")
            parts.append(f"p_uin=o{self._account_uin}")
        if self._skey:
            parts.append(f"skey={self._skey}")
        if self._p_skey:
            parts.append(f"p_skey={self._p_skey}")
        return "; ".join(parts)

    async def _post_qun_form(self, url: str, form: dict[str, str]) -> dict[str, Any]:
        if not self._logged_in or self._auth_http is None or self._auth_http.closed:
            raise WebQunAuthExpiredError("尚未扫码登录 QQ 群管理网页，或登录态已失效。")

        candidate_bkns = [self._bkn]
        for key in (self._skey, self._p_skey):
            if key:
                alt = calc_bkn(key)
                if alt not in candidate_bkns:
                    candidate_bkns.append(alt)

        cookie_header = self._build_auth_cookie_header()
        last_data: dict[str, Any] = {}
        for idx, bkn_val in enumerate(candidate_bkns):
            query_params = {
                **form,
                "bkn": str(bkn_val),
                "ts": str(int(time.time() * 1000)),
            }
            payload_form = {**form, "bkn": str(bkn_val)}
            try:
                async with self._auth_http.post(
                    url,
                    params=query_params,
                    data=payload_form,
                    headers={
                        "User-Agent": API_USER_AGENT,
                        "Cookie": cookie_header,
                        "Referer": QUN_REFERER,
                        "Origin": QUN_ORIGIN,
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
            last_data = data
            ec = data.get("ec")
            if ec in (0, None):
                if bkn_val != self._bkn:
                    self._bkn = bkn_val
                    self._save_session_file()
                return data
            if ec == 4 and idx + 1 < len(candidate_bkns):
                continue
            break

        ec = last_data.get("ec")
        if ec == 4:
            logger.warning(
                "qun.qq.com returned ec=4 (em=%s, url=%s, uin=%s, skey_len=%d, pskey_len=%d)",
                last_data.get("em") or last_data.get("msg") or "",
                url,
                self._account_uin or "unknown",
                len(self._skey),
                len(self._p_skey),
            )
            self._logged_in = False
            self._clear_session_file()
            raise WebQunAuthExpiredError(
                "QQ 群管理登录态已过期或无效 (ec=4, no login)，请重新扫码。"
            )
        err_msg = str(last_data.get("em") or last_data.get("msg") or f"ec={ec}")
        raise WebQunError(f"qun.qq.com 返回错误: {err_msg} (ec={ec})")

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
        max_count: int | None = None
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
            if max_count is None and data.get("max_count") is not None:
                try:
                    max_count = int(data["max_count"])
                except (TypeError, ValueError):
                    max_count = None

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
            "max_count": max_count,
            "members": members,
            "pages": pages,
        }

    async def probe_group_for_member(
        self, group_qq: str, keyword: str
    ) -> dict[str, Any]:
        """Probe one group with ``search_group_members(key=...)`` in a single request.

        Returns exact group member count and whether a specific Bot QQ or nickname
        is present in the group without paginating the entire member roster.

        Args:
            group_qq: Numeric QQ group number.
            keyword: Target Bot QQ number or nickname to search for.

        Returns:
            Dictionary with ``group_qq``, ``count``, ``max_count``, ``searched_key``,
            ``searched_by_uin``, and ``member`` (matching member dict or None).
        """
        clean_gc = str(group_qq or "").strip()
        clean_key = str(keyword or "").strip()
        if not clean_gc.isdigit():
            raise WebQunError("群号必须为纯数字。")
        if not clean_key:
            raise WebQunError("检索关键字不能为空。")

        data = await self._post_qun_form(
            QUN_MEMBERS_URL,
            {
                "gc": clean_gc,
                "st": "0",
                "end": "20",
                "sort": "0",
                "key": clean_key,
            },
        )
        total_count: int | None = None
        if data.get("count") is not None:
            try:
                total_count = int(data["count"])
            except (TypeError, ValueError):
                total_count = None
        max_count: int | None = None
        if data.get("max_count") is not None:
            try:
                max_count = int(data["max_count"])
            except (TypeError, ValueError):
                max_count = None

        searched_by_uin = clean_key.isdigit()
        norm_key = clean_key.lower()
        matched_member: dict[str, Any] | None = None
        raw_mems = data.get("mems")
        if isinstance(raw_mems, list):
            for mem in raw_mems:
                if not isinstance(mem, dict):
                    continue
                uin = str(mem.get("uin") or "").strip()
                if not uin:
                    continue
                nick = _unescape_text(mem.get("nick"))
                card = _unescape_text(mem.get("card"))
                is_match = (
                    uin == clean_key
                    if searched_by_uin
                    else nick.lower() == norm_key or card.lower() == norm_key
                )
                if is_match:
                    matched_member = {
                        "uin": uin,
                        "nick": nick,
                        "card": card,
                        "role": int(mem.get("role", 2) or 2),
                        "join_time": int(mem.get("join_time", 0) or 0),
                        "last_speak_time": int(mem.get("last_speak_time", 0) or 0),
                    }
                    break

        return {
            "group_qq": clean_gc,
            "count": total_count,
            "max_count": max_count,
            "searched_key": clean_key,
            "searched_by_uin": searched_by_uin,
            "member": matched_member,
        }

    async def fetch_friend_list(self) -> list[dict[str, Any]]:
        """Fetch the logged-in QQ account's friend list via ``qun_mgr/get_friend_list``.

        Reuses the active ``qun.qq.com`` QR session directly.

        Returns:
            Deduplicated list of dicts with ``uin``, ``nick``, ``remark``, ``category``.
        """
        data = await self._post_qun_form(QUN_FRIEND_LIST_URL, {})
        result_map = data.get("result")
        if not isinstance(result_map, dict):
            return []
        friends: list[dict[str, Any]] = []
        seen: set[str] = set()
        for category_obj in result_map.values():
            if not isinstance(category_obj, dict):
                continue
            category = _unescape_text(category_obj.get("gname"))
            mems = category_obj.get("mems")
            if not isinstance(mems, list):
                continue
            for mem in mems:
                if not isinstance(mem, dict):
                    continue
                uin = str(mem.get("uin") or "").strip()
                if not uin or not uin.isdigit() or uin in seen:
                    continue
                seen.add(uin)
                friends.append(
                    {
                        "uin": uin,
                        "nick": _unescape_text(mem.get("name")),
                        "remark": _unescape_text(mem.get("remark")),
                        "category": category,
                    }
                )
        return friends

    async def fetch_group_info_qinfo(self, group_qq: str) -> dict[str, Any]:
        """Attempt to fetch rich group metadata from ``qinfo.clt.qq.com``.

        Reuses the active ``qun.qq.com`` session's ``.qq.com``-scoped ``skey``
        (and falls back to ``p_skey``). Because ``qinfo.clt.qq.com`` is a
        different subdomain, auth failure here NEVER invalidates ``self._logged_in``.

        Args:
            group_qq: Numeric QQ group number.

        Returns:
            Structured dict with ``ok``, ``code``, ``message``, ``http_status``,
            ``raw_ec``, ``profile`` (normalized group metadata), and ``raw``.
        """
        clean_gc = str(group_qq or "").strip()
        if not clean_gc.isdigit():
            return {
                "ok": False,
                "code": "invalid_param",
                "message": "群号必须为纯数字。",
            }
        if not self._logged_in or self._auth_http is None or self._auth_http.closed:
            return {
                "ok": False,
                "code": "not_logged_in",
                "message": "尚未扫码登录 QQ 群管理网页。",
            }

        # Try skey-derived bkn first because skey is shared across .qq.com subdomains.
        attempts: list[tuple[str, int]] = []
        if self._skey:
            attempts.append(
                (f"uin=o{self._account_uin}; skey={self._skey}", calc_bkn(self._skey))
            )
            if self._p_skey:
                attempts.append(
                    (self._build_auth_cookie_header(), calc_bkn(self._skey))
                )
        if self._p_skey:
            attempts.append((self._build_auth_cookie_header(), calc_bkn(self._p_skey)))

        last_status: int | None = None
        last_raw: Any = None
        last_ec: Any = None
        for cookie_header, bkn_val in attempts:
            try:
                async with self._auth_http.get(
                    QINFO_GROUP_INFO_URL,
                    params={"gc": clean_gc, "bkn": str(bkn_val)},
                    headers={
                        "User-Agent": API_USER_AGENT,
                        "Cookie": cookie_header,
                        "Referer": QINFO_REFERER,
                    },
                    allow_redirects=False,
                ) as resp:
                    last_status = resp.status
                    if resp.status in (301, 302, 303, 307, 308):
                        last_raw = {"redirect": resp.headers.get("Location", "")}
                        continue
                    try:
                        payload = await resp.json(content_type=None)
                    except ValueError:
                        text = await resp.text(errors="replace")
                        last_raw = {"raw_text": text[:400]}
                        continue
            except Exception as exc:
                return {
                    "ok": False,
                    "code": "network_error",
                    "message": f"请求 qinfo.clt.qq.com 失败: {exc}",
                }

            last_raw = payload
            if not isinstance(payload, dict):
                continue
            ec = payload.get("ec")
            last_ec = ec
            if ec in (0, None) and (
                "gName" in payload
                or "gIntro" in payload
                or "gMemNum" in payload
                or "gOwner" in payload
            ):
                raw_tags = payload.get("gTag") or payload.get("gTags") or []
                tags: list[str] = []
                if isinstance(raw_tags, list):
                    for item in raw_tags:
                        if isinstance(item, dict):
                            val = _unescape_text(
                                item.get("tag") or item.get("name") or item.get("text")
                            )
                            if val:
                                tags.append(val)
                        elif str(item).strip():
                            tags.append(_unescape_text(item))
                elif isinstance(raw_tags, str) and raw_tags.strip():
                    tags = [_unescape_text(t) for t in raw_tags.split("|") if t.strip()]

                intro = _unescape_text(
                    payload.get("gRIntro") or payload.get("gIntro") or ""
                )
                class_text = _unescape_text(
                    payload.get("gClassText") or payload.get("gClass") or ""
                )
                profile = {
                    "group_qq": clean_gc,
                    "group_name": _unescape_text(payload.get("gName")),
                    "owner_qq": str(payload.get("gOwner") or "").strip(),
                    "member_count": int(payload.get("gMemNum") or 0) or None,
                    "max_member_count": int(payload.get("gMaxMem") or 0) or None,
                    "intro": intro,
                    "class_text": class_text,
                    "tags": tags,
                    "create_time": int(payload.get("gCrtTime") or 0) or None,
                }
                return {
                    "ok": True,
                    "code": "ok",
                    "message": "qinfo.clt.qq.com 复用登录态成功",
                    "http_status": last_status,
                    "raw_ec": ec,
                    "profile": profile,
                    "raw": payload,
                }

        return {
            "ok": False,
            "code": "qinfo_auth_rejected",
            "message": (
                f"qinfo.clt.qq.com 未接受当前 qun.qq.com 登录态 (http={last_status}, ec={last_ec})，"
                "需单独的 clt.qq.com 域票据；不影响 qun.qq.com 现有功能。"
            ),
            "http_status": last_status,
            "raw_ec": last_ec,
            "raw": last_raw,
        }
