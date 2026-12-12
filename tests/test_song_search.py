import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import requests

from song_search import KUGOU, KUWO, NETEASE, QQ, SearchThread, resolve_song


def source(name, limit=10):
    return Mock(source=name, search_size_per_source=limit)


def thread(*clients):
    catalog = SimpleNamespace(music_clients={c.source: c for c in clients})
    return SearchThread(catalog, "情动", "搜索歌曲", {KUWO: "酷我音乐", KUGOU: "酷狗音乐"})


def response(data):
    r = Mock()
    r.json.return_value = data
    return r


class SearchTests(unittest.TestCase):
    def test_search_does_not_resolve_audio(self):
        kg = source(KUGOU)
        track = {"songname": "<em>情动</em>", "singername": "水晶蝶", "hash": "single",
                 "duration": 210, "sqhash": "lossless"}
        kg.session.get.return_value = response({"status": 1, "data": {"info": [track, track]}})
        job = thread(kg)
        songs = job._search()[KUGOU]
        self.assertEqual(len(songs), 1)
        self.assertEqual((songs[0]["song_name"], songs[0]["duration"]), ("情动", "03:30"))
        self.assertEqual(kg.session.get.call_args.kwargs["params"]["keyword"], "情动")
        kg._parsewithofficialapiv1.assert_not_called()
        kg._parsewithofficialapiv1.return_value = Mock(with_valid_download_url=True, ext="flac")
        resolve_song(job.music_client, songs[0], ["flac"])
        self.assertEqual(kg._parsewithofficialapiv1.call_args.kwargs["search_result"]["hash"], "lossless")
        self.assertEqual(track["hash"], "single")

    def test_partial_failure_does_not_drop_other_sources(self):
        kw, ne = source(KUWO), source(NETEASE)
        kw._constructsearchurls.return_value = ["http://www.kuwo.cn/search"]
        kw.session.get.side_effect = requests.Timeout()
        items = [{"name": "情动", "id": 1, "ar": [{"name": "水晶蝶"}], "dt": 210000}]
        ne.session.get.return_value = response({"code": 200, "result": {"songs": items}})
        job = thread(kw, ne)
        songs = job._search()[NETEASE]
        self.assertEqual(job.failures, {"酷我音乐": "请求超时"})
        self.assertEqual(songs[0]["duration"], "03:30")
        self.assertEqual(songs[0]["singers"], "水晶蝶")

    def test_paging_and_limit(self):
        kg = source(KUGOU, 31)
        page = lambda start: response({"status": 1, "data": {"info": [
            {"hash": str(i), "songname": "test"} for i in range(start, start + 30)]}})
        kg.session.get.side_effect = [page(0), page(30)]
        self.assertEqual(len(thread(kg)._search()[KUGOU]), 31)
        self.assertEqual(kg.session.get.call_args.kwargs["params"]["page"], 2)
        kg.session.get.side_effect = [page(0), requests.Timeout()]
        self.assertEqual(len(thread(kg)._search()[KUGOU]), 30)

    def test_empty_is_distinct_from_failure(self):
        kg = source(KUGOU)
        kg.session.get.return_value = response({"status": 1, "data": {"info": []}})
        self.assertEqual(thread(kg)._search(), {KUGOU: []})
        kg.session.get.side_effect = requests.ConnectionError()
        with self.assertRaisesRegex(ValueError, "酷狗音乐.*连接失败"):
            thread(kg)._search()

    def test_qq_search(self):
        qq = source(QQ)
        key = "music.search.SearchCgiService.DoSearchForQQMusicMobile"
        qq._constructsearchurls.return_value = [{"url": "https://u.y.qq.com/", "data": b"{}"}]
        qq.session.post.return_value = response({key: {"code": 2001}})
        qq.session.get.return_value = response({key: {"code": 0, "data": {"body": {
            "item_song": [{"title": "情动", "mid": "mid-id"}]}}}})
        song = thread(qq)._search()[QQ][0]
        self.assertTrue(song["from_search"])
        self.assertEqual(song["identifier"], "mid-id")
