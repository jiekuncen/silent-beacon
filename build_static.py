# -*- coding: utf-8 -*-
"""生成纯静态版站点（web_static/），可直接放到 GitHub Pages。

    python tools/export_static.py     # 先导出数据
    python tools/build_static.py      # 再生成页面与资源

产物结构：
    web_static/index.html
    web_static/data/game.json
    web_static/static/css/style.css
    web_static/static/js/engine.js   （纯前端引擎，手写，别覆盖）
    web_static/static/js/game.js     （由 web/static/js/game.js 改写而来）
    web_static/static/img/...
"""

from __future__ import annotations

import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_WEB = ROOT / "web"
OUT = ROOT / "web_static"

API_ADAPTER = """async function api(path, options) {
  let body = {};
  try {
    body = options && options.body ? JSON.parse(options.body) : {};
  } catch (e) {
    body = {};
  }
  try {
    await SB.ready();
  } catch (e) {
    return { ok: false, error: "读取 data/game.json 失败：" + e.message };
  }
  return SB.handle(path, body);
}"""


def patch_game_js(text: str) -> str:
    # 1) 后端请求 -> 本地引擎
    start = text.index("async function api(path, options) {")
    end = text.index("\n}", start) + 2
    text = text[:start] + API_ADAPTER + text[end:]
    # 2) 绝对路径 -> 相对路径（GitHub Pages 项目站点在 /repo/ 下）
    text = text.replace('`/static/img/', "`static/img/")
    text = text.replace('"/static/img/', '"static/img/')
    text = text.replace("'/static/img/", "'static/img/")
    # 3) 静态版没有“未完成对局”的后端提示逻辑差异，保留原样即可
    return text


def build_index(template: str) -> str:
    html = template.replace("/static/", "static/")
    html = html.replace(
        '<script src="static/js/game.js"></script>',
        '<script src="static/js/engine.js"></script>\n<script src="static/js/game.js"></script>',
    )
    return html


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "static" / "css").mkdir(parents=True, exist_ok=True)
    (OUT / "static" / "js").mkdir(parents=True, exist_ok=True)

    shutil.copy2(SRC_WEB / "static" / "css" / "style.css", OUT / "static" / "css" / "style.css")

    # 图片：章节封面 + 结局插图
    dst_img = OUT / "static" / "img"
    if dst_img.exists():
        shutil.rmtree(dst_img)
    shutil.copytree(SRC_WEB / "static" / "img", dst_img)

    src_js = (SRC_WEB / "static" / "js" / "game.js").read_text(encoding="utf-8")
    patched = patch_game_js(src_js)
    (OUT / "static" / "js" / "game.js").write_text(patched, encoding="utf-8")

    tpl = (SRC_WEB / "templates" / "index.html").read_text(encoding="utf-8")
    (OUT / "index.html").write_text(build_index(tpl), encoding="utf-8")

    # GitHub Pages：跳过 Jekyll 处理，并给仓库首页一个说明
    (OUT / ".nojekyll").write_text("", encoding="utf-8")
    (OUT / "404.html").write_text(
        '<!doctype html><meta charset="utf-8"><title>404</title>'
        '<body style="background:#07090c;color:#cfe6ff;font-family:system-ui;'
        'display:flex;height:100vh;align-items:center;justify-content:center">'
        '<p>页面不存在 · <a style="color:#5ee7ff" href="./">回到《沉默的四方》</a></p>',
        encoding="utf-8",
    )

    files = [p for p in OUT.rglob("*") if p.is_file()]
    size = sum(p.stat().st_size for p in files) / (1024 * 1024)
    print(f"生成 {OUT}")
    print(f"文件 {len(files)} 个 / 合计 {size:.2f} MB")
    print("剩下要做的：把 web_static 里的内容推到 GitHub 仓库，开启 Pages。")


if __name__ == "__main__":
    main()
