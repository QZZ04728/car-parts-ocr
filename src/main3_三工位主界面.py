# -*- coding: utf-8 -*-
"""
汽车零件（机油滤清器）三工位混料检测界面（主程序）

===========================================================================
一、这个程序干什么
===========================================================================
三个海康相机对着三条线的产品，用 PaddleOCR 读出包装上的零件编码（VO-64、S4967XL…），
再按《金寨逻辑.docx》的规则判断有没有“混料”，有就声光报警。

    相机 15 帧/秒取图  →  OCR 识别文字  →  正则/面积/坐标筛选出编码
    →  3 次投票得到“当前结果”  →  10 秒内众数作为“标准答案”
    →  结果与标准答案不一致（混料）→ 串口报警 + 界面变红 + 存报警记录和截图

判定规则：
    画面一、画面二：各自跟自己 10 秒内的“标准答案”比，不一致就报警；
    画面三：        只要编码落在一、二画面的标准答案里就不报警，否则报警。

===========================================================================
二、命名约定（英文标识符 + 中文说明）
===========================================================================
变量、函数、类名一律用英文，方便通用；每个名字第一次出现的地方都用中文注释说明含义，
界面上的文字、打印的日志全部是中文。常用名字对照：

    StationState   单个画面的状态（当前帧、投票、标准答案、报警标记）
    StationWidget  界面上一个画面（图像 + 结果框 + 标准答案 + 复位按钮）
    CodeFilter     编码筛选器（正则 + 面积 + 坐标）
    OcrEngine      PaddleOCR 的封装（中/英文模型可切换）
    CameraThread   真实相机取流线程
    DemoThread     演示用的“假相机”线程（循环播放示例图片）
    OcrWorker      OCR 工作线程（轮流识别三个画面的最新帧）
    votes          最近 3 次 OCR 结果（用来投票）
    history        最近 10 秒的“当前结果”（用来算标准答案）
    std            标准答案（standard answer）
    std_key        标准答案的归一化写法（忽略 O/0、I/1 的差异）
    mismatch       连续几次与标准答案不一致
    alarmed        这一轮是否已经报过警（避免重复刷屏）

===========================================================================
三、运行方式
===========================================================================
    python main3_三工位主界面.py                      # 接真实相机
    python main3_三工位主界面.py --demo               # 没相机时用示例图片演示
    python main3_三工位主界面.py --demo --no-serial   # 没接报警器，只做界面报警
    python main3_三工位主界面.py --lang ch            # 用中文模型（能认中文文字）
"""

# ------------------------------ 标准库 ------------------------------
import argparse                     # 解析命令行参数（--demo / --lang 等）
import os                           # 拼接路径、设置 Qt 插件目录
import sys                          # 取命令行参数、设置退出码
import threading                    # 线程锁，保护三个画面共享的状态
import time                         # 计时、sleep 控制帧率
from collections import Counter, deque   # Counter 统计众数，deque 做定长队列/时间窗口
from datetime import datetime       # 生成报警记录里的时间字符串
from pathlib import Path            # 路径拼接，比字符串拼 os.path 清楚


def _fix_qt_plugins():
    """
    修复「项目路径带中文时 Qt 打不开」的问题。

    现象：双击/在 PyCharm 里运行，窗口还没出来进程就退了，退出码 -1073740791（0xC0000409），
    控制台只打印一句：
        qt.qpa.plugin: Could not find the Qt platform plugin "windows" in ""
    原因：Qt 自己算插件目录时会走 8 位编码，遇到“汽车零件”这种中文路径就算成
    D:/PycharmProjects/????/... 于是找不到 windows 平台插件，直接 abort。

    解决办法：在创建 QApplication 之前，把 QT_QPA_PLATFORM_PLUGIN_PATH 显式指到
    PyQt5 自带的 platforms 目录（环境变量走 Unicode，Qt 能正确读到中文路径）。
    """
    try:
        import PyQt5

        plugin_root = os.path.join(os.path.dirname(PyQt5.__file__), "Qt5", "plugins")
        platforms = os.path.join(plugin_root, "platforms")
        if os.path.isdir(platforms):
            os.environ["QT_QPA_PLATFORM_PLUGIN_PATH"] = platforms
    except Exception:
        pass


_fix_qt_plugins()                   # 必须在导入/创建 QApplication 之前执行

# ------------------------------ 第三方库 ------------------------------
import cv2                          # OpenCV：读图、缩放、颜色转换、编码 JPG
import numpy as np                  # 图像数组运算

# ------------------------------ PyQt5 界面 ------------------------------
from PyQt5.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt5.QtGui import QFont, QImage, QPixmap
from PyQt5.QtWidgets import (
    QApplication,      # 整个 GUI 程序的对象
    QComboBox,         # 右上角“识别语言”下拉框
    QDialog,           # 报警信息弹窗
    QHBoxLayout,       # 水平布局
    QHeaderView,       # 表格表头
    QLabel,            # 文字/图片标签
    QLineEdit,         # 识别结果的只读文本框
    QMessageBox,       # 弹窗提示
    QPushButton,       # 按钮
    QTableWidget,      # 报警记录表格
    QTableWidgetItem,  # 表格单元格
    QVBoxLayout,       # 垂直布局
    QWidget,           # 窗口基类
)

# ------------------------------ 固定路径 ------------------------------
BASE_DIR = Path(__file__).resolve().parent       # 本文件所在目录：我的文件
PROJECT_ROOT = BASE_DIR.parent                   # 项目根目录（汽车零件）
IMAGE_DIR = BASE_DIR / "汽车零件检测图片"          # 示例图片目录（演示模式用）
SNAP_DIR = BASE_DIR / "报警截图"                  # 报警时自动抓的图存这里

# 项目按老师那样分文件夹复刻：根目录放海康 SDK，我的代码都集中在 我的文件 里。
# 这里把根目录加进 import 搜索路径，相机线程里 import HKCamera_class 才找得到。
_root_path = str(PROJECT_ROOT)
if _root_path not in sys.path:
    sys.path.insert(0, _root_path)

# ------------------------------ 本项目其它模块 ------------------------------
# 串口声光报警器封装（同目录，指令与老师给的 jingbao.py 一致）
from alarm_device_报警器 import AlarmDevice
# 老师「2.正则判断」片段的增强版（同目录）：把一行文字按空格切开，挑出像零件编码的段
from regex_filter_正则筛选 import process_string
# 老师「3.三进一」片段的增强版（同目录）：每调用 N 次触发一次动作
from decorator_三进一 import execute_after_n_calls


