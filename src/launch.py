# -*- coding: utf-8 -*-
"""
启动器（给 .bat 双击用的，故意用纯英文文件名）

为什么要这个文件？
    在 .bat 里写中文文件名（比如 live_camera_实时检测.py）会踩编码坑：
    cmd 按系统代码页读批处理，Python 又按另一种编码拿参数，名字一变乱码就
    “can't open file ... ʵʱ���.py”。所以 .bat 里只写 ASCII 的 launch.py，
    具体去跑哪个中文名脚本，由这个文件用 Python 自己（Unicode 正常）去查找。

用法：
    python launch.py menu          # 打开菜单
    python launch.py live [参数]    # 实时检测（中文模型）
    python launch.py live-en       # 实时检测（英文模型）
    python launch.py demo          # 三工位界面（演示模式）
    python launch.py demo-real     # 三工位界面（真机模式）
    python launch.py ocr-test      # OCR 识别测试
    python launch.py models        # 下载 / 检查模型
    python launch.py draw          # 画框写字示例
"""

import glob
import os
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))


def find_script(prefix):
    """
    按文件名前缀找项目里的脚本（避开中文文件名在 cmd 里的编码问题）。

    项目按老师那样分了文件夹（1_实时检测、2_三工位界面、3_OCR测试、4_老师片段、5_相机SDK），
    所以先在根目录找，再到各个子文件夹里找。
    """
    patterns = [
        os.path.join(BASE, prefix + "*.py"),          # 根目录（比如 prepare_models_下载模型.py）
        os.path.join(BASE, "*", prefix + "*.py"),     # 各分类文件夹
    ]
    matches = []
    for pattern in patterns:
        matches.extend(glob.glob(pattern))
    if not matches:
        raise SystemExit("找不到以 %s 开头的脚本，检查文件是不是被改名了" % prefix)
    return sorted(matches)[0]


def run(prefix, extra_args=None):
    """用当前 Python 去跑找到的脚本，参数原样传过去。"""
    script = find_script(prefix)
    cmd = [sys.executable, script] + list(extra_args or [])
    print("运行：%s\n" % os.path.basename(script))
    return subprocess.call(cmd, cwd=BASE)


def menu_target():
    """选项 3：让用户输入要比对的编码，再去开实时检测。"""
    target = input("要比对的编码（例如 VO-64，直接回车用默认 VO-64）：").strip() or "VO-64"
    return run("live_camera_", ["--lang", "ch", "--target", target])


MENU = [
    ("1", "实时检测（拿东西对着摄像头，中文模型）", lambda: run("live_camera_", ["--lang", "ch"])),
    ("2", "实时检测（英文模型，速度快）", lambda: run("live_camera_", ["--lang", "en"])),
    ("3", "实时检测 + 比对编码", menu_target),
    ("4", "三工位界面（演示模式，用示例图片）", lambda: run("main3_", ["--demo", "--no-serial"])),
    ("5", "三工位界面（真机模式，要接三个海康相机）", lambda: run("main3_", ["--no-serial"])),
    ("6", "OCR 识别测试（批量跑示例图片）", lambda: run("test_ocr_")),
    ("7", "下载 / 检查 OCR 模型", lambda: run("prepare_models_")),
    ("8", "画框写字示例", lambda: run("ocr_draw_", ["--lang", "ch", "前端界面1.png"])),
    ("9", "颜色检测（黄色 / 牛皮纸箱占比）", lambda: run("yellow_color_", [])),
]


def menu():
    """主菜单：输入序号跑对应功能，跑完回菜单。"""
    while True:
        print("\n" + "=" * 52)
        print("        汽车零件检测   启动菜单")
        print("=" * 52)
        for key, text, _ in MENU:
            print("   %s. %s" % (key, text))
        print("   0. 退出")
        print("=" * 52)
        choice = input("请输入序号后回车：").strip()

        if choice == "0":
            return 0
        for key, _, action in MENU:
            if choice == key:
                try:
                    action()
                except SystemExit as e:
                    print(e)
                except Exception as e:
                    print("运行出错：%s" % e)
                input("\n按回车回到菜单…")
                break
        else:
            print("没有这个序号：%s" % choice)


def main():
    if len(sys.argv) < 2:
        return menu()

    command = sys.argv[1]
    extra = sys.argv[2:]

    if command == "menu":
        return menu()
    if command == "live":
        return run("live_camera_", extra or ["--lang", "ch"])
    if command == "live-en":
        return run("live_camera_", extra or ["--lang", "en"])
    if command == "demo":
        return run("main3_", extra or ["--demo", "--no-serial"])
    if command == "demo-real":
        return run("main3_", extra or ["--no-serial"])
    if command == "ocr-test":
        return run("test_ocr_")
    if command == "models":
        return run("prepare_models_")
    if command == "draw":
        return run("ocr_draw_", extra or ["--lang", "ch", "前端界面1.png"])
    if command == "color":
        return run("yellow_color_", extra)

    print("不认识的命令：%s" % command)
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
