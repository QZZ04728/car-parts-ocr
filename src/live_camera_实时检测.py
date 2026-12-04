# -*- coding: utf-8 -*-
"""
实时摄像头检测（自己拿东西就能测）

和 main3_三工位主界面.py 的区别：
    main3 是给三条产线固定相机用的，判定逻辑（标准答案、混料、报警）都是写死的；
    这个脚本是“随手测”的工具——打开电脑摄像头（或视频文件、海康相机），
    你拿什么对着镜头，它就实时识别什么，识别框、编码、中文文字都直接画在画面上。

用法：
    python live_camera_实时检测.py                      # 电脑自带摄像头（索引 0）
    python live_camera_实时检测.py --lang ch            # 用中文模型（编码 + 中文都能认）
    python live_camera_实时检测.py --target VO-64       # 拿东西比对该编码，屏幕上直接给合格/不合格
    python live_camera_实时检测.py --camera 1           # 第二个摄像头
    python live_camera_实时检测.py --video 现场.mp4      # 用视频文件代替摄像头
    python live_camera_实时检测.py --hk-ip 169.254.79.254   # 用海康工业相机

窗口里的按键：
    空格    立刻识别当前这一帧
    c       开/关“连续识别”（默认开，每秒识别一次）
    1 / 2   切换英文模型 / 中文模型
    s       把当前画面（带识别框）存到 检测截图/ 目录
    q / Esc 退出

命令行参数：
    --camera N       摄像头索引，默认 0
    --video 路径     用视频文件代替摄像头
    --hk-ip IP       用海康相机（需要 MVS 环境）
    --lang en|ch     识别语言，默认 en
    --target 编码    要比对的编码（如 VO-64，可逗号给多个），屏幕上直接显示合格/不合格
    --interval 秒    连续识别的间隔，默认 1.0 秒
    --manual         启动时不自动识别，按空格才识别
    --mirror         画面左右翻转（自拍镜头用，默认开）
    --no-window      不开窗口，配合 --headless 做无人测试
    --headless N     只处理 N 帧就退出（做自动测试用）
    --out 文件名     配合 --headless，把最后一帧存成图片
"""

import argparse
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

# 本文件和主程序都在 我的文件 里，直接 import 就行
BASE_DIR = Path(__file__).resolve().parent      # 本文件所在目录：我的文件
PROJECT_ROOT = BASE_DIR.parent                  # 项目根目录（汽车零件）

# 识别引擎直接复用主程序里的 OcrEngine（中英文模型、编码筛选规则都跟主程序一致）
# canon_code 用来把 O/0、I/1 这类容易看错的字符统一，比对时更稳
from main3_三工位主界面 import OcrEngine, canon_code

SNAP_DIR = BASE_DIR / "检测截图"                  # 按 s 保存的截图放这里

# 窗口标题用英文：OpenCV 的窗口标题走 ANSI 接口，中文容易变成乱码
# 中文操作提示画在画面里的状态栏上（见 draw_everything）
WINDOW_NAME = "Live OCR - camera preview"

# 系统中文字体，画中文必须用它（cv2.putText 不支持中文）
FONT_CANDIDATES = [
    r"C:\Windows\Fonts\msyh.ttc",      # 微软雅黑
    r"C:\Windows\Fonts\msyhbd.ttc",    # 微软雅黑粗体
    r"C:\Windows\Fonts\simhei.ttf",    # 黑体
    r"C:\Windows\Fonts\simsun.ttc",    # 宋体
]


def load_font(size):
    """找一个能显示中文的系统字体，找不到就用 PIL 默认字体（中文会变方块）。"""
    for font_path in FONT_CANDIDATES:
        if Path(font_path).exists():
            try:
                return ImageFont.truetype(font_path, size)
            except Exception:
                continue
    return ImageFont.load_default()


