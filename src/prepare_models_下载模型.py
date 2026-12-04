# -*- coding: utf-8 -*-
"""
一次性准备 OCR 模型：把中英文模型下载到 D:\paddle_models（纯英文路径）。

为什么不能在默认位置？Paddle 的推理引擎是 C++ 写的，打不开含中文的路径
（默认在 C:\\Users\\唐子涵\\.paddleocr，会报 Cannot open file ...inference.pdmodel），
所以这里把模型目录直接指到英文目录，让下载发生在英文路径下。

用法：
    python prepare_models.py          # 中英文都准备
    python prepare_models.py ch       # 只准备中文
"""

import sys
from pathlib import Path

MODELS_DIR = Path(r"D:\paddle_models")

# 每种语言用哪两个模型（与 main3.py 里的 OCR_MODELS 保持一致）
MODELS = {
    "en": ("en_PP-OCRv3_det_infer", "en_PP-OCRv4_rec_infer"),
    "ch": ("ch_PP-OCRv4_det_infer", "ch_PP-OCRv4_rec_infer"),
}
CLS_DIR = "ch_ppocr_mobile_v2.0_cls_infer"


def prepare(lang):
    from paddleocr import PaddleOCR

    det, rec = MODELS[lang]
    print("[%s] 准备模型：%s / %s" % (lang, det, rec))
    # 目录不存在时 PaddleOCR 会自己下载并解压到这个英文目录
    PaddleOCR(
        lang=lang,
        use_angle_cls=False,
        show_log=False,
        det_model_dir=str(MODELS_DIR / det),
        rec_model_dir=str(MODELS_DIR / rec),
        cls_model_dir=str(MODELS_DIR / CLS_DIR),
    )
    print("[%s] 就绪" % lang)


def main():
    langs = sys.argv[1:] or ["en", "ch"]
    for lang in langs:
        if lang not in MODELS:
            print("不支持的语言：%s（可选 en / ch）" % lang)
            return 2
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    for lang in langs:
        prepare(lang)
    print("\n模型目录 %s：" % MODELS_DIR)
    for path in sorted(MODELS_DIR.iterdir()):
        print("  " + path.name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
