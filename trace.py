# -*- coding: utf-8 -*-
"""单局追踪：打印每次选择后的资源与标记，用于调平衡。"""

import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core import engine  # noqa: E402
from core.data.registry import CHAPTERS  # noqa: E402


def trace(cid: int, seed: int, policy: str = "greedy"):
    random.seed(seed)
    ch = CHAPTERS[cid]
    state = engine.new_state(cid, "standard")
    print(f"\n=== CH{cid} {ch['title']} seed={seed} policy={policy}")
    while state["phase"] == "play":
        v = engine.view(state)
        ev = v["event"]
        if not ev:
            break
        avail = [c for c in ev["choices"] if not c["locked"]]
        if not avail:
            print("  全锁，停止")
            break
        need = engine._needed_flags(state, ch)

        def score(cv):
            c = next(x for x in engine.event_by_id(ch, state["event"])["choices"] if x["name"] == cv["name"])
            s = 1000 if set(c.get("flags", [])) & need else 0
            s += sum(v for v in c.get("eff", {}).values() if isinstance(v, (int, float)))
            return s

        pick = max(avail, key=score) if policy == "greedy" else random.choice(avail)
        engine.choose(state, pick["index"])
        res = " ".join(f"{r['short']}={r['value']}" for r in engine.view(state)["resources"])
        print(f"T{state['turn']-1:02d} {ev['title'][:8]} → {pick['name'][:14]:<16} {res}  flags={len(state['flags'])}")
    print("  结局:", state["ending"], "| flags:", state["flags"])


if __name__ == "__main__":
    for cid in (1, 5):
        for seed in (1, 2, 3):
            trace(cid, seed)
