import json
import unittest
from unittest.mock import Mock, patch

import requests

import qq_playlist as qq


class LinkTests(unittest.TestCase):
    def test_escaped_mobile_playlist(self):
        url = ("https://y.qq.com/n3/other/pages/details/playlist.html"
               "?platform=11&appshare=android_qq&id=7978977666&ADTAG=wxfshare")
        escaped = url.replace("&", r"\&")
        session = Mock()
        for text in (
            escaped, url.replace("&", r"\&amp;"), url.replace("&", r"\u0026"),
            url.replace("/", r"\/").replace("&", r"\\&"),
            f"[{url}]({escaped})", f"分享 [纯音乐]({escaped})。",
            f"[https://y.qq.com/playlist/123]({escaped})",
        ):
            with self.subTest(text=text):
                self.assertEqual(qq.qq_input(text), url)
                self.assertEqual(qq.resolve_id(qq.qq_input(text), session), "7978977666")
        self.assertEqual(qq.resolve_id(escaped, session), "7978977666")
        session.get.assert_not_called()

    def test_escaped_link_boundaries(self):
        self.assertIsNone(qq.qq_input("[https://y.qq.com/playlist/123](https://example.com/)"))
        url = r"https://y.qq.com/playlist.html?from=a%26id%3D123\&id=456"
        self.assertEqual(qq.qq_input(url), url.replace(r"\&", "&"))
        self.assertEqual(qq.resolve_id(qq.qq_input(url), Mock()), "456")

    def test_direct_links(self):
        session = Mock()
        for link in [
            "https://y.qq.com/n/ryqq/playlist/123?from=qq",
            "y.qq.com/n/yqq/playlist/123.html",
            "分享歌单《测试》 https://i.y.qq.com/n2/m/share/details/taoge.html?via=1&amp;id=123。复制链接",
            "https://y.qq.com/portal/playlist.html?disstid=123",
            "https://y.qq.com/#/playlist/123",
            "https://y.qq.com/n/ryqq_v2/playlist/123/",
            "https://y.qq.com/n/ryqq/playlist?dissid=123",
            "123",
        ]:
            with self.subTest(link=link):
                self.assertEqual(qq.resolve_id(qq.qq_input(link, True), session), "123")
        session.get.assert_not_called()

    def test_other_inputs(self):
        for text in ["123", "稻香", "https://music.163.com/#/playlist?id=123",
                     "https://y.qq.com.example.org/playlist/123", "https://noty.qq.com/playlist/123"]:
            self.assertIsNone(qq.qq_input(text))
        for path in ["songDetail/123", "albumDetail/123", "playlist/0", "playlist/123bad"]:
            with self.assertRaises(ValueError):
                qq.resolve_id("https://y.qq.com/n/ryqq/" + path, Mock())

    def test_share_redirect(self):
        session = Mock()
        session.get.side_effect = [
            Mock(headers={"Location": "/s/abc"}),
            Mock(headers={}, text='window.location.href = "https://i.y.qq.com/taoge.html?id=123";'),
        ]
        link = qq.qq_input("分享 https://c6.y.qq.com/base/fcgi-bin/u?__=t-1！")
        self.assertEqual(qq.resolve_id(link, session), "123")
        self.assertEqual(session.get.call_count, 2)
        self.assertFalse(session.get.call_args.kwargs["allow_redirects"])

    def test_redirect_to_unrelated_site(self):
        session = Mock()
        session.get.return_value.headers = {"Location": "https://example.org/playlist/123"}
        with self.assertRaisesRegex(ValueError, "非 QQ"):
            qq.resolve_id("https://c6.y.qq.com/base/fcgi-bin/u?__=a", session)
        session.get.assert_called_once()


class PlaylistTests(unittest.TestCase):
    @patch("requests.Session.get")
    def test_pages_and_deduplication(self, get):
        def page(*mids):
            response = Mock()
            tracks = [{"mid": mid, "title": mid, "interval": 125, "singer": [{"name": "歌手"}]}
                      for mid in mids]
            response.json.return_value = {"req_0": {"data": {"songlist": tracks, "total_song_num": 4}}}
            return response

        get.side_effect = [page("a", "b"), page("b", "c")]
        songs = qq.fetch_playlist("123")
        self.assertEqual([s["identifier"] for s in songs], ["a", "b", "c"])
        self.assertEqual(songs[0]["duration"], "02:05")
        self.assertEqual(songs[1]["singers"], "歌手")
        self.assertEqual(json.loads(get.call_args.kwargs["params"]["data"])["req_0"]["param"]["song_begin"], 2)

    @patch("requests.Session.get")
    def test_errors(self, get):
        get.return_value.json.return_value = {"req_0": {"code": 1}}
        with self.assertRaisesRegex(ValueError, "公开"):
            qq.fetch_playlist("123")
        get.return_value.json.return_value = {"req_0": {"data": {"songlist": []}}}
        with self.assertRaisesRegex(ValueError, "非空"):
            qq.fetch_playlist("123")
        get.side_effect = requests.Timeout()
        with self.assertRaisesRegex(ValueError, "网络"):
            qq.fetch_playlist("123")

    def test_download_by_mid_and_quality(self):
        source = Mock(work_dir="temp")
        client = Mock(music_clients={qq.SOURCE: source})
        track = {"mid": "the-id", "file": {"size_128mp3": 40, "size_flac": 0}}
        song = qq.track_info(track)
        self.assertTrue(qq.matches_quality(song, ["mp3"]))
        self.assertFalse(qq.matches_quality(song, ["flac"]))
        parsed = Mock(with_valid_download_url=True, ext="mp3")
        source._parsewithofficialapiv1.return_value = parsed
        self.assertIs(qq.resolve_song(client, song), parsed)
        self.assertEqual(parsed.work_dir, "temp")
        self.assertEqual(source._parsewithofficialapiv1.call_args.kwargs["search_result"]["mid"], "the-id")
        with self.assertRaises(ValueError):
            qq.resolve_song(client, song, ["flac"])
        other = {"source": "KuwoMusicClient"}
        self.assertIs(qq.resolve_song(client, other), other)
