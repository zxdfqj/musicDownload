"""QQ 音乐公开歌单。仅在下载时解析选中曲目的音频地址。"""

import html
import json
import re
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit

import requests

SOURCE = "QQMusicClient"
TIMEOUT = (4, 10)
PAGE_SIZE = 100
URL = re.compile(r"""(?:https?://|(?<![\w./-])(?:[a-z0-9-]+\.)*y\.qq\.com/)[^\s<>"'，。；！【】《》（）\u4e00-\u9fff]+""", re.I)
ID = re.compile(r"[1-9][0-9]{0,18}")
PLAYLIST = re.compile(r"/(?:playlist|taoge|diss)(?:/([0-9]+))?(?:\.html?)?/?$", re.I)
MARKDOWN_LINK = re.compile(r"\[[^\[\]\n]*\]\(\s*<?(https?://[^\s)>]+)>?(?:\s+\"[^\"]*\")?\s*\)", re.I)


def _share_text(text):
    # 只还原复制时转义的分隔符，保留参数值中的 %26、%3D 等 URL 编码。
    text = html.unescape(text.strip()).replace(r"\u0026", "&")
    text = re.sub(r"\\+([/&?=])", r"\1", text)
    # 链接标题本身也可能是网址，优先使用括号中的实际地址。
    return MARKDOWN_LINK.sub(r" \1 ", text).strip()


def _qq_url(url):
    parts = urlsplit(url)
    host = parts.hostname or ""
    return (parts.scheme in ("http", "https") and not parts.username
            and (host == "y.qq.com" or host.endswith(".y.qq.com") or host == "music.qq.com")
            and parts.port in (None, 80, 443))


def qq_input(text, playlist_mode=False):
    """普通数字搜索保留原行为。只有在歌单模式下才将纯数字解释为歌单 ID。"""
    text = _share_text(text)
    if playlist_mode and ID.fullmatch(text):
        return text
    for match in URL.finditer(text):
        url = match.group().rstrip(".,;!)]}、”’")
        if "://" not in url:
            url = "https://" + url
        try:
            if _qq_url(url):
                return url
        except ValueError:
            continue
    return None


def _extract_id(url):
    parts = urlsplit(url)
    # 兼容旧版网页将路由和查询参数放在 # 后面的链接。
    for route in (urlsplit(parts.fragment), parts):
        path = "/" + unquote(route.path).lstrip("/")
        match = PLAYLIST.search(path)
        if match and match[1]:
            return match[1] if ID.fullmatch(match[1]) else None
        params = {key.lower(): val for key, val in parse_qsl(route.query)}
        for key in ("disstid", "dissid", "playlistid", "tid", "id"):
            if key in ("tid", "id") and not match:
                continue
            value = params.get(key, "")
            if ID.fullmatch(value):
                return value
    return None


def resolve_id(value, session):
    if ID.fullmatch(value):
        return value
    url = _share_text(value)
    for _ in range(5):
        if not _qq_url(url):
            raise ValueError("分享链接跳转到了非 QQ 音乐网站，请复制歌单原链接。")
        if playlist_id := _extract_id(url):
            return playlist_id
        parts = urlsplit(url)
        if not (parts.path.rstrip("/") == "/base/fcgi-bin/u" or
                parts.hostname == "c6.y.qq.com" or parts.path.startswith("/s/")):
            break
        # 分享短链可能只支持 GET，也可能通过页面脚本跳转。
        response = session.get(url, timeout=TIMEOUT, allow_redirects=False)
        response.raise_for_status()
        target = response.headers.get("Location")
        if not target:
            page = html.unescape(response.text.replace(r"\/", "/"))
            redirect = re.search(r"""location(?:\.href\s*=|\.replace\(|\s*=)\s*['"]([^'"]+)""", page)
            if not redirect:
                break
            target = redirect[1]
        url = urljoin(url, _share_text(target))
    raise ValueError("未识别到 QQ 音乐歌单，请分享歌单页面，或在「解析歌单链接」模式输入歌单 ID。")


