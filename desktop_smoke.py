# -*- coding: utf-8 -*-
"""桌面端冒烟测试：构建窗口、跑两回合、截两张图，然后关掉。

不依赖人手操作，跑完不留窗口：
    python tools\\desktop_smoke.py
"""

import ctypes
import ctypes.wintypes as wt
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "desktop"))

from PIL import Image  # noqa: E402

import app as desktop  # noqa: E402

SHOTS = os.path.join(ROOT, "_shots")
user32 = ctypes.windll.user32
gdi32 = ctypes.windll.gdi32


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG),
        ("biPlanes", wt.WORD), ("biBitCount", wt.WORD), ("biCompression", wt.DWORD),
        ("biSizeImage", wt.DWORD), ("biXPelsPerMeter", wt.LONG),
        ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD), ("biClrImportant", wt.DWORD),
    ]


def print_window(hwnd):
    """把窗口自身内容渲染进位图（不依赖屏幕位置与缩放）。"""
    r = wt.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    if w <= 0 or h <= 0:
        return None

    hdc = user32.GetDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mdc, bmp)
    # PW_RENDERFULLCONTENT = 2，能抓到 Tk 这类 GDI 窗口
    user32.PrintWindow(hwnd, mdc, 2)

    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.biWidth = w
    bi.biHeight = -h  # 负数 = 自上而下
    bi.biPlanes = 1
    bi.biBitCount = 32
    bi.biCompression = 0

    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)

    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(hwnd, hdc)

    return Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).convert("RGB")


def grab(win, name):
    win.update_idletasks()
    win.update()
    img = print_window(win.winfo_id())
    if img is None:
        raise RuntimeError("抓图失败")
    os.makedirs(SHOTS, exist_ok=True)
    path = os.path.join(SHOTS, name)
    img.save(path)
    print("截图", name, img.size)
    return path


def main():
    win = desktop.App()
    win.attributes("-topmost", True)
    win.lift()
    win.update()
    grab(win, "desktop_home.png")

    win.start(1)
    win.update()
    grab(win, "desktop_game.png")

    # 一直点到本局结束，验证结局面板
    for _ in range(40):
        if win.state.get("phase") != "play":
            break
        v = desktop.engine.view(win.state)
        ev = v.get("event")
        if not ev:
            break
        idx = next((c["index"] for c in ev["choices"] if not c["locked"]), None)
        if idx is None:
            break
        win.on_choice(idx)
        win.update()
    grab(win, "desktop_ending.png")

    print("当前回合", win.state["turn"], "阶段", win.state["phase"], "结局", win.state.get("ending"))
    win.destroy()
    print("冒烟测试通过")


if __name__ == "__main__":
    main()
