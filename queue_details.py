"""下载队列详情和本机已下载记录。"""

import json
from pathlib import Path

from PySide6.QtCore import Qt, QIODevice, QSaveFile, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QHeaderView, QLabel, QProgressBar, QPushButton,
    QTableWidget, QTableWidgetItem, QTabWidget, QVBoxLayout, QWidget,
)


def track_labels(song, sources):
    artist = song.get("singers") or "未知歌手"
    if isinstance(artist, list):
        artist = "、".join(map(str, artist))
    source = song.get("source") or ""
    return song.get("song_name") or "未知歌曲", artist, sources.get(source, source)


class DownloadHistory:
    """只记录成功落盘的本地文件，同一路径重新下载时更新记录。"""

    def __init__(self, path):
        self.path = path
        self.records = {}
        self.warning = ""
        if path.is_file():
            try:
                for row in json.loads(path.read_text(encoding="utf-8")):
                    if isinstance(row, list) and len(row) == 4 and all(isinstance(v, str) for v in row):
                        self.records[row[3]] = row
            except (OSError, ValueError, TypeError):
                self.warning = "无法读取过去的下载记录"

    def add(self, labels, audio):
        key = str(audio)
        self.records.pop(key, None)
        self.records[key] = [*labels, key]
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            data = json.dumps(list(self.records.values()), ensure_ascii=False).encode("utf-8")
            output = QSaveFile(str(self.path))
            if (not output.open(QIODevice.OpenModeFlag.WriteOnly)
                    or output.write(data) != len(data) or not output.commit()):
                raise OSError(output.errorString())
            self.warning = ""
        except OSError:
            self.warning = "下载记录保存失败，本次记录仅在当前窗口中可见"


class QueueDetails(QDialog):
    def __init__(self, panel):
        super().__init__(panel.window())
        self.panel = panel
        self.setWindowTitle("下载队列")
        self.resize(820, 470)
        self.setMinimumSize(660, 340)
        self.setStyleSheet("""
            QDialog { background: #f5f7fa; }
            QTabWidget::pane { border: 1px solid #e2e8f0; background: #fff; border-radius: 8px; }
            QTabBar::tab { background: transparent; padding: 10px 18px; color: #64748b;
                           border-bottom: 3px solid transparent; font-size: 14px; }
            QTabBar::tab:selected { color: #0369a1; border-color: #0284c7; font-weight: bold; }
            QTableWidget { background: white; border: none; color: #1e293b; font-size: 13px; }
            QTableWidget::item { padding: 5px; border-bottom: 1px solid #f1f5f9; }
            QHeaderView::section { background: #f8fafc; color: #64748b; border: none; padding: 8px; }
            QPushButton { color: #0369a1; background: transparent; font-size: 12px; padding: 4px; }
            QPushButton:hover { background: #e0f2fe; }
            QPushButton#Stop { color: #b91c1c; }
            QPushButton#Stop:hover { background: #fef2f2; }
            QLabel { color: #64748b; font-size: 13px; }
            QProgressBar { background: #e2e8f0; border-radius: 4px; border: none; }
            QProgressBar::chunk { background: #059669; border-radius: 4px; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 12, 18, 12)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs)
        self.active, self.empty_active = self._tab("下载中", "进度", "暂无下载任务")
        self.saved, self.empty_saved = self._tab("已下载", "文件", "暂无已下载歌曲")
        self.footer = QLabel()
        self.footer.setTextFormat(Qt.TextFormat.PlainText)
        self.footer.setWordWrap(True)
        layout.addWidget(self.footer)
        self.tabs.currentChanged.connect(self._footer)
        self.current_bar = self.current_status = None

    def _tab(self, title, detail, empty_text):
        page = QWidget()
        layout = QVBoxLayout(page)
        table = QTableWidget(0, 5)
        table.setHorizontalHeaderLabels(["歌曲", "歌手", "来源", detail, "操作"])
        table.verticalHeader().hide()
        table.verticalHeader().setDefaultSectionSize(46)
        table.setShowGrid(False)
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        header = table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        table.setColumnWidth(2, 100)
        table.setColumnWidth(4, 86)
        layout.addWidget(table)
        empty = QLabel(empty_text)
        empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(empty)
        self.tabs.addTab(page, title)
        return table, empty

    @staticmethod
    def _row(table, row, values):
        for col, text in enumerate(values):
            item = QTableWidgetItem(str(text))
            item.setToolTip(str(text))
            table.setItem(row, col, item)

    def refresh_queue(self):
        panel = self.panel
        jobs = ([panel.current] if panel.current else []) + list(panel.pending)
        self.tabs.setTabText(0, f"下载中  {len(jobs)}")
        self.empty_active.setVisible(not jobs)
        self.active.setVisible(bool(jobs))
        self.active.setRowCount(0)
        self.active.setRowCount(len(jobs))
        self.current_bar = self.current_status = None
        for i, job in enumerate(jobs):
            self._row(self.active, i, track_labels(job[0], panel.sources))
            if job is panel.current:
                cell = QWidget()
                line = QHBoxLayout(cell)
                line.setContentsMargins(6, 0, 6, 0)
                self.current_bar = QProgressBar()
                self.current_bar.setFixedHeight(8)
                self.current_bar.setMinimumWidth(24)
                self.current_bar.setTextVisible(False)
                self.current_status = QLabel()
                line.addWidget(self.current_bar, 1)
                line.addWidget(self.current_status)
                self.active.setCellWidget(i, 3, cell)
                button = QPushButton("终止")
                button.setObjectName("Stop")
            else:
                self.active.setItem(i, 3, QTableWidgetItem("等待中"))
                button = QPushButton("移除")
            button.clicked.connect(lambda checked=False, job=job: panel.cancel_job(job))
            self.active.setCellWidget(i, 4, button)
        self.refresh_progress()
        self._footer()

    def refresh_progress(self):
        if self.current_bar is not None:
            bar = self.panel.bar
            self.current_bar.setRange(bar.minimum(), bar.maximum())
            self.current_bar.setValue(bar.value())
            self.current_status.setText(self.panel.status.text())

    def refresh_saved(self):
        records = self.panel.history.records
        self.tabs.setTabText(1, f"已下载  {len(records)}")
        self.empty_saved.setVisible(not records)
        self.saved.setVisible(bool(records))
        self.saved.setRowCount(0)
        self.saved.setRowCount(len(records))
        for i, (name, artist, source, filename) in enumerate(reversed(records.values())):
            path = Path(filename)
            self._row(self.saved, i, [name, artist, source, path.name])
            self.saved.item(i, 3).setToolTip(filename)
            button = QPushButton("打开目录")
            button.setToolTip(str(path.parent))
            button.clicked.connect(lambda checked=False, path=path: self._open_directory(path))
            self.saved.setCellWidget(i, 4, button)
        self._footer()

    def _open_directory(self, path):
        if not path.parent.is_dir() or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path.parent))):
            self.footer.setText(f"无法打开目录  {path.parent}")
        elif not path.is_file():
            self.footer.setText(f"文件已移动或删除  {path.name}")
        else:
            self._footer()

    def _footer(self):
        if self.tabs.currentIndex() == 1:
            self.footer.setText(self.panel.history.warning or "最近下载的歌曲排在最前，悬停在文件名上可查看完整路径。")
        else:
            self.footer.setText("关闭此窗口后下载会继续。终止当前歌曲后，将自动下载下一首。")