# ===========================================================================
#                            可调参数（按现场改这里）
# ===========================================================================
# 三个相机的 IP（在海康 MVS 客户端或设备列表里看，老师给的示例是这三个）
CAMERA_IPS = ["169.254.79.254", "169.254.183.69", "169.254.180.69"]

# 三个画面在界面上的标题
CAMERA_NAMES = ["画面一", "画面二", "画面三"]

CAPTURE_FPS = 15        # 采集帧率：老师要求三个画面统一 15 帧/秒
VOTE_N = 3              # 每个画面用最近 3 次 OCR 结果投票（对应“每 OCR 三次算一个结果”）
VOTE_MIN = 2            # 3 次里至少 2 次一致，才认作“当前结果”，过滤偶发错帧
MISMATCH_HITS = 2       # 连续 2 次“当前结果”都跟标准答案不符 → 报警
WINDOW_SECONDS = 10     # 标准答案的统计窗口：最近 10 秒
STD_MIN_SAMPLES = 3     # 窗口里至少要有 3 个结果，才敢认定标准答案

# 老师给的「正则判断」里，4~7 位纯数字也算编码（批号）。
# 但包装上还印着邮编、日期，纯数字很容易被误认成编码，所以流水线上默认关掉；
# 想完全按老师那版来，把这里改成 True 就行。
ALLOW_PURE_DIGITS = False

OCR_MAX_SIDE = 960      # 送进 OCR 前把图片长边缩到 960 像素：快，又不至于看不清小字
OCR_LANG = "en"         # 默认识别语言：en = 只认英文数字（快）；ch = 中英混排（能认中文）
SERIAL_PORT = "COM8"    # 报警器串口：设备管理器 -> 端口(COM 和 LPT) 里看到的 COM 号

# Paddle 的推理引擎是 C++ 写的，打不开含中文的路径（用户目录是“唐子涵”，会报
# Cannot open file ...inference.pdmodel），所以模型统一放在纯英文目录，
# 用 prepare_models_下载模型.py 一次性下载好。
MODELS_DIR = Path(r"D:\paddle_models")

# 每种语言用哪两个模型：det = 检测（找文字框），rec = 识别（认字）
OCR_MODELS = {
    "en": ("en_PP-OCRv3_det_infer", "en_PP-OCRv4_rec_infer"),
    "ch": ("ch_PP-OCRv4_det_infer", "ch_PP-OCRv4_rec_infer"),
}

# 方向分类模型（判断文字是不是倒着的），中英文共用
CLS_MODEL = "ch_ppocr_mobile_v2.0_cls_infer"

# 三个画面允许识别的区域：(x1, y1, x2, y2)，都是 0~1 的归一化坐标，None = 整幅图
# 比如只想认画面中间那条标签： [0.15, 0.35, 0.85, 0.75]
STATION_ROI = [None, None, None]

# 演示模式默认用这三张图：前两个画面都是 VO-88，第三个是 S4967XL，必然触发混料报警
DEMO_IMAGES = ["5.jpg", "5.jpg", "1.jpg"]


# ===========================================================================
#                          一、编码的规整与筛选
# ===========================================================================
def normalize_text(text):
    """
    把 OCR 识别出来的文字规整成“编码形状”。

    做的事：去掉首尾空白、转大写、把各种横线（– — － _）统一成 -、去掉空格和换行。
    例："vo - 64 " -> "VO-64"
    """
    text = (text or "").strip().upper()
    for ch in ("–", "—", "－", "_", " ", "\n", "\t"):
        # 横线类统一成 '-'，空格/换行直接删掉
        text = text.replace(ch, "-" if ch in ("–", "—", "－", "_") else "")
    return text


# OCR 常见的“看错”：字母 O 看成数字 0、字母 I/l 看成数字 1
# 中文模型特别容易把 VO-88 读成 V0-88，比较时统一成一种写法就不会自相矛盾
_CONFUSABLE = str.maketrans({"O": "0", "o": "0", "I": "1", "l": "1"})


def canon_code(code):
    """
    把编码转成“归一化写法”，只用于比较（界面显示仍用识别原文）。

    例：VO-88 和 V0-88 归一化后都是 V0-88，被认为同一个编码。
    """
    return code.translate(_CONFUSABLE)


class CodeFilter:
    """
    编码筛选器：从 PaddleOCR 的原始结果里挑出最像零件编码的那一条。

    PaddleOCR 返回的是 [[四个角点坐标, (文字, 置信度)], …]，一帧画面可能识别出
    十几条文字（"OIL FILTER"、"Valvoline"、"复位"……），这里按三道关卡过滤：
        1. 置信度够高（默认 >= 0.5）；
        2. 文字框面积占整图的比例在合理范围（太小是噪点，太大是整块色块）；
        3. 文字框中心落在画面允许的区域内（ROI，默认整幅图）；
        4. 文字本身要像编码（is_code_like）。
    过关的里面取置信度最高的那条。
    """

    def __init__(self, min_area_ratio=0.0002, max_area_ratio=0.40, min_score=0.5):
        self.min_area_ratio = min_area_ratio   # 文字框面积占整图的最小比例
        self.max_area_ratio = max_area_ratio   # 文字框面积占整图的最大比例
        self.min_score = min_score             # 置信度门槛

    def pick(self, result, small_shape, roi=None):
        """
        参数：
            result       PaddleOCR 的原始输出
            small_shape  送进 OCR 的那张图（可能是缩小过的）的尺寸 (h, w, …)
            roi          允许识别的区域 (x1, y1, x2, y2)，归一化，None 表示整幅图
        返回：
            (编码, 置信度)，没有合格的就返回 (None, 0.0)
        """
        if not result or result[0] is None:
            return None, 0.0

        items = result[0]
        h, w = small_shape[:2]
        img_area = float(h * w) or 1.0        # 整图面积，用来算面积占比
        best_code, best_score = None, 0.0

        for item in items:
            try:
                box, (text, score) = item[0], item[1]   # 框的四个点 + (文字, 置信度)
            except Exception:
                continue

            if float(score) < self.min_score:          # 关卡 1：置信度
                continue

            pts = np.asarray(box, dtype=np.float32)
            if pts.shape[0] < 3:                       # 点太少，不是正常的文字框
                continue

            area_ratio = float(cv2.contourArea(pts)) / img_area   # 关卡 2：面积占比
            if not (self.min_area_ratio <= area_ratio <= self.max_area_ratio):
                continue

            if roi is not None:                        # 关卡 3：坐标在 ROI 内
                cx = float(pts[:, 0].mean()) / w       # 框中心 x（归一化）
                cy = float(pts[:, 1].mean()) / h       # 框中心 y（归一化）
                if not (roi[0] <= cx <= roi[2] and roi[1] <= cy <= roi[3]):
                    continue

            # 关卡 4：用老师的正则判断，把这段文字按空格切开，逐段找像编码的
            #   例："Aceite p04476" -> ["p04476"]；"STP S4967XL" -> ["S4967XL"]
            candidates = process_string(str(text), allow_pure_digits=ALLOW_PURE_DIGITS)
            if not candidates:
                continue
            code = normalize_text(candidates[0])       # 取第一段，规整成大写统一格式

            if float(score) > best_score:              # 都过关，取置信度最高的
                best_code, best_score = code, float(score)

        return best_code, best_score


