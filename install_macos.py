"""Install Ecut in a user-owned macOS directory. Run with Python 3.9+."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

SOURCE = Path(__file__).resolve().parent
FILES = (
    'annotations.py', 'timeline.py', 'editor.py', 'mcp_server.py', 'codex_notes.py',
    'changes.py', 'screening.py', 'dictation.py',
    'live.py', 'live_client.py', 'web/live.js', 'web/live.css',
    'web/revisions.js', 'web/revisions.css',
    'styles.py', 'web/styles.js', 'web/styles.css', 'web/style_history.js', 'web/style_history.css',
    'README.md', '使用说明.md', 'requirements.txt', 'Lucide-LICENSE.txt',
    'demo/lake0.mp4', 'demo/lake1.mp4', 'demo/lake2.mp4', 'demo/water.m4a',
    'web/app.js', 'web/review.js', 'web/icons.js', 'web/index.html',
    'web/style.css', 'web/review.css', 'web/logo.svg',
    'web/changes.js', 'web/changes.css', 'web/dictate.js',
    'web/separate.js', 'web/separate.css', 'web/screening.js', 'web/screening.css',
    'web/audio_ranges.js', 'web/audio_ranges.css',
)


def tool(name):
    paths = [Path('/opt/homebrew/bin'), Path('/usr/local/bin')]
    if name == 'codex':
        for base in (Path('/Applications'), Path.home() / 'Applications'):
            paths.extend(base / app / 'Contents/Resources' for app in ('Codex.app', 'ChatGPT.app'))
    for parent in paths:
        path = parent / name
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return shutil.which(name)


def get_video_tools(install_missing):
    if not (tool('ffmpeg') and tool('ffprobe')) and install_missing:
        brew = tool('brew')
        if not brew:
            raise SystemExit('未检测到 Homebrew。请先安装支持 libx264 的新版 FFmpeg 和 FFprobe，再重试。')
        subprocess.run([brew, 'install', 'ffmpeg'], check=True)
    ffmpeg, ffprobe = tool('ffmpeg'), tool('ffprobe')
    if not ffmpeg or not ffprobe:
        raise SystemExit('缺少 FFmpeg 或 FFprobe。可通过 Homebrew 安装 ffmpeg，或添加 --install-ffmpeg 参数。')
    for option, feature in ((['-encoders'], 'libx264'), (['-h', 'filter=scale'], 'reset_sar')):
        output = subprocess.check_output([ffmpeg, '-hide_banner', *option], stderr=subprocess.STDOUT)
        if feature.encode() not in output:
            raise SystemExit('当前 FFmpeg 缺少 ' + feature + '，请更新 FFmpeg。')
    subprocess.run([ffprobe, '-version'], stdout=subprocess.DEVNULL, check=True)
    return {'ffmpeg': ffmpeg, 'ffprobe': ffprobe}


def connect_codex(python, server):
    cli = tool('codex')
    if not cli:
        raise SystemExit('编辑器已安装。找不到 Codex CLI，请在 Codex 本地任务中重新运行并加 --connect-codex。')
    entries = json.loads(subprocess.check_output([cli, 'mcp', 'list', '--json']))
    for item in entries:
        if item['name'].lower() != 'ecut':
            continue
        transport = item.get('transport', {})
        if (item.get('enabled') and transport.get('command') == str(python)
                and str(server) in transport.get('args', [])):
            print('当前 Ecut 已接入 Codex。')
            return
        raise SystemExit('已保留原有的 Ecut 配置。请先核对 codex mcp get Ecut 的结果。')
    subprocess.run([cli, 'mcp', 'add', 'Ecut', '--', str(python), '-X', 'utf8', '-B', str(server)], check=True)
    subprocess.run([cli, 'mcp', 'get', 'Ecut', '--json'], stdout=subprocess.DEVNULL, check=True)
    print('已接入 Codex。若当前会话还没有新工具，请在新对话中说「打开 Ecut」。')


def install(app, tools):
    marker = app / '.ecut-macos'
    python = app / '.venv/bin/python'
    launcher = app / 'Ecut.command'
    if app.exists():
        if not marker.is_file() or marker.read_text().strip() != 'Ecut-mac-1':
            raise SystemExit(f'已保留现有目录 {app}。请用 --destination 指定新目录。')
    else:
        for filename in FILES:
            if not (SOURCE / filename).is_file():
                raise SystemExit('请完整解压仓库。缺少 ' + filename)
        app.mkdir(parents=True, exist_ok=False)
        marker.write_text('Ecut-mac-1')
    for filename in FILES:
        dest = app / filename
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(SOURCE / filename, dest)
    if not python.exists():
        subprocess.run([sys.executable, '-m', 'venv', str(app / '.venv')], check=True)
    for name, executable in tools.items():
        link = python.parent / name
        if not link.is_symlink() and not link.exists():
            link.symlink_to(executable)
    subprocess.run([str(python), '-m', 'pip', 'install', '--only-binary=:all:', '-r', str(app / 'requirements.txt')], check=True)
    check = """from timeline import clip
import editor, mcp_server
sample = {'clips': [clip(editor.demo['lake0'])], 'ratio':'16:9'}
assert editor.snapshot(sample, .1)['data']
try:
    editor.subtitle_font(32)
except ValueError as exc:
    print('字幕提示', exc)
"""
    subprocess.run([str(python), '-X', 'utf8', '-B', '-c', check], cwd=app, check=True)
    if not launcher.exists():
        launcher.write_text('#!/bin/sh\ncd "$(dirname "$0")" || exit 1\nexec .venv/bin/python -X utf8 -B mcp_server.py --launch\n')
        launcher.chmod(0o755)
    print('演示预览通过。启动文件', launcher)
    return python


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', type=Path, default=Path.home() / 'Applications/Ecut')
    parser.add_argument('--install-ffmpeg', action='store_true', help='Use an existing Homebrew to install missing FFmpeg')
    parser.add_argument('--connect-codex', action='store_true', help='Register Ecut as a local Codex MCP server')
    parser.add_argument('--open', action='store_true', help='Launch the local editor after installation')
    args = parser.parse_args()
    if sys.platform != 'darwin' or sys.version_info < (3, 9):
        parser.error('请使用 macOS 和 Python 3.9 或更新版本。Windows 用户请使用 Install-Ecut.ps1。')
    app = args.destination.expanduser().resolve()
    if app == SOURCE or app.is_relative_to(SOURCE):
        parser.error('请将安装目录设在下载的源码目录之外。')
    python = install(app, get_video_tools(args.install_ffmpeg))
    server = app / 'mcp_server.py'
    if args.connect_codex:
        connect_codex(python, server)
    if args.open:
        subprocess.run([str(python), '-X', 'utf8', '-B', str(server), '--launch'], cwd=app, check=True)


if __name__ == '__main__':
    main()
