# Ecut

Ecut 是一款在 Windows 本机运行的视频剪辑器。打开浏览器就能在时间轴上剪辑，也可以通过 MCP 让 Codex 调整片段、查看批注和导出 MP4。

## 快速启动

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
- 导出支持多种画幅和帧率，最高可输出横屏或竖屏 4K。详见[使用说明](使用说明.md)。

## 可选的 Codex 接入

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