def _page(session, playlist_id, offset):
    payload = {
        "comm": {"ct": 24, "cv": 0},
        "req_0": {
            "module": "music.srfDissInfo.aiDissInfo", "method": "uniform_get_Dissinfo",
            "param": {"disstid": int(playlist_id), "tag": 1, "userinfo": 1,
                      "song_begin": offset, "song_num": PAGE_SIZE, "orderlist": 1},
        },
    }
    response = session.get(
        "https://u.y.qq.com/cgi-bin/musicu.fcg",
        headers={"Referer": f"https://y.qq.com/n/ryqq/playlist/{playlist_id}"},
        params={"data": json.dumps(payload, separators=(",", ":"))}, timeout=TIMEOUT,
    )
    response.raise_for_status()
    result = response.json()
    request = result.get("req_0") or {}
    data = request.get("data") or {}
    if any(obj.get("code", 0) for obj in (result, request, data)) or not data:
        raise ValueError("QQ 音乐未返回歌单，请检查链接、歌单公开状态及访问权限。")
    return data


def track_info(track):
    album = track.get("album") or {}
    mid = album.get("mid")
    seconds = int(track.get("interval") or 0)
    return {
        "source": SOURCE, "identifier": track["mid"], "qq_track": track,
        "song_name": track.get("title") or track.get("name") or "未知歌曲",
        "singers": "、".join(s["name"] for s in track.get("singer") or [] if s.get("name")),
        "album": album.get("title") or album.get("name") or "",
        "cover_url": f"https://y.gtimg.cn/music/photo_new/T002R150x150M000{mid}.jpg" if mid else "",
        "duration": f"{seconds // 60:02d}:{seconds % 60:02d}",
        "format": "待解析", "file_size": "—",
    }


def fetch_playlist(value, progress=None, cancelled=None):
    songs = []
    offset = 0
    seen = set()
    try:
        with requests.Session() as session:
            session.headers.update({"User-Agent": "Mozilla/5.0"})
            playlist_id = resolve_id(value, session)
            while True:
                if cancelled and cancelled():
                    return []
                data = _page(session, playlist_id, offset)
                tracks = data.get("songlist") or []
                total = int(data.get("total_song_num") or 0)
                if not tracks:
                    if offset and offset < total:
                        raise ValueError(f"QQ 音乐只返回了前 {offset}/{total} 首，请稍后重试。")
                    break
                before = len(seen)
                for track in tracks:
                    mid = track.get("mid")
                    if mid and mid not in seen:
                        songs.append(track_info(track))
                        seen.add(mid)
                offset += len(tracks)
                if progress:
                    progress(f"已读取 QQ 音乐歌单 {offset}/{total or '?'} 首")
                if offset > len(tracks) and len(seen) == before:
                    raise ValueError("QQ 音乐返回重复分页，请稍后重试。")
                if (total and offset >= total) or (not total and len(tracks) < PAGE_SIZE):
                    break
    except requests.exceptions.JSONDecodeError as exc:
        raise ValueError("QQ 音乐返回了无效的歌单数据，请稍后重试。") from exc
    except requests.RequestException as exc:
        raise ValueError("无法连接 QQ 音乐，请检查网络或稍后重试。") from exc
    if not songs:
        raise ValueError("未读取到歌曲，请确认歌单非空且已公开。")
    return songs


def matches_quality(song, allowed):
    """列表中的文件信息只用于初筛，实际可用格式在下载前再次检查。"""
    sizes = song["qq_track"].get("file") or {}
    if not allowed or not sizes:
        return True
    keys = ("flac", "ape", "hires") if "flac" in allowed else ("128mp3", "320mp3", "192ogg", "96aac", "192aac")
    return any(sizes.get("size_" + key) for key in keys)


def resolve_song(client, song, allowed=None):
    if not song.get("qq_track"):
        return song
    # musicdl 2.12.6 的单曲解析器接收原始 QQ 曲目，避免按歌名搜索时匹配到其他版本。
    qq = client.music_clients[SOURCE]
    track = dict(song["qq_track"])
    resolved = qq._parsewithofficialapiv1(search_result=track, request_overrides={"timeout": TIMEOUT})
    if not resolved.with_valid_download_url or (allowed and resolved.ext not in allowed):
        raise ValueError("QQ 音乐未提供符合所选音质的可用地址")
    resolved.work_dir = qq.work_dir
    return resolved