# ===========================================================================
#                          二、OCR 引擎封装
# ===========================================================================
class OcrEngine:
    """
    PaddleOCR 的封装，对外只暴露三个方法：read_code / recognize / load。

    两种模型：
        lang="en"：英文数字模型，认 VO-64、S4967XL 这类编码又快又准；
        lang="ch"：中英混排模型，编码和中文（“滤清器”“复位”…）都能认，但慢一些。
    模型文件都在 D:\\paddle_models（英文路径），切换语言时重建一次 predictor。
    """

    def __init__(self, lang=OCR_LANG, max_side=OCR_MAX_SIDE):
        self.max_side = max_side                 # 长边缩放上限
        self.filter = CodeFilter()               # 编码筛选器
        self._lock = threading.Lock()            # 保护 self.ocr，避免切换语言时和识别撞车
        self.ocr = None                          # PaddleOCR 实例
        self.lang = None                         # 当前语言：'en' / 'ch'
        self.load(lang)                          # 创建时就把模型加载好

    def load(self, lang):
        """
        加载（或切换）某一语言的模型。

        注意：PaddleOCR 的构造过程会检查模型文件在不在，不在就自动下载；
        这里显式传 det/rec/cls 三个目录，保证它下载到英文路径 D:\\paddle_models。
        """
        from paddleocr import PaddleOCR    # 延迟导入：只有真正要 OCR 时才加载，启动更快

        det, rec = OCR_MODELS.get(lang, OCR_MODELS["ch"])   # 找到该语言对应的两个模型名
        options = dict(
            lang=lang,                     # 语言
            use_angle_cls=False,           # 不做方向分类：现场标签基本是正的，省时间
            show_log=False,                # 不打印 Paddle 的调试日志
            det_limit_side_len=self.max_side,   # 检测时缩放到长边 960
            det_limit_type="max",               # "max" = 按长边限制
            enable_mkldnn=True,            # 打开 CPU 加速（Intel CPU 上明显更快）
            cpu_threads=4,                 # CPU 线程数
            det_model_dir=str(MODELS_DIR / det),   # 检测模型目录
            rec_model_dir=str(MODELS_DIR / rec),   # 识别模型目录
            cls_model_dir=str(MODELS_DIR / CLS_MODEL),  # 方向分类模型目录
        )
        engine = PaddleOCR(**options)      # 构造实例（内部会加载模型到内存）
        with self._lock:                   # 加锁替换，避免识别线程读到半成品
            self.ocr = engine
            self.lang = lang

    def read_code(self, image, roi=None):
        """
        识别一张图，返回 (编码, 置信度, 全部文字)。

        步骤：
            1. 长边超过 max_side 就先缩小（速度考虑，坐标按缩小后的图算比例）；
            2. 调 PaddleOCR 识别；
            3. 用 CodeFilter 从结果里挑编码；
            4. 把这次识别的所有文字也带回去，界面上可以显示（中文模式下就是中文）。
        """
        h, w = image.shape[:2]
        scale = min(1.0, self.max_side / float(max(h, w)))   # 缩放比例（>1 不放大）
        small = image
        if scale < 1.0:
            small = cv2.resize(image, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)

        result = self.recognize(small)                        # 第 2 步：识别
        code, score = self.filter.pick(result, small.shape, roi)   # 第 3 步：挑编码
        return code, score, self.texts_of(result)             # 第 4 步：附上全部文字

    def recognize(self, image):
        """
        直接返回 PaddleOCR 的原始结果（[[框, (文字, 置信度)], …]）。
        ocr_draw_画框写字.py 要自己画框，所以需要原始结果。
        """
        with self._lock:
            engine = self.ocr
        return engine.ocr(image, cls=False)

    @staticmethod
    def texts_of(result, max_lines=4, max_len=40):
        """
        把这次识别到的所有文字取出来，最多 max_lines 条、每条截到 max_len 个字。
        只用于界面显示，不参与判定。
        """
        texts = []
        if result and result[0]:
            for item in result[0]:
                try:
                    text = str(item[1][0]).strip()
                except Exception:
                    continue
                if text:
                    texts.append(text[:max_len])
        return texts[:max_lines]


# ===========================================================================
#                        三、每个画面的共享状态
# ===========================================================================
class StationState:
    """
    一个画面（工位）的全部状态。相机线程负责写 frame，OCR 线程读 frame、主线程读其它字段，
    所以读写 frame 的地方都要用 self.lock 加锁。

    字段说明：
        frame       最新一帧图像（numpy 数组，BGR）
        frame_seq   帧序号，每来一帧 +1；OCR 线程靠它判断“这帧识别过没有”
        frame_ts    这一帧的时间戳
        votes       最近 VOTE_N 次 OCR 得到的编码（deque，自动丢掉最老的）
        history     最近 WINDOW_SECONDS 秒的“当前结果”列表 [(时间, 编码), …]
        current     当前结果（投票出来的编码）
        std         标准答案（10 秒窗口里的众数编码）
        std_key     标准答案的归一化写法（比较用，忽略 O/0、I/1）
        mismatch    连续几次与标准答案不一致
        alarmed     这一轮是否已经报过警
    """

    def __init__(self, idx, name):
        self.idx = idx                    # 第几个画面：0 / 1 / 2
        self.name = name                  # 显示名：画面一 / 画面二 / 画面三
        self.lock = threading.Lock()      # 保护 frame / frame_seq 的锁
        self.frame = None                 # 最新一帧
        self.frame_seq = 0                # 帧序号
        self.frame_ts = 0.0               # 帧时间戳
        self.votes = deque(maxlen=VOTE_N) # 最近 3 次识别结果
        self.history = deque()            # 最近 10 秒的当前结果
        self.ocr_calls = 0                # 这个画面一共被识别了多少次
        self.settle = None                # “三进一”计数器，主窗口建好后注入
        self.current = None               # 当前结果
        self.std = None                   # 标准答案（原始写法，用于显示）
        self.std_key = None               # 标准答案（归一化写法，用于比较）
        self.mismatch = 0                 # 连续不一致次数
        self.alarmed = False              # 是否已报警


