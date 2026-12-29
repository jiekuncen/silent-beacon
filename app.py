# -*- coding: utf-8 -*-
"""网页版后端。

    python web/app.py            启动并自动打开浏览器
    python web/app.py --port 8800 --no-browser

优先使用 Flask；如果目标机器没装 Flask，会自动退回 Python 内置的
http.server（API 完全一致），所以换一台电脑也能跑起来。
"""

from __future__ import annotations

import json
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from core import engine, save  # noqa: E402
from core.data.common import ACHIEVEMENTS, DEFAULT_DIFFICULTY, DIFFICULTY  # noqa: E402

VERSION = "1.0.0"

# 每个请求一份"存档槽"：本机访问用共享档，其它 IP 各用各的档（见 core/save.py）
_LOCAL = threading.local()
TRUST_PROXY = False  # --trust-proxy 时才采信 X-Forwarded-For


def _is_loopback(ip: str) -> bool:
    return (ip or "").strip() in ("127.0.0.1", "::1", "localhost", "")


_LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1", "0.0.0.0")


def _is_local_host(host: str, lan_ips: list[str] | None = None) -> bool:
    """Host 头是不是本机 / 局域网的地址（而不是公网隧道域名）。"""
    name = (host or "").strip().lower()
    if not name:
        return True
    if name.startswith("["):
        name = name.split("]")[0].lstrip("[")
    else:
        name = name.split(":")[0]
    if name in _LOCAL_HOSTS:
        return True
    if name.startswith("192.168.") or name.startswith("10.") or name.startswith("172."):
        return True
    try:
        return socket.gethostbyname(name) in ("127.0.0.1", "::1")
    except Exception:
        return False


def slot_for(ip: str) -> str | None:
    """回环地址 -> 共享档（和桌面版同一个存档）；其它 IP / 令牌 -> 独立档。"""
    ip = (ip or "").strip()
    if _is_loopback(ip):
        return None
    safe = ip.replace(":", "-").replace("%", "-").replace("/", "-")
    return safe or None


def set_client(remote: str, cf_ip: str = "", forwarded: str = "",
               player: str = "", host: str = "") -> str:
    """记录本次请求属于谁。

    - 局域网/公网直连：用 TCP 层 remote_addr，忽略可伪造的头。
    - 本机 + 反向代理（内网穿透）：优先采信 CF-Connecting-IP / X-Forwarded-For；
      这些头也没有时（例如 localhost.run），改用浏览器自己生成的玩家令牌，
      这样每个访客一份档，谁也不覆盖谁。
    - 本机直连（Host 是本机/局域网地址）：走共享档，与桌面版互通。
    """
    ip = (remote or "").strip()
    if _is_loopback(ip):
        real = ""
        if TRUST_PROXY:
            real = (cf_ip or "").strip() or (forwarded or "").split(",")[0].strip()
        if real and not _is_loopback(real):
            ip = real
        elif _is_local_host(host):
            ip = ""                      # 本机直连 -> 共享档
        elif player:
            safe = "".join(ch for ch in player if ch.isalnum())[:24].lower()
            ip = "player-" + safe if safe else ""
        else:
            ip = ""
    _LOCAL.slot = slot_for(ip)
    _LOCAL.ip = ip
    return ip


def _slot() -> str | None:
    return getattr(_LOCAL, "slot", None)


def _client_label() -> str:
    slot = _slot()
    if not slot:
        return "本机（与桌面版共用存档）"
    ip = getattr(_LOCAL, "ip", "") or slot
    if ip.startswith("player-"):
        return f"访客 {ip[7:11]}… 的独立存档"
    return f"{ip} 的独立存档"


# ------------------------------------------------------------------ 工具


def _profile() -> dict:
    return save.load_profile(_slot())


