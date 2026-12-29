# -*- coding: utf-8 -*-
"""开发期自测：数据校验 + 批量模拟对局。

用法：
    python tools/selftest.py
"""

from __future__ import annotations

import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import engine  # noqa: E402
from core.data.registry import CHAPTERS, ORDER  # noqa: E402


def check_data() -> list[str]:
    problems: list[str] = []
    ids = set()
    for cid in ORDER:
        ch = CHAPTERS[cid]
        for key in ("title", "place", "tagline", "brief", "resources", "upkeep",
                    "objectives", "endings", "events", "turns"):
            if key not in ch:
                problems.append(f"[CH{cid}] 缺少字段 {key}")
        for ekey in ("fail", "survive", "perfect"):
            if ekey not in ch["endings"]:
                problems.append(f"[CH{cid}] 缺少结局 {ekey}")
        for k in ch["upkeep"]:
            if k not in ch["resources"]:
                problems.append(f"[CH{cid}] upkeep 出现未知资源 {k}")
        for ev in ch["events"]:
            if ev["id"] in ids:
                problems.append(f"[CH{cid}] 事件 id 重复：{ev['id']}")
            ids.add(ev["id"])
            if len(ev.get("choices", [])) < 2:
                problems.append(f"[{ev['id']}] 选项少于 2 个")
            for c in ev["choices"]:
                for k in c.get("eff", {}):
                    if k not in ch["resources"]:
                        problems.append(f"[{ev['id']}] eff 含未知资源 {k}")
                for it in c.get("req", {}).get("items", []) + c.get("items_add", []) + c.get("items_del", []):
                    from core.data.common import ITEMS
                    if it not in ITEMS:
                        problems.append(f"[{ev['id']}] 未知道具 {it}")
        # 目标标记是否有事件能设置
        settable = {f for ev in ch["events"] for c in ev["choices"] for f in c.get("flags", [])}
        for o in ch["objectives"]:
            if o["flag"] not in settable:
                problems.append(f"[CH{cid}] 目标 {o['flag']} 没有任何事件能设置")
    return problems


def coverage() -> dict:
    out = {}
    for cid in ORDER:
        ch = CHAPTERS[cid]
        achievable = set()
        for ev in ch["events"]:
            for c in ev["choices"]:
                achievable |= set(c.get("flags", []))
        out[cid] = all(o["flag"] in achievable for o in ch["objectives"])
    return out


def simulate(policy: str, runs: int = 400, chapter: int | None = None) -> Counter:
    """policy: random / greedy（贪目标）/ hoard（保资源）"""
    result = Counter()
    for cid in ([chapter] if chapter else ORDER):
        for _ in range(runs):
            state = engine.new_state(cid, "standard")
            guard = 0
            while state["phase"] == "play" and guard < 200:
                guard += 1
                v = engine.view(state)
                ev = v["event"]
                if not ev:
                    break
                avail = [c for c in ev["choices"] if not c["locked"]]
                if not avail:
                    # 全锁：直接当作失败，跳过
                    break
                if policy == "random":
                    pick = random.choice(avail)
                else:
                    pick = max(avail, key=lambda c: _score(state, cid, c, policy))
                engine.choose(state, pick["index"])
            result[(cid, state["ending"] or "stuck")] += 1
    return result


def _score(state: dict, cid: int, choice_view: dict, policy: str) -> float:
    ch = CHAPTERS[cid]
    c = next((x for x in engine.event_by_id(ch, state["event"])["choices"]
              if x["name"] == choice_view["name"]), None)
    if c is None:  # 补位选项（"先放着"之类）：没有收益，给最低分
        return -1e9
    flags = set(c.get("flags", []))
    need = engine._needed_flags(state, ch)
    score = 0.0
    if policy == "greedy":
        score += 1000 if flags & need else 0
        score += sum(v for v in c.get("eff", {}).values() if isinstance(v, (int, float)))
    elif policy == "hoard":
        for k, v in c.get("eff", {}).items():
            if not isinstance(v, (int, float)):
                continue
            weight = 3.0 if state["resources"].get(k, 50) < 40 else 1.0
            score += v * weight
        score += 200 if flags & need else 0
    if c.get("risk"):
        score -= 12
    return score


if __name__ == "__main__":
    probs = check_data()
    print(f"数据校验：{'通过' if not probs else str(len(probs)) + ' 个问题'}")
    for p in probs[:40]:
        print("  -", p)

    cov = coverage()
    print("目标可达性：", {k: ("OK" if v else "不可达") for k, v in cov.items()})

    ev_total = engine.total_event_count()
    print(f"事件总数：{ev_total}（图鉴口径）")

    random.seed(20261228)
    for policy in ("random", "greedy", "hoard"):
        res = simulate(policy, runs=300)
        print(f"\n策略 {policy}：")
        for cid in ORDER:
            parts = {k: v for (c, k), v in res.items() if c == cid}
            print(f"  CH{cid} {CHAPTERS[cid]['title']}: {parts}")
