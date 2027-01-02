"""Local, transient Ecut renderer previews, independent of project edits.

    with LivePreview(project_id, revision, message="正在渲染") as live:
        for image, percent in render():
            live.frame(image, progress=percent)

Use a fresh PIL image or immutable JPEG bytes per submission. All encoding and
network I/O after startup happen on one worker. Inspect live.error if stopped.
A token shared with MCP needs one sender at a time. Pass its next unused seq.
"""
import argparse
import base64
import http.client
import io
import json
import math
import os
from pathlib import Path
import stat
import sys
import threading
import time

from PIL import Image, ImageOps

_MAX_FILE = 16 * 1024 * 1024
_MAX_FRAME = 2 * 1024 * 1024


class LiveConflict(ValueError):
    """The editor superseded this preview. Never resume it automatically."""


def _local(path):
    raw = os.fspath(path)
    if not raw or '://' in raw or raw.replace('\\', '/').startswith('//'):
        raise ValueError('仅支持本地路径')
    path = Path(raw).absolute()
    if os.name == 'nt':
        import ctypes
        if not path.drive or ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) == 4:
            raise ValueError('不支持网络驱动器')
    # Do not follow junctions or symlinks out of the specified render directory.
    for part in (*reversed(path.parents), path):
        if part.is_symlink() or getattr(part, 'is_junction', lambda: False)():
            raise ValueError('请选择实际的本地路径')
    return path


def read_jpeg(path):
    """Read one specified local JPEG without following links or crawling folders."""
    path = _local(path)
    if path.suffix.lower() not in ('.jpg', '.jpeg'):
        raise ValueError('请指定 JPEG 预览文件')
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > _MAX_FILE:
        raise ValueError('需要不超过 16 MiB 的普通 JPEG 文件')
    with path.open('rb') as file:
        if not os.path.samestat(info, os.fstat(file.fileno())):
            raise ValueError('预览文件已更换')
        data = file.read(_MAX_FILE + 1)
    if not data.startswith(b'\xff\xd8') or len(data) > _MAX_FILE:
        raise ValueError('预览 JPEG 无效')
    return data


def _jpeg(source):
    if isinstance(source, bytes):
        if len(source) > _MAX_FILE:
            raise ValueError('预览输入超过 16 MiB')
        with Image.open(io.BytesIO(source), formats=['JPEG']) as im:
            if im.width * im.height > 36_000_000:
                raise ValueError('预览图分辨率过大')
            im.draft('RGB', (1024, 1024))
            image = ImageOps.exif_transpose(im)
    elif isinstance(source, Image.Image):
        image = source.copy()
    else:
        raise ValueError('image 需要 PIL.Image 或 JPEG 字节')
    image.thumbnail((1024, 1024), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    image.convert('RGB').save(buf, format='JPEG', quality=83)
    data = buf.getvalue()
    if len(data) > _MAX_FRAME:
        raise ValueError('编码后的预览图超过 2 MiB')
    return base64.b64encode(data).decode('ascii')


def send(id, expected, action, token=None, seq=1, image=None, message='', progress=None):
    """Send one update synchronously. The local port is the only endpoint option."""
    if action not in ('start', 'frame', 'progress', 'finish', 'cancel'):
        raise ValueError('预览操作无效')
    if not isinstance(id, str) or not id or type(expected) is not int or expected < 0:
        raise ValueError('请提供有效的工程 ID 和版本')
    if type(seq) is not int or seq < 1 or (action == 'start' and seq != 1):
        raise ValueError('请提供单调递增的正整数序号')
    data = dict(id=id, expected=expected, action=action, seq=seq)
    if action != 'start':
        if not isinstance(token, str) or not token:
            raise ValueError('请提供有效的预览 token')
        data['token'] = token
    if message:
        data['message'] = str(message)
    if progress is not None:
        if type(progress) not in (int, float) or not 0 <= progress <= 100:
            raise ValueError('进度应在 0 至 100 之间')
        data['progress'] = progress
    if action == 'frame':
        data['image'] = _jpeg(image)
    elif image is not None:
        raise ValueError('仅 frame 接受图片')
    port = int(os.getenv('ECUT_LOCAL_PORT', '41783'))
    if not 1 <= port <= 65535:
        raise ValueError('Ecut 本地端口无效')
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=2)
    try:
        conn.request('POST', '/api/live', json.dumps(data, allow_nan=False).encode(),
                     {'X-Editor': 'frame', 'Content-Type': 'application/json'})
        response = conn.getresponse()
        raw = response.read()
        if response.status == 409:
            raise LiveConflict('右侧已手动操作或工程状态改变，预览推送已停止')
        if response.status != 200:
            raise ValueError(f'Ecut 预览请求失败，HTTP {response.status}')
        result = json.loads(raw or b'{}')
        if action == 'start' and not result.get('token'):
            raise ValueError('未取得预览 token')
        return result
    finally:
        conn.close()


def _interval(fps):
    if not math.isfinite(fps) or not 1 <= fps <= 10:
        raise ValueError('预览帧率范围为 1 至 10')
    return 1 / fps


