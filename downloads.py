"""单曲下载队列。主进程仅在一首歌完整下载后才将其移入保存目录。"""

from collections import deque
from multiprocessing import get_context
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from time import monotonic

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton,
)
from rich.progress import Progress

from song_search import resolve_song
from queue_details import DownloadHistory, QueueDetails, track_labels

HISTORY_FILE = Path.cwd() / ".musicdl_temp" / "downloads.json"


class TransferProgress(Progress):
    """接收 musicdl 的字节或分片进度。未知长度时只显示已传输量。"""

    def __init__(self, pipe):
        super().__init__(auto_refresh=False)
        self.pipe = pipe
        self.last_report = 0
        self.unknown_size = False

    def update(self, task_id, **kwargs):
        if "total" in kwargs and kwargs["total"] is None:
            # musicdl 随后会把每次收到的累计字节数设置为 total。
            self.unknown_size = True
        super().update(task_id, **kwargs)
        if "advance" in kwargs or "completed" in kwargs:
            self._report(task_id)

    def advance(self, task_id, advance=1):
        super().advance(task_id, advance)
        self._report(task_id)

    def _report(self, task_id):
        task = self.tasks[task_id]
        total = None if self.unknown_size else task.total
        if monotonic() - self.last_report < 0.1 and task.completed != total:
            return
        self.last_report = monotonic()
        self.pipe.send(("progress", (task.completed, total)))


def _filename(song, short_names):
    singers = song.singers or "未知歌手"
    if isinstance(singers, list):
        singers = "&".join(map(str, singers))
    parts = [song.song_name or "未知歌曲", singers]
    if not short_names:
        parts.extend(str(v) for v in (song.album, song.identifier) if v)
    name = (" - " if short_names else "-").join(parts)
    return re.sub(r'[\\/*?:"<>|\x00-\x1f]', "_", name)


def _download_one(pipe, song, directory, allowed, short_names, overrides):
    from musicdl import musicdl

    source = song.get("source")
    client = musicdl.MusicClient(
        music_sources=[source], init_music_clients_cfg={source: {"work_dir": directory}}
    )
    song = resolve_song(client, song, allowed)
    if not song.with_valid_download_url or not re.fullmatch(r"\.?[a-zA-Z0-9]+", song.ext or ""):
        raise ValueError("没有可用的下载地址")
    song.work_dir = directory
    song._save_path = str(Path(directory) / ("audio." + song.ext.lstrip(".")))
    song.chunk_size = 64 * 1024
    # 使用各音源的原生下载器，保留歌词、专辑封面、标签及分片下载。
    progress = TransferProgress(pipe)
    task = progress.add_task("download", total=None)
    pipe.send(("loading", None))
    downloaded = []
    client.music_clients[source]._download(
        song_info=song, request_overrides={"timeout": (6, 25), **overrides},
        downloaded_song_infos=downloaded, progress=progress, song_progress_id=task,
    )
    if not downloaded:
        raise ValueError("音源未返回文件")
    result = downloaded[0]
    audio = Path(result.save_path)
    if not audio.parent.samefile(directory) or not audio.stat().st_size:
        raise ValueError("未生成有效的音频文件")
    return audio.name, _filename(result, short_names)


def _worker(pipe):
    # 同一批歌曲复用进程。终止当前进程不会影响主界面中的待下载队列。
    with pipe:
        pipe.send(("ready", None))
        while True:
            try:
                job = pipe.recv()
            except EOFError:
                return
            try:
                result = _download_one(pipe, *job)
            except Exception as exc:
                pipe.send(("error", str(exc) or type(exc).__name__))
            else:
                pipe.send(("done", result))


