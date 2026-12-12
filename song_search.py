"""搜索曲目资料。仅在下载时解析所选歌曲的实际音频地址。"""

from concurrent.futures import ThreadPoolExecutor, as_completed
from html import unescape
import re

from PySide6.QtCore import QThread, Signal
import requests

import qq_playlist

KUGOU = "KugouMusicClient"
KUWO = "KuwoMusicClient"
NETEASE = "NeteaseMusicClient"
QQ = qq_playlist.SOURCE
TIMEOUT = (4, 8)


def _clean(value):
    return unescape(re.sub(r"</?em>", "", str(value or ""), flags=re.I)).strip()


def _track(source, raw):
    if source == QQ:
        # QQ 搜索和歌单的曲目结构相同。保留搜索标记以区分两种界面。
        song = qq_playlist.track_info(raw)
        song["from_search"] = True
        return song
    if source == KUGOU:
        identifier = raw.get("hash")
        title = raw.get("songname") or raw.get("filename")
        artists = raw.get("singername")
        album = raw.get("album_name")
        seconds = raw.get("duration")
        cover = (raw.get("trans_param") or {}).get("union_cover") or raw.get("imgurl")
        lossless = bool(raw.get("sqhash") or raw.get("sqfilesize"))
    elif source == NETEASE:
        identifier = raw.get("id")
        title = raw.get("name")
        artists = "、".join(a["name"] for a in raw.get("ar") or [] if a.get("name"))
        album = (raw.get("al") or {}).get("name")
        cover = (raw.get("al") or {}).get("picUrl")
        seconds = (raw.get("dt") or 0) / 1000
        lossless = bool(raw.get("sq") or raw.get("hr"))
    else:
        identifier = str(raw.get("MUSICRID") or "").removeprefix("MUSIC_")
        title = raw.get("SONGNAME") or raw.get("NAME")
        artists = raw.get("ARTIST")
        album = raw.get("ALBUM")
        seconds = raw.get("DURATION")
        cover = raw.get("hts_MVPIC") or raw.get("pic")
        lossless = "FLAC" in str(raw.get("FORMATS", "")).upper() if raw.get("FORMATS") else None
    if not identifier or not title:
        raise ValueError("音源未返回曲目标识或歌名")
    duration = int(float(seconds or 0))
    return {
        "source": source, "identifier": str(identifier), "search_track": raw,
        "song_name": _clean(title), "singers": _clean(artists), "album": _clean(album),
        "cover_url": (cover or "").replace("{size}", "150"),
        "duration": f"{duration // 60:02d}:{duration % 60:02d}" if duration else "—",
        "format": "待解析", "file_size": "—", "lossless": lossless,
    }


