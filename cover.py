"""表格内可见时再请求封面，排序后结果仍跟随原控件。"""

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QPixmap, QPixmapCache
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkRequest
from PySide6.QtWidgets import QLabel


class AlbumCover(QLabel):
    def __init__(self, manager: QNetworkAccessManager, url: str):
        super().__init__("🎵")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.manager = manager
        self.url = url

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.url:
            return
        url, self.url = self.url, None
        cached = QPixmapCache.find(url)
        if cached is not None:
            self.setPixmap(cached)
            return
        request = QNetworkRequest(QUrl(url))
        request.setTransferTimeout(5000)
        reply = self.manager.get(request)
        reply.finished.connect(self._loaded)
        reply.finished.connect(reply.deleteLater)
        self.destroyed.connect(reply.abort)

    def _loaded(self):
        reply = self.sender()
        if reply.error() != reply.NetworkError.NoError:
            return
        pixmap = QPixmap()
        if pixmap.loadFromData(reply.readAll()):
            thumbnail = pixmap.scaled(44, 44, Qt.AspectRatioMode.KeepAspectRatio,
                                      Qt.TransformationMode.SmoothTransformation)
            QPixmapCache.insert(reply.request().url().toString(), thumbnail)
            self.setPixmap(thumbnail)
