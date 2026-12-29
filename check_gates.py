# -*- coding: utf-8 -*-
"""校验"道具选择题"规则。

规则（用户口径）：
  1. 需要某件道具的"选择题"（事件），在你没有那件道具之前根本不会被抽到；
     拿到之后它才会出现，并且它的选项照常全部显示；
  2. 选项里需要道具的那一条会标明「需要「X」」；
  3. 每章起始背包出发，所有被要求的道具都必须能靠其他（无道具门槛的）事件拿到；
  4. 每一回合都必须还有可选事件，不能因为过滤掉太多而被迫放出被门槛挡住的题。

用法：python tools\\check_gates.py
"""
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from core import engine  # noqa: E402
from core.data.registry import CHAPTERS, ORDER  # noqa: E402


def gated_events():
    out = []
    for cid in ORDER:
        for ev in CHAPTERS[cid]["events"]:
            req = {it for c in ev["choices"] for it in c.get("req", {}).get("items", [])}
            if req:
                out.append((cid, ev, req))
    return out


def main():
    problems = []
    random.seed(20261228)

    rated = gated_events()
    print(f"含道具要求的事件：{len(rated)}")

    # 1) 缺道具：事件不可抽；有道具：事件可抽
    for cid, ev, req in rated:
        base = engine.new_state(cid, "standard")["items"]
        st = engine.new_state(cid, "standard")
        st["items"] = [i for i in base if i not in req]
        lack = [it for it in req if it not in st["items"]]
        if lack and engine._eligible(ev, st):
            problems.append(f"{ev['id']} 缺 {lack} 却仍可抽到")
        st2 = engine.new_state(cid, "standard")
        st2["items"] = list(set(base) | req)
        st2["event"] = ev["id"]
        st2["used"] = [ev["id"]]
        rows = engine.view(st2)["event"]["choices"]
        bad = [c["name"] for c in rows if c["gated"] or c["gate_items"]]
        if bad:  # 道具齐了就不该还有"缺道具"的锁
            problems.append(f"{ev['id']} 道具齐全仍被道具挡住：" + "、".join(bad))

    # 2) 可解性：从起始背包出发，能否把被要求的道具都拿到
    for cid in ORDER:
        ch = CHAPTERS[cid]
        have = set(engine.new_state(cid, "standard")["items"])
        need_all = set()
        for ev in ch["events"]:
            for c in ev["choices"]:
                need_all |= set(c.get("req", {}).get("items", []))
        changed = True
        while changed:
            changed = False
            for ev in ch["events"]:
                ev_req = {it for c in ev["choices"] for it in c.get("req", {}).get("items", [])}
                if not ev_req <= have:
                    continue
                for c in ev["choices"]:
                    for it in c.get("items_add", []):
                        if it not in have:
                            have.add(it)
                            changed = True
        unreachable = sorted(need_all - have)
        if unreachable:
            problems.append(f"CH{cid} 这些道具永远拿不到：" + "、".join(unreachable))

    # 3) 每回合都要有可选事件（不得被迫放出被门槛挡住的题）
    falls = 0
    for cid in ORDER:
        ch = CHAPTERS[cid]
        for _ in range(200):
            st = engine.new_state(cid, random.choice(["cruise", "standard", "despair"]))
            engine.start_turn(st) if hasattr(engine, "start_turn") else None
            for _t in range(ch["turns"] + 2):
                if st["phase"] != "play":
                    break
                pool = [e for e in ch["events"] if e["id"] not in st["used"] and engine._eligible(e, st)]
                if not pool:
                    reuse = [e for e in ch["events"] if e["id"] != st["event"] and engine._eligible(e, st)]
                    if not reuse:
                        falls += 1
                        break
                ev = engine.event_by_id(ch, st["event"])
                pick = next((c["index"] for c in engine.view(st)["event"]["choices"] if not c["locked"]), None)
                if pick is None:
                    break
                engine.choose(st, pick)
    if falls:
        problems.append(f"有 {falls} 次出现『没有可选事件』（会放出被门槛挡住的题）")

    # 4) 选项全部显示 + 需要的道具标注
    item_choice = 0
    for cid, ev, req in rated:
        item_choice += sum(1 for c in ev["choices"] if c.get("req", {}).get("items"))
        base = engine.new_state(cid, "standard")["items"]
        st = engine.new_state(cid, "standard")
        st["event"] = ev["id"]
        st["used"] = [ev["id"]]
        st["items"] = list(set(base) | req)
        shown = engine.view(st)["event"]["choices"]
        if len(shown) != len(ev["choices"]):
            problems.append(f"{ev['id']} 选项数 {len(shown)}，应为 {len(ev['choices'])}")
        if [c["slot"] for c in shown] != list(range(1, len(shown) + 1)):
            problems.append(f"{ev['id']} slot 不连续")
        rank = {"grant": 0, "normal": 1, "need_item": 2, "locked": 3}
        keys = [(rank.get(c["kind"], 9), c["index"]) for c in shown]
        if keys != sorted(keys):
            problems.append(f"{ev['id']} 排序不符：{[c['kind'] for c in shown]}")
        for c in shown:
            if c["kind"] == "need_item" and not c["req_items"]:
                problems.append(f"{ev['id']} 「{c['name']}」标了需要道具却没说是什么")
            if c["gated"]:
                problems.append(f"{ev['id']} 「{c['name']}」道具齐全却仍锁着")
    print(f"需要道具才能用的选项：{item_choice}")

    # 5) 道具来路（被要求但整章没有来源）
    for cid in ORDER:
        ch = CHAPTERS[cid]
        got = set(engine.new_state(cid, "standard")["items"])
        need = set()
        for ev in ch["events"]:
            for c in ev["choices"]:
                need |= set(c.get("req", {}).get("items", []))
                got |= set(c.get("items_add", []))
        orphan = sorted(need - got)
        if orphan:
            problems.append(f"CH{cid} 被要求却无来源：" + "、".join(orphan))

    if problems:
        print("发现问题：")
        for p in problems:
            print("  -", p)
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
