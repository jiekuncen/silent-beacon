# -*- coding: utf-8 -*-
"""核心引擎：与界面完全解耦。

网页版（Flask）和桌面版（tkinter）都只调用这里的函数，
因此两端的规则、数值、存档完全一致。
"""

from __future__ import annotations

import random
from typing import Any

from .data.common import ACHIEVEMENTS, DEFAULT_DIFFICULTY, DIFFICULTY, ITEMS
from .data.registry import CHAPTERS, ORDER

# ----------------------------------------------------------------- 基础查询


def get_chapter(chapter_id: int) -> dict:
    """按 id 取章节配置，不存在则抛错。"""
    if chapter_id not in CHAPTERS:
        raise KeyError(f"没有第 {chapter_id} 章")
    return CHAPTERS[chapter_id]


def event_by_id(chapter: dict, event_id: str | None) -> dict | None:
    if not event_id:
        return None
    for ev in chapter["events"]:
        if ev["id"] == event_id:
            return ev
    return None


def all_events() -> list[dict]:
    """全事件池（用于图鉴统计）。"""
    out = []
    for cid in ORDER:
        for ev in CHAPTERS[cid]["events"]:
            out.append(ev)
    return out


def total_event_count() -> int:
    return len(all_events())


# ----------------------------------------------------------------- 新开一局


def new_state(chapter_id: int, difficulty: str = DEFAULT_DIFFICULTY) -> dict:
    ch = get_chapter(chapter_id)
    diff = DIFFICULTY.get(difficulty, DIFFICULTY[DEFAULT_DIFFICULTY])
    bonus = diff["start_bonus"]

    resources = {}
    for key, meta in ch["resources"].items():
        start = meta["start"] + bonus
        resources[key] = max(1, min(meta["max"], start))

    state = {
        "chapter": chapter_id,
        "difficulty": difficulty,
        "turn": 1,
        "phase": "play",
        "resources": resources,
        "items": list(ch["start_items"]),
        "flags": list(ch.get("start_flags", [])),
        "used": [],
        "event": None,
        "history": [],
        "last": None,
        "ending": None,
    }
    state["event"] = _draw_event(state, ch)["id"]
    state["used"].append(state["event"])
    return state


# ----------------------------------------------------------------- 事件抽取


def _event_sets_flag(ev: dict, flag: str) -> bool:
    return any(flag in c.get("flags", []) for c in ev["choices"])


def _flag_sources(ch: dict) -> dict[str, set[str]]:
    sources: dict[str, set[str]] = {}
    for ev in ch["events"]:
        for c in ev["choices"]:
            for f in c.get("flags", []):
                sources.setdefault(f, set()).add(ev["id"])
    return sources


def _needed_flags(state: dict, ch: dict) -> set[str]:
    """当前还缺的“关键标记”：目标标记 + 通往目标的前置标记。

    前置标记从两处推导，因此数据里改了条件，这里无需跟着改：
      1) 目标事件自身的 when.flags / 选项的 req.flags
      2) 递归一层：前置标记如果还有来源事件，也算需要
    """
    need = {o["flag"] for o in ch["objectives"]} - set(state["flags"])
    sources = _flag_sources(ch)
    extra: set[str] = set()
    for flag in list(need):
        for eid in sources.get(flag, ()):
            ev = event_by_id(ch, eid)
            extra |= set(ev.get("when", {}).get("flags", []))
            for c in ev["choices"]:
                if flag in c.get("flags", []):
                    extra |= set(c.get("req", {}).get("flags", []))
    # 再递归一层，处理"前置的前置"
    second: set[str] = set()
    for flag in extra:
        for eid in sources.get(flag, ()):
            ev = event_by_id(ch, eid)
            second |= set(ev.get("when", {}).get("flags", []))
            for c in ev["choices"]:
                if flag in c.get("flags", []):
                    second |= set(c.get("req", {}).get("flags", []))
    need |= {f for f in (extra | second) if f not in state["flags"]}
    return need