class LivePreview:
    """Single-slot preview queue. finish flushes the last image, cancel discards it."""

    def __init__(self, id, expected, *, token=None, seq=1, fps=5, message=''):
        self.interval = _interval(fps)
        self.id, self.expected = id, expected
        if token is None:
            token = send(id, expected, 'start', seq=seq, message=message, progress=0)['token']
            seq += 1
        if not token or type(seq) is not int or seq < 2:
            raise ValueError('复用已有 token 时需要提供下一条序号')
        self.token, self.seq = token, seq
        self.error = None
        self._cv = threading.Condition()
        self._pending = self._end = None
        self._worker = threading.Thread(target=self._run, name='Ecut-preview', daemon=True)
        self._worker.start()

    @property
    def stopped(self):
        return self.error is not None or self._end is not None

    def _queue(self, image, message, progress):
        with self._cv:
            if self.stopped:
                return False
            old_image, old_message, old_progress = self._pending or (None, '', None)
            self._pending = (image if image is not None else old_image, message or old_message,
                             progress if progress is not None else old_progress)
            self._cv.notify()
            return True

    def frame(self, image, *, message='', progress=None):
        return self._queue(image, message, progress)

    def progress(self, progress, message=''):
        return self._queue(None, message, progress)

    def _run(self):
        due = 0
        try:
            while True:
                with self._cv:
                    self._cv.wait_for(lambda: self._pending is not None or self._end is not None)
                    remaining = due - time.monotonic()
                    if self._pending is not None and remaining > 0:
                        self._cv.wait(remaining)
                        continue
                    if self._pending is not None:
                        image, message, progress = self._pending
                        self._pending = None
                        action = 'frame' if image is not None else 'progress'
                    else:
                        action, message, progress = self._end
                        image = None
                        if action is None:
                            return
                due = time.monotonic() + self.interval
                send(self.id, self.expected, action, self.token, self.seq, image, message, progress)
                self.seq += 1
                if action in ('finish', 'cancel'):
                    return
        except Exception as exc:
            # A network failure or manual edit must not interrupt local rendering.
            with self._cv:
                self.error = exc
                self._pending = None

    def _close(self, action, message, progress):
        with self._cv:
            if not self.stopped:
                self._end = (action, message, progress)
                if action == 'cancel':
                    self._pending = None
                self._cv.notify()
        self._worker.join()
        return self.error is None

    def finish(self, message='', progress=100):
        return self._close('finish', message, progress)

    def cancel(self, message=''):
        return self._close('cancel', message, None)

    def close(self):
        """Drain updates and return control of the token to the caller."""
        return self._close(None, '', None)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, *_):
        self.cancel() if exc_type else self.finish()


def watch(directory, id, expected, token, seq, *, seconds=60, fps=5, message=''):
    """Watch only fresh JPEGs in a dedicated local rendering directory, then exit."""
    if not 0 < seconds <= 3600:
        raise ValueError('监看时长须大于零且不超过 3600 秒')
    folder = _local(directory)
    if not folder.is_dir() or folder == folder.parent:
        raise ValueError('请选择渲染专用临时目录')
    interval = _interval(fps)
    deadline = time.monotonic() + seconds
    last = (time.time_ns(), '')
    while time.monotonic() < deadline:
        current = last
        with os.scandir(folder) as entries:
            for item in entries:
                if not item.name.lower().endswith(('.jpg', '.jpeg')):
                    continue
                try:
                    if item.is_file(follow_symlinks=False):
                        key = item.stat(follow_symlinks=False).st_mtime_ns, item.name
                        if key > current:
                            current = key
                except FileNotFoundError:
                    continue
        if current > last:
            try:
                image = read_jpeg(folder / current[1])
            except (OSError, ValueError):
                image = b''
            # A renderer may be halfway through writing. Retry until EOI is present.
            if image.endswith(b'\xff\xd9'):
                send(id, expected, 'frame', token, seq, image, message)
                last = current
                seq += 1
        time.sleep(max(0, min(interval, deadline - time.monotonic())))
    return {'nextSeq': seq}


def main(argv=None):
    parser = argparse.ArgumentParser(description='向本机 Ecut 已开启的预览会话发送渲染画面')
    commands = parser.add_subparsers(dest='mode', required=True)
    frame = commands.add_parser('frame', help='发送本地 JPEG 文件')
    frame.add_argument('image', type=Path)
    frame.add_argument('--progress', type=float)
    monitor = commands.add_parser('watch', help='限时监看指定的渲染临时目录，仅处理新 JPEG')
    monitor.add_argument('directory', type=Path)
    monitor.add_argument('--seconds', type=float, default=60)
    monitor.add_argument('--fps', type=float, default=5)
    for command in (frame, monitor):
        command.add_argument('--id', required=True)
        command.add_argument('--expected', type=int, required=True)
        command.add_argument('--token', required=True)
        command.add_argument('--seq', type=int, required=True, help='下一条未用序号')
        command.add_argument('--message', default='')
    options = vars(parser.parse_args(argv))
    mode = options.pop('mode')
    try:
        if mode == 'frame':
            options['image'] = read_jpeg(options['image'])
            send(action='frame', **options)
            result = {'nextSeq': options['seq'] + 1}
        else:
            result = watch(**options)
        print(json.dumps(result))
        return 0
    except (ValueError, OSError, http.client.HTTPException) as exc:
        print(str(exc), file=sys.stderr)
        return 3 if isinstance(exc, LiveConflict) else 1


if __name__ == '__main__':
    sys.exit(main())
