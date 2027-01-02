# Ecut 2.5

Ecut 是一款在电脑本地运行的视频剪辑器。打开浏览器就能在时间轴上剪辑，也可以通过 MCP 让 Codex 调整片段、查看批注和导出 MP4。

## 每完成一段就能审看

正式修改逐段送到当前时间线。新片段带青绿色标记，点标记或「审看第 N 段」直接定位。看完可以逐段清除，也可以点「全部审完」。标记仅供当前标签页审看，不会进入成片。每段修改都可单独撤销，在已处理记录中可以查看说明和对比。

渲染程序先用 `get_timeline` 确认当前工程、版本和手动修改。每完成一段，用 MCP 的 `deliver_clip` 传入 `id`、`expected`、`clip`（从 1 开始）、本机绝对路径 `path`，还可填写 `summary`。本机 Python 程序也可调用 `mcp_server.deliver_clip`。新视频的时刻应和原素材对应，覆盖当前出点。片段保留原剪辑点、字幕、速度、音量和适配设置，内嵌原声随新文件更新。根据回执核对 `lastDelivery` 和下一次提交所需的版本。遇到手动编辑、版本变化或受保护片段时停止覆盖，核对现有修改。尚未选定的风格小样只走预览流程。

## 在右侧看实时修改

Codex 在外部渲染时，可把当前处理好的画面和进度持续发到 Ecut 的预览框。播放、拖动或编辑时，预览会收起。点「查看实时」可再次展开。正式提交后，右侧同步显示新时间线。切换工程或修改版本后，旧预览自动失效。

渲染脚本可在 Ecut 目录使用以下方式接入。先用 `get_timeline` 取得当前工程和版本。每次传入本次处理后的一张 PIL 图片或 JPEG 字节，进度为 0 到 100。

```python
from live_client import LivePreview

with LivePreview(project_id, revision, message="正在调整画面") as live:
    for image, percent in render():
        if live.stopped:
            break
        live.frame(image, progress=percent)
```

MCP 也可使用 `live_preview`。先发 `start`，用返回的 token 和 nextSeq 发送 `frame` 及本机 JPEG 的绝对路径 imagePath，最后发送 `finish` 或 `cancel`。预览仅在本机内存保存最新一帧，停止更新两分钟后失效。重新核对工程后再用 `edit_timeline` 提交，手动改动优先。

## 一次对比四种全片风格

点「美颜调色」，从当前时间线生成清透明亮、奶油暖调、冷调电影和复古胶片四个静音样片。打开「批注 → 已处理」查看修改明细，点「对比」把四个版本同步放进预览框。右上角显示风格名，点画面可单独放大，按 Esc 返回。预览保存在本机，不会改写时间线。同一工程版本再次点击可立即调出已生成的预览。

告诉 Codex 选中的版本后，可通过 `style_previews` 读取源素材剪辑信息和调色参数。保留后续手动修改，用源素材制成正片。直接点「导出」仍导出实际时间线。

## 音频选区和同步编辑

在配乐波形上拖出选区，点「删除选区」或按 Delete。要删视频里的某句话，先选中视频，按 Shift + A 分离音频，再拖选新音轨的波形。删除处留空，后面的声音、画面和字幕都留在原位。按 Ctrl + Z 撤销，macOS 用 Command + Z。

同一个本机服务里的编辑窗口会同步显示已保存的修改。手动拖动或输入时，编辑器会暂缓可能冲突的 Codex 修改。遇到版本提示时，先核对最新时间线再继续。可在批注面板复核 Codex 的修改，或用「对比」查看上一个版本。

已有安装的用户请先退出旧服务，备份完整的「本地项目」目录，保留原安装。安装到新目录后，如需迁移旧工程，请在服务关闭时把备份复制到新安装目录中的「本地项目」。先保留新目录中已有的数据，避免覆盖。使用 Codex 时请同时核对 MCP 路径。

## 让 Codex 帮你安装

在有本机文件和终端权限的 Codex 桌面端新建一个本地对话，按系统复制下面对应的一段话。需要下载文件或添加本地 MCP 服务时，在自己的电脑上核对权限提示。

### Mac 试用版

> 请在我的 Mac 上安装 https://github.com/taozhang22/Ecut 。下载并解压 main 分支完整源码，检查 install_macos.py 和依赖。用 Python 3 运行 install_macos.py --install-ffmpeg --connect-codex --open，保留已有工程和同名配置。完成后验证演示画面、时间轴和中文导出，在右侧打开 Ecut。