class DownloadPanel(QFrame):
    def __init__(self, parent, short_names=False):
        super().__init__(parent)
        self.short_names = short_names
        self.sources = parent.source_map_en_to_cn
        self.history = DownloadHistory(HISTORY_FILE)
        self.details = None
        self.pending = deque()
        self.current = self.process = self.pipe = self.staging = None
        self.timer = QTimer(self, interval=60)
        self.timer.timeout.connect(self._poll)
        self.launch = QTimer(self, singleShot=True)
        self.launch.timeout.connect(self._launch)
        QApplication.instance().aboutToQuit.connect(self.shutdown)

        self.setObjectName("DownloadPanel")
        self.setStyleSheet("""
            #DownloadPanel { background: white; border: 1px solid #e2e8f0; border-radius: 9px; }
            QLabel { color: #334155; font-size: 12px; }
            QLabel#Count { color: #0369a1; font-weight: bold; }
            QProgressBar { background: #e2e8f0; border: none; border-radius: 4px; }
            QProgressBar::chunk { background: #059669; border-radius: 4px; }
            QPushButton { background: #fef2f2; color: #b91c1c; padding: 6px 12px; }
            QPushButton:hover { background: #fee2e2; }
            QPushButton:disabled { background: #f1f5f9; color: #64748b; }
            QPushButton#Details { background: #f0f9ff; color: #0369a1; }
            QPushButton#Details:hover { background: #e0f2fe; }
        """)
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 7, 8, 7)
        row.setSpacing(12)
        self.count = QLabel("下载")
        self.count.setObjectName("Count")
        self.title = QLabel("暂无下载任务")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setFixedWidth(240)
        self.bar = QProgressBar()
        self.bar.setFixedSize(148, 8)
        self.bar.setTextVisible(False)
        self.bar.setValue(0)
        self.status = QLabel("等待中")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setMinimumWidth(60)
        self.stop = QPushButton("终止当前")
        self.stop.setToolTip("仅终止当前歌曲，队列中的下一首将继续下载")
        self.stop.clicked.connect(self.cancel_current)
        self.stop.setEnabled(False)
        self.stop_all = QPushButton("全部取消")
        self.stop_all.clicked.connect(self.cancel_all)
        self.stop_all.hide()
        self.details_button = QPushButton("队列详情 ›")
        self.details_button.setObjectName("Details")
        self.details_button.clicked.connect(self.open_details)
        for widget in (self.count, self.title, self.bar, self.status):
            widget.installEventFilter(self)
            widget.setCursor(Qt.CursorShape.PointingHandCursor)
            widget.setToolTip("点击查看下载队列")
        for widget in (self.count, self.title, self.bar, self.status, self.details_button, self.stop, self.stop_all):
            row.addWidget(widget)

    def eventFilter(self, widget, event):
        if (event.type() == QEvent.Type.MouseButtonRelease
                and event.button() == Qt.MouseButton.LeftButton
                and widget.rect().contains(event.position().toPoint())):
            self.open_details()
            return True
        return super().eventFilter(widget, event)

    def open_details(self):
        if self.details is None:
            self.details = QueueDetails(self)
        if not self.details.isVisible():
            self.details.refresh_queue()
            self.details.refresh_saved()
            self.details.tabs.setCurrentIndex(0 if self.current or not self.history.records else 1)
            self.details.show()
        elif self.details.isMinimized():
            self.details.showNormal()
        self.details.raise_()
        self.details.activateWindow()

    def _refresh_queue(self):
        if self.details and self.details.isVisible():
            self.details.refresh_queue()

    def enqueue(self, client, songs, target, allowed):
        if not songs:
            return
        if self.current is None:
            self.success = self.cancelled = 0
            self.removed = 0
            self.failures = []
        for song in songs:
            overrides = client.requests_overrides.get(song.get("source"), {})
            self.pending.append((song, Path(target).absolute(), allowed, dict(overrides)))
        if self.current is None:
            self._next()
        else:
            self._update_count()
            self._refresh_queue()

    def _update_count(self):
        index = self.success + self.cancelled - self.removed + len(self.failures) + 1
        self.count.setText(f"下载  {index}/{index + len(self.pending)}")
        self.stop_all.setVisible(bool(self.pending))

    def _next(self):
        if not self.pending:
            self.shutdown()
            failed = len(self.failures)
            self.count.setText("下载结束")
            self.title.setText(f"成功 {self.success} 首   ·   终止 {self.cancelled} 首   ·   失败 {failed} 首")
            self.title.setToolTip("\n".join(self.failures[:20]))
            self.bar.setRange(0, 100)
            self.bar.setValue(100 if self.success else 0)
            self.status.setText("有失败" if failed else "已结束")
            self.stop.setEnabled(False)
            self.stop_all.hide()
            self._refresh_queue()
            if self.success and self.details and self.details.isVisible():
                self.details.tabs.setCurrentIndex(1)
            return

        self.current = self.pending.popleft()
        self._update_count()
        song, target, *_ = self.current
        name = song.get("song_name") or "未知歌曲"
        self.title.setText(self.title.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, 235))
        self.title.setToolTip(f"{name}\n{target}")
        self.stop.setEnabled(True)
        self.bar.setRange(0, 0)
        self.status.setText("解析中" if song.get("qq_track") or song.get("search_track") else "准备中")
        self._refresh_queue()
        # 在下个事件循环再启动，连续失败的任务不会递归调用。
        self.launch.start(0)

    def _launch(self):
        _, target, *_ = self.current
        try:
            target.mkdir(parents=True, exist_ok=True)
            self.staging = TemporaryDirectory(prefix=".musicdl-", dir=target)
            if self.process is None:
                ctx = get_context("spawn")
                self.pipe, child = ctx.Pipe()
                self.process = ctx.Process(target=_worker, args=(child,), daemon=True)
                try:
                    self.process.start()
                finally:
                    child.close()
            else:
                self._send()
            self.timer.start()
        except Exception as exc:
            self._stop_worker()
            self._finish("error", str(exc))

    def _send(self):
        song, _, allowed, overrides = self.current
        self.pipe.send((song, self.staging.name, allowed, self.short_names, overrides))

    def _poll(self):
        try:
            while self.pipe and self.pipe.poll():
                event, value = self.pipe.recv()
                if event == "ready":
                    self._send()
                elif event == "loading":
                    self.status.setText("下载中")
                elif event == "progress":
                    received, total = value
                    if total:
                        percent = min(100, int(100 * received / total))
                        self.bar.setRange(0, 100)
                        self.bar.setValue(percent)
                        self.status.setText(f"{percent}%" if percent < 100 else "写入中")
                    else:
                        self.status.setText(f"{received / 1048576:.1f} MB")
                else:
                    self._finish(event, value)
                    return
                if self.details and self.details.isVisible():
                    self.details.refresh_progress()
        except Exception as exc:
            self._stop_worker()
            self._finish("error", str(exc) or "下载进程已退出")

    def _finish(self, event, value):
        self.timer.stop()
        self.launch.stop()
        song, target, *_ = self.current
        if event == "done":
            filename, base = value
            audio = Path(self.staging.name) / filename
            try:
                destination = audio.replace(target / (base + audio.suffix))
                lyrics = audio.with_suffix(".lrc")
                if lyrics.exists():
                    lyrics.replace(target / (base + ".lrc"))
                self.success += 1
            except OSError as exc:
                event, value = "error", str(exc)
            else:
                self.history.add(track_labels(song, self.sources), destination)
                if self.details and self.details.isVisible():
                    self.details.refresh_saved()
        if event == "error":
            self.failures.append(f"{song.get('song_name')}：{value}")
        if self.staging:
            self.staging.cleanup()
            self.staging = None
        self._next()

    def cancel_job(self, job):
        if job is self.current:
            self.cancel_current()
            return
        # 同一首歌曲可能重复入队，按任务身份移除，避免误删另一条。
        for index, queued in enumerate(self.pending):
            if queued is job:
                del self.pending[index]
                self.cancelled += 1
                self.removed += 1
                self._update_count()
                self._refresh_queue()
                break

    def cancel_current(self):
        if self.current is not None:
            self._stop_worker()
            self.cancelled += 1
            self._finish("cancelled", None)

    def cancel_all(self):
        self.cancelled += len(self.pending)
        self.pending.clear()
        self.cancel_current()

    def _stop_worker(self):
        if self.process is not None:
            if self.process.is_alive():
                self.process.terminate()
                self.process.join(0.25)
                if self.process.is_alive():
                    self.process.kill()
                    self.process.join()
            self.process.close()
            self.process = None
        if self.pipe:
            self.pipe.close()
            self.pipe = None

    def shutdown(self):
        self.timer.stop()
        self.launch.stop()
        self._stop_worker()
        if self.staging:
            self.staging.cleanup()
            self.staging = None
        self.pending.clear()
        self.current = None
