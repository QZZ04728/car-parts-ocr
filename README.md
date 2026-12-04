# 汽车零件混料检测 · 三工位 OCR 编码识别

机油滤清器产线的**混料检测**：三台海康工业相机同时看三条产线的纸箱/产品，用 PaddleOCR 读出包装上的
零件编码（`VO-64`、`VO-88`、`S4967XL`…），按产线判定规则算出每个工位的「标准答案」，出现不一致就串口
驱动声光报警、抓图存档、界面标红。

![三工位界面](docs/预览-三工位界面.png)

## 判定逻辑

1. **采集**：三个工位各自 15 帧/秒取流，最新帧加锁写进共享状态；界面定时器统一刷新，避免高频重绘。
2. **识别**：单个 OCR 线程轮流处理三路的新帧（CPU 上单帧 0.5–1 s，三路同时识别会互相抢算力）。
3. **筛选**：OCR 原始结果先过三道过滤——正则（字母+数字 2~8 位）、文字框面积占比、ROI 中心坐标，
   剔除包装上的品名与批号，只留像零件编码的那条。
4. **三进一**：每个工位每 3 次识别投票一次，3 次里至少 2 次一致才认作「当前结果」，过滤偶发错帧。
5. **标准答案**：每个工位取最近 10 秒内出现次数最多的编码（至少 3 个结果）作为该工位的标准答案。
6. **混料判定**：画面一、画面二各自和自己的标准答案比；画面三只要落在画面一/二的标准答案里就不报警，
   否则报警。连续 2 次不一致才触发，避免抖动。
7. **报警**：串口十六进制指令驱动声光报警（2.5 s 后自动关闭），同时抓图存 `报警截图/`、写一条报警记录、
   界面标红；「复位」清空该工位的统计，「报警信息」查看历史。

比较编码时忽略 `O/0`、`I/1` 的差异（中文模型常把 `VO-88` 读成 `V0-88`），避免自相矛盾报警。

## 目录结构

```
car-parts-ocr/
├── src/
│   ├── main3_三工位主界面.py      三工位主程序：采集线程 + OCR 线程 + 判定 + 报警 + 界面
│   ├── live_camera_实时检测.py    单摄像头实时识别（拿东西对着镜头就能测）
│   ├── alarm_device_报警器.py     串口声光报警器封装（失败自动降级为仅界面报警）
│   ├── regex_filter_正则筛选.py   编码正则筛选（把一行 OCR 文字切成候选编码）
│   ├── decorator_三进一.py        「每 N 次调用执行一次」的装饰器计数器
│   ├── ocr_draw_画框写字.py       单张图画框 + 中文写字（PIL 渲染中文）
│   ├── yellow_color_颜色检测.py   黄色/牛皮纸箱面积占比检测
│   ├── test_ocr_识别测试.py       批量跑示例图片看识别结果
│   ├── prepare_models_下载模型.py 下载/检查 PaddleOCR 模型到英文目录
│   ├── launch.py                  启动器（.bat 只调它，中文文件名交给 Python 处理）
│   ├── 启动菜单.bat / start_实时检测.bat
│   └── 汽车零件检测图片/          演示用示例图片
├── docs/                          界面与识别效果截图
└── requirements.txt
```

## 环境

- Windows 10/11 + Python 3.9
- 没有 NVIDIA 显卡也能跑：用 CPU 版 PaddlePaddle（本机 Intel 核显）
- 真机模式额外需要**海康 MVS SDK**（`MvCameraControl_class.py` 等 5 个文件）和接在网口的工业相机

```bat
cd /d <仓库目录>
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Paddle 的推理引擎是 C++ 写的，**读不了含中文的路径**，模型要放在纯英文目录（默认 `D:\paddle_models`）：

```bat
.venv\Scripts\python.exe src\prepare_models_下载模型.py
```

## 运行

```bat
:: 三工位界面，演示模式（不用相机，循环播示例图片）
.venv\Scripts\python.exe src\main3_三工位主界面.py --demo --no-serial

:: 三工位界面，真机模式（三个海康相机 + 声光报警器 COM8）
.venv\Scripts\python.exe src\main3_三工位主界面.py

:: 实时检测：拿东西对着电脑摄像头
.venv\Scripts\python.exe src\live_camera_实时检测.py --lang ch
.venv\Scripts\python.exe src\live_camera_实时检测.py --target VO-64     :: 顺便判断合格/不合格

:: 菜单 / OCR 批量测试 / 颜色检测
.venv\Scripts\python.exe src\launch.py menu
```

也可以直接双击 `src\启动菜单.bat`，按序号选功能（菜单文字由 Python 打印，.bat 里只写 ASCII，
否则中文文件名会被 cmd 按代码页读成乱码）。

## 可调参数

参数都在 `main3_三工位主界面.py` 顶部：

| 参数 | 含义 | 默认 |
| --- | --- | --- |
| `CAMERA_IPS` | 三个海康相机 IP | 169.254.79.254 / .183.69 / .180.69 |
| `CAPTURE_FPS` | 采集帧率 | 15 |
| `VOTE_N` / `VOTE_MIN` | 投票次数 / 最少一致次数 | 3 / 2 |
| `MISMATCH_HITS` | 连续几次不一致报警 | 2 |
| `WINDOW_SECONDS` | 标准答案统计窗口 | 10 秒 |
| `OCR_LANG` | 识别语言（`en` 快 / `ch` 中英混排） | `en` |
| `SERIAL_PORT` | 报警器串口 | COM8 |
| `ALLOW_PURE_DIGITS` | 4~7 位纯数字是否算编码 | False |
| `MODELS_DIR` | 模型目录（必须是英文路径） | `D:\paddle_models` |

## 踩过的坑

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 窗口没出来，退出码 -1073740791（0xC0000409） | Qt 在中文路径下算错插件目录，找不到 `windows` 平台插件 | 启动前把 `QT_QPA_PLATFORM_PLUGIN_PATH` 指到 PyQt5 自带的 `platforms` |
| 双击 .bat 一闪而过 | .bat 里的中文文件名被 cmd 按 GBK 读成乱码 | .bat 只调 `launch.py`，中文交给 Python |
| 中文画不出来 | `cv2.putText` 只支持 ASCII | 转 PIL + 微软雅黑渲染 |
| 纯数字被当成编码 | 包装上的批号/邮编也是数字 | `ALLOW_PURE_DIGITS=False`，只认字母+数字的编码 |
| `Cannot open file ...inference.pdmodel` | Paddle 读不了中文用户目录 | 模型统一放 `D:\paddle_models` |

## 说明

- 仓库只包含本人实现的采集、识别、判定、报警与界面代码；**海康 SDK、Paddle 模型文件、示例视频不随仓库提供**。
- 项目最初来自产线实训（校方给了样例目录结构与若干片段，如正则判断、三进一），本仓库是把这些片段重写为
  可复用模块，并补齐采集、线程、判定、界面、报警、演示模式的完整实现，代码约 2500 行。
