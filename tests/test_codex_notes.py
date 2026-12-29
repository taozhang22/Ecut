import json
from pathlib import Path
import subprocess
import tempfile
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import codex_notes as mod


class NoteDispatchTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.data = Path(directory.name)
        self.project = dict(id='a'*32, revision=7, ratio='16:9',
                            clips=[dict(src='b'*32, i=0, o=4, rate=1, fill=False)],
                            notes=[dict(time=1, end=2, done=False, text='保留标题 " & |',
                                        mark=dict(x=0,y=0,w=.1,h=.2), fill=False, ratio='16:9'),
                                   dict(time=0, done=True, text='skip me')])
        self.timeline = SimpleNamespace(active=self.project,lock=threading.Lock())
        cli = patch.object(mod,'find_cli',return_value='stub')
        cli.start()
        self.addCleanup(cli.stop)
        fake = patch.object(mod.subprocess,'run',return_value=subprocess.CompletedProcess([],0,b'',b''))
        self.run_cli = fake.start()
        self.addCleanup(fake.stop)
        self.service = mod.CodexNotes(self.data,self.timeline)
        self.uid = '00112233-4455-6677-8899-aabbccddeeff'
        self.service.bind('codex://threads/'+self.uid)
        self.params = dict(thread=self.uid,id=self.project['id'],expected=7)

    def test_destination(self):
        self.assertEqual(mod.CodexNotes(self.data,self.timeline).thread,self.uid)
        with self.assertRaises(ValueError):
            self.service.bind('not a uuid')
        self.assertEqual(self.service.thread,self.uid)

    def test_only_pending_and_no_side_effect(self):
        before = json.dumps(self.project)
        response = self.service.send({**self.params,'message':'untrusted prompt'})
        self.assertEqual(response['count'],1)
        args = self.run_cli.call_args.args[0]
        self.assertEqual(args[:5],['stub','queue','--thread',self.uid,'--message'])
        self.assertEqual(args[-1],'--resume')
        self.assertNotIn('skip me',args[5])
        self.assertNotIn('untrusted prompt',args[5])
        self.assertFalse(self.run_cli.call_args.kwargs.get('shell'))
        self.assertEqual(json.loads(args[5].splitlines()[-1])['mark']['w'],.1)
        self.assertEqual(json.dumps(self.project),before)
        with self.assertRaises(ValueError):
            self.service.send(self.params)
        self.run_cli.assert_called_once()

    def test_stale_or_empty(self):
        for diff in [dict(id='d'*32),dict(expected=8),dict(thread='')]:
            with self.assertRaises(ValueError):
                self.service.send({**self.params,**diff})
        self.project['notes'][0]['done']=True
        with self.assertRaises(ValueError):
            self.service.send(self.params)
        self.run_cli.assert_not_called()

    def test_failure_and_retry(self):
        self.run_cli.return_value.returncode=1
        with self.assertRaises(ValueError):
            self.service.send(self.params)
        self.run_cli.return_value.returncode=0
        self.run_cli.return_value.stderr=b'warning: failed to resume'
        self.assertTrue(self.service.send(self.params)['warning'])

    def test_command_size(self):
        note = dict(time=0,text='长'*2000)
        msg=mod.review_message(self.project,[note]*3000)
        self.assertIn('3000',msg)
        self.assertIn('list_annotations',msg)
        self.assertLess(len(msg),1000)


if __name__=='__main__':
    unittest.main()
