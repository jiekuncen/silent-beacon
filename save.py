# -*- coding: utf-8 -*-
"""存档读写。

默认（桌面端、以及网页版从本机访问）读写共享档：

    saves/profile.json  长期档案（解锁进度、结局收集、成就、图鉴）
    saves/run.json      当前这一局（可直接跨端继续玩）

网页版从局域网其它设备访问时，会按客户端 IP 分档，互不覆盖：

    saves/players/<ip>/profile.json
    saves/players/<ip>/run.json
"""

from __future__ import annotations

import json
import shutil
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SAVE_DIR = ROOT / "saves"
PROFILE_PATH = SAVE_DIR / "profile.json"
RUN_PATH = SAVE_DIR / "run.json"

DEFAULT_PROFILE = {
    "version": 1,
    "difficulty": "standard",
    "unlocked": [1],
    "results": {},
    "endings": [],
    "achievements": [],
    "plays": 0,
    "seen_events": [],
    "choice_log": {},
    "items_seen": [],
    "updated": "",
}


def ensure_dir(path: Path | None = None) -> None:
    (path or SAVE_DIR).mkdir(parents=True, exist_ok=True)


def slot_dir(slot: str | None) -> Path:
    """slot 为 None 时是共享档（桌面端 / 本机网页），否则是 saves/players/<slot>/。"""
    return SAVE_DIR if not slot else SAVE_DIR / "players" / slot


def profile_path(slot: str | None = None) -> Path:
    return slot_dir(slot) / "profile.json"


def run_path(slot: str | None = None) -> Path:
    return slot_dir(slot) / "run.json"


def _read_json(path: Path) -> dict | None:
    if not path.exists():
        return None
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        # 文件坏了就留一份备份，避免直接覆盖掉用户的东西
        try:
            shutil.copy2(path, path.with_suffix(path.suffix + f".bak{int(time.time())}"))
        except OSError:
            pass
        return None


def _write_json(path: Path, data: dict) -> None:
    ensure_dir(path.parent)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    tmp.replace(path)


def load_profile(slot: str | None = None) -> dict:
    data = _read_json(profile_path(slot))
    if not isinstance(data, dict):
        data = json.loads(json.dumps(DEFAULT_PROFILE))
    merged = json.loads(json.dumps(DEFAULT_PROFILE))
    merged.update({k: v for k, v in data.items() if k in DEFAULT_PROFILE})
    merged["version"] = 1
    return merged


def save_profile(profile: dict, slot: str | None = None) -> None:
    profile["updated"] = time.strftime("%Y-%m-%d %H:%M:%S")
    _write_json(profile_path(slot), profile)


def load_run(slot: str | None = None) -> dict | None:
    data = _read_json(run_path(slot))
    if not isinstance(data, dict):
        return None
    if not {"chapter", "turn", "resources", "items", "flags", "phase"} <= set(data):
        return None
    return data


def save_run(state: dict, slot: str | None = None) -> None:
    _write_json(run_path(slot), state)


def clear_run(slot: str | None = None) -> None:
    path = run_path(slot)
    if path.exists():
        try:
            path.unlink()
        except OSError:
            pass


def reset_all(slot: str | None = None) -> None:
    """清空指定存档（界面上有二次确认）。"""
    clear_run(slot)
    _write_json(profile_path(slot), json.loads(json.dumps(DEFAULT_PROFILE)))


def list_slots() -> list[str]:
    """已经产生过存档的客户端目录名。"""
    base = SAVE_DIR / "players"
    if not base.exists():
        return []
    return sorted(p.name for p in base.iterdir() if p.is_dir())