def load_image(path):
    """
    读图片，支持中文路径。

    为什么不用 cv2.imread？Windows 下 cv2.imread 遇到中文路径会返回 None，
    所以先按二进制读进内存（np.fromfile），再让 OpenCV 从内存解码（cv2.imdecode）。
    """
    data = np.fromfile(str(path), dtype=np.uint8)
    if data.size == 0:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


# ===========================================================================
#                          四、采集线程与 OCR 线程
# ===========================================================================
class CameraThread(QThread):
    """
    真实海康相机的取流线程：一直以 CAPTURE_FPS 帧/秒取图，把最新帧写进 StationState。

    信号：
        frame_ready(idx)   取到新帧（界面其实靠定时器刷新，这个信号只作通知）
        error(idx, 文字)   相机打不开 / 取图出错时发出来
    """

    frame_ready = pyqtSignal(int)         # 参数：画面序号
    error = pyqtSignal(int, str)          # 参数：画面序号、错误文字

    def __init__(self, idx, ip, station, parent=None):
        super().__init__(parent)
        self.idx = idx                    # 画面序号
        self.ip = ip                      # 相机 IP
        self.station = station            # 对应的 StationState
        self._running = True              # 线程运行标记，stop() 置 False 让 run() 退出

    def stop(self):
        """请求停止线程（不会立刻停，run() 循环下一轮才退出）。"""
        self._running = False

    def run(self):
        """线程主体：打开相机 → 循环取图 → 退出时释放相机。"""
        cam = None
        try:
            # 海康相机封装（HKCamera_class.py 里封装了 MVS SDK）
            from HKCamera_class import HKCamera

            cam = HKCamera(CameraIp=self.ip)              # 按 IP 连接指定相机
            cam.set_Value("enum_value", "PixelFormat", "BayerGB8")   # 像素格式 Bayer GB8
            try:
                cam.set_Value("enum_value", "GainAuto", "Continuous")  # 自动增益（有的相机不支持，忽略）
            except Exception:
                pass
            cam.start_camera()                            # 开始取流
        except Exception as e:
            self.error.emit(self.idx, "相机 %s 打开失败：%s" % (self.ip, e))
            return

        period = 1.0 / CAPTURE_FPS        # 每帧应花的时间：1/15 秒
        while self._running:
            t0 = time.time()
            try:
                image = cam.get_image()   # 取一帧（Bayer 已转成 BGR）
            except Exception as e:
                self.error.emit(self.idx, "取图异常：%s" % e)
                break
            if image is not None:
                with self.station.lock:   # 写共享帧要加锁
                    self.station.frame = image
                    self.station.frame_seq += 1
                    self.station.frame_ts = time.time()
                self.frame_ready.emit(self.idx)
            cost = time.time() - t0       # 这一帧花了多久
            if cost < period:             # 没到 1/15 秒就补个 sleep，控制帧率
                time.sleep(period - cost)

        try:
            del cam                       # 触发 HKCamera.__del__，关闭设备、销毁句柄
        except Exception:
            pass


class DemoThread(QThread):
    """
    演示模式用的“假相机”线程：把一张示例图片当成 15 帧/秒的视频源，一直往 StationState 里塞。
    这样没有相机也能完整测试 OCR、投票、标准答案、报警整条流程。
    """

    frame_ready = pyqtSignal(int)
    error = pyqtSignal(int, str)

    def __init__(self, idx, image_path, station, parent=None):
        super().__init__(parent)
        self.idx = idx
        self.image_path = Path(image_path)   # 要循环播放的图片
        self.station = station
        self._running = True

    def stop(self):
        self._running = False

    def run(self):
        image = load_image(self.image_path)
        if image is None:
            self.error.emit(self.idx, "示例图片读取失败：%s" % self.image_path)
            return
        period = 1.0 / CAPTURE_FPS
        while self._running:
            with self.station.lock:
                self.station.frame = image
                self.station.frame_seq += 1
                self.station.frame_ts = time.time()
            self.frame_ready.emit(self.idx)
            time.sleep(period)


class OcrWorker(QThread):
    """
    OCR 工作线程：轮流看三个画面有没有“新帧”，有就识别一次。

    为什么用一个线程轮流做？CPU 上单张识别要 0.5~1 秒，三个相机同时识别会互相抢 CPU，
    轮流做反而更稳定。识别频率低于采集频率是正常的，界面画面仍然是 15 帧/秒。

    信号：
        result(idx, 编码, 置信度, 文字列表)
        error(错误文字)
    """

    result = pyqtSignal(int, str, float, object)   # object 用来传 Python 的 list
    error = pyqtSignal(str)

    def __init__(self, stations, engine, parent=None):
        super().__init__(parent)
        self.stations = stations       # 三个 StationState
        self.engine = engine           # OcrEngine
        self._running = True

    def stop(self):
        self._running = False

    def run(self):
        last_seq = {}                  # 每个画面上次识别的帧序号，避免重复识别同一帧
        while self._running:
            progressed = False         # 这一轮有没有识别到东西
            for station in self.stations:
                with station.lock:     # 读帧也要加锁
                    image, seq = station.frame, station.frame_seq
                if image is None or last_seq.get(station.idx) == seq:
                    continue           # 还没来新帧，跳过
                last_seq[station.idx] = seq
                progressed = True
                try:
                    code, score, texts = self.engine.read_code(image, STATION_ROI[station.idx])
                except Exception as e:
                    self.error.emit("OCR 异常：%s" % e)
                    continue
                self.result.emit(station.idx, code or "", score, texts)
            if not progressed:         # 三路都没新帧，歇 50 毫秒再看
                time.sleep(0.05)


