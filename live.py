"""One in-memory monitor per editor. No public read operation exposes a writer token."""
import base64
import binascii
from io import BytesIO
import secrets
import threading
import time

from PIL import Image


_MAX_JPEG = 2 * 1024 * 1024
_MAX_BASE64 = 4 * ((_MAX_JPEG + 2) // 3)
_IDLE_SECONDS = 120


def _thumbnail(encoded):
    if (not isinstance(encoded, str) or not 4 <= len(encoded) <= _MAX_BASE64
            or len(encoded) % 4 or not encoded.isascii()):
        raise ValueError('请发送不超过 2 MiB 的 JPEG 预览帧')
    try:
        raw = base64.b64decode(encoded, validate=True)
        if (len(raw) > _MAX_JPEG or not raw.startswith(b'\xff\xd8\xff')
                or not raw.endswith(b'\xff\xd9')):
            raise ValueError
        with Image.open(BytesIO(raw), formats=('JPEG',)) as src:
            if (src.format != 'JPEG' or max(src.size) > 4096
                    or src.width * src.height > 4096 * 2304):
                raise ValueError
            # Bound expanded image size before pixel decoding. Discard all input
            # metadata, trailers and ancillary segments in the regenerated JPEG.
            src.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
            rgb = src.convert('RGB')
            rgb.info.clear()
            result = BytesIO()
            rgb.save(result, format='JPEG', quality=85)
            return result.getvalue()
    except (binascii.Error, OSError, SyntaxError, ValueError, IndexError,
            OverflowError, Image.DecompressionBombError) as exc:
        raise ValueError('预览帧无效，请发送标准 JPEG 缩略图') from exc


def _identity(project):
    if isinstance(project, dict):
        pid, revision = project.get('id'), project.get('revision')
        if isinstance(pid, str) and pid and type(revision) is int and revision >= 0:
            return pid, revision
    return None


class LivePreview:
    """A fresh start supersedes old writers. Frame numbers are positive sequence IDs."""

    def __init__(self):
        self._lock = threading.Lock()
        self._decoder = threading.Lock()
        self.clear()

    def _reset(self):
        self._project = self._state = self._jpeg = self._token = None
        self._last = 0.

    def clear(self):
        with self._lock:
            self._reset()

    def _current(self, project):
        if self._state is not None and time.monotonic() - self._last >= _IDLE_SECONDS:
            self._reset()
        return self._state is not None and self._project == _identity(project)

    def view(self, project):
        with self._lock:
            return self._state.copy() if self._current(project) else None

    def image(self, project, key, frame):
        with self._lock:
            if (self._current(project) and key == self._state['key']
                    and type(frame) is int and 0 < frame == self._state['frame']):
                return self._jpeg
            return None

    def _authorize(self, project, token, seq):
        if (not self._current(project) or not isinstance(token, str) or len(token) != 64
                or not token.isascii() or not secrets.compare_digest(self._token, token)):
            raise ValueError('实时预览已失效或任务不匹配')
        if seq <= self._state['seq']:
            raise ValueError('实时预览序号必须递增')

    def update(self, project, data):
        """Return public fields plus a token on start, public fields on updates, {} on stop."""
        identity = _identity(project)
        if not identity or not isinstance(data, dict):
            raise ValueError('请先选择有效工程')
        action = data.get('action')
        if action not in ('start', 'frame', 'progress', 'finish', 'cancel'):
            raise ValueError('无效的实时预览操作')
        seq = data.get('seq', 0 if action == 'start' else None)
        if type(seq) is not int or not 0 <= seq <= 2**53 - 1:
            raise ValueError('请指定有效的预览序号')
        if ('image' in data) != (action == 'frame'):
            raise ValueError('仅 frame 操作需要传入 JPEG 图片')
        message, progress = data.get('message', ''), data.get('progress', 0)
        if (not isinstance(message, str) or len(message) > 240
                or any(0xD800 <= ord(c) <= 0xDFFF for c in message)):
            raise ValueError('预览说明应在 240 个字以内')
        if type(progress) not in (int, float) or not 0 <= progress <= 100:
            raise ValueError('预览进度应在 0 至 100 之间')
        token = data.get('token')
        if action == 'frame':
            # Serialize expensive decodes, without blocking readers, clear or start.
            # Check again before publication in case this frame has gone stale.
            with self._decoder:
                with self._lock:
                    self._authorize(project, token, seq)
                jpeg = _thumbnail(data['image'])
        with self._lock:
            if action == 'start':
                self._project = identity
                self._token = secrets.token_hex(32)
                self._jpeg = None
                self._last = time.monotonic()
                self._state = dict(key=secrets.token_hex(16), seq=seq, message=message,
                                   progress=float(progress), frame=0, revision=identity[1],
                                   updated=time.time())
                return dict(self._state, token=self._token)
            self._authorize(project, token, seq)
            if action in ('finish', 'cancel'):
                self._reset()
                return {}
            if action == 'frame':
                self._jpeg = jpeg
                self._state['frame'] = seq
            if 'message' in data:
                self._state['message'] = message
            if 'progress' in data:
                self._state['progress'] = float(progress)
            self._last = time.monotonic()
            self._state.update(seq=seq, updated=time.time())
            return self._state.copy()
