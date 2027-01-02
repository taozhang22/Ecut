"""Run with Ecut on PYTHONPATH. The server uses a disposable project and a free loopback port."""
import base64
import http.client
import importlib.util
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from PIL import Image
import timeline


ROOT = Path(timeline.__file__).resolve().parent


class LiveHTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        cls.addClassCleanup(temp.cleanup)
        root = Path(temp.name).resolve() / 'app'
        media = root / '本地项目' / '素材'
        media.mkdir(parents=True)
        (root / 'web').mkdir()
        shutil.copyfile(ROOT / 'editor.py', root / 'editor.py')
        for name in ('live.css', 'live.js', 'revisions.css', 'revisions.js'):
            shutil.copyfile(ROOT / 'web' / name, root / 'web' / name)
        for key in ('lake0', 'lake1', 'lake2', 'water'):
            item = dict(id=key, name=key, type='audio' if key == 'water' else 'video',
                        audio=True, dur=2, w=160, h=90, example=True)
            (media / (key + '.json')).write_text(json.dumps(item), 'utf-8')
        spec = importlib.util.spec_from_file_location('isolated_live_editor', root / 'editor.py')
        e = cls.app = importlib.util.module_from_spec(spec)
        path = os.pathsep.join((str(ROOT), str(ROOT / '.venv' / 'bin'), os.getenv('PATH', '')))
        with patch.dict(os.environ, PATH=path, ECUT_LOCAL_PORT='0'), patch('codex_notes.find_cli', return_value=None):
            spec.loader.exec_module(e)
        if e.MEDIA != media or e.EXPORT.parent != root.parent:
            raise AssertionError('Expected an isolated project')
        server = e.ThreadingHTTPServer(('127.0.0.1', 0), e.Handler)
        cls.addClassCleanup(server.server_close)
        e.PORT = server.server_address[1]
        e.URL = f'http://127.0.0.1:{e.PORT}'
        # Short keepalives let disconnected SSE clients close before cleanup.
        wait = e.timeline.wait_for_views
        e.timeline.wait_for_views = lambda previous: wait(previous, .08)
        server.daemon_threads = False
        thread = threading.Thread(target=server.serve_forever, kwargs=dict(poll_interval=.02))
        thread.start()
        cls.addClassCleanup(thread.join, 3)
        cls.addClassCleanup(server.shutdown)

    def request(self, route, data=None, status=200, headers=None):
        c = http.client.HTTPConnection('127.0.0.1', self.app.PORT, timeout=4)
        fields = {'Content-Type': 'application/json', 'X-Editor': 'frame'}
        fields.update(headers or {})
        try:
            body = data if data is None or isinstance(data, bytes) else json.dumps(data).encode()
            c.request('GET' if data is None else 'POST', route, body, fields)
            r = c.getresponse()
            body = r.read()
            self.assertEqual(r.status, status, (route, body[:200]))
            if route.startswith('/api/live-frame'):
                self.assertEqual(r.getheader('Cache-Control'), 'no-store')
                self.assertEqual(r.getheader('X-Content-Type-Options'), 'nosniff')
                if r.status == 200:
                    self.assertEqual(r.getheader('Content-Type'), 'image/jpeg')
            if r.getheader('Content-Type', '').startswith('application/json'):
                return json.loads(body)
            return body
        finally:
            c.close()

    def setUp(self):
        self.s = self.request('/api/action', dict(action='new', name='sample'))
        self.ver = dict(id=self.s['id'], expected=self.s['revision'])
        self.start = dict(action='start', **self.ver)
        self.assertIsNone(self.s['live'])
        out = BytesIO()
        Image.new('RGB', (320, 180), 'green').save(out, 'JPEG')
        self.jpg = base64.b64encode(out.getvalue()).decode()

    def test_routes_and_conflicts(self):
        self.assertEqual(self.request('/api/health')['version'], '2.5')
        for route in ('/live.js', '/live.css', '/revisions.js', '/revisions.css'):
            self.assertTrue(self.request(route))
        # The server rejects these headers before reading a body. Unread data
        # can reset the Windows socket before the client receives the response.
        self.request('/api/live', b'', 403, {'Origin': self.app.URL})
        self.request('/api/live', b'', 403, {'X-Editor': 'other'})
        self.request('/api/live', b'', 413, {'Content-Length': str(3 * 1024**2 + 1)})
        self.request('/api/live', b'', 400, {'Content-Length': '-1'})
        for bad in (dict(id='f' * 32), dict(expected=0), dict(expected=True), dict(expected=1.0)):
            err = self.request('/api/live', dict(self.start, **bad), 409)
            self.assertTrue(err['refresh'])
        self.assertIsNone(self.request('/api/action', dict(action='poll'))['live'])

    def test_sse_and_manual_priority(self):
        self.request('/api/action', dict(action='manual_activity', clientId='test', active=True,
                     serial=1, **self.ver), headers={'Origin': self.app.URL})
        self.addCleanup(self.request, '/api/action', dict(action='manual_activity', clientId='test',
                        active=False, serial=2, **self.ver), headers={'Origin': self.app.URL})
        snapshot = self.request('/api/action', dict(action='state'))
        self.assertTrue(snapshot['manualEditing'])
        def files():
            return {p: p.read_bytes() for p in self.app.DATA.rglob('*') if p.is_file()}
        before = files()
        c = http.client.HTTPConnection('127.0.0.1', self.app.PORT, timeout=4)
        self.addCleanup(c.close)
        c.request('GET', '/api/events')
        stream = c.getresponse()
        self.addCleanup(stream.close)
        self.assertEqual(stream.status, 200)
        def event():
            for _ in range(80):
                line = stream.readline()
                if line.startswith(b'data: '):
                    return json.loads(line[6:])
            self.fail('Expected a live SSE update')
        self.assertIsNone(event()['live'])
        start = self.request('/api/live', self.start)
        update = event()
        self.assertNotIn(start['token'], json.dumps(update))
        self.assertEqual(update['live']['key'], start['key'])
        self.assertGreater(update['liveSerial'], snapshot['liveSerial'])
        auth = dict(self.ver, token=start['token'])
        frame = self.request('/api/live', dict(action='frame', image=self.jpg, seq=1, **auth))
        signal = event()
        self.assertEqual(signal['live'], frame)
        self.assertGreater(signal['liveSerial'], update['liveSerial'])
        url = '/api/live-frame?' + urlencode(dict(project=self.s['id'], key=start['key'], frame=1))
        with Image.open(BytesIO(self.request(url))) as img:
            img.load()
            self.assertEqual(img.size, (320, 180))
        self.request(url.replace(self.s['id'], 'f' * 32), status=404)
        self.request(url.replace('frame=1', 'frame=2'), status=404)
        self.request(url + '&frame=1', status=404)
        self.request('/api/live', dict(action='progress', seq=1, **auth), 400)
        self.request('/api/live', dict(action='progress', progress=70, seq=2, **auth))
        self.assertEqual(event()['live']['frame'], 1)
        current = self.request('/api/action', dict(action='state'))
        self.assertEqual(current['live']['progress'], 70)
        self.assertTrue(self.request(url))
        self.request('/api/live', dict(action='finish', seq=3, **auth))
        self.assertIsNone(event()['live'])
        self.request(url, status=404)
        self.assertEqual(files(), before)
        for field in ('project', 'revision', 'event', 'view', 'syncSerial', 'manualEditing'):
            self.assertEqual(snapshot[field], current[field])

    def test_commit_switch_and_expiry(self):
        first = self.request('/api/live', self.start)
        serial = self.request('/api/action', dict(action='poll'))['liveSerial']
        new = self.request('/api/action', dict(action='edit', operations=[
            dict(op='rename', name='renamed')], **self.ver), headers={'Origin': self.app.URL})
        self.assertIsNone(new['live'])
        self.assertGreater(new['liveSerial'], serial)
        self.request('/api/live', dict(action='progress', seq=1, token=first['token'], **self.ver), 409)
        self.start.update(expected=new['revision'])
        self.request('/api/live', self.start)
        visible = self.request('/api/action', dict(action='poll'))
        with patch('live._IDLE_SECONDS', 0):
            expired = self.request('/api/action', dict(action='poll'))
        self.assertIsNone(expired['live'])
        self.assertGreater(expired['liveSerial'], visible['liveSerial'])
        self.request('/api/live', self.start)
        reopened = self.request('/api/action', dict(action='open', projectId=self.s['id']))
        self.assertIsNone(reopened['live'])
        self.assertEqual(reopened['revision'], new['revision'])
        self.assertGreater(reopened['liveSerial'], expired['liveSerial'])

    def test_render_client_integration(self):
        import live_client
        with patch.dict(os.environ, ECUT_LOCAL_PORT=str(self.app.PORT)):
            client = live_client.LivePreview(**self.ver, fps=10, message='开始')
            self.assertTrue(client.frame(base64.b64decode(self.jpg), message='最新帧', progress=53))
            self.assertTrue(client.close(), client.error)
            state = self.request('/api/action', dict(action='poll'))
            self.assertEqual(state['live']['frame'], 2)
            self.assertEqual(state['live']['message'], '最新帧')
            self.assertEqual(state['live']['progress'], 53)
            self.assertNotIn(client.token, json.dumps(state))
            other = live_client.LivePreview(**self.ver, token=client.token, seq=client.seq)
            self.assertTrue(other.finish(), other.error)
            self.assertIsNone(self.request('/api/action', dict(action='poll'))['live'])


if __name__ == '__main__':
    unittest.main()
