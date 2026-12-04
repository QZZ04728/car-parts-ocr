# -*- coding: utf-8 -*-
"""
老师的「三进一」装饰器片段（3.三进一.py）——整理成可复用的模块

老师的意思：被装饰的函数每被调用 n 次，就额外执行一次动作（w2set）。
名字“三进一”就是“每三次调用触发一次”。

在咱们这条流水线里它的用处：
    OCR 每秒都会出一个结果，但“当前结果”是每 3 次识别才结算一次
    （对应《金寨逻辑》：每个画面每 OCR 识别三次数据，作为当前的结果）。
    所以 MainWindow 里用 execute_after_n_calls(3, 结算函数) 包了一层计数器。

用法：
    def beep():
        print("叮")

    @execute_after_n_calls(3, beep)
    def read_once():
        print("识别一次")

    read_once()   # 识别一次
    read_once()   # 识别一次
    read_once()   # 识别一次 + 叮     ← 第 3 次触发 beep
"""

import functools


def execute_after_n_calls(n, action):
    """
    装饰器工厂：每调用 n 次被装饰函数，就执行一次 action。

    参数：
        n       每多少次触发一次（比如 3）
        action  要执行的动作（一个无参函数）
    返回：
        装饰器
    """

    def decorator(func):
        def wrapper(*args, **kwargs):
            wrapper.count += 1                  # 累计被调用次数
            result = func(*args, **kwargs)      # 先执行原来的函数
            if wrapper.count % n == 0:          # 每满 n 次
                action()                        # 触发一次附加动作
            return result

        wrapper.count = 0                       # 计数器挂在 wrapper 上，闭包里能改
        return functools.wraps(func)(wrapper)   # 保留原函数的名字/文档，方便调试

    return decorator


if __name__ == "__main__":
    # 老师的演示：aa 每调用 3 次，打印一次 b
    def bb():
        print("b")

    @execute_after_n_calls(3, bb)
    def aa():
        print("a")

    for i in range(1, 7):
        print("第 %d 次调用：" % i, end="")
        aa()
