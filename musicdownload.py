import sys
import os
from multiprocessing import freeze_support

import qq_playlist
from cover import AlbumCover
from downloads import DownloadPanel
from song_search import SearchThread
from PySide6.QtNetwork import QNetworkAccessManager
from PySide6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLayout,
    QSizePolicy,
    QGroupBox,
    QLabel,
    QLineEdit,
    QPushButton,
    QCheckBox,
    QComboBox,
    QSpinBox,
    QProgressBar,
    QTableWidget,
    QTableWidgetItem,
    QHeaderView,
    QMenu,
    QFileDialog,
    QMessageBox,
    QStyleOptionSpinBox,
    QStyle,
)
from PySide6.QtCore import (
    Qt,
    QSize,
    QRect,
    QPoint,
)
from PySide6.QtGui import QFont, QColor, QPainter, QAction

try:
    from musicdl import musicdl

    MUSICDL_AVAILABLE = True
except ImportError:
    musicdl = None
    MUSICDL_AVAILABLE = False
    print("警告：musicdl 库未安装，请运行 pip install musicdl")


class NumericTableItem(QTableWidgetItem):
    """支持按数值排序的表格项（用于大小、时长等列）"""

    def __lt__(self, other):
        if isinstance(other, QTableWidgetItem):
            my_val = self.data(Qt.ItemDataRole.UserRole)
            other_val = other.data(Qt.ItemDataRole.UserRole)
            if my_val is not None and other_val is not None:
                try:
                    return float(my_val) < float(other_val)
                except (ValueError, TypeError):
                    pass
        return super().__lt__(other)


def extract_numeric_value(text):
    """从显示文本中提取数值用于排序"""
    text = str(text).strip()
    if not text:
        return 0
    try:
        return float(text)
    except ValueError:
        pass
    if ":" in text:
        parts = text.split(":")
        try:
            if len(parts) == 2:
                return int(parts[0]) * 60 + float(parts[1])
        except ValueError:
            pass
    import re as _re

    m = _re.match(r"([\d.]+)", text)
    return float(m.group(1)) if m else 0


# ================= 自定义现代 UI 组件 (保留原样) =================
class ModernComboBox(QComboBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QColor("#6b7280"))
        font = self.font()
        font.setPixelSize(10)
        painter.setFont(font)
        rect = self.rect()
        painter.drawText(
            rect.adjusted(0, 0, -10, 0),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            "▼",
        )
        painter.end()


class ModernSpinBox(QSpinBox):
    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = self.font()
        font.setPixelSize(10)
        painter.setFont(font)
        opt = QStyleOptionSpinBox()
        self.initStyleOption(opt)

        up_rect = self.style().subControlRect(
            QStyle.ComplexControl.CC_SpinBox, opt, QStyle.SubControl.SC_SpinBoxUp, self
        )
        down_rect = self.style().subControlRect(
            QStyle.ComplexControl.CC_SpinBox,
            opt,
            QStyle.SubControl.SC_SpinBoxDown,
            self,
        )

        draw_up_rect = up_rect.translated(0, 2)
        draw_down_rect = down_rect.translated(0, -2)

        up_pressed = opt.activeSubControls == QStyle.SubControl.SC_SpinBoxUp and (
            opt.state & QStyle.StateFlag.State_Sunken
        )
        down_pressed = opt.activeSubControls == QStyle.SubControl.SC_SpinBoxDown and (
            opt.state & QStyle.StateFlag.State_Sunken
        )

        painter.setPen(QColor("#0078d4") if up_pressed else QColor("#4b5563"))
        painter.drawText(draw_up_rect, Qt.AlignmentFlag.AlignCenter, "▲")
        painter.setPen(QColor("#0078d4") if down_pressed else QColor("#4b5563"))
        painter.drawText(draw_down_rect, Qt.AlignmentFlag.AlignCenter, "▼")
        painter.end()


