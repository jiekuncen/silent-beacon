# -*- coding: utf-8 -*-
"""章节注册表：顺序、解锁关系都在这里。"""

from . import ch1, ch2, ch3, ch4, ch5

CHAPTERS = {
    ch1.CHAPTER["id"]: ch1.CHAPTER,
    ch2.CHAPTER["id"]: ch2.CHAPTER,
    ch3.CHAPTER["id"]: ch3.CHAPTER,
    ch4.CHAPTER["id"]: ch4.CHAPTER,
    ch5.CHAPTER["id"]: ch5.CHAPTER,
}

ORDER = [1, 2, 3, 4, 5]