此版本尚未在 Mac 真机验证。需要 Python 3.9 或以上版本、可创建虚拟环境的 Python 安装，以及支持 libx264 和 reset_sar 的新版 FFmpeg。已有 [Homebrew](https://brew.sh/) 时，`--install-ffmpeg` 会在缺少工具时运行 [brew install ffmpeg](https://formulae.brew.sh/formula/ffmpeg)。如果没有 Homebrew 和 FFmpeg，请先让 Codex 协助安装缺少的依赖。

也可[下载 ZIP](https://github.com/taozhang22/Ecut/archive/refs/heads/main.zip)，解压后在源码目录里执行以下命令。

```sh
python3 install_macos.py --install-ffmpeg --connect-codex --open
```

程序安装到 `~/Applications/Ecut`，依赖装进该目录的虚拟环境。安装器会试读内置演示画面。以后可以打开 `Ecut.command` 启动。只用浏览器剪辑时去掉 `--connect-codex`。已存在其他同名目录时用 `--destination` 指向新位置。若缺少可用的系统中文字体，可通过环境变量 `ECUT_FONT` 指定中文字体文件。

### Windows 64 位

> 请在我的 Windows 电脑上安装 https://github.com/taozhang22/Ecut 。下载并解压 main 分支完整源码，检查 Install-Ecut.ps1 后，用 PowerShell 7 运行它并加上 -ConnectCodex。保留已有工程和同名配置。完成后验证 Ecut 工具能读取时间轴，在右侧打开本机编辑器。

也可[下载 ZIP](https://github.com/taozhang22/Ecut/archive/refs/heads/main.zip)，解压后在包含 `Install-Ecut.ps1` 的目录打开 PowerShell 7 并运行以下命令。

```powershell
pwsh -NoProfile -File .\Install-Ecut.ps1 -ConnectCodex
& "$env:LOCALAPPDATA\Ecut\Ecut.cmd"
```

- 适用于 Windows 10/11 x64。安装器需要 `curl.exe` 和网络，下载约 140 MB。它会校验 [Python 嵌入版](https://www.python.org/ftp/python/3.14.11/)、[Pillow](https://pypi.org/project/pillow/13.0.0/) 和 [FFmpeg Essentials](https://www.gyan.dev/ffmpeg/builds/) 的 SHA-256，再安装到当前用户的 `%LOCALAPPDATA%\Ecut`，无需改动系统 PATH。
- 只想用编辑器时去掉 `-ConnectCodex`。加上它会用本机的 `codex mcp add` 注册 Ecut。若工具列表未更新，开一个新对话说「打开 Ecut」。[Codex MCP 配置说明](https://developers.openai.com/codex/mcp/)
- 安装器会试读演示画面。已有其他同名目录时请用 `-Destination` 指定一个新目录，已有其他 Ecut 服务配置时会保留原配置。再次运行只检查已有便携安装，不覆盖工程。
- 拿到的是你自己的本地编辑器。项目和素材不会同步给仓库作者。关闭编辑器后，若要移除接入，可用 `codex mcp remove Ecut`。卸载前先备份安装目录内的「本地项目」和旁边的「成片」。

## Windows 从源码手动启动

准备 Python 3.12 和支持 `libx264`、AAC 及 `scale=reset_sar` 的 FFmpeg。把 `ffmpeg.exe` 和 `ffprobe.exe` 放在 `editor.py` 旁，或将它们所在的目录加入 PATH。导出中文字幕时需要微软雅黑粗体字体 `msyhbd.ttc`。

在仓库根目录打开 PowerShell，首次运行以下命令。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\Ecut.cmd
```

之后双击 `Ecut.cmd` 即可打开 [本机编辑器](http://127.0.0.1:41783/)。首次启动会用 `demo/` 里的三段画面和湖畔环境声创建《暮色航行》。如果希望在终端中运行并用 Ctrl + C 停止服务，可在端口空闲时运行 `.\.venv\Scripts\python.exe -X utf8 -B editor.py --open`。

## 剪辑与批注

- 导入视频、图片或音频，拖动片段调整顺序或裁剪两端。按 S 分割，按 T 添加文字。
- 选中相邻视频后可合并。分离音轨支持设置起止点、调整音量、删除局部声音和单独导出 WAV。
- 点击素材名右侧的垃圾桶可删除项目素材。确认框会列出关联的片段和背景音轨，按 Ctrl + Z 可以整批恢复。
- 按 C 在预览画面上标记位置或框选区域。批注与时间轴关联，不会出现在成片里。
- 点批注面板下方的「发送给 Codex」提交待处理意见。发送前核对会话尾号，旁边的下拉箭头可以设置接收会话。需要支持 `codex queue` 的 Codex CLI，未接入时可复制清单。
- 语音输入依赖 Windows 本机的简体中文语音识别组件和浏览器麦克风权限。macOS 可用系统听写或键盘输入批注。
- 导出支持多种画幅和帧率，最高可输出横屏或竖屏 4K。详见[使用说明](使用说明.md)。

## Windows 手动接入 Codex（可选）

将 `mcp_server.py` 配置为本地 STDIO MCP 服务。在已安装 Codex CLI 的环境中，可从仓库根目录运行以下命令。

```powershell
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
$server = (Resolve-Path .\mcp_server.py).Path
codex mcp add Ecut -- $python -X utf8 -B $server
```

接入后，可以说「打开 Ecut，把第一个片段调成 1.5 倍速，让我预览」。浏览器和 MCP 使用同一个活动工程。若已启动别的 Ecut 副本，请先关闭对应服务，以免连接到另一个工程目录。

## 开发测试

在仓库根目录运行 `python -X utf8 -B -m unittest discover -s tests -v`。音频导出测试需要 Pillow、FFmpeg 和 FFprobe，使用临时工程与自动生成的测试信号。测试覆盖选区边界、撤销重做、分离音轨裁剪、静音、WAV 采样和横屏 4K 导出。未找到 FFmpeg 时，测试报告会列出跳过的导出检查。

## 文件与隐私

工程、编辑历史和导入副本保存在 `本地项目/`，导出的 MP4 保存在仓库同级的 `成片/`。备份剪辑工程时请另存整个 `本地项目/` 目录。Git 默认忽略该目录、虚拟环境和本机工具。仓库内的演示文件用于首次启动，请保留。

界面使用 Lucide 图标，许可条款见 [Lucide-LICENSE.txt](Lucide-LICENSE.txt)。
