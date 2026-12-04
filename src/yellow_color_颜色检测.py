# -*- coding: utf-8 -*-
"""
老师的「5.yellow.py」——黄色（牛皮纸箱）面积检测，整理成能直接用的工具

老师原来的做法：
    1. 摄像头读一帧；
    2. 转成 HSV（HSV 比 RGB 更适合按颜色筛选）；
    3. 用 cv2.inRange 把“偏黄/褐色”的像素抠出来，得到一张黑白 mask（白=命中）；
    4. 数白色像素占整图的比例，≥20% 就认为“检测到牛皮纸箱”。

我这里补了：
    1. 详细注释 + 参数化：颜色上下限、判定阈值、用摄像头/视频/单张图片、无人值守测试；
    2. 画面上直接用中文显示比例和判定结果（cv2.putText 不支持中文，用 PIL 写）；
    3. 只在“进入/离开”状态切换时打印一次，不然每秒刷屏；
    4. 按 q 退出、按 s 存图。

用法：
    python yellow_color_颜色检测.py                     # 摄像头 0，默认阈值 20%
    python yellow_color_颜色检测.py --camera 1
    python yellow_color_颜色检测.py --image 1.jpg        # 单张图片看效果
    python yellow_color_颜色检测.py --video 现场.mp4
    python yellow_color_颜色检测.py --percent 35         # 命中面积 ≥35% 才判定
    python yellow_color_颜色检测.py --image 1.jpg --no-window --out 结果.jpg
"""

import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parent        # 本文件所在目录：我的文件
PROJECT_ROOT = BASE_DIR.parent                    # 项目根目录
IMAGE_DIR = BASE_DIR / "汽车零件检测图片"           # 示例图片就在同目录下

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",      # 微软雅黑
    r"C:\Windows\Fonts\msyhbd.ttc",
    r"C:\Windows\Fonts\simhei.ttf",    # 黑体
]


def load_font(size):
    """加载一个能显示中文的字体。"""
    for path in FONT_CANDIDATES:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def load_image(path):
    """读图片，支持中文路径（cv2.imread 读不了中文路径）。"""
    data = np.fromfile(str(path), dtype=np.uint8)
    if data.size == 0:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def detect_color(frame, lower, upper):
    """
    核心检测：算出画面里“目标颜色”的占比。

    参数：
        frame   BGR 图像
        lower   HSV 下限，例如 (10, 30, 30)
        upper   HSV 上限，例如 (30, 255, 255)
    返回：
        mask    黑白掩码（白色 = 命中颜色的像素）
        ratio   命中像素占比（0~100，单位 %）
    """
    # 1) 转 HSV：H 色相 0~179，S 饱和 0~255，V 明度 0~255
    hsv_image = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)

    # 2) 按范围抠出目标颜色，命中=255（白），其它=0（黑）
    mask = cv2.inRange(hsv_image, lower, upper)

    # 3) 统计白色像素数量 / 总像素数量 * 100
    white_pixels = int(np.sum(mask == 255))
    total_pixels = mask.shape[0] * mask.shape[1]
    ratio = white_pixels / float(total_pixels) * 100.0 if total_pixels else 0.0
    return mask, ratio


def draw_status(frame, ratio, percent, font):
    """在画面左上角写一行中文状态（PIL 写字，支持中文）。"""
    text = "黄色占比：%.1f%%    判定阈值：%d%%    结果：%s" % (
        ratio, percent, "检测到（牛皮纸箱）" if ratio >= percent else "未检测到",
    )
    pil_image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil_image, "RGBA")
    line_h = font.size + 10
    draw.rectangle([(0, 0), (pil_image.width, line_h + 8)], fill=(0, 0, 0, 150))
    draw.text((10, 4), text, font=font, fill=(255, 255, 255, 255))
    return cv2.cvtColor(np.array(pil_image), cv2.COLOR_RGB2BGR)


