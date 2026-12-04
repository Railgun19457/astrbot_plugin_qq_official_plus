"""Cross-matching engine for QQ Official groups and group members."""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .models import GroupMappingRecord, UserMappingRecord


def _norm(text: str | None) -> str:
    return " ".join(str(text or "").strip().split())


def _normalize_official_role(role: str | int | None) -> int | None:
    """Normalize official role labels into qun.qq.com numeric roles (0=owner, 1=admin, 2=member)."""
    text = str(role or "").strip().lower()
    if text in {"0", "owner", "master", "group_owner", "群主"}:
        return 0
    if text in {"1", "admin", "administrator", "manager", "管理员"}:
        return 1
    if text in {"2", "member", "normal", "普通成员"}:
        return 2
    return None


def match_group_members(
    observed_members: list[dict[str, Any]],
    web_members: list[dict[str, Any]],
    existing_mappings: list[UserMappingRecord],
    *,
    tolerance_seconds: int = 5,
    auto_confirm_exact_join_time: bool = False,
) -> dict[str, Any]:
    """Match official-side members against web-scraped QQ members for one group.

    Never overwrites existing ``confirmed`` records. Conflicting or ambiguous
    matches are surfaced separately for manual review.

    Args:
        observed_members: Official-side members (from API or message events).
        web_members: Real QQ members scraped from ``qun.qq.com``.
        existing_mappings: All existing user mappings for this AppID.
        tolerance_seconds: Allowed Unix-second delta between ``joined_at`` and ``join_time``.
        auto_confirm_exact_join_time: When True, exact ``join_time + nick`` unique
            matches default to ``suggested_status='confirmed'``.

    Returns:
        Preview dict with ``matches``, ``conflicts``, ``already_confirmed``,
        ``unmatched``, and ``summary``.
    """
    existing_by_openid = {item.openid: item for item in existing_mappings}
    confirmed_qq_owner = {
        item.qq: item.openid
        for item in existing_mappings
        if item.status == "confirmed" and item.qq
    }

    already_confirmed: list[dict[str, Any]] = []
    pending_observed: list[dict[str, Any]] = []
    for obs in observed_members:
        openid = str(obs.get("openid") or "").strip()
        if not openid:
            continue
        existing = existing_by_openid.get(openid)
        if existing is not None and existing.status == "confirmed":
            already_confirmed.append(
                {
                    "openid": openid,
                    "qq": existing.qq,
                    "username": obs.get("username", ""),
                    "member_nickname": obs.get("member_nickname", ""),
                    "source": existing.source,
                }
            )
            continue
        pending_observed.append(obs)

    # Evaluate candidate web matches for every pending official member.
    per_openid_candidates: dict[str, list[tuple[float, str, dict[str, Any]]]] = {}
    for obs in pending_observed:
        openid = str(obs["openid"])
        obs_nick = _norm(obs.get("username"))
        obs_card = _norm(obs.get("member_nickname"))
        obs_join = obs.get("joined_at")
        obs_role = _normalize_official_role(obs.get("member_role"))

        tier1: list[tuple[float, str, dict[str, Any]]] = []
        tier2: list[tuple[float, str, dict[str, Any]]] = []
        tier3: list[tuple[float, str, dict[str, Any]]] = []
        tier4: list[tuple[float, str, dict[str, Any]]] = []

        for web in web_members:
            web_nick = _norm(web.get("nick"))
            web_card = _norm(web.get("card"))
            web_join = int(web.get("join_time") or 0)
            web_role = int(web.get("role", 2))

            time_ok = (
                obs_join is not None
                and web_join > 0
                and abs(int(obs_join) - web_join) <= tolerance_seconds
            )
            nick_ok = bool(obs_nick) and obs_nick == web_nick
            card_ok = bool(obs_card) and obs_card == web_card
            role_match = obs_role is not None and obs_role == web_role

            if time_ok and (nick_ok or card_ok):
                reason = "入群时间 + 昵称一致"
                if card_ok:
                    reason = "入群时间 + 群名片一致"
                score = 0.98 if role_match else 0.96
                tier1.append((score, reason, web))
            elif time_ok:
                score = 0.88 if role_match else 0.84
                reason = "入群时间一致（角色一致）" if role_match else "入群时间一致"
                tier2.append((score, reason, web))
            elif nick_ok and card_ok:
                score = 0.82 if role_match else 0.78
                tier3.append((score, "QQ 昵称 + 群名片一致", web))
            elif nick_ok:
                score = 0.62 if role_match else 0.58
                tier4.append((score, "QQ 昵称一致", web))
            elif not obs_nick and card_ok:
                tier4.append((0.55, "群名片一致", web))

        chosen = tier1 or tier2 or tier3 or tier4
        per_openid_candidates[openid] = chosen

    # Detect unique 1-to-1 matches vs multi-hit / reverse collisions.
    provisional: dict[str, tuple[float, str, dict[str, Any], dict[str, Any]]] = {}
    qq_claims: dict[str, list[str]] = defaultdict(list)
    conflicts: list[dict[str, Any]] = []
    unmatched: list[dict[str, Any]] = []

    obs_by_openid = {str(item["openid"]): item for item in pending_observed}
    for openid, candidates in per_openid_candidates.items():
        obs = obs_by_openid[openid]
        if not candidates:
            unmatched.append(
                {
                    "openid": openid,
                    "username": obs.get("username", ""),
                    "member_nickname": obs.get("member_nickname", ""),
                    "joined_at": obs.get("joined_at"),
                    "source": obs.get("source", "event"),
                }
            )
            continue
        if len(candidates) > 1:
            conflicts.append(
                {
                    "openid": openid,
                    "username": obs.get("username", ""),
                    "member_nickname": obs.get("member_nickname", ""),
                    "reason": f"命中 {len(candidates)} 个同名或同入群时间成员，需人工核对",
                    "candidates": [
                        {
                            "qq": str(web["uin"]),
                            "nick": web.get("nick", ""),
                            "card": web.get("card", ""),
                            "join_time": web.get("join_time", 0),
                            "rule": rule,
                        }
                        for _, rule, web in candidates[:5]
                    ],
                }
            )
            continue
        score, rule, web = candidates[0]
        qq = str(web["uin"])
        existing_owner = confirmed_qq_owner.get(qq)
        if existing_owner and existing_owner != openid:
            conflicts.append(
                {
                    "openid": openid,
                    "username": obs.get("username", ""),
                    "member_nickname": obs.get("member_nickname", ""),
                    "reason": f"QQ {qq} 已被已确认映射 {existing_owner[:10]}… 占用",
                    "candidates": [
                        {
                            "qq": qq,
                            "nick": web.get("nick", ""),
                            "card": web.get("card", ""),
                            "join_time": web.get("join_time", 0),
                            "rule": rule,
                        }
                    ],
                }
            )
            continue
        provisional[openid] = (score, rule, web, obs)
        qq_claims[qq].append(openid)

    matches: list[dict[str, Any]] = []
    for openid, (score, rule, web, obs) in provisional.items():
        qq = str(web["uin"])
        if len(qq_claims[qq]) > 1:
            conflicts.append(
                {
                    "openid": openid,
                    "username": obs.get("username", ""),
                    "member_nickname": obs.get("member_nickname", ""),
                    "reason": f"多个 OpenID 同时命中 QQ {qq}，需人工确认",
                    "candidates": [
                        {
                            "qq": qq,
                            "nick": web.get("nick", ""),
                            "card": web.get("card", ""),
                            "join_time": web.get("join_time", 0),
                            "rule": rule,
                        }
                    ],
                }
            )
            continue
        suggested_status = (
            "confirmed"
            if auto_confirm_exact_join_time and score >= 0.95
            else "candidate"
        )
        matches.append(
            {
                "openid": openid,
                "qq": qq,
                "confidence": round(score, 2),
                "rule": rule,
                "suggested_status": suggested_status,
                "source": (
                    "official_members_sync"
                    if obs.get("source") == "official_api"
                    else "event_match"
                ),
                "nickname": web.get("nick") or obs.get("username") or "",
                "group_card": web.get("card") or obs.get("member_nickname") or "",
                "official_username": obs.get("username") or "",
                "official_card": obs.get("member_nickname") or "",
                "joined_at": obs.get("joined_at"),
                "web_join_time": web.get("join_time") or 0,
            }
        )

    matches.sort(key=lambda item: (-item["confidence"], item["openid"]))
    return {
        "matches": matches,
        "conflicts": conflicts,
        "already_confirmed": already_confirmed,
        "unmatched": unmatched,
        "summary": {
            "observed_total": len(observed_members),
            "web_total": len(web_members),
            "matched": len(matches),
            "high_confidence": sum(1 for item in matches if item["confidence"] >= 0.9),
            "conflicts": len(conflicts),
            "already_confirmed": len(already_confirmed),
            "unmatched": len(unmatched),
        },
    }


