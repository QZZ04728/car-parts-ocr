# -*- coding: utf-8 -*-
"""
老师的「正则判断」片段（2.正则判断.py）——整理成可复用的模块

老师原来的逻辑：
    1. 把 OCR 识别出来的一整行文字按空格切开；
    2. 用两条正则判断每一段是不是“编码”：
         - 正则 1：同时含字母和数字，总长度 2~8，允许中间有横线（如 VO-64、s4967xl、v0-4985）
         - 正则 2：4~7 位纯数字（如 45825，用来认批号）
    3. 命中的段收进列表返回。

我在老师代码基础上只做了三件事：
    1. 加了详细注释和 docstring；
    2. 把「是否接受纯数字」做成参数 allow_pure_digits（流水线上包装还印着批号、邮编，
       纯数字容易误认成编码，默认开着是和老师代码一致，现场误报多就关掉）；
    3. 加了一个 __main__ 演示，跑出来跟老师截图里的结果一样。

用法：
    from regex_filter_正则筛选 import process_string, is_code_like

    process_string("Aceite p04476")      -> ["p04476"]
    process_string("shfsf v0-4985")      -> ["v0-4985"]
    is_code_like("s4967xl")              -> True
    is_code_like("sdighsg")              -> False
"""

import re

# 正则 1：必须同时有字母和数字，允许横线，整体 2~8 位
#   ^(?=.*[a-zA-Z])   后面任意位置得有字母
#   (?=.*\d)          后面任意位置得有数字
#   [a-zA-Z\d\-]{2,8} 全部字符只能是字母/数字/横线，长度 2~8
#   $                 到这里结束
PATTERN_ALPHANUMERIC = re.compile(r"^(?=.*[a-zA-Z])(?=.*\d)[a-zA-Z\d\-]{2,8}$")

# 正则 2：4~7 位纯数字（批号之类）
PATTERN_PURE_DIGITS = re.compile(r"^\d{4,7}$")


def is_code_like(text, allow_pure_digits=True):
    """
    判断一段文字像不像零件编码。

    参数：
        text                要判断的文字（可以带空格，会先按空格切开逐段判断）
        allow_pure_digits   True  = 4~7 位纯数字也算（老师原逻辑）
                            False = 只认“字母+数字”的编码，纯数字不要
    返回：
        True / False
    """
    for part in str(text or "").split():
        part = part.strip()
        if not part:
            continue
        if PATTERN_ALPHANUMERIC.match(part):
            return True
        if allow_pure_digits and PATTERN_PURE_DIGITS.match(part):
            return True
    return False


def process_string(input_string, allow_pure_digits=True):
    """
    老师原来的 process_string：把一行 OCR 文字按空格切开，挑出所有像编码的段。

    例：
        "Aceite p04476"   -> ["p04476"]
        "shfsf v0-4985"   -> ["v0-4985"]
        "1234568956"      -> []          （10 位纯数字，超过 7 位）
        "sdighsg"         -> []          （纯字母，没有数字）
    """
    result = []
    # 用空格切分字符串（多个空格也只会切一次，split() 不带参数就是按任意空白切）
    parts = input_string.split()
    # 遍历每个切分后的部分
    for part in parts:
        # 检查是不是“字母+数字”或者（允许时）4~7 位纯数字
        if PATTERN_ALPHANUMERIC.match(part) or (
            allow_pure_digits and PATTERN_PURE_DIGITS.match(part)
        ):
            result.append(part)
    return result


if __name__ == "__main__":
    # 老师演示用例，跑一遍看结果对不对
    a = "Aceite p04476"
    b = "sdighsg"
    c = "s4967xl"
    d = "v0-4985"
    e = "shfsf v0-4985"
    f = "123"
    g = "1234568956"
    h = "45825"

    ylist = []
    llist = [a, b, c, d, e, f, g, h]
    for i in llist:
        ma = process_string(i)
        ylist.extend(ma)
        print("%-20s -> %s" % (i, ma))
    print("\n全部命中：", ylist)
    print("预期     ： ['p04476', 's4967xl', 'v0-4985', 'v0-4985', '45825']")
    print("\n关掉纯数字后：", process_string("45825", allow_pure_digits=False))
