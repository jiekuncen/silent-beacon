# -*- coding: utf-8 -*-
"""生成“扁平目录版”静态站点（web_static_flat/）。

为什么要扁平：GitHub 网页上传只保留文件名、不保留子目录，
所以把 css / js / data / img 全部放到同一层，网页上一次性全选上传即可。

    python tools/export_static.py
    python tools/build_static_flat.py
"""

from __future__ import annotations

import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "web_static"
OUT = ROOT / "web_static_flat"


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir(parents=True)

    # 图片：章节封面 + 结局插图，全部放到同一层，重名风险为零（结局图带 ch 前缀）
    img = SRC / "static" / "img"
    for p in img.glob("*.jpg"):
        shutil.copy2(p, OUT / p.name)
    for p in (img / "endings").glob("*.jpg"):
        shutil.copy2(p, OUT / p.name)

    # 样式
    shutil.copy2(SRC / "static" / "css" / "style.css", OUT / "style.css")

    # 数据：data/game.json -> game.json
    shutil.copy2(SRC / "data" / "game.json", OUT / "game.json")

    # 引擎：把 data/game.json 与 static/img/endings/ 改成同级引用
    engine = (SRC / "static" / "js" / "engine.js").read_text(encoding="utf-8")
    engine = engine.replace('fetch("data/game.json"', 'fetch("game.json"')
    engine = engine.replace('"static/img/endings/ch"', '"ch"')
    (OUT / "engine.js").write_text(engine, encoding="utf-8")

    # 界面：所有 /static/... 与 static/img/... 都改成同级文件名
    game = (SRC / "static" / "js" / "game.js").read_text(encoding="utf-8")
    game = game.replace("`/static/img/", "`").replace('"/static/img/', '"').replace("'/static/img/", "'")
    game = game.replace("`static/img/", "`").replace('"static/img/', '"').replace("'static/img/", "'")
    game = game.replace("endings/ch", "ch")
    (OUT / "game.js").write_text(game, encoding="utf-8")

    # 页面
    html = (SRC / "index.html").read_text(encoding="utf-8")
    # 注意：build_static.py 已经把它写成相对路径 "static/css/style.css"（无前导斜杠），
    # 两种写法都要处理，否则 GitHub Pages 上会 404、页面变成无样式的裸 HTML。
    html = html.replace('href="/static/css/style.css"', 'href="style.css"')
    html = html.replace('href="static/css/style.css"', 'href="style.css"')
    html = html.replace('href="/static/js/', 'href="').replace('href="static/js/', 'href="')
    html = html.replace(
        '<script src="static/js/engine.js"></script>\n<script src="static/js/game.js"></script>',
        '<script src="engine.js"></script>\n<script src="game.js"></script>',
    )
    html = html.replace('src="/static/img/', 'src="')
    html = html.replace('src="static/img/', 'src="')
    (OUT / "index.html").write_text(html, encoding="utf-8")

    # 给网页上传用的说明（也一起传上去，方便以后自己找）
    (OUT / ".nojekyll").write_text("", encoding="utf-8")

    # 仓库说明页：存在 tools/static_readme.md 时一起带出去（OUT 每次重建，不会把它冲掉）
    readme = ROOT / "tools" / "static_readme.md"
    if readme.exists():
        shutil.copy2(readme, OUT / "README.md")

    files = sorted(p.name for p in OUT.iterdir() if p.is_file())
    size = sum((OUT / f).stat().st_size for f in files) / (1024 * 1024)
    print(f"生成 {OUT}：{len(files)} 个文件 / {size:.2f} MB")
    for f in files:
        print("  " + f)


if __name__ == "__main__":
    main()
