# -*- coding: utf-8 -*-
"""
PaddleOCR 冒烟测试：对 汽车零件检测图片 里的图片做识别，打印筛出来的编码和全部文字。

用法：
    python test_ocr.py                          # 英文模型，测 1.jpg ~ 7.jpg
    python test_ocr.py 1.jpg 5.jpg              # 只测指定图片
    python test_ocr.py --lang ch 1.jpg          # 中文模型（能认出中文）
    python test_ocr.py --lang ch 前端界面1.png   # 中文界面上会认出“复位 / 关闭 / 报警信息”
"""

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np

BASE_DIR = Path(__file__).resolve().parent       # 本文件所在目录：我的文件
PROJECT_ROOT = BASE_DIR.parent                   # 项目根目录
IMAGE_DIR = BASE_DIR / "汽车零件检测图片"          # 示例图片就在同目录下


def load_image(path):
    """支持中文路径的读图。"""
    data = np.fromfile(str(path), dtype=np.uint8)
    if data.size == 0:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def main():
    parser = argparse.ArgumentParser(description="PaddleOCR 冒烟测试")
    parser.add_argument("images", nargs="*", help="图片文件名，默认 1.jpg ~ 7.jpg")
    parser.add_argument("--lang", choices=["en", "ch"], default="en", help="识别语言")
    args = parser.parse_args()

    from main3_三工位主界面 import OcrEngine

    names = args.images or ["%d.jpg" % i for i in range(1, 8)]
    engine = OcrEngine(lang=args.lang)
    for name in names:
        path = Path(name)
        if not path.exists():
            path = IMAGE_DIR / name
        image = load_image(path)
        if image is None:
            print("%-16s 读取失败" % name)
            continue
        code, score, texts = engine.read_code(image)
        print("%-16s -> %-12s %.3f   %s" % (name, code or "未识别", score, " | ".join(texts)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
