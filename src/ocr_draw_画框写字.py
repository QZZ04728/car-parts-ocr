# -*- coding: utf-8 -*-
"""
把老师的 test.py 片段补充完整：图片 OCR → 画识别框 → 在图上写识别文字。

老师片段里有两个坑，这里都补上了：
1. cv2.imread 读中文路径会返回 None（本项目图片目录叫“汽车零件检测图片”），
   所以用 np.fromfile + cv2.imdecode 读图。
2. cv2.putText 用的是 Hershey 矢量字体，只认 ASCII，写中文会变成 “???”，
   所以框用 cv2.polylines 画，文字改用 PIL + 系统字体（微软雅黑）来写。

用法：
    python ocr_draw.py                               # 默认 1.jpg，英文模型
    python ocr_draw.py --lang ch 1.jpg               # 中文模型，编码+中文都能认
    python ocr_draw.py --lang ch 前端界面1.png       # 中文界面截图，会认出“复位/关闭/报警信息”
    python ocr_draw.py --lang ch 1.jpg --no-show     # 只保存不弹窗
"""

import argparse
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parent       # 本文件所在目录：我的文件
PROJECT_ROOT = BASE_DIR.parent                   # 项目根目录
IMAGE_DIR = BASE_DIR / "汽车零件检测图片"          # 示例图片就在同目录下

# 系统中文字体，按顺序找一个能用的
FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",      # 微软雅黑
    r"C:\Windows\Fonts\msyhbd.ttc",    # 微软雅黑粗体
    r"C:\Windows\Fonts\simhei.ttf",    # 黑体
    r"C:\Windows\Fonts\simsun.ttc",    # 宋体
]


def load_image(path):
    """支持中文路径的读图。"""
    data = np.fromfile(str(path), dtype=np.uint8)
    if data.size == 0:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def load_font(size):
    for font_path in FONT_CANDIDATES:
        if Path(font_path).exists():
            try:
                return ImageFont.truetype(font_path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def draw_result(image, result, font):
    """先 cv2 画框，再 PIL 写字（这样中文能正常显示）。"""
    if not result or not result[0]:
        return image

    for item in result[0]:
        box = np.array(item[0], dtype=np.int32).reshape(-1, 1, 2)
        cv2.polylines(image, [box], True, (147, 20, 255), 2)

    pil_image = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil_image)
    for item in result[0]:
        box, (text, score) = np.array(item[0], dtype=np.int32), item[1]
        x, y = int(box[:, 0].min()), int(box[:, 1].min())
        label = "%s %.2f" % (text, score)
        left, top, right, bottom = draw.textbbox((0, 0), label, font=font)
        y_text = max(0, y - (bottom - top) - 8)
        draw.text((x, y_text), label, font=font, fill=(255, 0, 0))
    return cv2.cvtColor(np.array(pil_image), cv2.COLOR_RGB2BGR)


def main():
    parser = argparse.ArgumentParser(description="OCR 画框写字的完整示例")
    parser.add_argument("image", nargs="?", default="1.jpg", help="图片文件名或完整路径")
    parser.add_argument("--lang", choices=["en", "ch"], default="en", help="识别语言")
    parser.add_argument("--out", default="ocr_result.jpg", help="结果图保存文件名")
    parser.add_argument("--no-show", action="store_true", help="不弹窗，只保存")
    args = parser.parse_args()

    path = Path(args.image)
    if not path.exists():
        path = IMAGE_DIR / args.image
    image = load_image(path)
    if image is None:
        print("图片读取失败：%s" % path)
        return 2

    from main3_三工位主界面 import OcrEngine

    engine = OcrEngine(lang=args.lang)
    result = engine.recognize(image)

    texts = []
    if result and result[0]:
        for item in result[0]:
            text, score = item[1][0], item[1][1]
            texts.append(text)
            print("  %-28s  %.3f" % (text, score))
    else:
        print("  没有识别到文字")

    annotated = draw_result(image, result, load_font(28))
    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = BASE_DIR / out_path
    ok, buf = cv2.imencode(".jpg", annotated)
    if ok:
        buf.tofile(str(out_path))
        print("\n结果图已保存：%s" % out_path)

    if not args.no_show:
        cv2.namedWindow("result", cv2.WINDOW_NORMAL)
        cv2.imshow("result", annotated)
        print("按任意键关闭窗口…")
        cv2.waitKey(0)
        cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    sys.exit(main())
