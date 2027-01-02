"""Concurrent edits and right-panel notification tests, with no real media or network."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import unittest
from unittest.mock import patch

from timeline import Timeline, RevisionConflict


class ManualPriorityTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        assets = {
            'video': dict(id='video', name='sample', type='video', dur=2, w=160, h=90, audio=True),
            'music': dict(id='music', name='test', type='audio', dur=2, audio=True)
        }
        self.t = Timeline(Path(folder.name), assets.__getitem__, assets,
                          lambda p: json.loads(p.read_text(encoding='utf8')),
                          lambda p, data: p.write_text(json.dumps(data), encoding='utf8'))
        self.v = dict(id=self.t.active['id'], expected=self.t.active['revision'])
        self.auto = dict(action='edit', actor='codex',
                         operations=[dict(op='rename', name='automatic')], **self.v)

    def gesture(self,seq,on=True,tab='one'):
        return self.t.action(dict(action='manual_activity',actor='manual',clientId=tab,
                                  serial=seq,active=on,**self.v))

    def test_no_stale_operation_or_missing_revision(self):
        for op in ('save','edit','undo','redo'):
            with self.assertRaises(RevisionConflict):
                self.t.action(dict(action=op,actor='codex'))
        state = self.t.action(dict(self.auto,actor='manual',
                                   operations=[dict(op='rename',name='manual')]))
        self.assertEqual(state['recentManualEdits'][0]['operations'][0]['op'],'rename')
        with self.assertRaises(RevisionConflict):
            self.t.action(self.auto)
        self.assertEqual(self.t.active['name'],'manual')
        self.assertFalse(self.t.action(dict(action='state'))['canRedo'])

    def test_manual_can_commit_and_release_with_old_revision(self):
        self.gesture(1)
        with self.assertRaises(RevisionConflict):
            self.t.action(self.auto)
        self.t.action(dict(self.auto,actor='manual'))
        self.gesture(2,False)
        self.gesture(1)
        self.assertFalse(self.t.action(dict(action='poll'))['manualEditing'])

    def test_tabs_independent_and_crash_expiry(self):
        with patch('timeline.time.monotonic',return_value=20):
            self.gesture(1)
            self.gesture(1,tab='two')
            self.gesture(2,False)
            self.assertTrue(self.t.manual_busy())
        with patch('timeline.time.monotonic',return_value=29):
            self.assertFalse(self.t.manual_busy())
            self.t.action(self.auto)

    def test_signal_on_project_switch_undo_edit_and_seek(self):
        start = self.t.view_signal()
        self.gesture(1)
        self.gesture(2,False)
        self.assertIsNone(self.t.wait_for_views(start,.001))
        received = []
        th = threading.Thread(target=lambda: received.append(self.t.wait_for_views(start,1)))
        th.start()
        update = self.t.action(self.auto)
        th.join(2)
        self.assertEqual(received[0]['revision'],update['revision'])
        self.assertGreater(received[0]['syncSerial'],start['syncSerial'])
        self.assertEqual(update['syncSerial'],self.t.action({'action':'poll'})['syncSerial'])
        self.t.action(dict(action='seek',time=0))
        self.assertNotEqual(self.t.view_signal()['eventKey'],start['eventKey'])
        prev = self.t.action(dict(action='undo',id=update['id'],expected=update['revision']))
        self.assertGreater(prev['syncSerial'],update['syncSerial'])
        switched = self.t.action(dict(action='new',name='new'))
        self.assertNotEqual(switched['id'],prev['id'])
        self.assertGreater(switched['syncSerial'],prev['syncSerial'])


if __name__=='__main__':
    unittest.main()