def _eligible(ev: dict, state: dict) -> bool:
    when = ev.get("when", {})
    turn = state["turn"]
    if "turn_min" in when and turn < when["turn_min"]:
        return False
    if "turn_max" in when and turn > when["turn_max"]:
        return False
    for f in when.get("flags", []):
        if f not in state["flags"]:
            return False
    for f in when.get("not_flags", []):
        if f in state["flags"]:
            return False
    for it in when.get("items", []):
        if it not in state["items"]:
            return False
    for k, v in when.get("min_res", {}).items():
        if state["resources"].get(k, 0) < v:
            return False
    # 关键规则：事件里只要有一条选项需要你还没有的道具，这个"选择题"就先不出现。
    # 等你在别的事件里拿到了那件道具，它才会被抽到；届时选项照常全部显示。
    for c in ev["choices"]:
        for it in c.get("req", {}).get("items", []):
            if it not in state["items"]:
                return False
    return True


def _gated(choice: dict, ok: bool, reason: str) -> bool:
    """这条选项是否属于"道具解锁项"（缺道具 → 显示但锁定）。"""
    return bool(choice.get("req", {}).get("items")) and not ok


def _visible_idx(ev: dict, state: dict) -> list[int]:
    return list(range(len(ev["choices"])))


def _draw_event(state: dict, ch: dict) -> dict:
    pool = [ev for ev in ch["events"] if ev["id"] not in state["used"] and _eligible(ev, state)]
    if not pool:
        # 事件池抽透了：允许重复，但排除刚发生的那个
        pool = [ev for ev in ch["events"] if ev["id"] != state["event"] and _eligible(ev, state)]
    if not pool:
        pool = list(ch["events"])

    need = _needed_flags(state, ch)
    progress = state["turn"] / max(1, ch["turns"])

    # 能补上你还缺的道具的事件适当加权，让你有机会先拿到工具、早点解锁更多选择题
    wanted = set()
    for ev0 in ch["events"]:
        for c0 in ev0["choices"]:
            for it in c0.get("req", {}).get("items", []):
                if it not in state["items"]:
                    wanted.add(it)

    # 进度靠后时，优先给"能推动目标"的事件
    if progress >= 0.65 and need:
        pref = [ev for ev in pool if any(_event_sets_flag(ev, f) for f in need)]
        if pref:
            pool = pref

    weights = []
    for ev in pool:
        w = float(ev.get("w", 5))
        if any(_event_sets_flag(ev, f) for f in need):
            w *= 1.0 + 6.0 * progress
        gives = {it for c in ev["choices"] for it in c.get("items_add", [])}
        if gives & wanted:
            w *= 1.6
        weights.append(w)
    return random.choices(pool, weights=weights, k=1)[0]


# ----------------------------------------------------------------- 选项门槛


def choice_req(ev: dict, idx: int) -> dict:
    return ev["choices"][idx].get("req", {})


def check_req(state: dict, req: dict) -> tuple[bool, str]:
    """返回 (是否可点, 不可点的原因文本)。"""
    reasons = []
    missing_items = [it for it in req.get("items", []) if it not in state["items"]]
    if missing_items:
        reasons.append("需要" + "".join(f"「{it}」" for it in missing_items) + "解锁")
    for f in req.get("flags", []):
        if f not in state["flags"]:
            reasons.append("前置条件尚未达成")
            break
    for f in req.get("not_flags", []):
        if f in state["flags"]:
            reasons.append("当前状态不允许")
            break
    for k, v in req.get("res", {}).items():
        if state["resources"].get(k, 0) < v:
            reasons.append(f"资源不足：{_res_name(state, k)} 需 ≥ {v}")
    if reasons:
        return False, "；".join(dict.fromkeys(reasons))
    return True, ""


def missing_items(state: dict, req: dict) -> list[str]:
    """这条选项还差哪几件道具（用来在界面上标注"需要 XX 解锁"）。"""
    return [it for it in req.get("items", []) if it not in state["items"]]


def visible_rows(state: dict, ev: dict) -> list[dict]:
    """这个事件的全部选项（一条都不隐藏）。

    需要道具的选项照常出现，并在 name 标签上带出所需道具；
    缺道具时它是不可点的（但按新规则，这种带未满足道具要求的事件根本不会被抽到，
    所以这里的"缺道具锁定"主要是兜底：例如同一事件里要求两件、你只拿到一件）。
    """
    rows = []
    for i, c in enumerate(ev["choices"]):
        req = c.get("req", {})
        ok, reason = check_req(state, req)
        lack = missing_items(state, req)
        req_items = list(req.get("items", []))
        grants = [it for it in c.get("items_add", [])]
        if grants and ok:
            kind = "grant"        # 能拿到道具的：排最前，方便先去搞工具
        elif lack:
            kind = "need_item"    # 需要道具（且确实缺）：标明所需道具
        elif not ok:
            kind = "locked"       # 其他条件不足（资源/前置）
        else:
            kind = "normal"
        rows.append({
            "index": i,
            "name": c["name"],
            "locked": not ok,
            "reason": reason,
            "risky": bool(c.get("risk")),
            "gated": bool(req_items) and not ok,
            "gate_items": lack,
            "req_items": req_items,
            "grants": grants,
            "kind": kind,
        })
    return rows


