"""单实例：已经有一份在跑了，第二份只负责把第一份叫到前台，然后自己退出。

为什么需要：这个程序一启动就是「Qt 运行时 + 字体 + OCR 引擎」一整套，
多开一份就多一份内存（实测每份工作集约 105MB、提交约 900MB）。用户双击两下
不该变成两份程序在后台各热一份 OCR。

做法走本地 socket：名字按「数据目录 + 用户名」算，换数据目录（便携版/测试）时
互不干扰；先试着连，连上了说明主实例在，发一行 "show" 就撤。
"""
from __future__ import annotations

import getpass
import hashlib
import os

from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


def instance_key() -> str:
    base = os.environ.get("KUAJI_DATA_DIR") or os.path.join(
        os.path.expanduser("~"), ".kuaiji")
    try:
        user = getpass.getuser()
    except Exception:
        user = "user"
    digest = hashlib.sha1(f"{base}|{user}".encode("utf-8")).hexdigest()[:12]
    return f"kuaiji-single-{digest}"


class SingleInstance(QObject):
    """try_lock() 返回 True 表示自己是主实例；False 表示已有主实例（已在跑）。"""

    activated = Signal()      # 又有人双击了图标：主实例该冒头了

    def __init__(self, key: str | None = None, parent=None):
        super().__init__(parent)
        self._key = key or instance_key()
        self._server: QLocalServer | None = None

    @property
    def key(self) -> str:
        return self._key

    def try_lock(self, timeout_ms: int = 400) -> bool:
        sock = QLocalSocket()
        sock.connectToServer(self._key)
        if sock.waitForConnected(timeout_ms):
            sock.write(b"show\n")
            sock.flush()
            sock.waitForBytesWritten(timeout_ms)
            sock.disconnectFromServer()
            return False

        server = QLocalServer(self)
        server.setSocketOptions(QLocalServer.UserAccessOption)
        if not server.listen(self._key):
            # 上次进程崩了没把 socket 名字清掉，清一次再试
            QLocalServer.removeServer(self._key)
            if not server.listen(self._key):
                # 连不上也抢不到：宁可多开一份，也别把用户挡在门外
                return True
        self._server = server
        server.newConnection.connect(self._on_connection)
        return True

    def release(self) -> None:
        if self._server is not None:
            try:
                self._server.close()
            except RuntimeError:
                pass
            self._server = None
        QLocalServer.removeServer(self._key)

    def _on_connection(self) -> None:
        while self._server is not None and self._server.hasPendingConnections():
            conn = self._server.nextPendingConnection()
            if conn is None:
                break
            # 默认参数里带一份强引用：不然 socket 包装对象先被回收，
            # 回调会报 "Cannot add dynamic method close() ... No Wrapper found"
            conn.readyRead.connect(lambda c=conn: c.close())
            conn.disconnected.connect(conn.deleteLater)
            self.activated.emit()