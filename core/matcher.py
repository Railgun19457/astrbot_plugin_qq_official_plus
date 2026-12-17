"""Unified multi-signal verification engine for QQ Official groups and members.

Combines all currently available non-beta signals into transparent, auditable
verification evidence for both:
1. User identity mapping (``openid <-> qq``):
   - Public avatar similarity (``q.qlogo.cn`` vs ``q1.qlogo.cn``, default filtered)
   - Join timestamp alignment (``joined_at`` vs ``join_time``)
   - Last speak timestamp alignment (``last_seen_at`` vs ``last_speak_time``)
   - Group card & QQ nickname match
   - Group role consistency
2. Group pairing (``group_openid <-> group_qq``):
   - Official Bot QQ presence & admin role consistency in web member list
   - Official Bot join timestamp consistency (``bot_joined_at`` vs ``join_time``)
   - Exact group name match
   - Rich group profile match (``group_finger_memo`` / ``group_class_text`` / ``group_tags``
     against cached ``web_group_profiles``)
   - Member count consistency
   - Member overlap (confirmed mappings + observed nicknames)
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from .avatar import official_avatar_url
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


def _verification_level(score: float) -> str:
    if score >= 0.95:
        return "strong"
    if score >= 0.80:
        return "high"
    if score >= 0.55:
        return "medium"
    return "weak"


def match_group_members(
    observed_members: list[dict[str, Any]],
    web_members: list[dict[str, Any]],
    existing_mappings: list[UserMappingRecord],
    *,
    tolerance_seconds: int = 5,
    speak_time_tolerance_seconds: int = 15,
    auto_confirm_enabled: bool = False,
    auto_confirm_threshold: float = 0.80,
    avatar_signals: dict[str, dict[str, dict[str, Any]]] | None = None,
    appid: str = "",
    exclude_uins: set[str] | None = None,
    all_conflict_candidates: bool = False,
) -> dict[str, Any]:
    """Match official-side members against web-scraped QQ members with structured evidence.

    Never overwrites existing ``confirmed`` records. Conflicting or ambiguous
    matches are surfaced separately for manual review.

    Args:
        observed_members: Official-side members (from events, ``/members/{openid}``,
            ``/users/{openid}/info``, or ``/members`` when permitted).
        web_members: Real QQ members scraped from ``qun.qq.com`` (or ``web_friends``).
        existing_mappings: All existing user mappings for this AppID.
        tolerance_seconds: Allowed Unix-second delta between ``joined_at`` and ``join_time``.
        speak_time_tolerance_seconds: Allowed Unix-second delta between observed
            message timestamp ``last_seen_at`` and web ``last_speak_time``.
        auto_confirm_exact_join_time: When True, ``strong`` unique matches
            (``confidence >= 0.95``) default to ``suggested_status='confirmed'``.
        avatar_signals: Optional ``openid -> {uin -> compare_dict}`` map from ``AvatarMatcher``.
        appid: Official Bot AppID (used to synthesize fallback OpenID avatar URLs).
        all_conflict_candidates: Include every top-tier candidate instead of the first five.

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
    av_signals = avatar_signals or {}
    excluded = {str(u).strip() for u in (exclude_uins or set()) if str(u).strip()}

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

    # Candidate tuple: (tier_rank, score, rule, evidence, web_dict, meta)
    per_openid_candidates: dict[
        str,
        list[
            tuple[
                int,
                float,
                str,
                list[dict[str, str]],
                dict[str, Any],
                dict[str, Any],
            ]
        ],
    ] = {}

    for obs in pending_observed:
        openid = str(obs["openid"])
        obs_nick = _norm(obs.get("username"))
        obs_card = _norm(obs.get("member_nickname"))
        obs_join = obs.get("joined_at")
        obs_seen = int(obs.get("last_seen_at") or 0)
        obs_role = _normalize_official_role(obs.get("member_role"))
        oid_av_map = av_signals.get(openid, {})

        buckets: dict[
            int,
            list[
                tuple[
                    int,
                    float,
                    str,
                    list[dict[str, str]],
                    dict[str, Any],
                    dict[str, Any],
                ]
            ],
        ] = defaultdict(list)

        for web in web_members:
            uin = str(web.get("uin") or "").strip()
            if not uin or uin in excluded:
                continue
            web_nick = _norm(web.get("nick"))
            web_card = _norm(web.get("card"))
            web_join = int(web.get("join_time") or 0)
            web_speak = int(web.get("last_speak_time") or 0)
            web_role = int(web.get("role", 2))

            join_ok = (
                obs_join is not None
                and web_join > 0
                and abs(int(obs_join) - web_join) <= tolerance_seconds
            )
            speak_delta = (
                abs(obs_seen - web_speak) if obs_seen > 0 and web_speak > 0 else None
            )
            speak_ok = (
                speak_delta is not None and speak_delta <= speak_time_tolerance_seconds
            )
            nick_ok = (bool(obs_nick) and obs_nick == web_nick) or (
                not obs_nick
                and not web_card
                and bool(obs_card)
                and obs_card == web_nick
            )
            card_ok = bool(obs_card) and bool(web_card) and obs_card == web_card
            role_match = obs_role is not None and obs_role == web_role
            role_conflict = obs_role is not None and obs_role != web_role

            av = oid_av_map.get(uin)
            av_matched = bool(av and av.get("matched"))
            av_mismatched = bool(av and av.get("mismatched"))
            av_default = bool(av and av.get("is_default"))
            av_mad = av.get("mad") if av else None

            evidence: list[dict[str, str]] = []
            if av_matched:
                mad_txt = f"MAD={av_mad}" if av_mad is not None else "像素一致"
                evidence.append(
                    {
                        "signal": "avatar",
                        "label": "头像一致",
                        "status": "pass",
                        "detail": mad_txt,
                    }
                )
            elif av_mismatched:
                mad_txt = f"MAD={av_mad}" if av_mad is not None else "差异较大"
                evidence.append(
                    {
                        "signal": "avatar",
                        "label": "头像不一致",
                        "status": "fail",
                        "detail": mad_txt,
                    }
                )
            elif av_default:
                evidence.append(
                    {
                        "signal": "avatar",
                        "label": "默认头像",
                        "status": "warn",
                        "detail": "默认企鹅头像不作为独立依据",
                    }
                )
            if join_ok:
                evidence.append(
                    {
                        "signal": "join_time",
                        "label": "入群时间一致",
                        "status": "pass",
                        "detail": f"Δ={abs(int(obs_join) - web_join)}s",
                    }
                )
            if speak_ok and speak_delta is not None:
                evidence.append(
                    {
                        "signal": "speak_time",
                        "label": "发言时间一致",
                        "status": "pass",
                        "detail": f"Δ={speak_delta}s",
                    }
                )
            if card_ok:
                evidence.append(
                    {
                        "signal": "card",
                        "label": "群名片一致",
                        "status": "pass",
                        "detail": web_card,
                    }
                )
            if nick_ok:
                evidence.append(
                    {
                        "signal": "nick",
                        "label": "QQ 昵称一致",
                        "status": "pass",
                        "detail": web_nick,
                    }
                )
            if role_match:
                evidence.append(
                    {
                        "signal": "role",
                        "label": "群角色一致",
                        "status": "pass",
                        "detail": str(web_role),
                    }
                )
            elif role_conflict:
                evidence.append(
                    {
                        "signal": "role",
                        "label": "群角色不一致",
                        "status": "warn",
                        "detail": f"{obs_role} vs {web_role}",
                    }
                )

            tier: int | None = None
            score = 0.0
            rule = ""

            if av_matched and (join_ok or speak_ok or nick_ok or card_ok):
                tier = 0
                parts = ["头像一致"]
                if join_ok:
                    parts.append("入群时间一致")
                if speak_ok:
                    parts.append("发言时间一致")
                if card_ok:
                    parts.append("群名片一致")
                elif nick_ok:
                    parts.append("昵称一致")
                score = 0.99 if (join_ok or speak_ok or (nick_ok and card_ok)) else 0.98
                rule = " + ".join(parts)
            elif join_ok and (nick_ok or card_ok) and not av_mismatched:
                tier = 1
                score = 0.98 if role_match else 0.96
                rule = "入群时间 + 群名片一致" if card_ok else "入群时间 + 昵称一致"
            elif av_matched:
                tier = 1
                mad_hint = f" (MAD={av_mad})" if av_mad is not None else ""
                score = 0.96 if role_match else 0.95
                rule = f"头像像素高度一致{mad_hint}"
            elif speak_ok and (nick_ok or card_ok) and not av_mismatched:
                tier = 2
                score = 0.93 if role_match else 0.91
                rule = "发言时间 + 群名片一致" if card_ok else "发言时间 + 昵称一致"
            elif join_ok and not av_mismatched:
                tier = 3
                score = 0.88 if role_match else 0.85
                rule = "入群时间一致（角色一致）" if role_match else "入群时间一致"
            elif speak_ok and not av_mismatched:
                tier = 3
                score = 0.86 if role_match else 0.84
                rule = f"最近发言时间一致 (Δ={speak_delta}s)"
            elif nick_ok and card_ok:
                if av_mismatched:
                    tier = 6
                    score = 0.40
                    rule = "昵称与群名片一致（但头像不一致，请核对）"
                else:
                    tier = 4
                    score = 0.82 if role_match else 0.78
                    rule = "QQ 昵称 + 群名片一致"
            elif nick_ok:
                if av_mismatched:
                    tier = 6
                    score = 0.35
                    rule = "QQ 昵称一致（但头像不一致，请核对）"
                else:
                    tier = 5
                    score = 0.62 if role_match else 0.58
                    rule = "QQ 昵称一致"
            elif not obs_nick and card_ok:
                if av_mismatched:
                    tier = 6
                    score = 0.35
                    rule = "群名片一致（但头像不一致，请核对）"
                else:
                    tier = 5
                    score = 0.55
                    rule = "群名片一致"

            if tier is not None:
                if role_conflict and score > 0.45:
                    score = max(0.45, round(score - 0.08, 2))
                buckets[tier].append(
                    (
                        tier,
                        score,
                        rule,
                        evidence,
                        web,
                        {
                            "avatar_matched": av_matched,
                            "avatar_mad": av_mad,
                            "speak_time_delta": speak_delta if speak_ok else None,
                        },
                    )
                )

        if buckets:
            best_tier = min(buckets.keys())
            per_openid_candidates[openid] = buckets[best_tier]
        else:
            per_openid_candidates[openid] = []

    # Detect unique 1-to-1 matches vs multi-hit / reverse collisions.
    provisional: dict[
        str,
        tuple[
            float,
            str,
            list[dict[str, str]],
            dict[str, Any],
            dict[str, Any],
            dict[str, Any],
        ],
    ] = {}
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
                    "last_seen_at": obs.get("last_seen_at"),
                    "source": obs.get("source", "event"),
                }
            )
            continue
        if len(candidates) > 1:
            displayed_candidates = (
                candidates if all_conflict_candidates else candidates[:5]
            )
            conflicts.append(
                {
                    "openid": openid,
                    "username": obs.get("username", ""),
                    "member_nickname": obs.get("member_nickname", ""),
                    "reason": f"命中 {len(candidates)} 个同级别候选成员，需人工核对",
                    "candidates": [
                        {
                            "qq": str(web["uin"]),
                            "nick": web.get("nick", ""),
                            "card": web.get("card", ""),
                            "join_time": web.get("join_time", 0),
                            "last_speak_time": web.get("last_speak_time", 0),
                            "rule": rule,
                            "evidence": ev,
                        }
                        for _, _, rule, ev, web, _ in displayed_candidates
                    ],
                }
            )
            continue

        _, score, rule, evidence, web, meta = candidates[0]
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
                            "last_speak_time": web.get("last_speak_time", 0),
                            "rule": rule,
                            "evidence": evidence,
                        }
                    ],
                }
            )
            continue
        provisional[openid] = (score, rule, evidence, web, obs, meta)
        qq_claims[qq].append(openid)

    matches: list[dict[str, Any]] = []
    for openid, (score, rule, evidence, web, obs, meta) in provisional.items():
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
                            "last_speak_time": web.get("last_speak_time", 0),
                            "rule": rule,
                            "evidence": evidence,
                        }
                    ],
                }
            )
            continue

        av_matched = bool(meta.get("avatar_matched"))
        rounded_score = round(score, 2)
        suggested_status = (
            "confirmed"
            if auto_confirm_enabled and rounded_score >= float(auto_confirm_threshold)
            else "candidate"
        )
        official_avatar = str(obs.get("avatar") or "").strip() or (
            official_avatar_url(appid, openid) if appid else ""
        )
        if av_matched and obs.get("source") != "official_api":
            match_source = "avatar_match"
        elif (
            meta.get("speak_time_delta") is not None
            and obs.get("source") != "official_api"
        ):
            match_source = "speak_time_match"
        elif obs.get("source") == "official_api":
            match_source = "official_members_sync"
        else:
            match_source = "event_match"

        matches.append(
            {
                "openid": openid,
                "qq": qq,
                "confidence": rounded_score,
                "verification_level": _verification_level(rounded_score),
                "rule": rule,
                "evidence": evidence,
                "suggested_status": suggested_status,
                "source": match_source,
                "nickname": web.get("nick") or obs.get("username") or "",
                "group_card": web.get("card") or obs.get("member_nickname") or "",
                "official_username": obs.get("username") or "",
                "official_card": obs.get("member_nickname") or "",
                "official_avatar": official_avatar,
                "avatar_matched": av_matched,
                "avatar_mad": meta.get("avatar_mad"),
                "speak_time_delta": meta.get("speak_time_delta"),
                "joined_at": obs.get("joined_at"),
                "web_join_time": web.get("join_time") or 0,
                "last_seen_at": obs.get("last_seen_at") or 0,
                "web_last_speak_time": web.get("last_speak_time") or 0,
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
            "strong_verified": sum(
                1 for item in matches if item["verification_level"] == "strong"
            ),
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
    web_profiles_by_group: dict[str, dict[str, Any]] | None = None,
    observed_by_group: dict[str, list[dict[str, Any]]] | None = None,
    confirmed_qq_by_openid: dict[str, str] | None = None,
    bot_probe_by_group: dict[str, dict[str, Any]] | None = None,
    owner_avatar_signals: dict[str, dict[str, dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    """Verify and suggest ``group_openid <-> group_qq`` pairings using unified checks.

    Verification dimensions:
    1. ``bot_presence``: Official Bot QQ or nickname appears in ``web_group_members``
       or single-request ``bot_probe_by_group`` search results.
    2. ``bot_join_time``: Official ``bot_joined_at`` matches web ``join_time`` of Bot QQ.
    3. ``bot_admin_role``: Official ``bot_state`` admin flag matches web ``role == 1``.
    4. ``group_name``: Exact normalized group name match.
    5. ``group_intro_tags``: Official ``group_finger_memo`` / ``group_class_text`` /
       ``group_tags`` match cached ``web_group_profiles``.
    6. ``member_count``: Official ``group_member_num`` matches web member count.
    7. ``member_overlap``: Overlap of already-confirmed QQ mappings and observed nicknames.

    Args:
        official_groups: Registered ``GroupMappingRecord`` entries for one AppID.
        web_groups: Group list entries from ``qun.qq.com``.
        bot_qq: Optional known numeric QQ number of the Official Bot.
        bot_name: Optional Official Bot nickname from ``GET /users/@me``.
        web_members_by_group: Cached ``group_qq -> members`` snapshots.
        web_profiles_by_group: Cached web metadata keyed by ``group_qq``.
        observed_by_group: Cached ``group_openid -> observed_members`` lists.
        confirmed_qq_by_openid: Confirmed ``openid -> qq`` mappings for this AppID.
        bot_probe_by_group: Optional lightweight ``group_qq -> probe`` results from
            ``WebQunManager.probe_group_for_member``.

    Returns:
        Dictionary containing ``suggestions``, ``detected_bot_qqs``, and ``summary``.
    """
    web_map = web_members_by_group or {}
    profile_map = web_profiles_by_group or {}
    obs_map = observed_by_group or {}
    confirmed_map = confirmed_qq_by_openid or {}
    probe_map = bot_probe_by_group or {}
    owner_av_map = owner_avatar_signals or {}
    clean_bot_qq = str(bot_qq or "").strip()
    norm_bot_name = _norm(bot_name)

    # Auto-detect candidate bot QQ numbers from synced web member lists or probes.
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
        for group_qq, probe in probe_map.items():
            mem = probe.get("member")
            if isinstance(mem, dict) and _norm(mem.get("nick")) == norm_bot_name:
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

    # Index web groups by group_qq, merging snapshot-only and profile-only groups.
    web_group_index: dict[str, dict[str, Any]] = {}
    for wg in web_groups:
        gc = str(wg.get("group_qq") or "").strip()
        if gc:
            web_group_index[gc] = dict(wg)
    for gc in set(web_map.keys()) | set(profile_map.keys()):
        if gc not in web_group_index:
            prof = profile_map.get(gc) or {}
            web_group_index[gc] = {
                "group_qq": gc,
                "group_name": prof.get("group_name", ""),
                "relation": "snapshot",
            }

    suggestions: list[dict[str, Any]] = []
    chosen_web_claims: dict[str, list[str]] = defaultdict(list)

    for og in official_groups:
        og_name = _norm(og.group_name)
        og_memo = _norm(og.group_finger_memo)
        og_class = _norm(og.group_class_text)
        og_tags = {_norm(t) for t in (og.group_tags or []) if _norm(t)}
        og_obs = obs_map.get(og.group_openid, [])
        og_obs_nicks = {
            _norm(m.get("username")) for m in og_obs if _norm(m.get("username"))
        }
        og_confirmed_qqs = {
            confirmed_map[str(m.get("openid") or "")]
            for m in og_obs
            if str(m.get("openid") or "") in confirmed_map
        }

        scored: list[tuple[int, list[str], list[dict[str, Any]], dict[str, Any]]] = []
        for gc, wg in web_group_index.items():
            score = 0
            reasons: list[str] = []
            checks: list[dict[str, Any]] = []
            w_members = web_map.get(gc, [])
            w_profile = profile_map.get(gc) or {}
            w_probe = probe_map.get(gc)

            # 1. Bot presence in web member list or lightweight Bot QQ probe.
            bot_member: dict[str, Any] | None = None
            bot_checked_by_uin = False
            if clean_bot_qq and w_members:
                bot_checked_by_uin = True
                for mem in w_members:
                    if str(mem.get("uin") or "").strip() == clean_bot_qq:
                        bot_member = mem
                        break
            elif clean_bot_qq and isinstance(w_probe, dict):
                if w_probe.get("searched_by_uin"):
                    bot_checked_by_uin = True
                probed_mem = w_probe.get("member")
                if (
                    isinstance(probed_mem, dict)
                    and str(probed_mem.get("uin") or "").strip() == clean_bot_qq
                ):
                    bot_member = probed_mem

            if bot_member is not None:
                score += 50
                msg = f"Bot QQ ({clean_bot_qq}) 在群内"
                reasons.append(msg)
                checks.append(
                    {
                        "key": "bot_presence",
                        "label": "Bot 在群",
                        "status": "pass",
                        "weight": 50,
                        "detail": clean_bot_qq,
                    }
                )
            elif bot_checked_by_uin:
                # Definitive negative proof: this group does not contain our Bot QQ.
                score -= 50
                reasons.append(f"Bot QQ ({clean_bot_qq}) 不在该群内")
                checks.append(
                    {
                        "key": "bot_presence",
                        "label": "Bot 不在该群",
                        "status": "fail",
                        "weight": -50,
                        "detail": clean_bot_qq,
                    }
                )
            elif norm_bot_name:
                if w_members:
                    for mem in w_members:
                        if _norm(mem.get("nick")) == norm_bot_name:
                            bot_member = mem
                            break
                elif isinstance(w_probe, dict):
                    probed_mem = w_probe.get("member")
                    if (
                        isinstance(probed_mem, dict)
                        and _norm(probed_mem.get("nick")) == norm_bot_name
                    ):
                        bot_member = probed_mem
                if bot_member is not None:
                    score += 30
                    msg = f"群内存在同名 Bot ({bot_member.get('uin')})"
                    reasons.append(msg)
                    checks.append(
                        {
                            "key": "bot_presence",
                            "label": "同名 Bot 在群",
                            "status": "pass",
                            "weight": 30,
                            "detail": str(bot_member.get("uin") or ""),
                        }
                    )

            # 2. Bot join timestamp alignment.
            if bot_member is not None and og.bot_joined_at:
                bot_web_join = int(bot_member.get("join_time") or 0)
                if bot_web_join > 0 and abs(int(og.bot_joined_at) - bot_web_join) <= 10:
                    score += 45
                    reasons.append("Bot 入群时间秒级一致")
                    checks.append(
                        {
                            "key": "bot_join_time",
                            "label": "Bot 入群时间一致",
                            "status": "pass",
                            "weight": 45,
                            "detail": f"Δ={abs(int(og.bot_joined_at) - bot_web_join)}s",
                        }
                    )

            # 3. Bot admin role consistency.
            if bot_member is not None and og.bot_is_admin is not None:
                web_is_admin = int(bot_member.get("role", 2)) == 1
                if og.bot_is_admin and web_is_admin:
                    score += 20
                    reasons.append("Bot 群管理员身份一致")
                    checks.append(
                        {
                            "key": "bot_admin_role",
                            "label": "Bot 管理员一致",
                            "status": "pass",
                            "weight": 20,
                            "detail": "admin",
                        }
                    )
                elif og.bot_is_admin != web_is_admin:
                    score -= 15
                    reasons.append("Bot 管理员身份不一致")
                    checks.append(
                        {
                            "key": "bot_admin_role",
                            "label": "Bot 管理员不一致",
                            "status": "fail",
                            "weight": -15,
                            "detail": f"{og.bot_is_admin} vs {web_is_admin}",
                        }
                    )

            # 4. Group owner verification (confirmed owner_openid or owner avatar match).
            web_owner_qq = str(
                wg.get("owner") or w_profile.get("owner_qq") or ""
            ).strip()
            if not web_owner_qq and w_members:
                for mem in w_members:
                    if int(mem.get("role", 2)) == 0:
                        web_owner_qq = str(mem.get("uin") or "").strip()
                        break
            if og.owner_openid and web_owner_qq:
                confirmed_owner_qq = confirmed_map.get(og.owner_openid, "")
                if confirmed_owner_qq:
                    if confirmed_owner_qq == web_owner_qq:
                        score += 55
                        reasons.append(f"群主 QQ 一致 ({web_owner_qq})")
                        checks.append(
                            {
                                "key": "group_owner",
                                "label": "群主 QQ 一致",
                                "status": "pass",
                                "weight": 55,
                                "detail": web_owner_qq,
                            }
                        )
                    else:
                        score -= 25
                        reasons.append("群主已确认 QQ 不一致")
                        checks.append(
                            {
                                "key": "group_owner",
                                "label": "群主 QQ 不一致",
                                "status": "fail",
                                "weight": -25,
                                "detail": f"{confirmed_owner_qq} vs {web_owner_qq}",
                            }
                        )
                else:
                    owner_sig = owner_av_map.get(og.owner_openid, {}).get(web_owner_qq)
                    if isinstance(owner_sig, dict) and owner_sig.get("matched"):
                        score += 45
                        reasons.append(
                            f"群主头像一致 ({web_owner_qq}, MAD={owner_sig.get('mad')})"
                        )
                        checks.append(
                            {
                                "key": "group_owner_avatar",
                                "label": "群主头像一致",
                                "status": "pass",
                                "weight": 45,
                                "detail": f"{web_owner_qq} (MAD={owner_sig.get('mad')})",
                            }
                        )
                    elif isinstance(owner_sig, dict) and owner_sig.get("mismatched"):
                        score -= 15
                        reasons.append("群主头像不一致")
                        checks.append(
                            {
                                "key": "group_owner_avatar",
                                "label": "群主头像不一致",
                                "status": "fail",
                                "weight": -15,
                                "detail": f"MAD={owner_sig.get('mad')}",
                            }
                        )

            # 5. Exact group name match.
            wg_name = _norm(wg.get("group_name") or w_profile.get("group_name"))
            if og_name and wg_name and og_name == wg_name:
                score += 35
                reasons.append("群名称完全一致")
                checks.append(
                    {
                        "key": "group_name",
                        "label": "群名称一致",
                        "status": "pass",
                        "weight": 35,
                        "detail": wg_name,
                    }
                )

            # 5. Compare available introductions, categories and tags.
            w_intro = _norm(w_profile.get("intro"))
            if og_memo and w_intro and og_memo == w_intro:
                score += 40
                reasons.append("群简介完全一致")
                checks.append(
                    {
                        "key": "group_intro",
                        "label": "群简介一致",
                        "status": "pass",
                        "weight": 40,
                        "detail": w_intro[:24],
                    }
                )
            w_class = _norm(w_profile.get("class_text"))
            if og_class and w_class and og_class == w_class:
                score += 15
                reasons.append(f"群分类一致 ({w_class})")
                checks.append(
                    {
                        "key": "group_class",
                        "label": "群分类一致",
                        "status": "pass",
                        "weight": 15,
                        "detail": w_class,
                    }
                )
            w_tags = {_norm(t) for t in (w_profile.get("tags") or []) if _norm(t)}
            tag_overlap = len(og_tags & w_tags)
            if tag_overlap > 0:
                pts = min(25, tag_overlap * 10)
                score += pts
                reasons.append(f"群标签重合 {tag_overlap} 项")
                checks.append(
                    {
                        "key": "group_tags",
                        "label": "群标签重合",
                        "status": "pass",
                        "weight": pts,
                        "detail": f"{tag_overlap} 项",
                    }
                )

            # 6. Member count consistency.
            probe_cnt = w_probe.get("count") if isinstance(w_probe, dict) else None
            web_cnt = (
                len(w_members)
                if w_members
                else (probe_cnt or w_profile.get("member_count"))
            )
            if og.member_count is not None and web_cnt:
                diff = abs(int(og.member_count) - int(web_cnt))
                if diff == 0:
                    score += 25
                    reasons.append(f"群人数一致 ({web_cnt})")
                    checks.append(
                        {
                            "key": "member_count",
                            "label": "群人数一致",
                            "status": "pass",
                            "weight": 25,
                            "detail": str(web_cnt),
                        }
                    )
                elif diff <= 2:
                    score += 10
                    reasons.append(f"群人数接近 ({web_cnt} vs {og.member_count})")
                    checks.append(
                        {
                            "key": "member_count",
                            "label": "群人数接近",
                            "status": "warn",
                            "weight": 10,
                            "detail": f"{web_cnt} vs {og.member_count}",
                        }
                    )

            # 7. Member overlap (confirmed QQ mappings + observed nicknames).
            if w_members:
                w_uins = {str(m.get("uin") or "").strip() for m in w_members}
                confirmed_overlap = len(og_confirmed_qqs & w_uins)
                if confirmed_overlap > 0:
                    pts = min(50, confirmed_overlap * 25)
                    score += pts
                    reasons.append(f"已确认成员重合 {confirmed_overlap} 人")
                    checks.append(
                        {
                            "key": "confirmed_members",
                            "label": "已确认成员重合",
                            "status": "pass",
                            "weight": pts,
                            "detail": f"{confirmed_overlap} 人",
                        }
                    )
                if og_obs_nicks:
                    w_nicks = {
                        _norm(m.get("nick")) for m in w_members if _norm(m.get("nick"))
                    }
                    overlap = len(og_obs_nicks & w_nicks)
                    if overlap > 0:
                        pts = min(40, overlap * 10)
                        score += pts
                        reasons.append(f"成员昵称重合 {overlap} 人")
                        checks.append(
                            {
                                "key": "member_overlap",
                                "label": "成员昵称重合",
                                "status": "pass",
                                "weight": pts,
                                "detail": f"{overlap} 人",
                            }
                        )

            if score >= 30:
                scored.append((score, reasons, checks, wg))

        scored.sort(key=lambda item: (-item[0], item[3]["group_qq"]))
        if not scored:
            continue
        top_score, top_reasons, top_checks, top_wg = scored[0]
        ambiguous = len(scored) > 1 and (top_score - scored[1][0]) < 15
        if ambiguous:
            confidence = "conflict"
            top_reasons = [*top_reasons, f"存在 {len(scored)} 个接近候选群，请人工确认"]
        elif top_score >= 70:
            confidence = "verified"
        elif top_score >= 55:
            confidence = "high"
        else:
            confidence = "medium"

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
                "checks": top_checks,
                "already_paired": bool(og.group_qq),
                "alternatives": [
                    {
                        "group_qq": item[3]["group_qq"],
                        "group_name": item[3].get("group_name", ""),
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
                1 for item in suggestions if item["confidence"] in {"verified", "high"}
            ),
        },
    }