class CameraSource:
    """
    图片来源的统一封装，三种来源都能当“摄像头”用：

        "usb"   电脑自带/USB 摄像头（cv2.VideoCapture）
        "video" 视频文件
        "hk"    海康工业相机（HKCamera_class）

    read() 返回一帧 BGR 图像，读不到返回 None。
    """

    def __init__(self, kind="usb", camera_index=0, video_path=None, hk_ip=None):
        self.kind = kind
        self.cap = None
        self.hk = None

        if kind == "hk":
            # 海康相机：用法跟 main0.py 里一样，取流后一帧一帧拿
            from HKCamera_class import HKCamera

            self.hk = HKCamera(CameraIp=hk_ip)
            self.hk.set_Value("enum_value", "PixelFormat", "BayerGB8")
            try:
                self.hk.set_Value("enum_value", "GainAuto", "Continuous")
            except Exception:
                pass
            self.hk.start_camera()
        elif kind == "video":
            self.cap = cv2.VideoCapture(str(video_path))
            if not self.cap.isOpened():
                raise RuntimeError("打不开视频文件：%s" % video_path)
        else:
            # Windows 上用 DirectShow 打开更快；失败再退回默认后端
            self.cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
            if not self.cap.isOpened():
                self.cap = cv2.VideoCapture(camera_index)
            if not self.cap.isOpened():
                raise RuntimeError(
                    "打不开摄像头 %d。\n"
                    "1) 看看是不是被别的软件（相机、会议软件）占用了；\n"
                    "2) 试试 --camera 1 或 --camera 2；\n"
                    "3) 也可以在 设备管理器 -> 相机 里确认一下设备在不在。" % camera_index
                )
            # 尽量设成 1280x720，画面大一点识别得清楚
            self.cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
            self.cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    def read(self):
        """读一帧，返回 BGR 图像或 None。"""
        if self.kind == "hk":
            return self.hk.get_image()
        ok, frame = self.cap.read()
        return frame if ok else None

    def release(self):
        """释放资源。"""
        try:
            if self.cap is not None:
                self.cap.release()
        except Exception:
            pass
        try:
            if self.hk is not None:
                del self.hk          # 触发 __del__，关闭海康相机
        except Exception:
            pass


class ScanWorker(threading.Thread):
    """
    识别线程：界面线程只管画，识别放到后台，窗口就不会卡住。

    用法：
        request(frame)   请求识别这一帧（会覆盖上一次没来得及处理的请求）
        take_result()    取走最新结果（取走后清空）
    """

    def __init__(self, engine):
        super().__init__(daemon=True)
        self.engine = engine            # OcrEngine
        self._lock = threading.Lock()   # 保护 pending / result
        self._pending = None            # 待识别的帧
        self._result = None             # 最新结果 dict
        self._running = True

    def stop(self):
        """停止线程。"""
        self._running = False

    def request(self, frame):
        """请求识别一帧（只保留最新的一帧，旧的会被覆盖）。"""
        with self._lock:
            self._pending = frame.copy()

    def take_result(self):
        """取走最新结果，没有就返回 None。"""
        with self._lock:
            result = self._result
            self._result = None
        return result

    def run(self):
        """线程主体：等请求 → 识别 → 存结果。"""
        while self._running:
            frame = None
            with self._lock:
                if self._pending is not None:
                    frame, self._pending = self._pending, None
            if frame is None:
                time.sleep(0.02)     # 没请求就歇一下
                continue
            try:
                raw = self.engine.recognize(frame)                              # 原始识别结果
                code, score = self.engine.filter.pick(raw, frame.shape)         # 挑出编码
                texts = self.engine.texts_of(raw)                               # 全部文字
                with self._lock:
                    self._result = {
                        "raw": raw,
                        "code": code,
                        "score": score,
                        "texts": texts,
                        "time": time.time(),
                    }
            except Exception as e:
                print("[识别出错]", e)


