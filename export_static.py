# -*- coding: utf-8 -*-
"""把 core/ 里的章节数据导出成 JSON，供纯静态版（GitHub Pages）使用。

    python tools/export_static.py

输出：web_static/data/game.json
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from core.data.common import (  # noqa: E402
    ACHIEVEMENTS,
    DEFAULT_DIFFICULTY,
    DIFFICULTY,
    ITEMS,
)
from core.data.registry import CHAPTERS, ORDER  # noqa: E402
from web.app import VERSION  # noqa: E402

OUT = ROOT / "web_static" / "data" / "game.json"


def main() -> None:
    payload = {
        "version": VERSION,
        "order": ORDER,
        "chapters": {str(cid): CHAPTERS[cid] for cid in ORDER},
        "items": ITEMS,
        "difficulties": DIFFICULTY,
        "default_difficulty": DEFAULT_DIFFICULTY,
        "achievements": ACHIEVEMENTS,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    events = sum(len(CHAPTERS[c]["events"]) for c in ORDER)
    choices = sum(len(e["choices"]) for c in ORDER for e in CHAPTERS[c]["events"])
    print(f"写出 {OUT}")
    print(f"章节 {len(ORDER)} / 事件 {events} / 选项 {choices} / 道具 {len(ITEMS)} / 成就 {len(ACHIEVEMENTS)}")
    print(f"大小 {OUT.stat().st_size / 1024:.1f} KB")


if __name__ == "__main__":
    main()