# ===========================================================================
#                              五、界面控件
# ===========================================================================
class StationWidget(QWidget):
    """
    界面上一个画面的控件组合（从上到下）：
        标题（画面一）
        图像显示区
        识别结果框（只读）
        识别到的全部文字（灰色小字，中文模式下能看到中文）
        标准答案 / 参照答案
        复位按钮
    """

    def __init__(self, idx, name, on_reset, parent=None):
        super().__init__(parent)
        self.idx = idx                                   # 画面序号

        # 标题
        self.title = QLabel(name)
        self.title.setAlignment(Qt.AlignCenter)
        self.title.setStyleSheet("color:#37474f;font-weight:bold;font-size:15px;")

        # 图像显示区（黑底，等宽高比缩放）
        self.image_label = QLabel("等待画面…")
        self.image_label.setAlignment(Qt.AlignCenter)
        self.image_label.setMinimumSize(360, 300)
        self.image_label.setStyleSheet(
            "background:#101418;color:#78909c;border:2px solid #cfd8dc;font-size:14px;"
        )
        self.image_label.setScaledContents(False)

        # 识别结果框（大字号、居中、只读）
        self.result_edit = QLineEdit()
        self.result_edit.setReadOnly(True)
        self.result_edit.setAlignment(Qt.AlignCenter)
        self.result_edit.setFont(QFont("微软雅黑", 20, QFont.Bold))
        self.result_edit.setFixedHeight(48)
        self.result_edit.setMaximumWidth(260)

        # 识别到的全部文字（中文模型时会显示中文，如“滤清器”“复位”）
        self.text_label = QLabel("")
        self.text_label.setAlignment(Qt.AlignCenter)
        self.text_label.setWordWrap(True)
        self.text_label.setStyleSheet("color:#8d6e63;font-size:12px;")

        # 标准答案 / 参照答案
        self.std_label = QLabel("标准答案：--")
        self.std_label.setAlignment(Qt.AlignCenter)
        self.std_label.setStyleSheet("color:#607d8b;font-size:13px;")

        # 复位按钮（回调里带自己的序号，主窗口统一处理）
        self.reset_btn = QPushButton("复位")
        self.reset_btn.setFixedSize(120, 40)
        self.reset_btn.clicked.connect(lambda: on_reset(idx))

        # 结果框左右留白，让它居中
        top = QHBoxLayout()
        top.addStretch(1)
        top.addWidget(self.result_edit)
        top.addStretch(1)

        # 复位按钮居中
        mid = QHBoxLayout()
        mid.addStretch(1)
        mid.addWidget(self.reset_btn)
        mid.addStretch(1)

        # 整体竖向排布，图像区占剩余空间（权重 1）
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(10)
        layout.addWidget(self.title)
        layout.addWidget(self.image_label, 1)
        layout.addLayout(top)
        layout.addWidget(self.text_label)
        layout.addWidget(self.std_label)
        layout.addLayout(mid)

    def show_frame(self, image):
        """
        把一帧 BGR 图像显示到标签上。

        先缩小到宽 640 再显示（界面不需要 1920 大图，省 CPU），
        再转成 QImage/QPixmap，按标签大小等比例缩放。
        """
        if image is None:
            return
        h, w = image.shape[:2]
        max_w = 640
        if w > max_w:
            scale = max_w / float(w)
            image = cv2.resize(image, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
            h, w = image.shape[:2]
        # QImage 直接引用 numpy 内存，必须 copy()，否则 numpy 数组释放后会花屏
        qimg = QImage(image.data, w, h, 3 * w, QImage.Format_BGR888).copy()
        pix = QPixmap.fromImage(qimg).scaled(
            self.image_label.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation
        )
        self.image_label.setPixmap(pix)

    def set_result(self, code):
        """设置识别结果框的内容。"""
        self.result_edit.setText(code or "")

    def set_std(self, std, prefix="标准答案"):
        """
        设置标准答案文字。画面三显示的是“参照答案”（画面一、二的标准答案），
        所以 prefix 可以改成“参照答案”。
        """
        self.std_label.setText("%s：%s" % (prefix, std or "--"))

    def set_texts(self, texts):
        """显示这次 OCR 识别到的全部文字（中文模式下就是中文）。"""
        self.text_label.setText(" | ".join(texts) if texts else "")

    def set_alarm(self, alarmed):
        """报警时把图像边框和结果框标红，复位后恢复原样。"""
        if alarmed:
            self.image_label.setStyleSheet(
                "background:#101418;border:3px solid #e53935;font-size:14px;"
            )
            self.result_edit.setStyleSheet(
                "background:#ffebee;color:#c62828;border:2px solid #e53935;border-radius:4px;"
            )
        else:
            self.image_label.setStyleSheet(
                "background:#101418;color:#78909c;border:2px solid #cfd8dc;font-size:14px;"
            )
            self.result_edit.setStyleSheet("")


class AlarmDialog(QDialog):
    """
    报警信息弹窗：一个表格，列出每次报警的时间、画面、标准答案、识别结果、截图路径。
    """

    def __init__(self, records, parent=None):
        super().__init__(parent)
        self.setWindowTitle("报警信息")
        self.resize(820, 420)

        self.table = QTableWidget(0, 5)                     # 5 列
        self.table.setHorizontalHeaderLabels(["时间", "画面", "标准答案", "识别结果", "截图"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)   # 列宽铺满
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)                   # 不允许编辑

        clear_btn = QPushButton("清空列表显示")     # 只清空表格显示，不清空内存里的记录
        close_btn = QPushButton("关闭")
        clear_btn.clicked.connect(self.table.clearContents)
        close_btn.clicked.connect(self.accept)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        bottom.addWidget(clear_btn)
        bottom.addWidget(close_btn)

        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addLayout(bottom)

        self.reload(records)

    def reload(self, records):
        """把记录列表（list[dict]）填进表格，最新的排在最上面。"""
        self.table.setRowCount(0)
        for rec in reversed(records):
            row = self.table.rowCount()
            self.table.insertRow(row)
            for col, key in enumerate(["time", "station", "std", "code", "snapshot"]):
                self.table.setItem(row, col, QTableWidgetItem(str(rec.get(key, ""))))


# ===========================================================================
#                              六、主窗口
# ===========================================================================
class MainWindow(QWidget):
    """
    主窗口：三个画面 + 底部“关闭 / 报警信息” + 右上角“识别语言”。

    职责：
        1. 建好界面、建好三个 StationState；
        2. 启动三个采集线程（真相机或演示图片）+ 一个 OCR 线程；
        3. 收到 OCR 结果后做投票、算标准答案、判断混料、触发报警；
        4. 定时刷新画面，处理“复位”“关闭”“报警信息”“切换语言”。
    """

    def __init__(self, demo_images=None, serial_enabled=True, lang=OCR_LANG):
        """
        参数：
            demo_images      None = 用真实相机；否则是三个图片文件名，走演示模式
            serial_enabled   是否打开串口报警器（False 时只做界面报警）
            lang             识别语言：'en' / 'ch'
        """
        super().__init__()
        self.setWindowTitle("汽车零件混料检测 - 三工位")
        self.resize(1500, 900)

        # 三个画面的状态（相机线程写、OCR 线程读、主线程判定）
        self.stations = [StationState(i, CAMERA_NAMES[i]) for i in range(3)]

        # 给每个画面装一个“三进一”计数器：每识别 3 次，才结算一次当前结果
        for station in self.stations:
            station.settle = self._make_settle_trigger(station)

        # 串口报警器（打不开会自动降级成“仅界面报警”）
        self.alarm = AlarmDevice(port=SERIAL_PORT, enabled=serial_enabled)

        # 报警记录列表，每条是 dict：time/station/std/code/snapshot
        self.alarm_records = []

        # 每个画面“上次显示过的帧序号”，避免重复刷新同一帧
        self._last_shown = {}

        # 所有后台线程，关闭时要一个个停
        self._threads = []

        # 三个画面的界面控件
        self.station_widgets = [
            StationWidget(i, CAMERA_NAMES[i], self.reset_station) for i in range(3)
        ]

        # ---------------- 顶部状态栏 + 语言选择 ----------------
        top_bar = QHBoxLayout()
        self.status_label = QLabel()
        self.status_label.setStyleSheet("color:#455a64;font-size:13px;")
        top_bar.addWidget(self.status_label)
        top_bar.addStretch(1)

        self.lang_box = QComboBox()
        self.lang_box.addItems(["英文编码（快）", "中英混排（含中文）"])
        self.lang_box.setCurrentIndex(1 if lang == "ch" else 0)
        self.lang_box.setFixedWidth(180)
        self.lang_box.currentIndexChanged.connect(self.change_lang)
        top_bar.addWidget(QLabel("识别语言："))
        top_bar.addWidget(self.lang_box)

        # ---------------- 三个画面横排 ----------------
        cols = QHBoxLayout()
        cols.setSpacing(6)
        for widget in self.station_widgets:
            cols.addWidget(widget, 1)

        # ---------------- 底部按钮 ----------------
        self.close_btn = QPushButton("关闭")
        self.close_btn.setFixedSize(160, 46)
        self.close_btn.clicked.connect(self.on_close_clicked)
        self.alarm_btn = QPushButton("报警信息")
        self.alarm_btn.setFixedSize(160, 46)
        self.alarm_btn.clicked.connect(self.show_alarm_info)

        bottom = QHBoxLayout()
        bottom.addStretch(2)
        bottom.addWidget(self.close_btn)
        bottom.addStretch(1)
        bottom.addWidget(self.alarm_btn)
        bottom.addStretch(2)

        # ---------------- 整体布局 ----------------
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 14)
        layout.addLayout(top_bar)
        layout.addLayout(cols, 1)     # 画面区占满剩余高度
        layout.addLayout(bottom)

        # ---------------- 顶部状态文字 ----------------
        if self.alarm.enabled:
            serial_state = "串口 %s 已连接" % SERIAL_PORT
        else:
            serial_state = "串口未连接（仅界面报警）"
        self.status_label.setText(
            "相机：%s    采集：%d 帧/秒    串口：%s    OCR：加载中…"
            % ("演示图片" if demo_images else "、".join(CAMERA_IPS), CAPTURE_FPS, serial_state)
        )

        # ---------------- 加载 OCR 模型（第一次会慢几秒） ----------------
        self.engine = OcrEngine(lang=lang)
        self.status_label.setText(
            self.status_label.text().replace(
                "OCR：加载中…", "OCR：已就绪（%s）" % ("中文" if lang == "ch" else "英文")
            )
        )
        # 记住状态栏里 OCR 之前的部分，切换语言时只改后面
        self._status_head = self.status_label.text().split("    OCR：")[0]

        # ---------------- 启动三个采集线程 ----------------
        for idx in range(3):
            if demo_images:
                path = IMAGE_DIR / demo_images[idx]
                thread = DemoThread(idx, path, self.stations[idx])
            else:
                thread = CameraThread(idx, CAMERA_IPS[idx], self.stations[idx])
            thread.frame_ready.connect(self._on_frame_ready)
            thread.error.connect(self._on_thread_error)
            thread.start()
            self._threads.append(thread)

        # ---------------- 启动 OCR 线程 ----------------
        self.ocr_worker = OcrWorker(self.stations, self.engine)
        self.ocr_worker.result.connect(self.on_ocr_result)
        self.ocr_worker.error.connect(lambda msg: print("[OCR]", msg))
        self.ocr_worker.start()
        self._threads.append(self.ocr_worker)

        # ---------------- 界面刷新定时器（30 帧/秒） ----------------
        self.repaint_timer = QTimer(self)
        self.repaint_timer.timeout.connect(self.refresh_frames)
        self.repaint_timer.start(33)

        # 真相机模式下，过 8 秒还没画面就提示用户怎么办（没连相机时最常见）
        if not demo_images:
            QTimer.singleShot(8000, self._warn_if_no_camera)

    def _warn_if_no_camera(self):
        """
        启动 8 秒后检查：三个画面是不是都还没有图像。
        都没有，说明相机没连上（或 IP 不对），弹窗告诉用户下一步该怎么做。
        """
        for station in self.stations:
            with station.lock:
                if station.frame is not None:
                    return          # 至少有一路有画面，不打扰
        QMessageBox.information(
            self,
            "没有画面",
            "三个相机都没取到图。\n\n"
            "1) 先确认相机通电、网线接好，CAMERA_IPS 里的 IP 和相机一致；\n"
            "2) 只想看界面和识别效果的话，关掉程序，用演示模式跑：\n"
            "   .venv\\Scripts\\python.exe main3_三工位主界面.py --demo --no-serial",
        )

    # ------------------------------------------------------------------
    #                        线程回调 / 界面刷新
    # ------------------------------------------------------------------
    def _on_frame_ready(self, idx):
        """采集线程来了新帧。这里不做重绘，统一交给定时器，避免高频重绘。"""
        pass

    def _on_thread_error(self, idx, message):
        """线程出错：打印到控制台，并在状态栏后面追加提示。"""
        print("[线程]", message)
        self.status_label.setText("%s    | %s" % (self.status_label.text(), message))

    def refresh_frames(self):
        """定时器回调：把三个画面最新的帧画到界面上（同一帧只画一次）。"""
        for station in self.stations:
            with station.lock:
                image, seq = station.frame, station.frame_seq
            if image is None or self._last_shown.get(station.idx) == seq:
                continue
            self._last_shown[station.idx] = seq
            self.station_widgets[station.idx].show_frame(image)

    # ------------------------------------------------------------------
    #                    核心：一次 OCR 结果的处理
    # ------------------------------------------------------------------
    def on_ocr_result(self, idx, code, score, texts):
        """
        每收到一次 OCR 结果都会进来，但这里只做两件事：
            1. 更新界面上“识别到的文字”；
            2. 把结果记进投票队列，然后调用 station.settle()。

        station.settle() 是用老师的「三进一」装饰器包出来的计数器：
        每 3 次调用才会真正执行一次 settle_station() 去结算当前结果，
        跟《金寨逻辑》“每个画面每 OCR 识别三次数据，作为当前的结果”一致。
        """
        station = self.stations[idx]
        widget = self.station_widgets[idx]

        widget.set_texts(texts or [])          # 先在界面上显示这次识别到的文字
        station.votes.append(code or None)     # 没识别到编码就记 None（参与投票的空票）
        station.ocr_calls += 1                 # 累计识别次数
        station.settle()                       # 三进一：每 3 次识别才结算一次

    def _make_settle_trigger(self, station):
        """
        给某个画面生成“三进一”计数器。

        用的是老师的装饰器（decorator_三进一.py 里的 execute_after_n_calls）：
        被它包住的 count_one_call() 每调用 VOTE_N 次，就执行一次 lambda 里的结算函数。
        """
        @execute_after_n_calls(VOTE_N, lambda: self.settle_station(station))
        def count_one_call():
            """每来一次 OCR 结果调用一次，本身不做事，只负责计数。"""
            return None

        return count_one_call

    def settle_station(self, station):
        """
        结算一个画面的“当前结果”（每 3 次识别才执行一次）：

            1. 用最近 3 次识别结果投票，至少 2 次一致才算“当前结果”；
            2. 当前结果记进 10 秒窗口，算出该画面的标准答案；
            3. 画面一/二跟自己的标准答案比，画面三跟画面一、二的标准答案比；
            4. 不一致就累计次数，连续 MISMATCH_HITS 次就报警。
        """
        widget = self.station_widgets[station.idx]
        idx = station.idx
        now = time.time()

        values = [v for v in station.votes if v]
        if not values:
            widget.set_result("")
            return

        # 投票：按归一化写法统计（忽略 O/0、I/1），避免“VO-88 / V0-88”互相打架
        key_now, count = Counter(canon_code(v) for v in values).most_common(1)[0]
        if count < VOTE_MIN:
            return                             # 票数还不够，先不更新界面
        # 从一致的那几次里挑一个出现最多的原始写法来显示
        code_now = Counter(v for v in values if canon_code(v) == key_now).most_common(1)[0][0]

        # 当前结果进 10 秒窗口，过期的扔掉。
        # 注意这里额外保证“至少留 STD_MIN_SAMPLES 条”：CPU 上识别慢的时候，
        # 两次结算可能间隔 8~9 秒，如果只按时间剪，3 条永远凑不齐、标准答案算不出来。
        station.current = code_now
        station.history.append((now, code_now))
        while (
            len(station.history) > STD_MIN_SAMPLES
            and now - station.history[0][0] > WINDOW_SECONDS
        ):
            station.history.popleft()

        # 算标准答案：窗口里的众数（至少 STD_MIN_SAMPLES 个样本才算数）
        std, std_key = None, None
        if len(station.history) >= STD_MIN_SAMPLES:
            std_key = Counter(canon_code(c) for _, c in station.history).most_common(1)[0][0]
            std = Counter(
                c for _, c in station.history if canon_code(c) == std_key
            ).most_common(1)[0][0]
        station.std = std
        station.std_key = std_key

        # 更新界面：结果、标准答案（画面三显示“参照答案”）
        widget.set_result(code_now)
        if idx == 2:
            refs = sorted({s for s in (self.stations[0].std, self.stations[1].std) if s})
            widget.set_std(" / ".join(refs) if refs else None, prefix="参照答案")
        else:
            widget.set_std(std)

        # 判断是否混料（按归一化写法比较）
        if idx in (0, 1):
            # 画面一、画面二：跟自己 10 秒内的标准答案比
            is_mismatch = (std_key is not None) and (key_now != std_key)
        else:
            # 画面三：只要落在一、二画面的标准答案里就不算混料
            ref_keys = {self.stations[0].std_key, self.stations[1].std_key}
            ref_keys.discard(None)
            is_mismatch = bool(ref_keys) and (key_now not in ref_keys)

        if is_mismatch:
            station.mismatch += 1
            if station.mismatch >= MISMATCH_HITS and not station.alarmed:
                self.trigger_alarm(station, std, code_now)
        else:
            # 恢复正常：清零计数、允许下次再报
            station.mismatch = 0
            station.alarmed = False
            widget.set_alarm(False)

    # ------------------------------------------------------------------
    #                            报警处理
    # ------------------------------------------------------------------
    def trigger_alarm(self, station, std, code_now):
        """
        触发一次报警：
            1. 画面标红；
            2. 抓当前帧存进 报警截图/；
            3. 记一条报警记录（时间、画面、标准答案、识别结果、截图）；
            4. 串口发“闪光+声音”，2.5 秒后自动关闭。
        """
        station.alarmed = True
        self.station_widgets[station.idx].set_alarm(True)

        # 画面三是拿画面一、画面二的标准答案做参照，报警记录里写参照值
        if station.idx == 2:
            refs = [s for s in (self.stations[0].std, self.stations[1].std) if s]
            std_text = " / ".join(refs) if refs else "--"
        else:
            std_text = std or "--"

        snapshot = self.save_snapshot(station)      # 抓图
        record = {
            "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "station": station.name,
            "std": std_text,
            "code": code_now,
            "snapshot": snapshot,
        }
        self.alarm_records.append(record)
        print("[报警] %s 标准答案=%s 识别=%s" % (station.name, record["std"], code_now))

        self.alarm.beep_on()                        # 声光报警开始响
        QTimer.singleShot(2500, self.alarm.beep_off)  # 2.5 秒后自动关（不阻塞界面）

    def save_snapshot(self, station):
        """把该画面当前这一帧存成 JPG，返回文件路径（失败返回空字符串）。"""
        with station.lock:
            image = None if station.frame is None else station.frame.copy()
        if image is None:
            return ""
        SNAP_DIR.mkdir(parents=True, exist_ok=True)
        # 文件名：画面一_20261114_101500.jpg
        path = SNAP_DIR / ("%s_%s.jpg" % (station.name, datetime.now().strftime("%Y%m%d_%H%M%S")))
        ok, buf = cv2.imencode(".jpg", image)
        if ok:
            buf.tofile(str(path))     # tofile 支持中文路径
            return str(path)
        return ""

    # ------------------------------------------------------------------
    #                          复位 / 切语言
    # ------------------------------------------------------------------
    def reset_station(self, idx):
        """
        复位某个画面：清空投票、标准答案窗口、报警状态，界面恢复初始样子。
        现场处理完一次混料后点这个按钮重新开始统计。
        """
        station = self.stations[idx]
        with station.lock:
            station.votes.clear()
            station.history.clear()
            station.current = None
            station.std = None
            station.std_key = None
            station.mismatch = 0
            station.alarmed = False
            station.ocr_calls = 0
        # 老师“三进一”装饰器的计数器也要清零，否则复位后第一次识别可能立刻结算
        try:
            if station.settle is not None:
                station.settle.count = 0
        except Exception:
            pass

        widget = self.station_widgets[idx]
        widget.set_result("")
        widget.set_texts([])
        if idx == 2:
            widget.set_std(None, prefix="参照答案")
        else:
            widget.set_std(None)
        widget.set_alarm(False)

    def change_lang(self, index):
        """
        切换识别语言：0 = 英文模型，1 = 中文模型。
        模型不一样，要重建 PaddleOCR，期间界面会显示等待光标。
        切换后三个画面的统计全部复位，避免拿英文模型的结果跟中文模型比。
        """
        lang = "en" if index == 0 else "ch"
        if lang == getattr(self.engine, "lang", None):
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            self.engine.load(lang)
        except Exception as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(
                self, "模型加载失败",
                "%s\n\n先运行 python prepare_models_下载模型.py 把中英文模型下载到 D:\\paddle_models。" % e,
            )
            return
        QApplication.restoreOverrideCursor()

        self.status_label.setText(
            "%s    OCR：已就绪（%s）" % (self._status_head, "中文" if lang == "ch" else "英文")
        )
        for station in self.stations:
            self.reset_station(station.idx)

    def show_alarm_info(self):
        """弹出报警信息列表。"""
        AlarmDialog(self.alarm_records, self).exec_()

    # ------------------------------------------------------------------
    #                            关闭程序
    # ------------------------------------------------------------------
    def on_close_clicked(self):
        """点“关闭”按钮：先收拾线程和串口，再关窗口。"""
        self.shutdown()
        self.close()

    def shutdown(self):
        """停止定时器、停掉所有线程（最多等 2 秒）、关掉报警器。可以被调用多次。"""
        self.repaint_timer.stop()
        for thread in self._threads:                 # 先请求停止
            try:
                if hasattr(thread, "stop"):
                    thread.stop()
            except Exception:
                pass
        for thread in self._threads:                 # 再等它们退出
            try:
                thread.wait(2000)
            except Exception:
                pass
        try:
            self.alarm.beep_off()                    # 关掉还在响的报警器
            self.alarm.close()
        except Exception:
            pass

    def closeEvent(self, event):
        """点窗口右上角 × 关闭时，也要收拾线程。"""
        self.shutdown()
        event.accept()


