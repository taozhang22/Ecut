"""Per-clip delivery regressions. Only synthetic metadata and isolated projects."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import time
import unittest

from timeline import Timeline, RevisionConflict


def replace(index, src, **kwargs):
    return dict(op='replace_clip', clip=index, src=src, **kwargs)


class ClipDeliveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name)
        self.assets = {
            key: dict(id=key, name=key, type='video', dur=5.0, audio=True, w=3840, h=2160)
            for key in ('one', 'two', 'three', 'fresh', 'again', 'short', 'bad', 'still')
        }
        self.assets['fresh'].update(dur=4, audio=False)
        self.assets['short']['dur'] = 3.99999
        self.assets['still']['type'] = 'image'
        self.assets['bad']['dur'] = float('nan')
        self.assets['bg'] = dict(id='bg', name='bg', type='audio', audio=True, dur=18)
        self.assets['voice'] = dict(id='voice', name='voice', type='audio', audio=True, dur=2,
                                    origin=dict(src='two', i=1, o=4, rate=1.5))
        self.t = self.load()
        self.edit(dict(op='set_clip', clip=2, i=1, o=4, rate=1.5, vol=.42, fill=True,
                       text='subtitle', pos=75, size=8, color='#abadfe'),
                  dict(op='delete_audio_range', track='sound', src='bg', start=1, end=2),
                  dict(op='note_add', time=5.3, end=6.3, text='adjust color',
                       mark=dict(x=.1, y=.2, w=.1, h=.2)),
                  dict(op='note_add', time=7.0, text='next shot'),
                  dict(op='note_add', time=0, whole=True, text='whole film'), actor='manual')

    def load(self):
        return Timeline(self.data, self.assets.__getitem__, ['one','two','three','bg'],
                        lambda f: json.loads(f.read_text('utf8')),
                        lambda f,v: f.write_text(json.dumps(v, allow_nan=False), 'utf8'))

    def act(self, action, **kwargs):
        return self.t.action(dict(action=action, id=self.t.active['id'],
                                  expected=self.t.active['revision'], **kwargs))

    def edit(self, *ops, actor='codex', **kwargs):
        return self.act('edit', actor=actor, operations=list(ops), **kwargs)

    def test_delivery_preserves_edit_and_review_position(self):
        before = deepcopy(self.t.active)
        self.act('view', selection=3, time=7.3)
        start = time.time_ns() // 1_000_000
        result = self.edit(replace(2, 'fresh', summary='cleaner sky'))
        marker = result['lastDelivery']
        self.assertEqual(marker['revision'], before['revision'] + 1)
        self.assertGreaterEqual(marker['at'], start)
        self.assertEqual(marker['indices'], [2])
        self.assertEqual(result['view']['selection'], 3)
        self.assertAlmostEqual(result['view']['time'], 7.3)
        after = result['project']
        self.assertEqual(after['clips'], [before['clips'][0], dict(before['clips'][1], src='fresh'),
                                         before['clips'][2]])
        self.assertEqual(after['sound'], before['sound'])
        self.assertEqual(after['notes'], [dict(before['notes'][0], source='fresh'), *before['notes'][1:]])
        self.assertIn('fresh', after['assets'])
        self.assertTrue(result['hasComparison'])
        self.assertEqual(self.act('comparison')['previous']['project']['clips'], before['clips'])
        self.assertEqual(self.t.view_signal()['lastDelivery'], marker)
        self.assertEqual(self.act('poll')['lastDelivery'], marker)
        self.assertEqual(self.act('state')['lastDelivery'], marker)
        marker['indices'].clear()
        self.assertEqual(self.act('state')['lastDelivery']['indices'], [2])
        self.assertIsNone(self.load().state()['lastDelivery'])
        for path in self.data.rglob('*.json'):
            self.assertNotIn('lastDelivery', path.read_text('utf8'))

    def test_undo_redo_selective_review_and_note_completion(self):
        note = self.t.active['notes'][0]['id']
        result = self.edit(replace(2, 'fresh', noteId=note),
                           dict(op='note_update', noteId=note, done=True))
        self.assertTrue(result['project']['notes'][0]['done'])
        self.assertEqual(result['lastDelivery']['indices'], [2])
        batch = result['codexBatch']['id']
        old = self.act('undo')
        self.assertIsNone(old['lastDelivery'])
        self.assertEqual(old['project']['notes'][0]['source'], 'two')
        again = self.act('redo')
        self.assertIsNone(again['lastDelivery'])
        self.assertEqual(again['project']['notes'][0]['source'], 'fresh')
        self.edit(dict(op='move', clip=2, to=1), actor='manual')
        disabled = self.act('select_changes', updates={batch: [0]})
        self.assertEqual(disabled['project']['clips'][0]['src'], 'two')
        self.assertEqual(disabled['project']['notes'][0]['source'], 'two')
        enabled = self.act('select_changes', updates={batch: []})
        self.assertEqual(enabled['project']['clips'][0]['src'], 'fresh')
        self.assertEqual(enabled['project']['notes'][0]['source'], 'fresh')

    def test_no_short_media_or_protected_bypass(self):
        self.edit(dict(op='protect', clip=1, value=True), actor='manual')
        prior = deepcopy(self.t.active)
        cases = [replace(1,'again'), replace(2,'missing'), replace(2,'still'), replace(2,'bg'),
                 replace(2,'short'), replace(2,'bad'), replace(0,'fresh'), replace(4,'fresh'),
                 replace(True,'fresh'), replace(2.0,'fresh'), replace(2,'two')]
        for op in cases:
            with self.subTest(op=op), self.assertRaises(ValueError):
                self.edit(dict(op='set_clip', clip=2, text='must roll back'), op)
            self.assertEqual(self.t.active, prior)
            self.assertIsNone(self.t.state()['lastDelivery'])
        with self.assertRaises(ValueError):
            self.edit(dict(op='protect', clip=1, value=False), replace(1,'again'))
        done = self.edit(replace(2, 'fresh'))
        self.assertEqual(done['project']['clips'][0], prior['clips'][0])
        self.edit(dict(op='protect', clip=2, value=True), actor='manual')
        with self.assertRaises(ValueError):
            self.act('select_changes', updates={done['codexBatch']['id']: [0]})

    def test_audio_links_survive_replacement(self):
        self.edit(dict(op='detach_audio', clip=2, src='voice'),
                  dict(op='delete_audio_range', track='separated', src='voice', start=5.3, end=6.1),
                  actor='manual')
        original = deepcopy(self.t.active)
        for asset in ('fresh','again','two'):
            p = self.edit(replace(2,asset))['project']
            self.assertEqual(p['separated'], original['separated'])
            self.assertEqual(p['sound'], original['sound'])
            self.assertEqual(p['clips'][1]['audioRef'], 'voice')
            self.assertEqual(p['clips'][1]['vol'], 0)
            self.assertEqual(self.load().active['separated'], original['separated'])
        self.assertEqual(p['clips'][1], original['clips'][1])
        self.edit(replace(2, 'fresh'))
        restored = self.act('undo')
        self.assertEqual(restored['project']['clips'], original['clips'])

    def test_mark_only_changed_keys_and_clear_on_manual_or_open(self):
        first = self.edit(replace(2,'fresh'))
        second = self.edit(replace(3,'again'))
        self.assertEqual(first['lastDelivery']['indices'], [2])
        self.assertEqual(second['lastDelivery']['indices'], [3])
        manual = self.edit(dict(op='set_clip', clip=1, text='manual'), actor='manual')
        self.assertIsNone(manual['lastDelivery'])
        inserted = self.edit(dict(op='duplicate', clip=1), replace(3,'two'))
        self.assertEqual(inserted['lastDelivery']['indices'], [2,3])
        moved = self.edit(dict(op='move', clip=3, to=1))
        self.assertEqual(moved['lastDelivery']['indices'], [1])
        opened = self.act('open', projectId=self.t.active['id'])
        self.assertIsNone(opened['lastDelivery'])
        self.assertEqual(self.edit(dict(op='rename', name='title'))['lastDelivery']['indices'], [])
        self.assertIsNone(self.act('new', name='other')['lastDelivery'])

    def test_manual_editing_conflict_is_atomic(self):
        old = self.edit(replace(2,'fresh'))
        self.act('manual_activity', actor='manual', clientId='panel', serial=1, active=True)
        with self.assertRaises(RevisionConflict):
            self.edit(replace(3,'again'))
        self.assertEqual(self.act('state')['lastDelivery'], old['lastDelivery'])
        self.act('manual_activity', actor='manual', clientId='panel', serial=2, active=False)
        unchanged = self.edit(dict(op='set_clip', clip=2, text='user'), actor='manual')
        with self.assertRaises(RevisionConflict):
            self.t.action(dict(action='edit', id=old['id'], expected=old['revision'],
                               actor='codex', operations=[replace(2,'again')]))
        self.assertEqual(unchanged['project'], self.t.active)
        self.assertIsNone(self.t.state()['lastDelivery'])


if __name__ == '__main__':
    unittest.main()