def _res_name(state: dict, key: str) -> str:
    ch = get_chapter(state["chapter"])
    return ch["resources"].get(key, {}).get("name", key)


# ----------------------------------------------------------------- 结算


def _apply_effects(state: dict, eff: dict) -> dict[str, int]:
    """应用资源增减，返回实际变化量（用于界面提示）。"""
    ch = get_chapter(state["chapter"])
    deltas: dict[str, int] = {}
    for k, v in (eff or {}).items():
        if k not in ch["resources"]:
            continue  # 数据里不属于本章资源的键，直接忽略
        before = state["resources"][k]
        after = max(0, min(ch["resources"][k]["max"], before + int(v)))
        state["resources"][k] = after
        if after != before:
            deltas[k] = after - before
    return deltas


def _apply_items(state: dict, add=(), remove=()) -> None:
    for it in add:
        state["items"].append(it)
    for it in remove:
        if it in state["items"]:
            state["items"].remove(it)


def _upkeep(state: dict) -> dict[str, int]:
    ch = get_chapter(state["chapter"])
    diff = DIFFICULTY.get(state["difficulty"], DIFFICULTY[DEFAULT_DIFFICULTY])
    scaled = {}
    for k, v in ch["upkeep"].items():
        scaled[k] = int(round(v * diff["drain"]))
    return _apply_effects(state, scaled)


def choose(state: dict, idx: int) -> dict:
    """执行一个选项，推进一回合。返回本次结果描述。"""
    ch = get_chapter(state["chapter"])
    if state["phase"] != "play":
        return {"ok": False, "error": "本局已结束"}

    ev = event_by_id(ch, state["event"])
    if not ev or idx < 0 or idx >= len(ev["choices"]):
        return {"ok": False, "error": "无效的选项"}

    choice = ev["choices"][idx]
    ok, reason = check_req(state, choice.get("req", {}))
    if not ok:
        return {"ok": False, "error": reason}

    deltas: dict[str, int] = {}
    text = choice["text"]

    deltas.update(_apply_effects(state, choice.get("eff", {})))
    _apply_items(state, choice.get("items_add", []), choice.get("items_del", []))
    for f in choice.get("flags", []):
        if f not in state["flags"]:
            state["flags"].append(f)
    for f in choice.get("flags_del", []):
        if f in state["flags"]:
            state["flags"].remove(f)

    # 风险判定：成功率 p，难度系数会放大失败概率
    risk = choice.get("risk")
    if risk:
        diff = DIFFICULTY.get(state["difficulty"], DIFFICULTY[DEFAULT_DIFFICULTY])
        p = min(0.98, max(0.05, risk["p"] / diff["risk"]))
        if random.random() > p:
            fail = risk["fail"]
            text = fail["text"]
            deltas.update(_apply_effects(state, fail.get("eff", {})))

    state["last"] = {
        "event": ev["title"],
        "choice": choice["name"],
        "result": text,
        "deltas": deltas,
    }
    # 把你的每一次选择和它造成的结果记在本局里，收局/推进时并入长期档案（图鉴可回看）
    logs = state.setdefault("choice_log", {})
    logs.setdefault(ev["id"], {})[choice["name"]] = text
    state["history"].append({
        "turn": state["turn"],
        "event": ev["title"],
        "choice": choice["name"],
        "result": text,
    })

    # 回合损耗
    up = _upkeep(state)
    for k, v in up.items():
        deltas[k] = deltas.get(k, 0) + v

    state["turn"] += 1
    state["event"] = None

    if _any_zero(state, ch):
        _finish(state, ch, "fail")
        return {"ok": True, "last": state["last"]}

    if state["turn"] > ch["turns"]:
        _finish(state, ch, _judge(state, ch))
        return {"ok": True, "last": state["last"]}

    nxt = _draw_event(state, ch)
    state["event"] = nxt["id"]
    if nxt["id"] not in state["used"]:
        state["used"].append(nxt["id"])
    return {"ok": True, "last": state["last"]}