class SimpleProgressDialog(QDialog):
    def reject(self):
        # 后台工作仍在执行，防止按 Esc 后重复启动同一任务。
        pass

    def __init__(self, title, message, save_dir=None, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setFixedSize(360, 130)
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Dialog)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setStyleSheet("""
            QDialog { background-color: #ffffff; border: 1px solid #d1d5db; border-radius: 10px; }
        """)
        if parent:
            self.move(
                parent.x() + (parent.width() - self.width()) // 2,
                parent.y() + (parent.height() - self.height()) // 2,
            )
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(10)

        self.message_label = label = QLabel(message)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        label.setStyleSheet("font-size: 11pt; color: #1f2937; font-weight: bold;")
        layout.addWidget(label)

        if save_dir:
            dir_label = QLabel(f"保存到：{save_dir}")
            dir_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            dir_label.setStyleSheet("font-size: 9pt; color: #6b7280;")
            dir_label.setWordWrap(True)
            layout.addWidget(dir_label)

        progress = QProgressBar()
        progress.setRange(0, 0)
        progress.setStyleSheet("""
            QProgressBar { border: none; border-radius: 4px; background-color: #f3f4f6; height: 6px; }
            QProgressBar::chunk { background-color: #0078d4; border-radius: 4px; }
        """)
        layout.addWidget(progress)


