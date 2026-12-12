"""使用本地生成的静音音频，实际传输并中断当前下载。"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from time import monotonic
import unittest
from unittest.mock import patch
import wave

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from musicdl.modules import SongInfo
from musicdownload import MusicDownloader
from musicdownload_debug import MusicDownloader as DebugWindow
from types import SimpleNamespace


def silent_wav():
    data = BytesIO()
    with wave.open(data, "wb") as stream:
        stream.setparams((1, 2, 44100, 0, "NONE", ""))
        stream.writeframes(bytes(44100 * 2 * 6))
    return data.getvalue()


class LocalAudio(BaseHTTPRequestHandler):
    audio = silent_wav()

    def log_message(self, *args):
        pass

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(self.audio)))
        self.end_headers()
        if self.path == "/slow":
            self.wfile.write(self.audio[:131072])
            # 剩余数据不发送，客户端必须能主动断开。
            self.connection.settimeout(12)
            try:
                if not self.connection.recv(1):
                    self.server.disconnected.set()
            except ConnectionResetError:
                self.server.disconnected.set()
        else:
            self.wfile.write(self.audio)


class DownloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), LocalAudio)
        cls.server.disconnected = Event()
        Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.target = Path(tmp.name)
        self.history = self.target / "records" / "downloads.json"
        self.enterContext(patch("downloads.HISTORY_FILE", self.history))

    def window(self, cls):
        win = cls()
        win.music_client = SimpleNamespace(requests_overrides={})
        win.save_dir = str(self.target)
        win.show()
        self.addCleanup(win.close)
        self.addCleanup(win.download_panel.shutdown)
        return win

    def song(self, name):
        return SongInfo(
            source="QQMusicClient", song_name=name, singers="artist", ext="wav",
            identifier=name, lyric="[00:00.00]test",
            download_url=f"http://127.0.0.1:{self.server.server_port}/{name}",
            download_url_status={"ok": True},
        )

    def wait_until(self, predicate, seconds=15):
        end = monotonic() + seconds
        while not predicate():
            if monotonic() >= end:
                self.fail("下载状态未按预期更新")
            QTest.qWait(30)

    def test_stop_one_continue_queue(self):
        win = self.window(MusicDownloader)
        panel = win.download_panel
        self.server.disconnected.clear()
        win._start_download_task([self.song("slow"), self.song("next")])
        self.wait_until(lambda: 0 < panel.bar.value() < 100 or panel.current is None)
        self.assertIsNotNone(panel.current, panel.failures)
        self.assertEqual(panel.count.text(), "下载  1/2")
        self.assertIsNone(self.app.activeModalWidget())
        self.assertTrue(panel.stop.isEnabled())
        panel.stop.click()
        self.assertEqual(panel.title.text(), "next")
        self.assertTrue(self.server.disconnected.wait(2))
        self.wait_until(lambda: panel.current is None)
        self.assertEqual(panel.failures, [])
        self.assertEqual((panel.success, panel.cancelled), (1, 1))
        self.assertFalse(panel.stop.isEnabled())
        self.assertEqual(sorted(p.name for p in self.target.iterdir() if p.is_file()),
                         ["next-artist-next.lrc", "next-artist-next.wav"])
        self.assertIsNone(self.app.activeModalWidget())

    def test_cancel_during_startup(self):
        win = self.window(DebugWindow)
        panel = win.download_panel
        win._start_download_task([self.song("one")])
        panel.stop.click()
        self.assertEqual(panel.cancelled, 1)
        self.assertIsNone(panel.current)
        self.assertEqual(list(self.target.iterdir()), [])
        win._start_download_task([self.song("two")])
        win._start_download_task([self.song("three")])
        panel.stop_all.click()
        self.assertEqual(panel.cancelled, 2)
        self.assertEqual(list(self.target.iterdir()), [])

    def test_cancel_does_not_replace_existing_file(self):
        win = self.window(MusicDownloader)
        panel = win.download_panel
        old = self.target / "slow-artist-slow.wav"
        old.write_bytes(b"previous version")
        win._start_download_task([self.song("slow")])
        self.wait_until(lambda: 0 < panel.bar.value() < 100 or panel.current is None)
        self.assertIsNotNone(panel.current, panel.failures)
        panel.stop.click()
        self.assertEqual(panel.cancelled, 1)
        self.assertEqual(list(self.target.iterdir()), [old])
        self.assertEqual(old.read_bytes(), b"previous version")

    def test_invalid_target(self):
        win = self.window(MusicDownloader)
        file = self.target / "file"
        file.touch()
        win.save_dir = str(file)
        win._start_download_task([self.song("one"), self.song("two")])
        panel = win.download_panel
        self.wait_until(lambda: panel.current is None)
        self.assertEqual(len(panel.failures), 2)
        self.assertIsNone(panel.process)

    def test_failed_track_and_appended_track(self):
        win = self.window(DebugWindow)
        panel = win.download_panel
        bad = self.song("unavailable")
        bad.download_url = None
        win._start_download_task([bad])
        win._start_download_task([self.song("ok")])
        self.wait_until(lambda: panel.current is None)
        self.assertEqual(len(panel.failures), 1, panel.failures)
        self.assertEqual(panel.success, 1)
        self.assertTrue((self.target / "ok - artist.wav").is_file())
        self.assertFalse(any(self.target.glob(".musicdl-*")))
        panel.open_details()
        self.assertEqual(panel.details.saved.rowCount(), 1)
        self.assertEqual(panel.details.saved.item(0, 0).text(), "ok")

    def test_queue_details_live_and_reopen(self):
        win = self.window(MusicDownloader)
        panel = win.download_panel
        self.assertIsNone(panel.details)
        QTest.mouseClick(panel.bar, Qt.MouseButton.LeftButton)
        dialog = panel.details
        self.assertTrue(dialog.isVisible())
        self.assertTrue(dialog.empty_active.isVisible())
        self.assertEqual(dialog.tabs.count(), 2)
        self.assertIsNone(self.app.activeModalWidget())

        duplicate = self.song("next")
        win._start_download_task([self.song("slow"), duplicate, duplicate])
        self.assertEqual(dialog.active.rowCount(), 3)
        keep = panel.pending[0]
        dialog.active.cellWidget(2, 4).click()
        self.assertEqual(dialog.active.rowCount(), 2)
        self.assertEqual(panel.count.text(), "下载  1/2")
        self.assertIs(panel.pending[0], keep)
        self.assertEqual(dialog.active.item(1, 3).text(), "等待中")
        self.wait_until(lambda: 0 < panel.bar.value() < 100)
        self.assertEqual(dialog.current_bar.value(), panel.bar.value())
        self.assertEqual(dialog.current_status.text(), panel.status.text())
        dialog.close()
        self.assertFalse(dialog.isVisible())
        self.assertTrue(panel.process.is_alive())
        panel.details_button.click()
        self.assertIs(dialog, panel.details)
        dialog.active.cellWidget(0, 4).click()
        self.assertEqual(dialog.active.item(0, 0).text(), "next")
        self.wait_until(lambda: panel.current is None)
        self.assertEqual(dialog.active.rowCount(), 0)
        self.assertEqual(dialog.saved.rowCount(), 1)
        self.assertEqual(dialog.tabs.currentIndex(), 1)
        self.assertEqual(dialog.saved.item(0, 0).text(), "next")
        self.assertEqual(dialog.saved.item(0, 2).text(), "QQ音乐")
        self.assertNotIn("127.0.0.1", self.history.read_text())
        dialog.close()
        other = self.window(DebugWindow)
        other.download_panel.open_details()
        history = other.download_panel.details
        self.assertEqual(history.saved.rowCount(), 1)
        with patch("queue_details.QDesktopServices.openUrl", return_value=True) as open_url:
            history.saved.cellWidget(0, 4).click()
            self.assertEqual(open_url.call_args.args[0].toLocalFile(), str(self.target))