def build_parser():
    parser = argparse.ArgumentParser(description="黄色（牛皮纸箱）面积检测")
    parser.add_argument("--camera", type=int, default=0, help="摄像头索引，默认 0")
    parser.add_argument("--video", default=None, help="用视频文件代替摄像头")
    parser.add_argument("--image", default=None, help="只检测一张图片")
    parser.add_argument(
        "--lower", default="10,30,30",
        help="HSV 下限，默认 10,30,30（偏黄/褐）；格式 H,S,V",
    )
    parser.add_argument(
        "--upper", default="30,255,255",
        help="HSV 上限，默认 30,255,255；格式 H,S,V",
    )
    parser.add_argument("--percent", type=float, default=20.0, help="判定阈值（百分比），默认 20")
    parser.add_argument("--no-window", action="store_true", help="不弹窗（配合 --image 测试）")
    parser.add_argument("--out", default="颜色检测结果.jpg", help="--image 模式下保存的结果图名")
    return parser


def parse_hsv(text):
    """把 "10,30,30" 解析成 numpy 数组。"""
    parts = [int(x) for x in text.replace("，", ",").split(",")]
    if len(parts) != 3:
        raise ValueError("HSV 要写三个数，例如 10,30,30")
    return np.array(parts, dtype=np.uint8)


def main():
    args = build_parser().parse_args()
    lower, upper = parse_hsv(args.lower), parse_hsv(args.upper)
    font = load_font(22)

    # ---------------- 单张图片模式 ----------------
    if args.image:
        path = Path(args.image)
        if not path.exists():
            path = IMAGE_DIR / args.image
        image = load_image(path)
        if image is None:
            print("图片读取失败：%s" % path)
            return 2
        mask, ratio = detect_color(image, lower, upper)
        result = "检测到（牛皮纸箱）" if ratio >= args.percent else "未检测到"
        print("图片：%s" % path.name)
        print("黄色占比：%.2f%%（阈值 %.1f%%）→ %s" % (ratio, args.percent, result))
        shown = draw_status(image, ratio, args.percent, font)
        if not args.no_window:
            cv2.namedWindow("颜色检测", cv2.WINDOW_NORMAL)
            cv2.imshow("颜色检测", shown)
            cv2.namedWindow("mask", cv2.WINDOW_NORMAL)
            cv2.imshow("mask", mask)
            print("按任意键关闭窗口…")
            cv2.waitKey(0)
            cv2.destroyAllWindows()
        out_path = Path(args.out)
        if not out_path.is_absolute():
            out_path = BASE_DIR / out_path
        ok, buf = cv2.imencode(".jpg", shown)
        if ok:
            buf.tofile(str(out_path))
            print("结果图已保存：%s" % out_path)
        return 0

    # ---------------- 摄像头 / 视频模式 ----------------
    if args.video:
        cap = cv2.VideoCapture(str(args.video))
        source_name = "视频：%s" % args.video
    else:
        cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap = cv2.VideoCapture(args.camera)
        source_name = "摄像头：%d" % args.camera
    if not cap.isOpened():
        print("打不开画面来源（%s）。换个 --camera 1，或者用 --image 单张测试。" % source_name)
        return 2
    print("画面来源 %s；按 q 退出，按 s 存图。" % source_name)

    last_state = None          # 上一次的判定结果，只在变化时打印
    try:
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                print("画面读完了/断开了。")
                break
            mask, ratio = detect_color(frame, lower, upper)
            matched = ratio >= args.percent
            state = "检测到" if matched else "未检测到"
            if state != last_state:                 # 只在状态变化时打印，不刷屏
                print("[%s] 黄色占比 %.1f%%（阈值 %.0f%%）" % (state, ratio, args.percent))
                last_state = state

            shown = draw_status(frame, ratio, args.percent, font)
            cv2.imshow("颜色检测", shown)
            cv2.imshow("mask", mask)

            key = cv2.waitKey(1) & 0xFF
            if key in (ord("q"), 27):
                break
            if key == ord("s"):
                out_dir = PROJECT_ROOT / "检测截图"
                out_dir.mkdir(parents=True, exist_ok=True)
                path = out_dir / ("颜色检测_%s.jpg" % time.strftime("%Y%m%d_%H%M%S"))
                ok, buf = cv2.imencode(".jpg", shown)
                if ok:
                    buf.tofile(str(path))
                    print("已保存：%s" % path)
    finally:
        cap.release()
        cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    sys.exit(main())