def _any_zero(state: dict, ch: dict) -> bool:
    return any(state["resources"][k] <= 0 for k in ch["resources"])


def _judge(state: dict, ch: dict) -> str:
    """回合耗尽后的结局判定。"""
    flags = set(state["flags"])
    objectives_done = all(o["flag"] in flags for o in ch["objectives"])
    min_ok = all(v >= ch.get("perfect_min", 0) for v in state["resources"].values())
    extra = ch.get("perfect_res", {})
    extra_ok = all(state["resources"].get(k, 0) >= v for k, v in extra.items())
    return "perfect" if (objectives_done and min_ok and extra_ok) else "survive"


def _finish(state: dict, ch: dict, key: str) -> None:
    state["phase"] = "ended"
    state["ending"] = key
    state["event"] = None


# ----------------------------------------------------------------- 界面视图


def view(state: dict) -> dict:
    """把内部状态翻译成前端可以直接渲染的字典。"""
    ch = get_chapter(state["chapter"])
    flags = set(state["flags"])

    res_list = []
    for key, meta in ch["resources"].items():
        val = state["resources"][key]
        res_list.append({
            "key": key,
            "name": meta["name"],
            "short": meta["short"],
            "value": val,
            "max": meta["max"],
            "warn": meta["warn"],
            "pct": round(val / meta["max"] * 100, 1),
            "state": "danger" if val <= meta["warn"] else "ok",
        })

    items = []
    for name in dict.fromkeys(state["items"]):
        meta = ITEMS.get(name, {"icon": "▪", "desc": ""})
        items.append({
            "name": name,
            "count": state["items"].count(name),
            "icon": meta["icon"],
            "desc": meta["desc"],
        })

    ev = event_by_id(ch, state["event"])
    event_view = None
    if ev:
        rows = visible_rows(state, ev)
        # 排序：能拿到道具的排第一 → 普通 → 需要道具（标明所需）→ 其他锁定项
        rank = {"grant": 0, "normal": 1, "need_item": 2, "locked": 3}
        rows.sort(key=lambda r: (rank.get(r["kind"], 9), r["index"]))
        for slot, r in enumerate(rows, 1):
            r["slot"] = slot
        choices = rows
        event_view = {
            "id": ev["id"],
            "title": ev["title"],
            "body": ev["body"],
            "choices": choices,
        }

    ending = None
    if state.get("ending"):
        e = ch["endings"][state["ending"]]
        ending = {"key": state["ending"], "name": e["name"], "text": e["text"]}

    objectives = [{"label": o["label"], "done": o["flag"] in flags} for o in ch["objectives"]]
    labels = ch.get("flag_labels", {})
    milestones = [{"label": text, "done": flag in flags} for flag, text in labels.items()]

    return {
        "chapter": {
            "id": ch["id"],
            "code": ch["code"],
            "title": ch["title"],
            "place": ch["place"],
            "tagline": ch["tagline"],
            "brief": ch["brief"],
            "illustration": ch["illustration"],
            "turns": ch["turns"],
            "objectives": objectives,
            "milestones": milestones,
        },
        "turn": min(state["turn"], ch["turns"] + 1),
        "turns": ch["turns"],
        "progress": round(min(1.0, (state["turn"] - 1) / ch["turns"]) * 100, 1),
        "difficulty": state["difficulty"],
        "difficulty_name": DIFFICULTY.get(state["difficulty"], {}).get("name", "标准"),
        "resources": res_list,
        "items": items,
        "flags": state["flags"],
        "event": event_view,
        "ending": ending,
        "last": state.get("last"),
        "phase": state["phase"],
        "log": state["history"][-30:],
    }


def chapter_list(profile: dict) -> list[dict]:
    """章节选择列表（含解锁状态与最好成绩）。"""
    out = []
    for cid in ORDER:
        ch = CHAPTERS[cid]
        best = profile.get("results", {}).get(str(cid))
        out.append({
            "id": cid,
            "code": ch["code"],
            "title": ch["title"],
            "place": ch["place"],
            "tagline": ch["tagline"],
            "illustration": ch["illustration"],
            "hidden": bool(ch.get("hidden")),
            "unlocked": cid in profile.get("unlocked", [1]),
            "best": best,
            "turns": ch["turns"],
        })
    return out