class FlowLayout(QLayout):
    # (流式布局代码较长，未修改，保持原样)
    def __init__(self, parent=None, margin=-1, hspacing=-1, vspacing=-1):
        super(FlowLayout, self).__init__(parent)
        self._item_list = []
        self._hspacing = hspacing
        self._vspacing = vspacing
        self.setContentsMargins(margin, margin, margin, margin)

    def __del__(self):
        item = self.takeAt(0)
        while item:
            item = self.takeAt(0)

    def addItem(self, item):
        self._item_list.append(item)

    def horizontalSpacing(self):
        return (
            self._hspacing
            if self._hspacing >= 0
            else self.smartSpacing(QStyle.PixelMetric.PM_LayoutHorizontalSpacing)
        )

    def verticalSpacing(self):
        return (
            self._vspacing
            if self._vspacing >= 0
            else self.smartSpacing(QStyle.PixelMetric.PM_LayoutVerticalSpacing)
        )

    def count(self):
        return len(self._item_list)

    def itemAt(self, index):
        return self._item_list[index] if 0 <= index < len(self._item_list) else None

    def takeAt(self, index):
        return self._item_list.pop(index) if 0 <= index < len(self._item_list) else None

    def expandingDirections(self):
        return Qt.Orientation(0)

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self.calculateHeight(QRect(0, 0, width, 0), True)

    def setGeometry(self, rect):
        super(FlowLayout, self).setGeometry(rect)
        self.calculateHeight(rect, False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._item_list:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(
            margins.left() + margins.right(), margins.top() + margins.bottom()
        )

    def calculateHeight(self, rect, testOnly):
        margins = self.contentsMargins()
        effective = rect.adjusted(
            margins.left(), margins.top(), -margins.right(), -margins.bottom()
        )
        x, y = effective.x(), effective.y()
        lineHeight = 0
        for item in self._item_list:
            widget = item.widget()
            spaceX = self.horizontalSpacing()
            if spaceX == -1:
                spaceX = widget.style().layoutSpacing(
                    QSizePolicy.ControlType.PushButton,
                    QSizePolicy.ControlType.PushButton,
                    Qt.Orientation.Horizontal,
                )
            spaceY = self.verticalSpacing()
            if spaceY == -1:
                spaceY = widget.style().layoutSpacing(
                    QSizePolicy.ControlType.PushButton,
                    QSizePolicy.ControlType.PushButton,
                    Qt.Orientation.Vertical,
                )
            nextX = x + item.sizeHint().width() + spaceX
            if nextX - spaceX > effective.right() and lineHeight > 0:
                x, y = effective.x(), y + lineHeight + spaceY
                nextX, lineHeight = x + item.sizeHint().width() + spaceX, 0
            if not testOnly:
                item.setGeometry(QRect(QPoint(x, y), item.sizeHint()))
            x, lineHeight = nextX, max(lineHeight, item.sizeHint().height())
        return y + lineHeight - rect.y() + margins.bottom()

    def smartSpacing(self, pm):
        parent = self.parent()
        if not parent:
            return -1
        if isinstance(parent, QWidget):
            return parent.style().pixelMetric(pm, None, parent)
        elif isinstance(parent, QLayout):
            return parent.spacing()
        return -1


# 主窗口
class MusicDownloader(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("🎵 音乐下载器")
        self.setMinimumSize(1000, 700)
        self.resize(1200, 800)

        font = QApplication.font()
        font.setPointSize(10)
        font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
        QApplication.setFont(font)
        self.setStyleSheet(self.get_modern_style())

        self.source_map_cn_to_en = {
            "苹果音乐": "AppleMusicClient",
            "Deezer": "DeezerMusicClient",
            "5sing": "FiveSingMusicClient",
            "Jamendo": "JamendoMusicClient",
            "Joox": "JooxMusicClient",
            "酷我音乐": "KuwoMusicClient",
            "酷狗音乐": "KugouMusicClient",
            "咪咕音乐": "MiguMusicClient",
            "网易云音乐": "NeteaseMusicClient",
            "QQ音乐": "QQMusicClient",
            "千千音乐": "QianqianMusicClient",
            "Qobuz": "QobuzMusicClient",
            "SoundCloud": "SoundCloudMusicClient",
            "StreetVoice": "StreetVoiceMusicClient",
            "汽水音乐": "SodaMusicClient",
            "Spotify": "SpotifyMusicClient",
            "TIDAL": "TIDALMusicClient",
        }
        self.source_map_en_to_cn = {v: k for k, v in self.source_map_cn_to_en.items()}

        self.search_results = {}
        self.music_records = {}
        self.music_client = None
        self.current_right_click_row = -1

        self.cover_manager = QNetworkAccessManager(self)
        self.current_dir = os.getcwd()
        self.save_dir = os.path.join(self.current_dir, "已下载音乐")
        os.makedirs(self.save_dir, exist_ok=True)

        self.auto_download_after_search = False

        # 音质过滤相关
        self.quality_filter = "全部音质"
        self.quality_map = {
            "全部音质": None,
            "标准品质": ["mp3", "m4a", "aac", "ogg", "wma"],
            "高品质": ["flac", "wav", "ape", "alac", "wv", "dsf", "dff"],
            "无损品质": ["flac", "wav", "ape", "alac", "wv", "dsf", "dff"],
        }

        central = QWidget()
        central.setObjectName("CentralWidget")
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(15, 15, 15, 15)
        main_layout.setSpacing(12)

        self.setup_top(main_layout)
        self.setup_table(main_layout)
        self.download_panel = DownloadPanel(self, short_names=False)
        main_layout.addWidget(self.download_panel, 0, Qt.AlignmentFlag.AlignRight)

        if not MUSICDL_AVAILABLE:
            QMessageBox.warning(
                self, "警告", "musicdl 库未安装！\n请运行: pip install musicdl"
            )

    def get_modern_style(self):
        # 样式表太长省略部分重复内容，保留核心
        return """
        #CentralWidget { background-color: #f3f4f6; }
        QGroupBox { font-size: 11pt; font-weight: bold; color: #1f2937; background-color: #ffffff; border: 1px solid #e5e7eb; border-radius: 8px; margin-top: 12px; padding-top: 14px; padding-bottom: 6px; }
        QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; color: #0078d4; }
        QCheckBox { padding: 2px; color: #4b5563; }
        QCheckBox:hover { color: #0078d4; }
        QLineEdit, ModernComboBox, ModernSpinBox { border: 1px solid #d1d5db; border-radius: 6px; padding: 4px 10px; background: #ffffff; min-height: 24px; color: #1f2937; }
        QLineEdit:focus, ModernComboBox:focus, ModernSpinBox:focus { border: 1px solid #0078d4; }
        ModernComboBox::drop-down { width: 24px; border: none; background: transparent; }
        ModernComboBox::down-arrow { image: none; }
        ModernComboBox QAbstractItemView { border: 1px solid #d1d5db; border-radius: 6px; background-color: #ffffff; selection-background-color: #e0f2fe; selection-color: #0369a1; outline: none; padding: 2px; }
        ModernComboBox QAbstractItemView::item { min-height: 28px; border-radius: 4px; padding-left: 6px; }
        ModernSpinBox { padding-right: 22px; }
        ModernSpinBox::up-button, ModernSpinBox::down-button { subcontrol-origin: border; width: 20px; border-left: 1px solid transparent; background: transparent; }
        ModernSpinBox::up-button { subcontrol-position: top right; border-bottom: 1px solid transparent; border-top-right-radius: 5px; }
        ModernSpinBox::down-button { subcontrol-position: bottom right; border-bottom-right-radius: 5px; }
        ModernSpinBox::up-button:hover, ModernSpinBox::down-button:hover { background: #f3f4f6; }
        ModernSpinBox::up-arrow, ModernSpinBox::down-arrow { image: none; }
        QPushButton { border: none; border-radius: 6px; padding: 6px 16px; background-color: #0078d4; color: white; font-weight: bold; font-size: 10pt; }
        QPushButton:hover { background-color: #1089e5; }
        QPushButton:pressed { background-color: #005a9e; }
        QPushButton:disabled { background-color: #9ca3af; color: #f3f4f6; }
        QPushButton#SearchBtn { background-color: #10b981; }
        QPushButton#SearchBtn:hover { background-color: #059669; }
        QTableWidget { border: 1px solid #e5e7eb; border-radius: 8px; background: #ffffff; alternate-background-color: #f9fafb; color: #374151; selection-background-color: #e0f2fe; selection-color: #0369a1; outline: none; }
        QHeaderView::section { background: #f3f4f6; color: #4b5563; font-weight: bold; border: none; border-bottom: 1px solid #e5e7eb; border-right: 1px solid #e5e7eb; padding: 6px 8px; }
        QTableWidget::item { padding: 2px; border-bottom: 1px solid #f3f4f6; }
        QScrollBar:vertical { border: none; background: #f3f4f6; width: 8px; border-radius: 4px; }
        QScrollBar::handle:vertical { background: #d1d5db; min-height: 20px; border-radius: 4px; }
        QScrollBar::handle:vertical:hover { background: #9ca3af; }
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
        """

    def setup_top(self, parent_layout):
        layout = QVBoxLayout()
        layout.setSpacing(10)

        group = QGroupBox("选择音乐源")
        flow = FlowLayout()
        self.source_checkboxes = []
        default_checked = ["酷狗音乐", "网易云音乐"]
        for cn_name in self.source_map_cn_to_en.keys():
            cb = QCheckBox(cn_name)
            if cn_name in default_checked:
                cb.setChecked(True)
            self.source_checkboxes.append(cb)
            flow.addWidget(cb)
        group.setLayout(flow)
        layout.addWidget(group)

        h1 = QHBoxLayout()
        label_limit = QLabel("单源获取数量：")
        self.spin_limit = ModernSpinBox()
        self.spin_limit.setRange(1, 999)
        self.spin_limit.setValue(10)
        self.spin_limit.setSuffix(" 条")
        self.spin_limit.setFixedWidth(100)

        label_save = QLabel("保存目录：")
        self.save_dir_edit = QLineEdit(self.save_dir)
        self.save_dir_edit.setReadOnly(True)
        self.btn_browse = QPushButton("📁 浏览...")
        self.btn_browse.clicked.connect(self.on_browse_save_dir)

        self.check_auto_download = QCheckBox("🚀 搜索后自动下载全部")
        self.check_auto_download.setStyleSheet("font-weight: bold; color: #dc2626;")
        self.check_auto_download.toggled.connect(self.on_auto_download_toggle)

        h1.addWidget(label_limit)
        h1.addWidget(self.spin_limit)
        h1.addSpacing(15)
        h1.addWidget(label_save)
        h1.addWidget(self.save_dir_edit, 1)
        h1.addWidget(self.btn_browse)
        h1.addSpacing(15)
        h1.addWidget(self.check_auto_download)
        layout.addLayout(h1)

        h2 = QHBoxLayout()
        self.search_mode = ModernComboBox()
        self.search_mode.addItems(["搜索歌曲", "解析歌单链接"])
        self.search_mode.setFixedWidth(130)

        label_quality = QLabel("音质：")
        self.combo_quality = ModernComboBox()
        self.combo_quality.addItems(["全部音质", "标准品质", "高品质", "无损品质"])
        self.combo_quality.setFixedWidth(110)
        self.combo_quality.currentTextChanged.connect(self.on_quality_changed)

        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(
            "输入关键词或粘贴 QQ 音乐歌单分享文字、链接，按回车搜索"
        )
        self.search_edit.returnPressed.connect(self.on_search)

        self.btn_search = QPushButton("🔍 立即搜索")
        self.btn_search.setObjectName("SearchBtn")
        self.btn_search.setFixedWidth(110)
        self.btn_search.clicked.connect(self.on_search)

        h2.addWidget(self.search_mode)
        h2.addWidget(label_quality)
        h2.addWidget(self.combo_quality)
        h2.addWidget(self.search_edit)
        h2.addWidget(self.btn_search)
        layout.addLayout(h2)
        parent_layout.addLayout(layout)

    def setup_table(self, parent_layout):
        layout = QVBoxLayout()
        layout.setSpacing(10)

        batch = QHBoxLayout()
        scope_label = QLabel("下载范围：")
        self.combo_download_scope = ModernComboBox()
        self.combo_download_scope.addItems(["勾选", "全选", "未勾选"])
        self.combo_download_scope.setFixedWidth(110)

        self.btn_download = QPushButton("⬇️ 下载选中内容")
        self.btn_download.clicked.connect(self.on_download)
        self.btn_download.setEnabled(False)

        batch.addWidget(scope_label)
        batch.addWidget(self.combo_download_scope)
        batch.addStretch()
        batch.addWidget(self.btn_download)
        layout.addLayout(batch)

        self.results_table = QTableWidget()
        self.results_table.setColumnCount(9)
        self.results_table.setHorizontalHeaderLabels(
            [
                "选择",
                "专辑封面",
                "歌曲名",
                "歌手",
                "专辑",
                "格式",
                "大小",
                "时长",
                "来源",
            ]
        )
        self.results_table.horizontalHeader().setStretchLastSection(True)
        self.results_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.results_table.verticalHeader().setVisible(False)
        self.results_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows
        )
        self.results_table.setAlternatingRowColors(True)
        self.results_table.setShowGrid(False)
        self.results_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.results_table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.results_table.customContextMenuRequested.connect(
            self.show_table_context_menu
        )

        self.results_table.setColumnWidth(0, 40)
        self.results_table.setColumnWidth(1, 65)
        self.results_table.setColumnWidth(2, 280)
        self.results_table.setColumnWidth(3, 160)
        self.results_table.setColumnWidth(4, 200)
        self.results_table.setColumnWidth(5, 60)
        self.results_table.setColumnWidth(6, 80)
        self.results_table.setColumnWidth(7, 70)
        self.results_table.verticalHeader().setDefaultSectionSize(54)

        self.results_table.setSortingEnabled(True)
        header = self.results_table.horizontalHeader()
        header.setSortIndicatorShown(True)
        header.setSectionsClickable(True)

        layout.addWidget(self.results_table)
        parent_layout.addLayout(layout)

    def on_auto_download_toggle(self, state):
        self.auto_download_after_search = state

    def on_quality_changed(self, quality_text):
        """音质下拉框变化时更新过滤条件并重新过滤当前结果"""
        self.quality_filter = quality_text
        if self.search_results:
            self.load_table_with_results(self.search_results, refresh=True)

    def _song_matches_quality(self, song_info):
        """判断歌曲是否符合当前音质过滤条件

        Args:
            song_info: 歌曲信息字典

        Returns:
            bool: 是否通过音质过滤
        """
        allowed_exts = self.quality_map.get(self.quality_filter)
        if allowed_exts is None:
            return True  # "全部音质"不过滤
        if song_info.get("qq_track"):
            return qq_playlist.matches_quality(song_info, allowed_exts)
        if song_info.get("search_track"):
            return "flac" not in allowed_exts or song_info.get("lossless") is not False
        song_ext = self.get_file_format(song_info).lower()
        return song_ext in allowed_exts

    # 右键菜单等保持原样...
    def show_table_context_menu(self, pos):
        item = self.results_table.itemAt(pos)
        if not item:
            return
        row = item.row()
        self.current_right_click_row = row

        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background-color: white; border: 1px solid #e5e7eb; border-radius: 6px; } QMenu::item { padding: 4px 20px; color: #374151; } QMenu::item:selected { background-color: #0078d4; color: white; }"
        )

        song_name_item = self.results_table.item(row, 2)
        singer_item = self.results_table.item(row, 3)
        action_text = (
            f"📥 下载：{song_name_item.text()} - {singer_item.text()}"
            if (song_name_item and singer_item)
            else "📥 下载此歌曲"
        )

        download_action = QAction(action_text, self)
        download_action.triggered.connect(self.download_current_row)
        menu.addAction(download_action)
        menu.addSeparator()

        select_all_action = QAction("☑️ 全选所有歌曲", self)
        select_all_action.triggered.connect(self.select_all_songs)
        menu.addAction(select_all_action)

        deselect_all_action = QAction("🔲 取消全选", self)
        deselect_all_action.triggered.connect(self.deselect_all_songs)
        menu.addAction(deselect_all_action)

        menu.exec(self.results_table.mapToGlobal(pos))

    def download_current_row(self):
        # 获取当前行对应的 checkbox，并从 checkbox 上取得绑定的 song_info，
        # 这样在表格排序后仍可保证下载顺序与可视顺序一致。
        if self.current_right_click_row < 0 or not self.music_client:
            return
        cell_widget = self.results_table.cellWidget(self.current_right_click_row, 0)
        if not cell_widget:
            return
        checkbox = cell_widget.findChild(QCheckBox)
        song_info = getattr(checkbox, "song_info", None) or self.music_records.get(
            str(self.current_right_click_row)
        )
        if not song_info:
            return
        song_name = song_info.get("song_name", "未知歌曲")
        singers = song_info.get("singers") or "未知歌手"
        if isinstance(singers, list):
            singers = "、".join(singers)

        reply = QMessageBox.question(
            self,
            "确认下载",
            f"确定要下载这首歌曲吗？\n\n🎵 {song_name} - {singers}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        self._start_download_task([song_info])

    def select_all_songs(self):
        for row in range(self.results_table.rowCount()):
            cell_widget = self.results_table.cellWidget(row, 0)
            if cell_widget:
                # Use a lowercase variable name 'checkbox'
                checkbox = cell_widget.findChild(QCheckBox)
                if checkbox:
                    checkbox.setChecked(True)

    def deselect_all_songs(self):
        for row in range(self.results_table.rowCount()):
            cell_widget = self.results_table.cellWidget(row, 0)
            if cell_widget:
                # Use a lowercase variable name 'checkbox'
                checkbox = cell_widget.findChild(QCheckBox)
                if checkbox:
                    checkbox.setChecked(False)

    def on_browse_save_dir(self):
        dir_path = QFileDialog.getExistingDirectory(
            self, "选择保存/导出目录", self.current_dir
        )
        if dir_path:
            self.save_dir = dir_path
            self.save_dir_edit.setText(dir_path)

    def init_music_client(self, qq_only=False):
        if not MUSICDL_AVAILABLE:
            return None
        os.makedirs(self.save_dir, exist_ok=True)
        temp_work_dir = os.path.join(self.current_dir, ".musicdl_temp")
        os.makedirs(temp_work_dir, exist_ok=True)

        src_names = [qq_playlist.SOURCE] if qq_only else self.get_selected_sources()
        if not src_names:
            QMessageBox.warning(self, "提示", "请至少选择一个音乐来源！")
            return None

        cfg = {
            src: {
                "search_size_per_source": self.spin_limit.value(),
                "work_dir": temp_work_dir,
            }
            for src in src_names
        }
        try:
            if musicdl:
                return musicdl.MusicClient(
                    music_sources=src_names, init_music_clients_cfg=cfg
                )
            return None
        except Exception as e:
            QMessageBox.critical(self, "错误", f"初始化 musicdl 客户端失败：{str(e)}")
            return None

    def get_selected_sources(self):
        return [
            self.source_map_cn_to_en[cb.text()]
            for cb in self.source_checkboxes
            if cb.isChecked()
        ]

    def get_file_format(self, song_info):
        for field in ["format", "ext", "file_format", "type"]:
            if song_info.get(field):
                return str(song_info[field]).upper()
        url = str(song_info.get("download_url") or "").lower()
        for ext in ["mp3", "flac", "wav", "m4a", "aac"]:
            if f".{ext}" in url:
                return ext.upper()
        return "未知"

    def get_album_image_url(self, song_info):
        for field in [
            "cover",
            "album_cover",
            "pic",
            "picture",
            "img",
            "image",
            "album_img",
            "album_pic",
            "cover_url",
            "pic_url",
        ]:
            url = str(song_info.get(field, ""))
            if url.startswith("http"):
                return url
        return ""

    def load_table_with_results(self, search_results, refresh=False, failures=None):
        self.results_table.setUpdatesEnabled(False)
        self.results_table.setSortingEnabled(False)
        qq_songs = search_results.get(qq_playlist.SOURCE)
        is_qq_playlist = bool(
            qq_songs and qq_songs[0].get("qq_track") and not qq_songs[0].get("from_search")
        )
        if is_qq_playlist:
            self.results_table.horizontalHeader().setSortIndicator(-1, Qt.SortOrder.AscendingOrder)
        self.results_table.setRowCount(0)
        self.search_results = search_results
        self.music_records = {}

        total_count = sum(len(songs) for songs in search_results.values())
        filtered_count = 0

        self.results_table.setRowCount(total_count)
        row = 0
        for _, per_source_search_results in search_results.items():
            for per_source_search_result in per_source_search_results:
                # 音质过滤：不符合条件的跳过
                if not self._song_matches_quality(per_source_search_result):
                    filtered_count += 1
                    continue

                # Checkbox
                w = QWidget()
                lay = QHBoxLayout(w)
                checkbox = QCheckBox()
                # attach song_info to checkbox so it stays with the widget when the table is sorted
                checkbox.song_info = per_source_search_result
                lay.addWidget(checkbox)
                lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lay.setContentsMargins(0, 0, 0, 0)
                self.results_table.setCellWidget(row, 0, w)

                song_name = per_source_search_result.get("song_name", "")
                singers = per_source_search_result.get("singers", "")
                album = per_source_search_result.get("album", "")
                source_cn = self.source_map_en_to_cn.get(
                    per_source_search_result.get("source", ""), ""
                )

                columns_data = [
                    (2, str(song_name)),
                    (3, str(singers)),
                    (4, str(album)),
                    (5, self.get_file_format(per_source_search_result)),
                    (6, str(per_source_search_result.get("file_size", ""))),
                    (7, str(per_source_search_result.get("duration", ""))),
                    (8, str(source_cn)),
                ]

                for column, text in columns_data:
                    if column in (6, 7):
                        table_item = NumericTableItem(text)
                        table_item.setData(
                            Qt.ItemDataRole.UserRole,
                            extract_numeric_value(text),
                        )
                    else:
                        table_item = QTableWidgetItem(text)
                    align = (
                        Qt.AlignmentFlag.AlignLeft
                        if column in [2, 3, 4]
                        else Qt.AlignmentFlag.AlignHCenter
                    )
                    table_item.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | align)
                    self.results_table.setItem(row, column, table_item)

                self.music_records[str(row)] = per_source_search_result

                url = self.get_album_image_url(per_source_search_result)
                self.results_table.setCellWidget(row, 1, AlbumCover(self.cover_manager, url))
                row += 1

        # 修正表格行数为实际显示的行数
        self.results_table.setRowCount(row)
        self.btn_download.setEnabled(row > 0)
        self.results_table.setSortingEnabled(True)
        self.results_table.setUpdatesEnabled(True)

        if refresh:
            return
        filtered_songs = list(self.music_records.values())
        if is_qq_playlist and not (self.auto_download_after_search and filtered_songs):
            QMessageBox.information(
                self, "QQ 音乐歌单",
                f"已读取 {total_count} 首，当前显示 {row} 首。\n下载时将核实所选曲目的可用音质和访问权限。",
            )
            return
        if self.auto_download_after_search and filtered_songs:
            self._start_download_task(filtered_songs)
        else:
            lines = [f"共找到 {total_count} 首歌曲，显示 {row} 首。" if total_count else "没有匹配的歌曲，请尝试其他关键词。"]
            if filtered_count:
                lines.append(f"已过滤 {filtered_count} 首，可切换至「全部音质」查看。")
            if failures:
                lines.extend(f"{name}：{reason}" for name, reason in failures.items())
            if any(s.get("search_track") or s.get("qq_track") for s in filtered_songs):
                lines.append("下载时将核实实际音质和访问权限。")
            QMessageBox.information(self, "搜索完成", "\n".join(lines))

    def _start_download_task(self, songs_list):
        self.download_panel.enqueue(
            self.music_client, songs_list, self.save_dir,
            self.quality_map[self.combo_quality.currentText()],
        )

    def get_songs_by_download_scope(self):
        scope = self.combo_download_scope.currentText()
        songs = []
        for row in range(self.results_table.rowCount()):
            cell_widget = self.results_table.cellWidget(row, 0)
            if not cell_widget:
                continue
            checkbox = cell_widget.findChild(QCheckBox)
            is_checked = checkbox.isChecked() if checkbox else False
            if (
                scope == "全选"
                or (scope == "勾选" and is_checked)
                or (scope == "未勾选" and not is_checked)
            ):
                # 首先尝试从 checkbox 获取绑定的 song_info（此对象随行排序移动），
                # 否则退回到旧的 music_records 映射以保持兼容性。
                song_info = getattr(checkbox, "song_info", None)
                if not song_info and str(row) in self.music_records:
                    song_info = self.music_records[str(row)]
                if song_info:
                    songs.append(song_info)
        return songs

    def on_search(self):
        keyword = self.search_edit.text().strip()
        if not keyword:
            QMessageBox.warning(self, "提示", "请输入你要搜索的关键词！")
            return

        if not self.btn_search.isEnabled():
            return
        mode = self.search_mode.currentText()
        qq_value = qq_playlist.qq_input(keyword, mode == "解析歌单链接")
        if qq_value:
            mode, keyword = "QQ音乐歌单", qq_value
        client = self.init_music_client(qq_only=bool(qq_value))
        if not client:
            return

        # [优化 3] 搜索时禁用按钮防止重复点击引发异常
        self.btn_search.setEnabled(False)
        self.btn_search.setText("搜索中...")

        dlg = SimpleProgressDialog(
            "🔍 搜索中", "正在读取 QQ 音乐歌单…" if qq_value else "正在搜索，请稍候…", None, self
        )
        dlg.show()

        self.search_thread = SearchThread(client, keyword, mode, self.source_map_en_to_cn)

        def on_finished(results):
            dlg.accept()
            self.btn_search.setEnabled(True)
            self.btn_search.setText("🔍 立即搜索")
            self.music_client = client
            self.load_table_with_results(results, failures=self.search_thread.failures)

        def on_error(error_msg):
            dlg.accept()
            self.btn_search.setEnabled(True)
            self.btn_search.setText("🔍 立即搜索")
            QMessageBox.critical(self, "错误", f"搜索失败：{error_msg}")

        self.search_thread.status_updated.connect(dlg.message_label.setText)
        self.search_thread.completed.connect(on_finished)
        self.search_thread.error.connect(on_error)
        self.search_thread.finished.connect(dlg.deleteLater)
        self.search_thread.start()

    def on_download(self):
        if not self.music_client:
            return
        songs_to_download = self.get_songs_by_download_scope()
        if not songs_to_download:
            QMessageBox.warning(self, "提示", "没有符合条件的歌曲，请检查是否已勾选！")
            return

        reply = QMessageBox.question(
            self,
            "确认下载",
            f"确定要下载选中的 {len(songs_to_download)} 首歌曲吗？\n保存目录：{self.save_dir}",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._start_download_task(songs_to_download)


if __name__ == "__main__":
    freeze_support()
    app = QApplication(sys.argv)
    win = MusicDownloader()
    win.show()
    sys.exit(app.exec())