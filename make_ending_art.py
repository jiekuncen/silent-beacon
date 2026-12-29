# -*- coding: utf-8 -*-
"""把结局原图下载并统一成 1200x800 JPEG，放到 web\\static\\img\\endings\\。"""
import io
import os
import urllib.request

from PIL import Image

TARGET = (1200, 800)
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "web", "static", "img", "endings")

SRC = {
    "1_fail": "https://aka.doubaocdn.com/s/ZeDQY7okGm",
    "1_survive": "https://aka.doubaocdn.com/s/oJgwuoExyd",
    "1_perfect": "https://aka.doubaocdn.com/s/QugSaYdnO7",
    "2_fail": "https://aka.doubaocdn.com/s/MZYoUqILXX",
    "2_survive": "https://aka.doubaocdn.com/s/Xfr0kd8Ibg",
    "2_perfect": "https://aka.doubaocdn.com/s/NKowsRRIf2",
    "3_fail": "https://aka.doubaocdn.com/s/DVvHagQrt6",
    "3_survive": "https://aka.doubaocdn.com/s/wrjR2OofEJ",
    "3_perfect": "https://aka.doubaocdn.com/s/TUb9SMVAjU",
    "4_fail": "https://aka.doubaocdn.com/s/Cv6tsyzrES",
    "4_survive": "https://aka.doubaocdn.com/s/dquSsouhZg",
    "4_perfect": "https://aka.doubaocdn.com/s/WysaVjUGOV",
    "5_fail": "https://aka.doubaocdn.com/s/UmkiPhliLF",
    "5_survive": "https://aka.doubaocdn.com/s/HxCb4igEVY",
    "5_perfect": "https://aka.doubaocdn.com/s/lc3qi2VAKD",
}


def fit(img, size):
    tw, th = size
    w, h = img.size
    scale = max(tw / w, th / h)
    img = img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS)
    left = (img.width - tw) // 2
    top = (img.height - th) // 2
    return img.crop((left, top, left + tw, top + th))


def main():
    os.makedirs(OUT, exist_ok=True)
    for stem, url in SRC.items():
        path = os.path.join(OUT, f"ch{stem}.jpg")
        with urllib.request.urlopen(url, timeout=60) as resp:
            raw = resp.read()
        with Image.open(io.BytesIO(raw)) as im:
            out = fit(im.convert("RGB"), TARGET)
        out.save(path, "JPEG", quality=85, optimize=True, progressive=True)
        print("%-12s %dx%d %.0fKB" % (f"ch{stem}.jpg", TARGET[0], TARGET[1], os.path.getsize(path) / 1024))


if __name__ == "__main__":
    main()
