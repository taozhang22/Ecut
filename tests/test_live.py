"""Offline checks for the in-memory JPEG monitor. Run with Ecut on PYTHONPATH."""
import base64
from io import BytesIO
from threading import Event, Thread
import unittest
from unittest.mock import patch

from PIL import Image

import live


def jpeg(size=(64, 36), color='blue'):
    out = BytesIO()
    with Image.new('RGB', size, color) as image:
        image.save(out, 'JPEG', exif=b'Exif\x00\x00private-stamp')
    return base64.b64encode(out.getvalue()).decode('ascii')


class LiveTests(unittest.TestCase):
    def setUp(self):
        self.p = dict(id='a' * 32, revision=3)
        self.live = live.LivePreview()
        self.start = self.live.update(self.p, dict(action='start', message='初始', progress=1))
        self.key = self.start['key']
        self.token = self.start['token']
        self.jpg = jpeg()

    def post(self, action, seq, **kwargs):
        data = dict(action=action, seq=seq, token=self.token)
        data.update(kwargs)
        return self.live.update(self.p, data)

    def test_lifecycle(self):
        self.assertNotEqual(self.token, self.key)
        public = self.live.view(self.p)
        self.assertEqual(set(public), {'key', 'seq', 'message', 'progress', 'frame', 'revision', 'updated'})
        self.assertEqual((public['seq'], public['frame'], public['revision']), (0, 0, 3))
        self.assertIsNone(self.live.image(self.p, self.key, 0))
        public['seq'] = -1
        self.assertEqual(self.live.view(self.p)['seq'], 0)
        frame = self.post('frame', 1, image=jpeg((1920, 1080)))
        self.assertEqual((frame['message'], frame['progress']), ('初始', 1.0))
        self.assertNotIn('token', frame)
        data = self.live.image(self.p, self.key, 1)
        self.assertNotIn(b'private-stamp', data)
        with Image.open(BytesIO(data)) as img:
            img.load()
            self.assertEqual((img.format, img.size), ('JPEG', (1280, 720)))
        state = self.post('progress', 3, progress=55.5, message='过半')
        self.assertEqual((state['frame'], state['seq'], state['progress']), (1, 3, 55.5))
        self.assertEqual(self.live.image(self.p, self.key, 1), data)
        self.assertIsNone(self.live.image(self.p, self.key, True))
        self.assertIsNone(self.live.image(self.p, self.key, 3))
        self.post('frame', 4, image=self.jpg)
        self.assertIsNone(self.live.image(self.p, self.key, 1))
        with Image.open(BytesIO(self.live.image(self.p, self.key, 4))) as img:
            self.assertEqual(img.size, (64, 36))
        self.assertEqual(self.post('finish', 5), {})
        self.assertIsNone(self.live.view(self.p))
        self.assertIsNone(self.live.image(self.p, self.key, 4))
        with self.assertRaises(ValueError):
            self.post('frame', 6, image=self.jpg)

    def test_project_and_version(self):
        self.post('frame', 1, image=self.jpg)
        for other in (None, {}, dict(self.p, revision=4), dict(self.p, id='b' * 32)):
            self.assertIsNone(self.live.view(other))
            self.assertIsNone(self.live.image(other, self.key, 1))
            with self.assertRaises(ValueError):
                self.live.update(other, dict(action='cancel', seq=2, token=self.token))
        self.assertIsNone(self.live.image(self.p, self.token, 1))
        self.assertIsNotNone(self.live.image(self.p, self.key, 1))
        self.live.clear()
        self.live.clear()
        self.assertIsNone(self.live.view(self.p))
        self.assertIsNone(self.live.image(self.p, self.key, 1))

    def test_replace_cancel(self):
        self.post('frame', 1, image=self.jpg)
        second = self.live.update(self.p, dict(action='start', seq=0, token=self.token))
        self.assertNotEqual(self.token, second['token'])
        self.assertNotEqual(self.key, second['key'])
        self.assertIsNone(self.live.image(self.p, self.key, 1))
        with self.assertRaises(ValueError):
            self.post('cancel', 2)
        self.assertEqual(self.post('cancel', 1, token=second['token']), {})
        self.assertIsNone(self.live.view(self.p))

    def test_expiry(self):
        with patch.object(live.time, 'monotonic', return_value=100) as now:
            state = self.live.update(self.p, dict(action='start'))
            now.return_value = 215
            self.post('frame', 1, token=state['token'], image=self.jpg)
            now.return_value = 334.9
            self.assertIsNotNone(self.live.image(self.p, state['key'], 1))
            now.return_value = 335
            self.assertIsNone(self.live.image(self.p, state['key'], 1))
            self.assertIsNone(self.live.view(self.p))
            with self.assertRaises(ValueError):
                self.post('progress', 2, token=state['token'])

    def test_invalid_updates_do_not_advance(self):
        before = self.post('frame', 4, image=self.jpg)
        for invalid in (dict(seq=4), dict(seq=1), dict(seq=-1), dict(seq=True),
                        dict(seq=None), dict(seq=1.5), dict(seq=2**53),
                        dict(token=self.key), dict(token=None), dict(token='字' * 64),
                        dict(action='invalid'), dict(action='frame'), dict(image=self.jpg),
                        dict(message='x' * 241), dict(message=5), dict(message='\ud800'),
                        dict(progress=None), dict(progress=True), dict(progress=-1),
                        dict(progress=float('nan')), dict(progress=float('inf')), dict(progress=101)):
            data = dict(action='progress', seq=5, token=self.token)
            data.update(invalid)
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.live.update(self.p, data)
        self.assertEqual(self.live.view(self.p), before)

    def test_reject_bad_images(self):
        out = BytesIO()
        Image.new('RGB', (10, 10)).save(out, 'PNG')
        truncated = base64.b64decode(self.jpg)[:100] + b'\xff\xd9'
        before = self.post('frame', 1, image=self.jpg)
        for invalid in (None, 42, {}, '', 'AB&C', 'photo', '字' * 4,
                        'data:image/jpeg;base64,' + self.jpg,
                        base64.b64encode(out.getvalue()).decode('ascii'),
                        base64.b64encode(truncated).decode('ascii'),
                        jpeg((4097, 8)), jpeg((3100, 3100)), 'A' * 2_800_000):
            with self.assertRaises(ValueError):
                self.post('frame', 2, image=invalid)
        self.assertEqual(self.live.view(self.p), before)
        self.assertIsNotNone(self.live.image(self.p, self.key, 1))

    def test_superseded_decode(self):
        ready, proceed = Event(), Event()
        errors = []

        def slow_decode(_):
            ready.set()
            proceed.wait(3)
            return b'outdated'

        def upload():
            try:
                self.post('frame', 1, image=self.jpg)
            except ValueError as exc:
                errors.append(exc)

        with patch.object(live, '_thumbnail', side_effect=slow_decode):
            worker = Thread(target=upload)
            worker.start()
            try:
                self.assertTrue(ready.wait(3))
                new = self.live.update(self.p, dict(action='start'))
            finally:
                proceed.set()
                worker.join(3)
        self.assertFalse(worker.is_alive())
        self.assertEqual(len(errors), 1)
        self.assertEqual(self.live.view(self.p)['key'], new['key'])
        self.assertIsNone(self.live.image(self.p, new['key'], 1))


if __name__ == '__main__':
    unittest.main()
