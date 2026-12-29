# Ecut

Ecut 是一款在电脑本地运行的视频剪辑器。打开浏览器就能在时间轴上剪辑，也可以通过 MCP 让 Codex 调整片段、查看批注和导出 MP4。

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
- 点击素材名右侧的垃圾桶可删除项目素材。确认框会列出关联的片段和背景音轨，按 Ctrl + Z 可以整批恢复。
- 按 C 在预览画面上标记位置或框选区域。批注与时间轴关联，不会出现在成片里。
- 点批注面板下方的「发送给 Codex」提交待处理意见。旁边的下拉箭头可以设置本机接收会话。需要支持 `codex queue` 的 Codex CLI，未接入时可复制清单。
- 导出支持多种画幅和帧率，最高可输出横屏或竖屏 4K。详见[使用说明](使用说明.md)。

## Windows 手动接入 Codex（可选）

将 `mcp_server.py` 配置为本地 STDIO MCP 服务。在已安装 Codex CLI 的环境中，可从仓库根目录运行以下命令。

```powershell
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
$server = (Resolve-Path .\mcp_server.py).Path
codex mcp add Ecut -- $python -X utf8 -B $server
```

接入后，可以说「打开 Ecut，把第一个片段调成 1.5 倍速，让我预览」。浏览器和 MCP 使用同一个活动工程。若已启动别的 Ecut 副本，请先关闭对应服务，以免连接到另一个工程目录。

## 文件与隐私

工程、编辑历史和导入副本保存在 `本地项目/`，导出的 MP4 保存在仓库同级的 `成片/`。备份剪辑工程时请另存整个 `本地项目/` 目录。Git 默认忽略该目录、虚拟环境和本机工具。仓库内的演示文件用于首次启动，请保留。

界面使用 Lucide 图标，许可条款见 [Lucide-LICENSE.txt](Lucide-LICENSE.txt)。
