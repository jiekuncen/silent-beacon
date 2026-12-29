# -*- coding: utf-8 -*-
"""把生成的概念原图统一为 1600x1000 的 JPEG，减小网页加载体积。

用法：python tools\\make_art.py
原图放 web\\static\\img\\_src\\，输出覆盖 web\\static\\img\\chN.jpg。
"""
import os
from PIL import Image

TARGET = (1600, 1000)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG_DIR = os.path.join(ROOT, "web", "static", "img")


def fit(img, size):
    tw, th = size
    w, h = img.size
    scale = max(tw / w, th / h)
    img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    left = (img.width - tw) // 2
    top = (img.height - th) // 2
    return img.crop((left, top, left + tw, top + th))


def main():
    for i in range(1, 6):
        name = "ch%d.jpg" % i
        path = os.path.join(IMG_DIR, name)
        if not os.path.exists(path):
            print("缺少", name)
            continue
        with Image.open(path) as im:
            out = fit(im.convert("RGB"), TARGET)
            out.save(path, "JPEG", quality=84, optimize=True, progressive=True)
        print("%s -> %dx%d %.0fKB" % (name, TARGET[0], TARGET[1], os.path.getsize(path) / 1024))


if __name__ == "__main__":
    main()