# ----------------------------------------------------------------- 成就与进度


def record_progress(profile: dict, state: dict) -> None:
    """把本局已经点过的选项结果和见过的道具并进长期档案（随时可并入，不必等收局）。"""
    log = profile.setdefault("choice_log", {})
    for ev_id, picked in (state.get("choice_log") or {}).items():
        slot = log.setdefault(ev_id, {})
        for name, text in picked.items():
            slot[name] = text
    seen = set(profile.setdefault("items_seen", []))
    seen.update(state.get("items") or [])
    profile["items_seen"] = sorted(seen)


def refresh_unlocks(profile: dict) -> None:
    """根据已通关记录刷新解锁状态。"""
    unlocked = set(profile.setdefault("unlocked", [1]))
    results = profile.setdefault("results", {})
    for cid in (2, 3, 4):
        if results.get(str(cid - 1)) in ("survive", "perfect"):
            unlocked.add(cid)
    if all(results.get(str(cid)) == "perfect" for cid in (1, 2, 3, 4)):
        unlocked.add(5)
    profile["unlocked"] = sorted(unlocked)


def record_finish(state: dict, profile: dict) -> list[str]:
    """把一局结果写进档案，返回本次新获得的成就 id 列表。"""
    ch = get_chapter(state["chapter"])
    ending = state["ending"]
    if not ending:
        return []

    profile["plays"] = profile.get("plays", 0) + 1
    results = profile.setdefault("results", {})
    prev = results.get(str(ch["id"]))
    rank = {"fail": 0, "survive": 1, "perfect": 2}
    if rank.get(ending, 0) >= rank.get(prev, -1):
        results[str(ch["id"])] = ending

    endings = set(profile.setdefault("endings", []))
    endings.add(f'{ch["id"]}:{ending}')
    profile["endings"] = sorted(endings)

    seen = set(profile.setdefault("seen_events", []))
    seen.update(state["used"])
    profile["seen_events"] = sorted(seen)

    record_progress(profile, state)

    refresh_unlocks(profile)

    new = check_achievements(state, profile, ending)
    have = set(profile.setdefault("achievements", []))
    gained = [a for a in new if a not in have]
    profile["achievements"] = sorted(have | set(gained))
    return gained


def check_achievements(state: dict, profile: dict, ending: str) -> list[str]:
    ch = get_chapter(state["chapter"])
    flags = set(state["flags"])
    out: list[str] = []
    results = profile.get("results", {})
    gained: list[str] = []

    if ending in ("survive", "perfect"):
        gained.append("ach_first_clear")

    for cid in (1, 2, 3, 4):
        if results.get(str(cid)) == "perfect":
            gained.append(f"ach_ch{cid}_perfect")

    if all(results.get(str(cid)) == "perfect" for cid in (1, 2, 3, 4)):
        gained.append("ach_all_perfect")

    if ch["id"] == 5 and ending in ("survive", "perfect"):
        gained.append("ach_final")

    died = any(f.endswith("_dead") for f in flags) or (ch["id"] == 1 and "crew_all_alive" not in flags)
    if ending in ("survive", "perfect") and not died:
        gained.append("ach_no_death")

    if ch["id"] == 2 and ending in ("survive", "perfect"):
        if "refused_outsiders" in flags and "gate_answered" in flags:
            gained.append("ach_cold_heart")
        if "took_outsiders" in flags:
            gained.append("ach_good_samaritan")

    if ending in ("survive", "perfect") and any(v <= 5 for v in state["resources"].values()):
        gained.append("ach_saving")

    if ending in ("survive", "perfect") and len(set(state["items"])) >= 8:
        gained.append("ach_hoarder")

    if ch["id"] == 4 and "opened_door" in flags:
        gained.append("ach_deep")

    if len(profile.get("seen_events", [])) >= 100:
        gained.append("ach_all_events")

    if state["difficulty"] == "despair" and ending in ("survive", "perfect"):
        gained.append("ach_despair")

    if profile.get("plays", 0) >= 10:
        gained.append("ach_survivor_3")

    valid = {a["id"] for a in ACHIEVEMENTS}
    return [a for a in dict.fromkeys(gained) if a in valid]


def achievements_view(profile: dict) -> list[dict]:
    have = set(profile.get("achievements", []))
    return [{**a, "got": a["id"] in have} for a in ACHIEVEMENTS]