def match_groups_automatically(
    official_groups: list[GroupMappingRecord],
    web_groups: list[dict[str, Any]],
    *,
    bot_qq: str = "",
    bot_name: str = "",
    web_members_by_group: dict[str, list[dict[str, Any]]] | None = None,
    observed_by_group: dict[str, list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Suggest automatic ``group_openid <-> group_qq`` pairings using multi-signal scoring.

    Signals used:
    1. Official Bot's own QQ number or nickname appearing in ``web_group_members``
       (plus verifying admin role consistency when ``bot_state`` reports admin).
    2. Exact group name match between Official ``/info`` and ``qun.qq.com`` ``get_group_list``.
    3. Member count match between Official ``/info`` and scraped ``web_group_members``.
    4. Member nickname overlap between official observations and web snapshots.

    Args:
        official_groups: Registered ``GroupMappingRecord`` entries for one AppID.
        web_groups: Group list entries from ``qun.qq.com`` (and/or web snapshots).
        bot_qq: Optional known numeric QQ number of the Official Bot.
        bot_name: Optional Official Bot nickname from ``GET /users/@me``.
        web_members_by_group: Cached ``group_qq -> members`` snapshots.
        observed_by_group: Cached ``group_openid -> observed_members`` lists.

    Returns:
        Dictionary containing ``suggestions``, ``detected_bot_qqs``, and ``summary``.
    """
    web_map = web_members_by_group or {}
    obs_map = observed_by_group or {}
    clean_bot_qq = str(bot_qq or "").strip()
    norm_bot_name = _norm(bot_name)

    # Auto-detect candidate bot QQ numbers from synced web member lists using bot_name.
    bot_qq_hits: dict[str, dict[str, Any]] = {}
    if norm_bot_name:
        for group_qq, members in web_map.items():
            for mem in members:
                if _norm(mem.get("nick")) == norm_bot_name:
                    uin = str(mem.get("uin") or "").strip()
                    if not uin:
                        continue
                    entry = bot_qq_hits.setdefault(
                        uin,
                        {
                            "uin": uin,
                            "nick": mem.get("nick", ""),
                            "groups": [],
                            "is_admin_anywhere": False,
                        },
                    )
                    if group_qq not in entry["groups"]:
                        entry["groups"].append(group_qq)
                    if int(mem.get("role", 2)) == 1:
                        entry["is_admin_anywhere"] = True

    detected_bot_qqs = sorted(
        bot_qq_hits.values(),
        key=lambda item: (
            0 if item["uin"].startswith(("3889", "4019", "2854")) else 1,
            -len(item["groups"]),
            item["uin"],
        ),
    )

    # Index web groups by group_qq, merging any snapshot-only groups.
    web_group_index: dict[str, dict[str, Any]] = {}
    for wg in web_groups:
        gc = str(wg.get("group_qq") or "").strip()
        if gc:
            web_group_index[gc] = dict(wg)
    for gc in web_map:
        if gc not in web_group_index:
            web_group_index[gc] = {
                "group_qq": gc,
                "group_name": "",
                "relation": "snapshot",
            }

    suggestions: list[dict[str, Any]] = []
    chosen_web_claims: dict[str, list[str]] = defaultdict(list)

    for og in official_groups:
        og_name = _norm(og.group_name)
        og_obs = obs_map.get(og.group_openid, [])
        og_obs_nicks = {
            _norm(m.get("username")) for m in og_obs if _norm(m.get("username"))
        }

        scored: list[tuple[int, list[str], dict[str, Any]]] = []
        for gc, wg in web_group_index.items():
            score = 0
            reasons: list[str] = []
            w_members = web_map.get(gc, [])

            # Signal 1: Bot presence & admin role consistency in web member list.
            bot_member: dict[str, Any] | None = None
            if clean_bot_qq and w_members:
                for mem in w_members:
                    if str(mem.get("uin") or "").strip() == clean_bot_qq:
                        bot_member = mem
                        score += 50
                        reasons.append(f"Bot QQ ({clean_bot_qq}) 在群内")
                        break
            elif norm_bot_name and w_members:
                for mem in w_members:
                    if _norm(mem.get("nick")) == norm_bot_name:
                        bot_member = mem
                        score += 30
                        reasons.append(f"群内存在同名 Bot ({mem.get('uin')})")
                        break

            if bot_member is not None and og.bot_is_admin is not None:
                web_is_admin = int(bot_member.get("role", 2)) == 1
                if og.bot_is_admin and web_is_admin:
                    score += 20
                    reasons.append("Bot 群管理员身份一致")
                elif og.bot_is_admin != web_is_admin:
                    score -= 15
                    reasons.append("Bot 管理员身份不一致")

            # Signal 2: Exact group name match.
            wg_name = _norm(wg.get("group_name"))
            if og_name and wg_name and og_name == wg_name:
                score += 35
                reasons.append("群名称完全一致")

            # Signal 3: Member count match.
            if og.member_count is not None and w_members:
                diff = abs(int(og.member_count) - len(w_members))
                if diff == 0:
                    score += 25
                    reasons.append(f"群人数一致 ({len(w_members)})")
                elif diff <= 2:
                    score += 10
                    reasons.append(
                        f"群人数接近 ({len(w_members)} vs {og.member_count})"
                    )

            # Signal 4: Member nickname overlap.
            if og_obs_nicks and w_members:
                w_nicks = {
                    _norm(m.get("nick")) for m in w_members if _norm(m.get("nick"))
                }
                overlap = len(og_obs_nicks & w_nicks)
                if overlap > 0:
                    score += min(40, overlap * 10)
                    reasons.append(f"成员昵称重合 {overlap} 人")

            if score >= 30:
                scored.append((score, reasons, wg))

        scored.sort(key=lambda item: (-item[0], item[2]["group_qq"]))
        if not scored:
            continue
        top_score, top_reasons, top_wg = scored[0]
        ambiguous = len(scored) > 1 and (top_score - scored[1][0]) < 15
        confidence = "high" if (top_score >= 60 and not ambiguous) else "medium"
        if ambiguous:
            confidence = "conflict"
            top_reasons = [*top_reasons, f"存在 {len(scored)} 个接近候选群，请人工确认"]

        suggestions.append(
            {
                "group_openid": og.group_openid,
                "official_group_name": og.group_name,
                "current_group_qq": og.group_qq,
                "suggested_group_qq": top_wg["group_qq"],
                "web_group_name": top_wg.get("group_name", ""),
                "score": top_score,
                "confidence": confidence,
                "reasons": top_reasons,
                "already_paired": bool(og.group_qq),
                "alternatives": [
                    {
                        "group_qq": item[2]["group_qq"],
                        "group_name": item[2].get("group_name", ""),
                        "score": item[0],
                        "reasons": item[1],
                    }
                    for item in scored[1:4]
                ],
            }
        )
        chosen_web_claims[top_wg["group_qq"]].append(og.group_openid)

    # Downgrade suggestions if two different group_openids claim the same group_qq.
    for item in suggestions:
        if len(chosen_web_claims[item["suggested_group_qq"]]) > 1:
            item["confidence"] = "conflict"
            item["reasons"].append("与其它 group_openid 命中了同一群号")

    return {
        "suggestions": suggestions,
        "detected_bot_qqs": detected_bot_qqs,
        "summary": {
            "official_groups": len(official_groups),
            "web_groups": len(web_group_index),
            "suggested": len(suggestions),
            "high_confidence": sum(
                1 for item in suggestions if item["confidence"] == "high"
            ),
        },
    }
