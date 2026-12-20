"""本地 OCR：RapidOCR + ONNX Runtime，模型随依赖打包，离线识别中英文字。

预处理固定为：Lanczos 放大 2 倍 → 灰度 → 增强对比度。
"""
from __future__ import annotations

import re
import threading
from io import BytesIO
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage

from . import layout

try:
    import numpy as np
    import rapidocr
    from rapidocr import RapidOCR
    from PIL import Image, ImageOps
except Exception:  # pragma: no cover
    np = rapidocr = RapidOCR = None
    Image = ImageOps = None

_CJK = r"\u4e00-\u9fff\u3400-\u4dbf"

# 保留设置页原有语言值；PP-OCRv4 中文模型默认可识别中英混排。
LANG_OPTIONS = {
    "中英混合": "chi_sim+eng",
    "仅中文": "chi_sim",
    "仅英文": "eng",
}


def lang_code(display: str) -> str:
    return LANG_OPTIONS.get(display, "chi_sim+eng")


_engine = None
_engine_lock = threading.Lock()


def _model_paths() -> dict[str, Path]:
    root = Path(rapidocr.__file__).resolve().parent / "models"
    return {
        "Det.model_path": root / "ch_PP-OCRv4_det_infer.onnx",
        "Cls.model_path": root / "ch_ppocr_mobile_v2.0_cls_infer.onnx",
        "Rec.model_path": root / "ch_PP-OCRv4_rec_infer.onnx",
    }


def _get_engine():
    global _engine
    if _engine is not None:
        return _engine
    with _engine_lock:
        if _engine is not None:
            return _engine
        if RapidOCR is None or rapidocr is None or np is None:
            raise RuntimeError("未安装 RapidOCR，请执行 pip install rapidocr onnxruntime")
        paths = _model_paths()
        missing = [path.name for path in paths.values() if not path.is_file()]
        if missing:
            raise RuntimeError(f"RapidOCR 本地模型缺失：{', '.join(missing)}")
        try:
            # 显式传入随包模型路径，避免引擎尝试联网下载。
            _engine = RapidOCR(params={
                **{key: str(path) for key, path in paths.items()},
                "Global.log_level": "error",
                # 截图默认正向，跳过 180° 分类；提高识别批大小。
                "Global.use_cls": False,
                "Global.max_side_len": 1800,
                "Det.limit_side_len": 960,
                "Det.limit_type": "max",
                "Rec.rec_batch_num": 16,
                "EngineConfig.onnxruntime.intra_op_num_threads": 4,
            })
        except Exception as e:
            raise RuntimeError(f"RapidOCR 初始化失败：{e}") from e
    return _engine


def available() -> bool:
    try:
        _get_engine()
    except RuntimeError:
        return False
    return True


def preload() -> None:
    """启动后在后台加载模型，避免第一次截图等太久。"""
    try:
        _get_engine()
    except RuntimeError:
        pass


_warm_started = False
_warm_lock = threading.Lock()


def preload_async() -> None:
    """按需预热：鼠标搭上悬浮球、或按下截图热键的那一刻才拉模型，只拉一次。

    启动就预热的话，不截图的人也要白背 90MB；改成现在这样，闲置时是 0，
    真要截图时这点开销在「拖选区」那一两秒里正好垫掉。
    """
    global _warm_started
    with _warm_lock:
        if _warm_started:
            return
        _warm_started = True
    threading.Thread(target=preload, daemon=True).start()


def _qimage_to_pil(image: QImage) -> "Image.Image":
    img = image.convertToFormat(QImage.Format_RGBA8888)
    buf = QBuffer()
    buf.open(QIODevice.ReadWrite)
    img.save(buf, "PNG")
    data = bytes(buf.data())
    buf.close()
    return Image.open(BytesIO(data)).convert("RGB")


def _prepare(img: "Image.Image") -> tuple["Image.Image", float]:
    enlarged = img.resize((img.width * 2, img.height * 2), Image.Resampling.LANCZOS)
    gray = ImageOps.grayscale(enlarged)
    return ImageOps.autocontrast(gray), 2.0