def _record_if_finished(state: dict) -> list[dict]:
    """一局刚结束时，把成绩写进档案（只写一次）。"""
    if state.get("phase") != "ended" or state.get("recorded"):
        return []
    state["recorded"] = True
    profile = _profile()
    gained_ids = engine.record_finish(state, profile)
    save.save_profile(profile, _slot())
    got = {a["id"]: a for a in ACHIEVEMENTS}
    return [got[a] for a in gained_ids if a in got]


def _current() -> dict | None:
    return save.load_run(_slot())


def _persist(state: dict | None = None) -> None:
    state = state if state is not None else _current()
    if state:
        save.save_run(state, _slot())


# ------------------------------------------------------------------ 接口


def api_bootstrap() -> dict:
    profile = _profile()
    engine.refresh_unlocks(profile)
    state = _current()
    run_summary = None
    if state and state.get("phase") == "play":
        ch = engine.get_chapter(state["chapter"])
        run_summary = {
            "chapter": state["chapter"],
            "title": ch["title"],
            "turn": state["turn"],
            "turns": ch["turns"],
        }
    return {
        "ok": True,
        "version": VERSION,
        "client": {"label": _client_label(), "slot": _slot() or ""},
        "chapters": engine.chapter_list(profile),
        "difficulties": [{"key": k, **v} for k, v in DIFFICULTY.items()],
        "default_difficulty": profile.get("difficulty", DEFAULT_DIFFICULTY),
        "profile": {
            "plays": profile.get("plays", 0),
            "unlocked": profile.get("unlocked", [1]),
            "results": profile.get("results", {}),
            "achievements": profile.get("achievements", []),
            "endings": profile.get("endings", []),
        },
        "achievements": engine.achievements_view(profile),
        "gallery": engine.gallery_view(profile),
        "items": engine.items_view(profile),
        "has_run": bool(run_summary),
        "run_summary": run_summary,
    }


def api_start(payload: dict) -> dict:
    profile = _profile()
    engine.refresh_unlocks(profile)
    chapter_id = int(payload.get("chapter", 1))
    difficulty = payload.get("difficulty") or profile.get("difficulty", DEFAULT_DIFFICULTY)
    if difficulty not in DIFFICULTY:
        difficulty = DEFAULT_DIFFICULTY
    if chapter_id not in profile.get("unlocked", [1]):
        return {"ok": False, "error": "该章节尚未解锁"}

    profile["difficulty"] = difficulty
    save.save_profile(profile, _slot())

    state = engine.new_state(chapter_id, difficulty)
    _persist(state)
    return {"ok": True, "state": engine.view(state)}


def api_resume() -> dict:
    state = save.load_run(_slot())
    if not state:
        return {"ok": False, "error": "没有可继续的对局"}
    gained = _record_if_finished(state)
    _persist(state)
    return {"ok": True, "state": engine.view(state), "gained": gained}


def api_choice(payload: dict) -> dict:
    state = _current()
    if not state:
        return {"ok": False, "error": "当前没有进行中的对局"}
    idx = int(payload.get("index", -1))
    result = engine.choose(state, idx)
    if not result.get("ok"):
        return {"ok": False, "error": result.get("error", "无法执行该选项")}
    profile = _profile()
    engine.record_progress(profile, state)
    save.save_profile(profile, _slot())
    gained = _record_if_finished(state)
    _persist(state)
    return {"ok": True, "state": engine.view(state), "gained": gained}


def api_abandon() -> dict:
    save.clear_run(_slot())
    return {"ok": True}


def api_reset() -> dict:
    save.reset_all(_slot())
    return {"ok": True}


def api_gallery() -> dict:
    profile = _profile()
    return {
        "ok": True,
        "gallery": engine.gallery_view(profile),
        "achievements": engine.achievements_view(profile),
        "items": engine.items_view(profile),
    }


API = {
    "bootstrap": api_bootstrap,
    "start": api_start,
    "resume": api_resume,
    "choice": api_choice,
    "abandon": api_abandon,
    "reset": api_reset,
    "gallery": api_gallery,
}