# ===========================================================================
#                          七、命令行入口
# ===========================================================================
def parse_args(argv=None):
    """定义命令行参数。"""
    parser = argparse.ArgumentParser(description="汽车零件混料检测界面")
    parser.add_argument("--demo", action="store_true", help="无相机演示模式（播放示例图片）")
    parser.add_argument(
        "--demo-images",
        default=",".join(DEMO_IMAGES),
        help="演示模式下三个画面用的图片文件名，逗号分隔",
    )
    parser.add_argument("--no-serial", action="store_true", help="不打开串口，只做界面报警")
    parser.add_argument("--port", default=SERIAL_PORT, help="报警器串口号，默认 %s" % SERIAL_PORT)
    parser.add_argument(
        "--lang", choices=["en", "ch"], default=OCR_LANG,
        help="识别语言：en=英文编码，ch=中英混排（可识别中文）",
    )
    return parser.parse_args(argv)


def main():
    """程序入口：解析参数 → 建 QApplication → 建主窗口 → 进事件循环。"""
    args = parse_args()

    global SERIAL_PORT          # 允许用 --port 覆盖全局串口号
    SERIAL_PORT = args.port

    app = QApplication(sys.argv)

    demo_images = None
    if args.demo:
        demo_images = [name.strip() for name in args.demo_images.split(",") if name.strip()]
        if len(demo_images) != 3:
            QMessageBox.critical(None, "参数错误", "--demo-images 需要恰好 3 个文件名")
            return 2

    window = MainWindow(
        demo_images=demo_images, serial_enabled=not args.no_serial, lang=args.lang
    )
    window.show()
    print(
        "界面已启动。没有相机就加 --demo 用示例图片演示；没接报警器加 --no-serial。",
        flush=True,
    )
    return app.exec_()          # 进入 Qt 事件循环，直到窗口关闭


if __name__ == "__main__":
    sys.exit(main())