def draw_everything(frame, result, status_lines, font, mirror=False, banner=None, banner_font=None):
    """
    把识别框、识别文字、状态栏、结果横幅都画到画面上，返回画好的新图。

    分两步：
        1. cv2.polylines 画框（快）；
        2. 转成 PIL 写字（能显示中文），写完再转回 OpenCV 的 BGR。

    banner 是一个 (文字, 文字颜色, 底色) 三元组，用来在画面上方显示“合格/不合格”；
    没有比对目标时传 None。
    """
    image = cv2.flip(frame, 1) if mirror else frame.copy()

    # ---- 第 1 步：画识别框 ----
    if result and result.get("raw"):
        for item in result["raw"][0] or []:
            box = np.array(item[0], dtype=np.int32).reshape(-1, 1, 2)
            cv2.polylines(image, [box], True, (147, 20, 255), 2)

    # ---- 第 2 步：PIL 写文字（识别结果 + 状态栏 + 横幅） ----
    pil_image = Image.fromarray(cv2.cvtColor(image, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(pil_image, "RGBA")

    if result and result.get("raw"):
        for item in result["raw"][0] or []:
            box = np.array(item[0], dtype=np.int32)
            text, score = item[1][0], item[1][1]
            label = "%s %.2f" % (text, score)
            x, y = int(box[:, 0].min()), int(box[:, 1].min())
            left, top, right, bottom = draw.textbbox((0, 0), label, font=font)
            draw.text((x, max(0, y - (bottom - top) - 6)), label,
                      font=font, fill=(255, 80, 80, 255))

    # 状态栏：左上角半透明黑底 + 白字
    line_h = font.size + 8
    bar_height = line_h * len(status_lines) + 8
    draw.rectangle([(0, 0), (image.shape[1], bar_height)], fill=(0, 0, 0, 150))
    for i, line in enumerate(status_lines):
        draw.text((10, 4 + i * line_h), line, font=font, fill=(255, 255, 255, 255))

    # 结果横幅：画面正中偏上，合格绿底、不合格红底、还没识别到灰底
    if banner:
        text, text_color, bg_color = banner
        font_banner = banner_font or font
        left, top, right, bottom = draw.textbbox((0, 0), text, font=font_banner)
        text_w, text_h = right - left, bottom - top
        box_w, box_h = text_w + 60, text_h + 30
        x0 = (image.shape[1] - box_w) // 2
        y0 = bar_height + 12
        draw.rectangle([(x0, y0), (x0 + box_w, y0 + box_h)], fill=bg_color)
        draw.text((x0 + 30, y0 + 15 - top), text, font=font_banner, fill=text_color)

    return cv2.cvtColor(np.array(pil_image), cv2.COLOR_RGB2BGR)


def probe_cameras(max_index=4):
    """依次试 0~N 号摄像头，返回能打开的那些索引，方便提示用户。"""
    found = []
    for idx in range(max_index + 1):
        cap = cv2.VideoCapture(idx, cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap = cv2.VideoCapture(idx)
        if cap.isOpened():
            found.append(idx)
        cap.release()
    return found


def build_arg_parser():
    """命令行参数。"""
    parser = argparse.ArgumentParser(description="实时摄像头检测（自己拿东西测）")
    parser.add_argument("--camera", type=int, default=0, help="摄像头索引，默认 0")
    parser.add_argument("--video", default=None, help="用视频文件代替摄像头")
    parser.add_argument("--hk-ip", default=None, help="用海康相机，填相机 IP")
    parser.add_argument("--lang", choices=["en", "ch"], default="en", help="识别语言")
    parser.add_argument(
        "--target", default=None,
        help="要比对的编码，如 VO-64；多个用逗号分隔。填了就会在画面上显示合格/不合格",
    )
    parser.add_argument("--interval", type=float, default=1.0, help="连续识别间隔（秒）")
    parser.add_argument("--manual", action="store_true", help="不自动识别，按空格才识别")
    parser.add_argument("--mirror", dest="mirror", default=None, action="store_true",
                        help="画面左右翻转（默认：摄像头开，视频/海康关）")
    parser.add_argument("--no-mirror", dest="mirror", action="store_false", help="画面不翻转")
    parser.add_argument("--no-window", action="store_true", help="不开窗口（测试用）")
    parser.add_argument("--headless", type=int, default=0, help="只处理 N 帧就退出（测试用）")
    parser.add_argument("--out", default="检测结果.jpg", help="--headless 时保存的图片名")
    return parser


def main():
    args = build_arg_parser().parse_args()

    # ---------------- 打开画面来源 ----------------
    if args.video:
        source = CameraSource(kind="video", video_path=args.video)
        print("视频来源：%s" % args.video)
    elif args.hk_ip:
        source = CameraSource(kind="hk", hk_ip=args.hk_ip)
        print("海康相机：%s" % args.hk_ip)
    else:
        source = CameraSource(kind="usb", camera_index=args.camera)
        print("摄像头索引：%d" % args.camera)

    frame = source.read()
    if frame is None:
        print("读不到画面，程序退出。")
        return 2

    # ---------------- 加载识别模型 ----------------
    print("正在加载 OCR 模型（%s）…" % ("中文" if args.lang == "ch" else "英文"))
    engine = OcrEngine(lang=args.lang)
    print("模型加载完成。")

    worker = ScanWorker(engine)
    worker.start()

    font = load_font(24)                 # 画中文用的字体
    banner_font = load_font(52)          # “合格 / 不合格”横幅用的大字
    # 摄像头默认左右翻转（自拍更顺眼），视频文件/海康相机不翻
    mirror = args.mirror if args.mirror is not None else (source.kind == "usb")
    continuous = not args.manual         # 是否连续识别
    last_scan = 0.0                      # 上次请求识别的时间
    last_result = None                   # 最近一次识别结果（画在画面上）
    lang_name = "中文" if args.lang == "ch" else "英文"
    frame_count = 0
    saved_shot = None

    # 要比对的编码（可能多个），比较时忽略 O/0、I/1 的差异
    targets = {canon_code(t.strip().upper()) for t in (args.target or "").split(",") if t.strip()}
    if targets:
        print("比对目标：%s" % ", ".join(sorted(targets)))

    try:
        while True:
            if frame_count > 0:          # 第一帧已经在上面读过了
                frame = source.read()
            if frame is None:
                print("画面读完了/相机断开了，退出。")
                break
            frame_count += 1

            # 到时间就请求识别一次（连续模式）
            now = time.time()
            if continuous and now - last_scan >= args.interval:
                worker.request(frame)
                last_scan = now

            # 取识别结果（如果有新的）
            new_result = worker.take_result()
            if new_result is not None:
                last_result = new_result
                print("[识别] 编码=%s（%.2f）  文字：%s"
                      % (new_result["code"] or "未找到", new_result["score"],
                         " | ".join(new_result["texts"][:4])))

            # 画状态栏 + 识别框
            if last_result and last_result["code"]:
                head = "识别到编码：%s   （%.2f）" % (last_result["code"], last_result["score"])
            elif last_result:
                head = "这一帧没找到编码（看看有没有对准包装上的型号）"
            else:
                head = "正在识别…" if continuous else "按空格识别"
            status = [
                head,
                "语言：%s   连续：%s   第 %d 帧" % (lang_name, "开" if continuous else "关", frame_count),
            ]
            if targets:
                status.insert(1, "比对目标：%s" % ", ".join(sorted(targets)))
            if last_result and last_result["texts"]:
                status.append("文字：" + " | ".join(last_result["texts"][:3]))
            status.append("[空格]识别  [c]连续开/关  [1]英文  [2]中文  [s]保存  [q]退出")

            # 有比对目标时，画面中间显示一条大横幅：合格 / 不合格
            banner = None
            if targets:
                if last_result and last_result["code"]:
                    matched = canon_code(last_result["code"]) in targets
                    banner = (
                        "√ 合格" if matched else "× 不合格",
                        (255, 255, 255, 255),
                        (0, 150, 60, 230) if matched else (198, 40, 40, 230),
                    )
                    if not matched:
                        print("[比对] %s 不在目标里" % last_result["code"])
                else:
                    banner = ("等待识别…", (255, 255, 255, 255), (90, 90, 90, 200))

            shown = draw_everything(
                frame, last_result, status, font,
                mirror=mirror, banner=banner, banner_font=banner_font,
            )

            # ---------------- 无窗口测试模式 ----------------
            if args.no_window or args.headless:
                if args.headless and frame_count >= args.headless:
                    out_path = Path(args.out)
                    if not out_path.is_absolute():
                        out_path = BASE_DIR / out_path
                    ok, buf = cv2.imencode(".jpg", shown)
                    if ok:
                        buf.tofile(str(out_path))
                        saved_shot = out_path
                    if last_result:
                        print("最后识别结果：编码=%s 文字=%s"
                              % (last_result["code"] or "未找到", " | ".join(last_result["texts"])))
                    print("已处理 %d 帧，保存：%s" % (frame_count, saved_shot))
                    break
                time.sleep(0.03)      # 模拟摄像头帧率，给后台识别线程留出时间
                continue

            # ---------------- 正常：显示窗口 ----------------
            cv2.imshow(WINDOW_NAME, shown)
            key = cv2.waitKey(1) & 0xFF

            if key in (ord("q"), 27):                 # q / Esc 退出
                break
            elif key == ord(" "):                     # 空格：立刻识别
                worker.request(frame)
                last_scan = time.time()
            elif key == ord("c"):                     # c：连续识别开关
                continuous = not continuous
            elif key in (ord("1"), ord("2")):         # 1/2：切换语言
                want = "en" if key == ord("1") else "ch"
                if want != engine.lang:
                    print("正在加载%s模型…" % ("中文" if want == "ch" else "英文"))
                    engine.load(want)
                    lang_name = "中文" if want == "ch" else "英文"
                    last_result = None
            elif key == ord("s"):                     # s：保存截图
                SNAP_DIR.mkdir(parents=True, exist_ok=True)
                path = SNAP_DIR / ("检测截图_%s.jpg" % time.strftime("%Y%m%d_%H%M%S"))
                ok, buf = cv2.imencode(".jpg", shown)
                if ok:
                    buf.tofile(str(path))
                    print("已保存：%s" % path)
    finally:
        worker.stop()
        source.release()
        if not (args.no_window or args.headless):
            cv2.destroyAllWindows()

    return 0


if __name__ == "__main__":
    sys.exit(main())