def api_whoami(headers: dict | None = None, remote: str = "") -> dict:
    """诊断用：看看这次请求带了哪些转发头。"""
    h = headers or {}
    keep = {k: v for k, v in h.items() if k.lower() in (
        "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto",
        "cf-connecting-ip", "x-real-ip", "user-agent", "host", "x-player",
    )}
    return {"ok": True, "remote": remote, "headers": keep,
            "slot": _slot() or "", "label": _client_label()}


# ------------------------------------------------------------------ Flask 版


def run_flask(port: int, open_browser: bool, host: str = "0.0.0.0") -> None:
    from flask import Flask, jsonify, request, send_from_directory

    app = Flask(__name__, static_folder=str(WEB / "static"), static_url_path="/static")

    @app.before_request
    def _identify():
        set_client(
            request.remote_addr or "",
            request.headers.get("CF-Connecting-IP", ""),
            request.headers.get("X-Forwarded-For", ""),
            request.headers.get("X-Player", ""),
            request.host or "",
        )

    @app.get("/")
    def index():
        return send_from_directory(str(WEB / "templates"), "index.html")

    @app.get("/favicon.ico")
    def favicon():
        return ("", 204)

    def envelope(name: str, payload: dict | None = None):
        fn = API[name]
        try:
            data = fn() if payload is None else fn(payload)
        except Exception as exc:  # 让前端拿到可读的错误，而不是 500 页面
            return jsonify({"ok": False, "error": f"{type(exc).__name__}: {exc}"}), 200
        return jsonify(data)

    @app.get("/api/bootstrap")
    def r_boot():
        return envelope("bootstrap")

    @app.get("/api/resume")
    def r_resume():
        return envelope("resume")

    @app.get("/api/gallery")
    def r_gallery():
        return envelope("gallery")

    @app.get("/api/whoami")
    def r_whoami():
        return jsonify(api_whoami(dict(request.headers), request.remote_addr or ""))

    @app.post("/api/start")
    def r_start():
        return envelope("start", request.get_json(silent=True) or {})

    @app.post("/api/choice")
    def r_choice():
        return envelope("choice", request.get_json(silent=True) or {})

    @app.post("/api/abandon")
    def r_abandon():
        return envelope("abandon", {})

    @app.post("/api/reset")
    def r_reset():
        return envelope("reset", {})

    print(f"  [后端] Flask {_flask_version()}")
    _serve(app, port, open_browser, host)


def _flask_version() -> str:
    try:
        from importlib.metadata import version

        return version("flask")
    except Exception:
        return "(未知版本)"


def _serve(app, port: int, open_browser: bool, host: str = "0.0.0.0") -> None:
    _announce(port, open_browser, "http://127.0.0.1:%d/" % port, host)
    app.run(host=host, port=port, debug=False, threaded=True, use_reloader=False)


# ------------------------------------------------------------------ 标准库版（无 Flask 的兜底）