def _pages(client, keyword):
    source = client.source
    limit = client.search_size_per_source
    if source == QQ:
        for args in client._constructsearchurls(keyword):
            response = client.session.post(args["url"], data=args["data"], timeout=TIMEOUT)
            response.raise_for_status()
            key = "music.search.SearchCgiService.DoSearchForQQMusicMobile"
            data = response.json()[key]
            if data.get("code"):
                response = client.session.get(args["url"], params={"data": args["data"]}, timeout=TIMEOUT)
                response.raise_for_status()
                data = response.json()[key]
            if data.get("code"):
                raise ValueError("QQ 音乐暂时无法搜索")
            yield data["data"]["body"].get("item_song", [])
        return

    if source == KUWO:
        for url in client._constructsearchurls(keyword):
            response = client.session.get(url.replace("http://", "https://", 1), timeout=TIMEOUT)
            response.raise_for_status()
            yield response.json()["abslist"]
        return

    size = min(limit, 30)
    for offset in range(0, limit, size):
        if source == KUGOU:
            response = client.session.get(
                "https://mobiles.kugou.com/api/v3/search/song",
                params={"keyword": keyword, "format": "json", "page": offset // size + 1, "pagesize": size},
                timeout=TIMEOUT,
            )
            response.raise_for_status()
            data = response.json()
            if data.get("status") != 1:
                raise ValueError("酷狗暂时无法搜索")
            yield data["data"]["info"]
        else:
            response = client.session.get(
                "https://music.163.com/api/cloudsearch/pc",
                params={"s": keyword, "type": 1, "offset": offset, "limit": size},
                timeout=TIMEOUT,
            )
            response.raise_for_status()
            data = response.json()
            if data.get("code") != 200:
                raise ValueError("网易云暂时无法搜索")
            yield data["result"].get("songs", [])


def search_source(client, keyword, cancelled, songs):
    seen = set()
    pages = _pages(client, keyword)
    while not cancelled():
        page = next(pages, None)
        if not page or cancelled():
            break
        count = len(songs)
        for raw in page:
            try:
                song = _track(client.source, raw)
            except (KeyError, ValueError, TypeError, AttributeError):
                continue
            if song["identifier"] not in seen:
                seen.add(song["identifier"])
                songs.append(song)
            if len(songs) >= client.search_size_per_source:
                return songs
        if not songs:
            raise ValueError("音源返回的曲目格式异常")
        if len(songs) == count:
            break
    return songs


def resolve_song(client, song, allowed):
    if not song.get("search_track"):
        return qq_playlist.resolve_song(client, song, allowed)
    source = client.music_clients[song["source"]]
    raw = dict(song["search_track"])
    if song["source"] == KUGOU and allowed and "flac" in allowed and raw.get("sqhash"):
        raw["hash"] = raw["sqhash"]
    resolved = source._parsewithofficialapiv1(search_result=raw, request_overrides={"timeout": TIMEOUT})
    if not resolved.with_valid_download_url or (allowed and resolved.ext not in allowed):
        raise ValueError("音源未提供所选音质的可用地址，请检查音质或访问权限")
    return resolved


class SearchThread(QThread):
    status_updated = Signal(str)
    completed = Signal(dict)
    error = Signal(str)

    def __init__(self, music_client, keyword, search_type, names):
        super().__init__()
        self.music_client = music_client
        self.keyword = keyword
        self.search_type = search_type
        self.names = names
        self.failures = {}

    def cancel(self):
        self.requestInterruption()

    def _search_one(self, source, songs):
        client = self.music_client.music_clients[source]
        if source in (KUGOU, NETEASE, KUWO, QQ):
            return search_source(client, self.keyword, self.isInterruptionRequested, songs)
        return client.search(
            keyword=self.keyword, num_threadings=self.music_client.clients_threadings[source],
            request_overrides=dict(self.music_client.requests_overrides[source]),
            rule=self.music_client.search_rules[source],
        )

    def _search(self):
        sources = self.music_client.music_clients
        results = {source: [] for source in sources}
        with ThreadPoolExecutor(max_workers=min(len(sources), 10)) as pool:
            tasks = {pool.submit(self._search_one, s, results[s]): s for s in sources}
            for index, future in enumerate(as_completed(tasks), 1):
                if self.isInterruptionRequested():
                    break
                source = tasks[future]
                name = self.names.get(source, source)
                try:
                    results[source] = future.result() or []
                except requests.Timeout:
                    self.failures[name] = "请求超时"
                except requests.exceptions.JSONDecodeError:
                    self.failures[name] = "音源返回格式异常"
                except requests.RequestException:
                    self.failures[name] = "连接失败"
                except ValueError as exc:
                    self.failures[name] = str(exc)
                except Exception as exc:
                    self.failures[name] = "返回数据异常"
                    print(f"{name} 搜索出错：{exc}")
                self.status_updated.emit(f"已搜索 {index}/{len(sources)} 个音源（{name}）")
        if not any(results.values()) and self.failures:
            details = "、".join(f"{name}（{reason}）" for name, reason in self.failures.items())
            raise ValueError(f"{details}。请检查网络或选择其他音乐源。")
        return results

    def run(self):
        try:
            if self.search_type == "QQ音乐歌单":
                songs = qq_playlist.fetch_playlist(
                    self.keyword, self.status_updated.emit, self.isInterruptionRequested
                )
                results = {QQ: songs}
            elif self.search_type == "搜索歌曲":
                results = self._search()
            else:
                self.status_updated.emit("正在解析歌单链接...")
                results = self.music_client.parseplaylist(self.keyword)
                if not isinstance(results, dict):
                    results = {"歌单": results}
            if not self.isInterruptionRequested():
                self.completed.emit(results)
        except Exception as exc:
            if not self.isInterruptionRequested():
                self.error.emit(str(exc))
