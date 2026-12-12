# MusicDownload

MusicDownload 是一款基于 PySide6 和 [musicdl](https://github.com/CharlesPikachu/musicdl) 的桌面音乐下载器。你可以按歌名或歌手搜索、粘贴 QQ 音乐公开歌单，筛选曲目后逐首或批量下载。下载进度显示在主窗口右下角，排队期间仍可继续搜索。

[快速启动](#快速启动) · [搜索与下载](#搜索与下载) · [QQ 音乐歌单](#qq-音乐歌单) · [音质筛选](#音质筛选) · [下载队列](#下载队列) · [常见问题](#常见问题) · [开发与测试](#开发与测试)

![主窗口中的音源选择、歌曲搜索结果和右下角下载进度](images/main.png)

本文截图来自当前程序，曲目、文件名和进度均为演示数据。

## 快速启动

以下命令均在包含 `musicdownload.py` 和 `requirements.txt` 的项目根目录执行。首次安装依赖需要联网。项目使用本机已有的 Python 3，已在 macOS、Apple Silicon、CPython 3.15.2 环境下验证。

### macOS 一键启动

本机已有 `python3` 和 `uv` 时，双击 [start.command](start.command) 即可启动。也可以在终端中运行，方便查看报错。

```bash
./start.command
```

脚本会进入项目目录，选取本机已安装的最新正式版常规 CPython，检查并安装 [requirements.txt](requirements.txt) 中的依赖，然后打开主窗口。它禁用了 Python 自动下载，不会安装旧版解释器。

- 默认使用 `.venv/`。如果现有环境的版本信息不匹配，脚本会改用 `.venv-<版本号>/`。
- 如果提示没有执行权限，运行 `chmod +x start.command` 后重试。
- 如果没有安装 uv，可直接使用下方的手动启动方式。

### macOS 或 Linux 手动启动

确认 `python3 --version` 指向要使用的本机版本。下面单独创建 `.venv-manual`，避免与一键启动的环境混用。

```bash
python3 -m venv .venv-manual
.venv-manual/bin/python -m pip install -r requirements.txt
.venv-manual/bin/python musicdownload.py
```

### Windows 手动启动

在 PowerShell 中运行以下命令。若本机没有 `py` 启动器，请用已安装的 Python 3 解释器路径替换第一行的 `py -3`。

```powershell
py -3 -m venv .venv-manual
.\.venv-manual\Scripts\python.exe -m pip install -r requirements.txt
.\.venv-manual\Scripts\python.exe musicdownload.py
```

手动安装完成后，日常启动只需执行对应平台的最后一行。若更新了依赖清单，请重新执行安装命令。

## 搜索与下载

1. **选择音源。** 默认勾选酷狗音乐和网易云音乐。可以改选 QQ 音乐、酷我音乐、咪咕音乐等。每个音源默认取 10 条，数量可设置为 1 至 999。
2. **搜索歌曲。** 保持「搜索歌曲」模式，输入歌名或歌手，按回车或点击「立即搜索」。同一首歌可能有多个来源或版本，可结合歌手、专辑、时长和来源判断。
3. **选择音质和目录。** 先选音质，再勾选歌曲。切换音质会重新生成列表并清除勾选。默认保存到工作目录下的 `已下载音乐/`，点击「浏览」可更改。
4. **提交下载。** 选择「下载范围」，点击「下载选中内容」，核对数量和目录后确认。只下载一首时，可右键点击歌名，直接选择下载该曲。

| 下载范围 | 加入队列的歌曲 |
| --- | --- |
| 勾选 | 当前列表中已打勾的歌曲 |
| 全选 | 当前列表中的所有歌曲，无需逐一勾选 |
| 未勾选 | 当前列表中没有打勾的歌曲 |

**只想浏览时，请保持「搜索后自动下载全部」未勾选。** 启用后，每次搜索或解析歌单成功，程序会直接将通过筛选的全部曲目加入队列，跳过手动确认。单独切换音质不会触发自动下载。

## QQ 音乐歌单

直接粘贴公开歌单链接或手机分享文字，按回车即可。程序会自动识别 QQ 音乐，无需勾选 QQ 音源，也不会改动原来的音源选择。

| 输入形式 | 示例或用法 |
| --- | --- |
| 网页链接 | `https://y.qq.com/n/ryqq/playlist/7707261125` |
| 手机分享链接 | `https://y.qq.com/n3/other/pages/details/playlist.html?platform=11&id=7707261125` |
| 分享文字、短链接 | 可粘贴包含链接的整段文字。短链接需要联网解析跳转。 |
| Markdown 链接 | `[歌单](https://y.qq.com/playlist.html?platform=11\&id=7707261125)` |
| 纯数字 ID | 先切换到「解析歌单链接」，再输入 `7707261125`。在「搜索歌曲」模式下，纯数字按关键词搜索。 |

分享地址中的 `\&`、`&amp;` 和 `\u0026` 会自动还原。程序按歌单顺序分页读取曲目，并按歌曲标识去重，不受「单源获取数量」限制。其他平台的歌单可勾选相应音源，在「解析歌单链接」模式下尝试读取，具体支持情况取决于音源。

## 音质筛选

搜索和歌单列表会先显示曲目信息。**「待解析」表示程序尚未取得实际音频地址。** 列表会按音源提供的格式和文件信息初筛，下载时再检查实际可用的格式。能看到歌曲不代表当前账号或音源允许下载该版本。

| 选项 | 主程序当前的筛选规则 |
| --- | --- |
| 全部音质 | 不限制文件格式，不保证取得最高码率 |
| 标准品质 | 接受 MP3、M4A、AAC、OGG、WMA，不区分 128 和 320 kbps |
| 高品质 | 与「无损品质」使用相同的格式条件 |
| 无损品质 | 接受 FLAC、WAV、APE、ALAC、WV、DSF、DFF |

「高品质」和「无损品质」目前显示相同的曲目。若要查找 320 kbps 的 MP3，请选择「标准品质」或「全部音质」。当前不能单独指定 320 kbps，也不会把有损文件转换成无损文件。

## 下载队列

右下角的 `2/4` 表示正在处理第 2 首，共 4 首。百分比表示**当前单曲**的进度。音源未提供总大小时，下载栏显示已接收的数据量。新提交的歌曲会追加到队尾，已排队歌曲保留提交时的保存目录和音质选择。

点击进度条、当前曲名或「队列详情」打开详情窗口。关闭详情窗口后下载会继续。退出主程序会停止下载，重启后不会恢复未完成的队列。

### 下载中

![下载中标签页中的单曲进度、等待列表和操作按钮](images/queue.png)

| 想做什么 | 操作 |
| --- | --- |
| 跳过当前歌曲 | 点击右下角「终止当前」或详情中的「终止」。程序会清理本次临时文件，并继续下一首。 |
| 取消某首排队歌曲 | 在对应行点击「移除」，不影响正在下载的歌曲。 |
| 停止整个队列 | 有歌曲等待时，点击右下角「全部取消」。 |
| 查看失败原因 | 队列结束后，将鼠标悬停在右下角统计文字上，可查看前 20 条失败信息。 |

### 已下载

![已下载标签页中的歌曲、来源、文件名和打开目录按钮](images/history.png)

「已下载」只记录成功保存的歌曲，最近下载的排在最前。悬停在文件名上可查看完整路径，点击「打开目录」可在文件管理器中定位保存目录。

- 主程序按 `歌名-歌手-专辑-歌曲标识.扩展名` 命名，缺失的专辑和标识会省略。音源提供歌词且成功生成歌词文件时，会同时保存同名 `.lrc`。
- **同名文件会在新文件下载成功后被替换。** 如需保留不同版本，请提前改名或更换保存目录。
- 下载记录保存在工作目录的 `.musicdl_temp/downloads.json`，包含曲名、歌手、来源和本地文件路径。相同路径只保留最新记录。程序不会自动扫描目录补录旧文件。
- 一键启动时，工作目录就是项目根目录。移动项目或音乐文件后，原记录中的绝对路径可能失效。分享项目时，请排除下载记录、临时目录和个人音乐文件。

## 常见问题

| 现象 | 排查方法 |
| --- | --- |
| 启动时提示缺少模块 | 确认安装依赖和启动程序使用同一环境。用一键脚本创建的环境可能不含 pip，可重新运行 `./start.command`。 |
| 移动或重命名目录后无法启动 | 虚拟环境的激活脚本可能仍指向旧位置。先按上面的命令直接调用环境内的 Python。若解释器链接也失效，请在新目录创建独立环境。 |
| 搜索不到歌曲 | 先切回「全部音质」，确认至少勾选一个音源。若提示连接失败或超时，请检查网络，或换用其他音源。 |
| 歌单解析失败 | 确认歌单已公开且非空。短链接失效时，可复制网页原链接，或在「解析歌单链接」模式输入数字 ID。 |
| 歌曲在列表中，但下载失败 | 查看右下角的失败原因，检查保存目录是否可写，再确认音源是否提供允许访问的对应音质。 |
| 已下载列表为空 | 确认启动时的工作目录和 `.musicdl_temp/downloads.json` 是否与上次一致。删除记录文件不会删除已经保存的音频。 |

## 开发与测试

项目依赖以 [requirements.txt](requirements.txt) 为准。当前固定使用 `musicdl==2.12.6`，部分音源适配依赖该版本的内部方法。升级前请验证搜索、歌单解析和下载流程。

| 文件 | 用途 |
| --- | --- |
| [musicdownload.py](musicdownload.py) | 主窗口、结果表格、音质筛选和下载入口 |
| [musicdownload_debug.py](musicdownload_debug.py) | 调试版入口，支持取消搜索，使用较短的文件名 |
| [song_search.py](song_search.py) | 并发搜索、曲目信息整理和下载前解析 |
| [qq_playlist.py](qq_playlist.py) | QQ 音乐分享链接识别、分页、去重和音质初筛 |
| [downloads.py](downloads.py) | 下载进程、进度反馈、队列调度和临时文件清理 |
| [queue_details.py](queue_details.py) | 队列详情和本地下载记录 |
| [cover.py](cover.py) | 按需加载并缓存专辑封面 |
| [tests/](tests/) | 搜索、歌单、下载中断和队列界面的回归测试 |

### 运行测试

在项目根目录使用已安装依赖的解释器运行。若实际环境目录是 `.venv-<版本号>` 或 `.venv-manual`，请相应替换路径。

```bash
# macOS / Linux
.venv/bin/python -m unittest discover -s tests -v
```

```powershell
# Windows
.\.venv-manual\Scripts\python.exe -m unittest discover -s tests -v
```

测试使用模拟的音源响应和本地 HTTP 服务生成的静音音频，不需要下载平台歌曲。测试通过后，仍可用公开歌单手动检查线上接口是否可用。

### 打包

打包脚本会调用 `pyinstaller`，分别生成带控制台的调试版和无控制台的主程序，默认输出到 `dist/`。请先按手动启动步骤创建 `.venv-manual` 并安装运行依赖，再在目标平台执行对应命令。

**macOS / Linux**

```bash
.venv-manual/bin/python -m pip install pyinstaller
PATH="$PWD/.venv-manual/bin:$PATH" bash make_release.sh
```

**Windows PowerShell**

```powershell
.\.venv-manual\Scripts\python.exe -m pip install pyinstaller
$env:Path = "$PWD\.venv-manual\Scripts;$env:Path"
.\make_release.bat
```

## 项目来源

本项目在 [MusicDownload](https://github.com/MrsEWE44/musicDownload) 和 [musicdl 图形界面示例](https://github.com/CharlesPikachu/musicdl/blob/master/examples/musicdlgui/musicdlgui.py) 的基础上修改。请遵守各音乐平台的使用条款，仅下载你有权保存的内容。
