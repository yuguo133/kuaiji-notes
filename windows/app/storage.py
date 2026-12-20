"""图片存储：截图原图落盘到应用数据目录。"""
from __future__ import annotations

import uuid
from datetime import datetime
from pathlib import Path

from PySide6.QtGui import QPixmap

from .db import data_dir


class ImageStore:
    def __init__(self, base: Path | None = None):
        self.base = Path(base) if base else data_dir()
        self.dir = self.base / "images"
        self.dir.mkdir(parents=True, exist_ok=True)

    def save_pixmap(self, pixmap: QPixmap, prefix: str = "cap") -> str | None:
        if pixmap is None or pixmap.isNull():
            return None
        name = f"{prefix}_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}.png"
        path = self.dir / name
        if pixmap.save(str(path), "PNG"):
            return str(path)
        return None

    def save_bytes(self, data: bytes, prefix: str = "chart") -> str | None:
        """把内存里的 PNG 字节存进 images 目录，返回绝对路径；失败返回 None。"""
        if not data:
            return None
        name = f"{prefix}_{datetime.now():%Y%m%d_%H%M%S}_{uuid.uuid4().hex[:6]}.png"
        path = self.dir / name
        try:
            path.write_bytes(data)
        except OSError:
            return None
        return str(path)

    def delete(self, path: str | None) -> None:
        if not path:
            return
        try:
            p = Path(path)
            if p.is_file() and self.dir in p.parents:
                p.unlink()
        except OSError:
            pass