def _result_lines(result) -> list[str]:
    """按检测框的垂直位置分行，再按水平位置拼接，保持原文行序。"""
    txts = getattr(result, "txts", None)
    boxes = getattr(result, "boxes", None)
    if txts is None:
        return []
    if boxes is None:
        return [str(text).strip() for text in txts if str(text).strip()]

    entries = []
    for text, box in zip(txts, boxes):
        top = min(float(point[1]) for point in box)
        bottom = max(float(point[1]) for point in box)
        left = min(float(point[0]) for point in box)
        entries.append(((top + bottom) / 2, left, bottom - top, str(text)))
    entries.sort(key=lambda item: (item[0], item[1]))

    groups = []
    for entry in entries:
        if groups:
            current = groups[-1]
            line_y = sum(item[0] for item in current) / len(current)
            line_height = max(item[2] for item in current)
            tolerance = max(1.0, line_height, entry[2]) * 0.6
            if abs(entry[0] - line_y) <= tolerance:
                current.append(entry)
                continue
        groups.append([entry])

    lines = []
    for group in groups:
        group.sort(key=lambda item: item[1])
        line = " ".join(item[3].strip() for item in group if item[3].strip())
        if line:
            lines.append(line)
    return lines


def clean_text(text: str) -> str:
    if not text:
        return ""
    lines = [ln.strip() for ln in text.replace("\r\n", "\n").split("\n")]
    out = []
    for ln in lines:
        # 英文单词之间保留一个空格，去掉中文字符之间的多余空格。
        ln = re.sub(r"[^\S\n]+", " ", ln)
        ln = re.sub(rf"(?<=[{_CJK}])\s+(?=[{_CJK}])", "", ln)
        # 中英文/数字边界统一为一个空格，避免不同缩放比例下结果不一致。
        ln = re.sub(rf"(?<=[{_CJK}])(?=[A-Za-z0-9])", " ", ln)
        ln = re.sub(rf"(?<=[A-Za-z0-9])(?=[{_CJK}])", " ", ln)
        # 中文与中文标点之间的空格
        ln = re.sub(rf"\s+(?=[，。；：！？、）】》])", "", ln)
        ln = re.sub(rf"(?<=[（【《])\s+", "", ln)
        out.append(ln)
    text = "\n".join(out)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _sharpness(img: "Image.Image") -> float:
    """灰度拉普拉斯方差：越低说明图越糊，用来给识别结果降级。"""
    gray = np.asarray(img.convert("L"), dtype=np.float32)
    if gray.shape[0] < 3 or gray.shape[1] < 3:
        return 999.0
    lap = (-4 * gray[1:-1, 1:-1]
           + gray[:-2, 1:-1] + gray[2:, 1:-1]
           + gray[1:-1, :-2] + gray[1:-1, 2:])
    return float(lap.var())


def recognize_layout(image: QImage, lang: str = "chi_sim+eng") -> dict:
    """识别并返回版面结果：标题、正文、置信度、过滤块、坐标块。"""
    if image is None or image.isNull():
        raise RuntimeError("识别失败：截图无效，请重新框选")
    engine = _get_engine()
    width, height = int(image.width()), int(image.height())
    try:
        source = _qimage_to_pil(image)
        sharp = _sharpness(source)
        prepared, scale = _prepare(source)
        result = engine(np.asarray(prepared))
    except Exception as e:
        raise RuntimeError(f"识别失败：{e}") from e

    txts = [clean_text(str(t)) for t in (getattr(result, "txts", None) or [])]
    if not any(txts):
        raise RuntimeError("未识别到文字，请重新框选清晰的文字区域")

    boxes = getattr(result, "boxes", None)
    scores = getattr(result, "scores", None)
    data = layout.process(txts, boxes, scores, scale, width, height, sharp)
    data["meta"] = {
        "ocr": {
            "engine": "RapidOCR/PP-OCRv4",
            "image_size": [width, height],
            "sharpness": round(sharp, 1),
            "confidence": data.get("avg_score", 0.0),
            "level": data.get("level", "low"),
            "low_marks": data.get("marks", []),
            "filtered": data.get("filtered", []),
            "blocks": data.get("blocks", []),
        }
    }
    return data


def recognize(image: QImage, lang: str = "chi_sim+eng") -> str:
    """兼容旧调用：只返回正文。"""
    return recognize_layout(image, lang).get("body", "")
