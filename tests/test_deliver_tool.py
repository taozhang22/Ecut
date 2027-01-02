"""Test one-clip delivery at the MCP boundary without connecting to an editor."""
from copy import deepcopy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import mcp_server


class DeliverClipTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name).resolve() / 'clip 02.mp4'
        # Only the importer would inspect the container. Its entire API is mocked.
        self.path.write_bytes(b'\x00\x00\x00\x14ftypisom\x00\x00\x02\x00isom')
        self.args = dict(id='a' * 32, expected=7, clip=2, path=str(self.path))
        old = dict(src='old', i=0, o=2, vol=0, rate=1, fill=False)
        project = dict(id=self.args['id'], revision=7, name='Test', ratio='16:9',
                       clips=[dict(old, protected=True), dict(old)], assets=['old'], notes=[])
        asset = dict(id='old', type='video', name='original.mp4', dur=2, w=3840, h=2160)
        self.state = dict(id=project['id'], revision=7, manualEditing=False, duration=4,
                          project=project, assets={'old': asset},
                          view=dict(time=.75, selection=1, playing=True))
        self.upload = dict(asset, id='new', name=self.path.name)
        self.reject = None
        self.events = []
        self.edits = []
        # Also forbid direct sockets and accidental startup outside the two mocked
        # entry points. Neither importing the test nor running it launches Ecut.
        for guard in (patch('socket.create_connection', side_effect=AssertionError('network')),
                      patch('subprocess.Popen', side_effect=AssertionError('process')),
                      patch.object(mcp_server, 'ready', return_value=None),
                      patch.object(mcp_server, 'request', side_effect=self.request)):
            guard.start()
            self.addCleanup(guard.stop)

    def request(self, route, body=None, file=None):
        if route == '/api/import':
            self.events.append('import')
            self.assertEqual(Path(file), self.path)
            if self.reject == 'import':
                raise ValueError('import failed')
            return deepcopy(self.upload)
        self.assertEqual(route, '/api/action')
        self.assertIsNone(file)
        self.events.append(body['action'])
        if body['action'] == 'state':
            return deepcopy(self.state)
        self.assertEqual(body['action'], 'edit')
        self.edits.append(deepcopy(body))
        if self.reject == 'edit':
            raise ValueError('revision conflict')
        result = deepcopy(self.state)
        result['revision'] = result['project']['revision'] = 8
        result['project']['clips'][body['operations'][0]['clip'] - 1]['src'] = 'new'
        result['project']['assets'].append('new')
        result['assets']['new'] = deepcopy(self.upload)
        result['lastDelivery'] = dict(revision=8, indices=[body['operations'][0]['clip']], at=1234)
        return result

    def deliver(self, **changes):
        return mcp_server.call('deliver_clip', dict(self.args, **changes))

    def assert_rejected_before_import(self, **changes):
        start = len(self.events)
        with self.assertRaises((ValueError, OSError)):
            self.deliver(**changes)
        self.assertTrue(all(event == 'state' for event in self.events[start:]))
        self.assertFalse(self.edits)

    def test_schema(self):
        spec = next(t['inputSchema'] for t in mcp_server.tools if t['name'] == 'deliver_clip')
        self.assertSetEqual(set(spec['required']), {'id', 'expected', 'clip', 'path'})
        self.assertSetEqual(set(spec['properties']), {'id', 'expected', 'clip', 'path', 'summary'})
        self.assertFalse(spec['additionalProperties'])
        self.assertEqual(spec['properties']['clip']['minimum'], 1)
        self.assertEqual(spec['properties']['summary']['maxLength'], 240)

    def test_replace_exactly_one_preserving_manual_view(self):
        summary = '修正画面' * 60
        receipt = self.deliver(summary=summary)
        self.assertEqual(self.events, ['state', 'import', 'edit'])
        edit, = self.edits
        self.assertEqual(edit['id'], self.args['id'])
        self.assertEqual(edit['expected'], 7)
        self.assertNotIn('time', edit)
        self.assertNotIn('selection', edit)
        self.assertNotIn('view', edit)
        self.assertNotIn('playing', edit)
        self.assertEqual(edit['operations'], [
            dict(op='replace_clip', clip=2, src='new', summary=summary)])
        wanted = dict(id=self.args['id'], revision=8, clip=2, src='new')
        self.assertEqual({k: receipt[k] for k in wanted}, wanted)
        self.assertEqual(receipt['lastDelivery'], dict(revision=8, indices=[2], at=1234))

    def test_first_clip_and_optional_summary(self):
        self.state['project']['clips'][0].pop('protected')
        self.state['project']['clips'][1]['protected'] = True
        receipt = self.deliver(clip=1)
        self.assertEqual(receipt['clip'], 1)
        self.assertEqual(self.events, ['state', 'import', 'edit'])
        op, = self.edits[0]['operations']
        self.assertEqual((op['op'], op['clip'], op['src']), ('replace_clip', 1, 'new'))
        self.assertEqual(op['summary'], '')

    def test_non_video_target_stops_before_upload(self):
        self.state['assets']['old']['type'] = 'image'
        self.assert_rejected_before_import()
        self.assertEqual(self.events, ['state'])

    def test_mcp_receipt_does_not_return_local_file_or_project_contents(self):
        from json import loads
        args = dict(self.args, summary='  更新片段  ')
        msg = dict(id=1, method='tools/call', params=dict(name='deliver_clip', arguments=args))
        reply = mcp_server.handle(msg)['result']
        self.assertFalse(reply['isError'])
        text = reply['content'][0]['text']
        self.assertNotIn(self.path.name, text)
        receipt = loads(text)
        self.assertNotIn('project', receipt)
        self.assertNotIn('assets', receipt)
        self.assertEqual(receipt['revision'], 8)
        self.assertEqual(receipt['lastDelivery']['indices'], [2])
        self.assertNotIn('path',receipt)

    def test_manual_edit_stops_before_upload(self):
        self.state['manualEditing'] = True
        self.assert_rejected_before_import()
        self.assertEqual(self.events, ['state'])

    def test_project_and_revision_must_match(self):
        for changes in [dict(id='b' * 32), dict(expected=6), dict(expected=8)]:
            with self.subTest(changes=changes):
                self.assert_rejected_before_import(**changes)

    def test_protected_target_checked_using_one_based_index(self):
        self.assert_rejected_before_import(clip=1)
        self.assertEqual(self.events, ['state'])

    def test_invalid_arguments_never_change_the_timeline(self):
        for changes in [dict(clip=0), dict(clip=-1), dict(clip=3), dict(clip=1.5),
                        dict(clip=True), dict(summary='字' * 241), dict(summary=False),
                        dict(expected=True), dict(time=3), dict(selection=1)]:
            with self.subTest(changes=changes):
                self.assert_rejected_before_import(**changes)

    def test_local_mp4_required(self):
        wrong = self.path.with_suffix('.txt')
        wrong.touch()
        for path in [self.path.name, str(wrong), str(self.path.parent / 'missing.mp4'),
                     'https://example.invalid/sample.mp4']:
            with self.subTest(path=path):
                self.assert_rejected_before_import(path=path)

    def test_import_failure_does_not_edit(self):
        self.reject = 'import'
        with self.assertRaises(ValueError):
            self.deliver()
        self.assertEqual(self.events, ['state', 'import'])
        self.assertFalse(self.edits)

    def test_edit_conflict_after_import_does_not_retry_or_rebase(self):
        self.reject = 'edit'
        with self.assertRaises(ValueError):
            self.deliver()
        self.assertEqual(self.events, ['state', 'import', 'edit'])
        self.assertEqual(len(self.edits), 1)
        self.assertEqual(self.edits[0]['expected'], 7)


if __name__ == '__main__':
    unittest.main()
