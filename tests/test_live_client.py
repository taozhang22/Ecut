"""Isolated localhost tests using a synthetic JPEG and a disposable mock editor."""
import base64
import io
import json
import os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from PIL import Image
import live_client as client
import mcp_server


def jpeg(size=(80, 40), color='green'):
    out = io.BytesIO()
    Image.new('RGB', size, color).save(out, format='JPEG')
    return out.getvalue()


class Stub(BaseHTTPRequestHandler):
    def do_POST(self):
        data = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        server = self.server
        server.records.append((self.path, self.headers, data, time.monotonic()))
        if data['action'] == 'frame':
            server.received.set()
            server.release.wait(1)
        status = 409 if data['action'] == server.conflict else 200
        body = {'token': 'test'} if data['action'] == 'start' else {'seq': data['seq']}
        self.send_response(status)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode('ascii'))

    def log_message(self, *args):
        pass


class Tests(unittest.TestCase):
    def setUp(self):
        self.http = server = ThreadingHTTPServer(('127.0.0.1', 0), Stub)
        server.records, server.conflict = [], None
        server.received, server.release = threading.Event(), threading.Event()
        server.release.set()
        env = patch.dict(os.environ, {'ECUT_LOCAL_PORT': str(server.server_port)})
        env.start()
        self.addCleanup(env.stop)
        thread = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.addCleanup(server.release.set)

    def bodies(self):
        return [x[2] for x in self.http.records]

    def test_headers_resize_and_start(self):
        res = client.send('example', 2, 'start')
        client.send('example', 2, 'frame', res['token'], 2, jpeg((3200, 1800)))
        client.send('example', 2, 'progress', res['token'], 3, message='编码中', progress=12.5)
        for route, headers, _, _ in self.http.records:
            self.assertEqual(route, '/api/live')
            self.assertEqual(headers['X-Editor'], 'frame')
            self.assertEqual(headers['Content-Type'], 'application/json')
            self.assertNotIn('Origin', headers)
        start, frame, info = self.bodies()
        self.assertEqual(start, {'action': 'start', 'seq': 1, 'id': 'example', 'expected': 2})
        with Image.open(io.BytesIO(base64.b64decode(frame['image']))) as decoded:
            self.assertEqual(decoded.size, (1024, 576))
            self.assertEqual(decoded.format, 'JPEG')
        self.assertEqual(info['message'], '编码中')
        self.assertEqual(info['progress'], 12.5)
        self.assertNotIn('image', info)

    def test_latest_only_and_finish(self):
        self.http.release.clear()
        live = client.LivePreview('example', 3)
        live.frame(jpeg(), progress=1)
        self.assertTrue(self.http.received.wait(1))
        for i in range(50):
            self.assertTrue(live.frame(Image.new('RGB', (80 + i, 50)), progress=i))
        live.progress(78)
        self.http.release.set()
        self.assertTrue(live.finish())
        self.assertFalse(live.frame(jpeg()))
        updates = self.bodies()
        self.assertEqual([u['action'] for u in updates], ['start', 'frame', 'frame', 'finish'])
        self.assertEqual([u['seq'] for u in updates], [1, 2, 3, 4])
        self.assertEqual(updates[2]['progress'], 78)
        with Image.open(io.BytesIO(base64.b64decode(updates[2]['image']))) as decoded:
            self.assertEqual(decoded.width, 129)
        self.assertGreaterEqual(self.http.records[2][3] - self.http.records[1][3], .14)
        self.assertNotIn('image', updates[-1])

    def test_conflict_never_resubmits(self):
        self.http.conflict = 'frame'
        live = client.LivePreview('example', 4, token='given', seq=6)
        live.frame(jpeg())
        self.assertFalse(live.finish())
        self.assertIsInstance(live.error, client.LiveConflict)
        self.assertFalse(live.progress(50))
        self.assertFalse(live.cancel())
        self.assertEqual([u['seq'] for u in self.bodies()], [6])

    def test_cancel_on_exception(self):
        with self.assertRaises(RuntimeError):
            with client.LivePreview('example', 3) as live:
                raise RuntimeError('Interrupted')
        self.assertEqual([u['action'] for u in self.bodies()], ['start', 'cancel'])
        self.assertTrue(live.stopped)

    def test_reject_bad_inputs(self):
        for item in ['http://invalid.invalid/x.jpg', '//host/path/file.jpg', r'\\server\folder\x.jpg']:
            with self.assertRaises(ValueError):
                client.read_jpeg(item)
        for args in [dict(progress=101), dict(progress=float('nan')), dict(seq=0)]:
            with self.assertRaises(ValueError):
                client.send('example', 4, 'progress', token='test', **args)
        with self.assertRaises(ValueError):
            client.watch('.', 'example', 1, 'test', 2, seconds=10000)
        with self.assertRaises((OSError, ValueError)):
            client.send('example', 4, 'frame', 'test', 2, b'not jpeg')
        with patch.dict(os.environ, ECUT_LOCAL_PORT='not.a.host:8888'):
            with self.assertRaises(ValueError):
                client.send('example', 1, 'start')
        self.assertFalse(self.http.records)

    def test_cli_and_watch_only_fresh_top_level_jpg(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp).resolve()
            old = folder / 'old.jpg'
            old.write_bytes(jpeg())
            flags = ['--id', 'sample', '--expected', '3', '--seq', '7', '--token', 'sample']
            with patch('sys.stdout', new=io.StringIO()) as output:
                self.assertEqual(client.main(['frame', str(old), *flags]), 0)
                self.assertEqual(json.loads(output.getvalue()), {'nextSeq': 8})
            def write():
                (folder / 'inner').mkdir()
                (folder / 'inner' / 'nested.jpg').write_bytes(jpeg())
                (folder / 'wrong.png').write_bytes(jpeg())
                (folder / 'incomplete.jpg').write_bytes(b'\xff\xd8')
                time.sleep(.14)
                (folder / 'fresh.jpeg').write_bytes(jpeg((67, 31)))
            writer = threading.Timer(.07, write)
            writer.start()
            result = client.watch(folder, 'sample', 3, 'sample', 8, seconds=.62, fps=10)
            writer.join()
            self.assertEqual(result, {'nextSeq': 9})
            self.assertEqual([u['seq'] for u in self.bodies()], [7, 8])
            with Image.open(io.BytesIO(base64.b64decode(self.bodies()[-1]['image']))) as im:
                self.assertEqual(im.size, (67, 31))

    def test_mcp_start_frame_progress_finish(self):
        info = mcp_server.handle(dict(id=1, method='initialize'))['result']
        self.assertEqual(info['serverInfo']['version'], '2.4.0')
        self.assertIn('live_client.LivePreview', info['instructions'])
        catalog = mcp_server.handle(dict(id=2, method='tools/list'))['result']['tools']
        schema = next(t['inputSchema'] for t in catalog if t['name'] == 'live_preview')
        self.assertFalse(schema['additionalProperties'])
        args = dict(id='sample', expected=4)
        with tempfile.TemporaryDirectory() as tmp, patch.object(mcp_server, 'ready') as ready:
            image = Path(tmp).resolve() / 'example.jpg'
            image.write_bytes(jpeg())
            start = mcp_server.call('live_preview', dict(args, action='start'))
            args.update(token=start['token'], seq=start['nextSeq'])
            frame = mcp_server.call('live_preview', dict(args, action='frame', imagePath=str(image)))
            self.assertEqual(frame['nextSeq'], 3)
            args.update(seq=frame['nextSeq'])
            update = mcp_server.call('live_preview', dict(args, action='progress', progress=90))
            args.update(seq=update['nextSeq'])
            end = mcp_server.call('live_preview', dict(args, action='finish'))
            ready.assert_not_called()
            self.assertNotIn('nextSeq', end)
        self.assertEqual([i['action'] for i in self.bodies()], ['start', 'frame', 'progress', 'finish'])
        self.assertEqual([i['seq'] for i in self.bodies()], [1, 2, 3, 4])
        self.assertNotIn('imagePath', self.bodies()[1])
        self.assertEqual(self.bodies()[-1]['progress'], 100)

    def test_mcp_invalid_and_conflict(self):
        args = dict(id='sample', expected=5, token='test', seq=2, action='frame')
        for update in [dict(seq=1), dict(imagePath='test.jpg'),
                       dict(imagePath='http://invalid.invalid/preview.jpg'),
                       dict(imagePath='//server/dir/image.jpg'), dict(action='start'),
                       dict(action='progress', imagePath='ignore.jpg'),
                       dict(action='cancel', token=''), dict(action='frame', host='example')]:
            with self.assertRaises(ValueError):
                mcp_server.call('live_preview', dict(args, **update))
        self.assertFalse(self.http.records)
        self.http.conflict = 'progress'
        params = dict(name='live_preview', arguments=dict(args, action='progress', progress=50))
        result = mcp_server.handle(dict(method='tools/call', id=4, params=params))['result']
        self.assertTrue(result['isError'])
        self.assertEqual(len(self.http.records), 1)


if __name__ == '__main__':
    unittest.main()