def run_stdlib(port: int, open_browser: bool, host: str = "0.0.0.0") -> None:
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import urlparse

    class Handler(BaseHTTPRequestHandler):
        server_version = "SilentBeacon/1.0"

        def log_message(self, fmt, *args):  # 静音访问日志
            pass

        def _identify(self) -> None:
            set_client(
                self.client_address[0],
                self.headers.get("CF-Connecting-IP", ""),
                self.headers.get("X-Forwarded-For", ""),
                self.headers.get("X-Player", ""),
                self.headers.get("Host", ""),
            )

        def _send(self, code: int, ctype: str, body: bytes) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data: dict) -> None:
            self._send(200, "application/json; charset=utf-8",
                       json.dumps(data, ensure_ascii=False).encode("utf-8"))

        def do_GET(self):
            self._identify()
            path = urlparse(self.path).path
            if path in ("/", "/index.html"):
                body = (WEB / "templates" / "index.html").read_bytes()
                return self._send(200, "text/html; charset=utf-8", body)
            if path.startswith("/static/"):
                rel = path[len("/static/"):]
                target = (WEB / "static" / rel).resolve()
                if WEB.joinpath("static").resolve() in target.parents and target.is_file():
                    return self._send(200, _ctype(target.name), target.read_bytes())
                return self._send(404, "text/plain; charset=utf-8", b"404")
            if path.startswith("/api/"):
                name = path[len("/api/"):]
                if name == "whoami":
                    return self._json(api_whoami(dict(self.headers), self.client_address[0]))
                if name in ("bootstrap", "resume", "gallery"):
                    try:
                        return self._json(API[name]())
                    except Exception as exc:
                        return self._json({"ok": False, "error": f"{type(exc).__name__}: {exc}"})
            return self._send(404, "text/plain; charset=utf-8", b"404")

        def do_POST(self):
            self._identify()
            path = urlparse(self.path).path
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length) if length else b"{}"
            try:
                payload = json.loads(raw or b"{}")
            except json.JSONDecodeError:
                payload = {}
            name = path[len("/api/"):] if path.startswith("/api/") else ""
            if name in ("start", "choice", "abandon", "reset", "gallery"):
                try:
                    data = API[name](payload) if name in ("start", "choice") else API[name]()
                except Exception as exc:
                    data = {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
                return self._json(data)
            return self._send(404, "text/plain; charset=utf-8", b"404")

    _announce(port, open_browser, "http://127.0.0.1:%d/" % port, host)
    ThreadingHTTPServer((host, port), Handler).serve_forever()


def _ctype(name: str) -> str:
    ext = Path(name).suffix.lower()
    return {
        ".html": "text/html; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".js": "application/javascript; charset=utf-8",
        ".json": "application/json; charset=utf-8",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".png": "image/png",
        ".svg": "image/svg+xml",
        ".ico": "image/x-icon",
        ".woff2": "font/woff2",
    }.get(ext, "application/octet-stream")


# ------------------------------------------------------------------ 启动


def _lan_ip() -> str:
    """猜一个局域网地址，方便同一 WiFi 下的手机/另一台电脑访问。"""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(0.4)
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
    except OSError:
        return ""


def _announce(port: int, open_browser: bool, url: str, host: str = "0.0.0.0") -> None:
    print("=" * 56)
    print("  沉默的四方 · Silent Beacon")
    print(f"  网页版已启动：{url}")
    if host in ("0.0.0.0", "::"):
        lan = _lan_ip()
        if lan:
            print(f"  局域网访问：http://{lan}:{port}/  （同一个 WiFi 下的设备都能打开）")
            print("  每个 IP 各自一份存档；本机访问和桌面版共用同一份存档")
    print("  关闭这个窗口即可停止服务")
    print("=" * 56)
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()


def _free_port(preferred: int) -> int:
    for p in range(preferred, preferred + 40):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(("127.0.0.1", p)) != 0:
                return p
    return preferred


def main() -> None:
    global TRUST_PROXY
    args = sys.argv[1:]
    port = 8777
    open_browser = True
    host = "0.0.0.0"
    if "--port" in args:
        port = int(args[args.index("--port") + 1])
    if "--host" in args:
        host = args[args.index("--host") + 1]
    if "--no-browser" in args:
        open_browser = False
    if "--trust-proxy" in args:
        TRUST_PROXY = True
    port = _free_port(port)

    try:
        import flask  # noqa: F401
        has_flask = True
    except ImportError:
        has_flask = False

    if has_flask:
        run_flask(port, open_browser, host)
    else:
        print("  [提示] 未安装 Flask，已切换到内置服务器（功能相同）")
        print("       想用 Flask 版可执行：pip install flask")
        run_stdlib(port, open_browser, host)


if __name__ == "__main__":
    main()
