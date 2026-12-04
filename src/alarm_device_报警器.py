# -*- coding: utf-8 -*-
"""
声光报警器（串口）控制模块

硬件：通过 USB 转串口接的声光报警器，指令为十六进制字符串（与 jingbao.py 中一致）。
用法：
    dev = AlarmDevice(port="COM8")
    dev.beep_on()            # 触发闪光 + 声音
    dev.beep_off()           # 关闭声光
    dev.close()

串口打不开时不会抛异常，只是 enabled=False，界面上会提示“仅界面报警”，
方便在没有接报警器的电脑上调试。
"""

import logging
import time

# 十六进制指令（与老师给的 jingbao.py 完全一致）
LIGHT_BUZZ1 = "0110001A000101CE18"       # 闪光 + 声音1
LIGHT_BUZZ2 = "0110001A0001040E1B"       # 闪光 + 声音2
LIGHT = "0110001A0001028E19"             # 仅闪光
BUZZ1 = "0110001A0001034FD9"             # 仅声音1
BUZZ2 = "0110001A000105CFDB"             # 仅声音2
BUZZ_CMD_CLOSE = "0110001A0001000FD8"    # 关闭声音和闪光

log = logging.getLogger(__name__)


class AlarmDevice:
    """串口声光报警器，失败自动降级为“无硬件模式”。"""

    def __init__(self, port="COM8", baudrate=9600, enabled=True):
        self.port = port
        self.enabled = False
        self.ser = None
        self.last_error = ""
        if not enabled:
            self.last_error = "已手动关闭串口"
            return
        try:
            import serial  # pyserial
            self.ser = serial.Serial(port, baudrate=baudrate, timeout=0.5)
            self.enabled = True
            log.info("串口 %s 打开成功", port)
        except Exception as e:  # 没有硬件 / 串口被占用 / 没装 pyserial
            self.last_error = str(e)
            log.warning("串口 %s 打开失败，进入仅界面报警模式：%s", port, e)
            self.ser = None

    # ------------------------------------------------------------------
    def send(self, cmd):
        """发送一条十六进制指令。"""
        if not self.enabled or self.ser is None:
            log.info("[模拟] 发送指令 %s", cmd)
            return False
        try:
            self.ser.write(bytes.fromhex(cmd))
            return True
        except Exception as e:
            self.last_error = str(e)
            log.error("串口发送失败：%s", e)
            return False

    def beep_on(self, cmd=LIGHT_BUZZ1):
        """触发声光报警（一直响，直到 beep_off）。"""
        return self.send(cmd)

    def beep_off(self):
        return self.send(BUZZ_CMD_CLOSE)

    def beep(self, seconds=2.0, cmd=LIGHT_BUZZ1):
        """阻塞式响 seconds 秒（脚本里用，界面里请用 beep_on/beep_off）。"""
        self.beep_on(cmd)
        time.sleep(seconds)
        self.beep_off()

    def close(self):
        try:
            if self.ser is not None:
                self.ser.close()
        except Exception:
            pass
        finally:
            self.ser = None
            self.enabled = False