def gallery_view(profile: dict) -> dict:
    """图鉴：按章列出事件、选项结果与结局，标注是否解锁过。"""
    seen = set(profile.get("seen_events", []))
    endings_have = set(profile.get("endings", []))
    choice_log = profile.get("choice_log", {}) or {}
    chapters = []
    for cid in ORDER:
        ch = CHAPTERS[cid]
        events = []
        for e in ch["events"]:
            picked = (choice_log.get(e["id"]) or {})
            events.append({
                "id": e["id"],
                "title": e["title"],
                "body": e["body"],
                "seen": e["id"] in seen,
                "choices": [{
                    "name": c["name"],
                    "chosen": c["name"] in picked,
                    "text": picked.get(c["name"], ""),
                    "need": "、".join(c.get("req", {}).get("items", [])),
                } for c in e["choices"]],
                "picked_count": len(picked),
            })
        endings = []
        for key, e in ch["endings"].items():
            got = f"{cid}:{key}" in endings_have
            endings.append({
                "key": key,
                "fan": {"fail": "失败", "survive": "存活", "perfect": "完美"}.get(key, key),
                "name": e["name"],
                "text": e["text"] if got else "解锁后显示这段结局正文。",
                "got": got,
                "hint": _ending_hint(ch, key),
                "img": f"/static/img/endings/ch{cid}_{key}.jpg",
                "art": f"/static/img/endings/ch{cid}_{key}.jpg",
            })
        unlocked = cid in profile.get("unlocked", [1])
        chapters.append({
            "id": cid,
            "title": ch["title"],
            "place": ch.get("place", ""),
            "unlocked": unlocked,
            "unlock_hint": "" if unlocked else (
                "四章全部完美通关后开启" if cid == 5 else f"以存活或更好成绩走完第 {cid - 1} 章后开启"
            ),
            "events": events,
            "endings": endings,
            "seen_count": sum(1 for e in events if e["seen"]),
            "total": len(events),
            "endings_got": sum(1 for e in endings if e["got"]),
        })
    return {
        "chapters": chapters,
        "seen_total": len(seen),
        "event_total": total_event_count(),
        "endings_total": sum(len(c["endings"]) for c in chapters),
        "endings_got": sum(c["endings_got"] for c in chapters),
        "choices_total": sum(len(e["choices"]) for c in chapters for e in c["events"]),
        "choices_got": sum(e["picked_count"] for c in chapters for e in c["events"]),
    }


def items_view(profile: dict) -> list[dict]:
    """道具图鉴：所有道具都列出来，标注是否拿到过、在哪里能拿到。"""
    have = set(profile.get("items_seen", []))
    src = item_sources()
    return [{
        "name": name,
        **meta,
        "got": name in have,
        "sources": src.get(name, []),
    } for name, meta in ITEMS.items()]


_ITEM_SRC_CACHE: dict | None = None


def item_sources() -> dict:
    """统计每件道具的来路：哪几章的起始装备、哪几个事件的选项会给。"""
    global _ITEM_SRC_CACHE
    if _ITEM_SRC_CACHE is not None:
        return _ITEM_SRC_CACHE
    src: dict[str, list[str]] = {}
    for cid in ORDER:
        ch = CHAPTERS[cid]
        for name in ch.get("start_items", []):
            src.setdefault(name, []).append(f'第{cid}章「{ch["title"]}」起始装备')
        for e in ch["events"]:
            for c in e["choices"]:
                for name in c.get("items_add", []):
                    src.setdefault(name, []).append(f'第{cid}章事件「{e["title"]}」')
    _ITEM_SRC_CACHE = src
    return src


def _ending_hint(ch: dict, key: str) -> str:
    """一句话说明这个结局怎么解锁。"""
    if key == "fail":
        return "任意一项资源归零，或没撑到最后一回合。"
    if key == "survive":
        return f'打完第 {ch["turns"]} 回合且没有失败。'
    # perfect：目标全达成 + 所有资源不低于门槛 + 额外的指定资源要求
    parts = ["本章目标全部达成"]
    m = ch.get("perfect_min")
    if m:
        parts.append("、".join(f"{r['name']}≥{m}" for r in ch["resources"].values()))
    for k, v in (ch.get("perfect_res") or {}).items():
        parts.append(f"{ch['resources'][k]['name']}≥{v}")
    return "存活通关，且" + "，".join(parts) + "。"


