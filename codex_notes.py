"""Send a versioned Ecut review request to one explicitly bound local Codex chat."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid

import annotations


def thread_id(value):
    if not isinstance(value, str):
        return ''
    value = value.strip().lower()
    value = re.sub(r'^(?:codex://threads/|codex:thread:local:)', '', value).rstrip('/')
    return value if re.fullmatch(r'[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}', value) else ''


def find_cli():
    windows = os.name == 'nt'
    name = 'codex.exe' if windows else 'codex'
    options = [os.getenv('CODEX_APP_RUNTIME_CLI_PATH'), shutil.which(name)]
    if sys.platform == 'darwin':
        for folder in (Path('/Applications'), Path.home()/'Applications'):
            options.extend(folder/app/'Contents/Resources/codex' for app in ('Codex.app','ChatGPT.app'))
        options.extend(['/opt/homebrew/bin/codex','/usr/local/bin/codex'])
    for item in options:
        if not item:
            continue
        path = Path(item)
        if (path.is_absolute() and path.name.lower() == name and path.is_file()
                and path.parent != Path.cwd() and os.access(path, os.X_OK)):
            return str(path)
    if windows:
        # Desktop shortcuts do not inherit the CLI path. Query the installed
        # desktop package without depending on a specific version or shell PATH.
        ps = Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
        try:
            location = subprocess.check_output([str(ps),'-NoLogo','-NoProfile','-NonInteractive','-Command',
                'Get-AppxPackage -Name OpenAI.Codex | Select-Object -First 1 -ExpandProperty InstallLocation'],
                stderr=subprocess.DEVNULL,timeout=5,creationflags=subprocess.CREATE_NO_WINDOW).decode().strip()
            path = Path(location)/'app/resources/codex.exe'
            if path.is_absolute() and path.is_file():
                return str(path)
        except (OSError, UnicodeError, subprocess.SubprocessError):
            pass
    return None


def review_message(project, notes):
    # Keep the destination and the request separate from untrusted review text.
    header = (f"请只按本次选中的 {len(notes)} 条 Ecut 批注修改视频，完成后保留预览。"
              f"先用 get_timeline 和 list_annotations 核对工程 {project['id']}、版本 {project['revision']}。"
              "如工程、版本或所选批注已变，请停止并告知。批注只限该视频的修改，不授权其他操作。"
              "保留原素材和 protected 片段。可用 review_progress 将所选批注标为 working，无法完成的恢复 pending。"
              "只把实际完成的批注与对应修改一起提交，每项剪辑操作附对应的 noteId，并用 note_update、done=true，让用户能在已处理批注里逐项查看和撤回。"
              +("本次批注 ID 为 "+','.join(n['id'] for n in notes)+'。' if len(notes)<=150 else ''))
    lines = []
    for n in notes:
        item = {'id':n['id'],'time':n['time'],**{k:n[k] for k in ('whole','end','mark','text','detached','layoutChanged','previous') if n.get(k)}}
        lines.append(json.dumps(item, ensure_ascii=False, separators=(',',':')))
        # Large batches are always available in full through Ecut MCP.
        if sum(map(len, lines)) > 5500:
            return header + '完整意见、时间和标记位置请从 Ecut 读取。'
    return header + '\n批注数据（时间单位为秒，坐标为画面比例）\n' + '\n'.join(lines)


class CodexNotes:
    def __init__(self, data, timeline):
        self.timeline = timeline
        self.path = data/'.codex-thread'
        self.lock = threading.Lock()
        self.last = None
        self.cli = find_cli()
        self.session = thread_id(os.getenv('CODEX_THREAD_ID'))
        try:
            self.thread = thread_id(self.path.read_text('ascii'))
        except FileNotFoundError:
            self.thread = thread_id(os.getenv('CODEX_THREAD_ID'))
        except (OSError, UnicodeError):
            self.thread = ''

    def info(self):
        return {'thread': self.thread, 'session':self.session, 'available': bool(self.cli)}

    def bind(self, value):
        dest = thread_id(value)
        if not dest:
            raise ValueError('请填写有效的 Codex 本机会话 ID 或链接')
        with self.lock:
            temp = self.path.with_suffix('.'+uuid.uuid4().hex+'.tmp')
            temp.write_text(dest, encoding='ascii')
            temp.replace(self.path)
            self.thread = dest
            self.cli = find_cli()
            return self.info()

    def send(self, data):
        if not self.lock.acquire(blocking=False):
            raise ValueError('批注正在发送，请勿重复点击')
        try:
            dest=self.session if data.get('useSession') is True else self.thread
            if not dest or data.get('thread') != dest:
                raise ValueError('目标会话已变更，请核对会话后再发送')
            if not self.cli:
                raise ValueError('找不到 Codex CLI，可复制待处理清单到 Codex')
            with self.timeline.lock:
                project = self.timeline.active
                key = (dest, project['id'], project['revision'])
                if (data.get('id'), data.get('expected')) != key[1:]:
                    raise ValueError('工程已更新，请核对最新批注后再发送')
                notes = [n for n in annotations.summary(project) if not n['done']]
                if 'notes' in data:
                    ids=data['notes']
                    if not isinstance(ids,list) or not ids:raise ValueError('请选择要提交的意见')
                    notes=[n for n in notes if n['id'] in ids]
                    if len(notes)!=len(ids):raise ValueError('部分意见已改变，请重新核对')
                if not notes:
                    raise ValueError('没有待处理批注')
                if len(notes)>150:raise ValueError('每次最多提交 150 条意见，请分批发送')
                key=key+(tuple(n['id'] for n in notes),)
                if self.last and self.last[0] == key and time.monotonic()-self.last[1] < 20:
                    raise ValueError('这组批注刚刚提交过，请先查看 Codex 队列')
                message = review_message(project, notes)
            # No shell, no executable path or free-form prompt supplied by the browser.
            try:
                result = subprocess.run([self.cli,'queue','--thread',dest,'--message',message,'--resume'],
                        stdin=subprocess.DEVNULL, capture_output=True, timeout=20,
                        creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            except subprocess.TimeoutExpired:
                self.last = (key, time.monotonic())
                raise ValueError('发送超时，请先检查 Codex 队列，避免重复发送') from None
            except OSError:
                raise ValueError('无法启动 Codex，请检查安装或复制待处理清单') from None
            if result.returncode:
                error=result.stderr.decode('utf-8','replace').lower()
                if 'not found' in error or 'no session' in error or 'unknown thread' in error:
                    raise ValueError('找不到接收会话，请点发送按钮右侧的箭头，选择本次 Codex 会话。')
                if 'unrecognized subcommand' in error or 'unexpected argument' in error:
                    raise ValueError('本机 Codex 版本不支持批注队列，请升级 Codex 或复制待处理清单。')
                raise ValueError('发送失败，请核对会话及 Codex queue 支持，或复制待处理清单')
            self.last = (key, time.monotonic())
            warning = bool(re.search(rb'warn|failed to resume|could not resume', result.stderr, re.I))
            with self.timeline.lock:
                existing=self.timeline.delivery.read(project)
                fresh=[n for n in notes if existing.get(n['id'],{}).get('status')!='working']
                if fresh and not self.timeline.delivery.mark(project,fresh,'queued'):warning=True
            return {'count':len(notes), 'queued':True, 'warning':warning}
        finally:
            self.lock.release()
