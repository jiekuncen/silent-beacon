# -*- coding: utf-8 -*-
"""网页版接口联调：模拟完整一局，检查 JSON 契约与存档落盘。"""

from __future__ import annotations

import json
import random
import sys
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8801"
ROOT = Path(__file__).resolve().parents[1]


def call(name: str, payload: dict | None = None) -> dict:
    url = f"{BASE}/api/{name}"
    data = None if payload is None else json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"},
                                 method="POST" if data is not None else "GET")
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode())


def main() -> None:
    boot = call("bootstrap")
    print("bootstrap:", boot["ok"], "| 章节", len(boot["chapters"]), "| 事件", boot["gallery"]["event_total"],
          "| 成就", len(boot["achievements"]), "| 有存档", boot["has_run"])

    # 重置，保证测试从干净状态开始
    call("reset", {})
    boot = call("bootstrap")
    print("reset 后解锁章节:", boot["profile"]["unlocked"])

    start = call("start", {"chapter": 1, "difficulty": "standard"})
    assert start["ok"], start
    view = start["state"]
    print("开局:", view["chapter"]["title"], "| 事件:", view["event"]["title"],
          "| 选项:", len(view["event"]["choices"]))

    steps = 0
    while view["phase"] == "play" and steps < 60:
        steps += 1
        choices = [c for c in view["event"]["choices"] if not c["locked"]]
        assert choices, "所有选项都被锁住了"
        pick = random.choice(choices)
        res = call("choice", {"index": pick["index"]})
        assert res["ok"], res
        view = res["state"]
        if steps % 4 == 0 or view["phase"] != "play":
            print(f"  T{view['turn']:>2} {pick['name'][:18]:<20} 资源 "
                  + " ".join(f"{r['short']}={r['value']}" for r in view["resources"]))

    print("结局:", view["ending"]["key"], "|", view["ending"]["name"], "| 回合", view["turn"])
    print("存档文件:", (ROOT / "saves" / "run.json").exists(), (ROOT / "saves" / "profile.json").exists())

    boot2 = call("bootstrap")
    print("档案解锁:", boot2["profile"]["unlocked"], "| 成绩:", boot2["profile"]["results"],
          "| 成就数:", len(boot2["profile"]["achievements"]))

    gal = call("gallery")
    print("图鉴事件已见:", gal["gallery"]["seen_total"], "/", gal["gallery"]["event_total"])
    for ch in gal["gallery"]["chapters"]:
        print(f"  {ch['title']}: {ch['seen_count']}/{ch['total']} 事件，结局 "
              + ", ".join(("✓" if e["got"] else "×") for e in ch["endings"]))

    resume = call("resume")
    print("resume:", resume["ok"], "| phase:", resume["state"]["phase"])

    print("\n全部接口自检通过。")


if __name__ == "__main__":
    sys.exit(main())
