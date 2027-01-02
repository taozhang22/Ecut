"""Exercise the offline preview archive using synthetic, disposable media only."""
from copy import deepcopy
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading
import time
import unittest

from styles import Styles


FF=shutil.which('ffmpeg')
FLAGS=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0

def project(rev=7):
    return dict(id='a'*32,revision=rev,name='sample',ratio='16:9',assets=['src','bgm'],
                clips=[dict(src='src',i=0,o=.4,rate=1,vol=.7,text='title'),
                       dict(src='src',i=.4,o=1.,rate=1,vol=.6)],
                sound=dict(src='bgm',cuts=[[.2,.3]]),notes=[dict(text='private')])

@unittest.skipUnless(FF and shutil.which('ffprobe'),'Requires FFmpeg and FFprobe')
class StylesTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.source=self.root/'source.mp4'
        subprocess.run([FF,'-v','error','-f','lavfi','-i','testsrc2=s=320x180:r=30:d=1',
                        '-f','lavfi','-i','sine=d=1','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac',
                        str(self.source)],creationflags=FLAGS,check=True)
        self.rendered=[]
        self.p=project()
        self.archive=Styles(self.root,self.render,FF,FLAGS)

    def render(self,job,p,dest):
        self.rendered.append(p)
        shutil.copyfile(self.source,dest)

    def wait(self):
        for _ in range(500):
            status=self.archive.list(self.p)
            job=status['job']
            if not job or job['status']!='running':
                return status
            time.sleep(.03)
        self.fail("preview timed out")

    def test_auto_generation_and_replay(self):
        original=deepcopy(self.p)
        status=self.archive.start(self.p)
        self.assertEqual(status['job']['status'],'running')
        self.assertEqual(self.p,original)
        self.p['clips'][0]['text']='new'
        status=self.wait()
        self.assertIsNone(status['job'],status)
        self.assertEqual(len(self.rendered),1)
        self.assertIsNone(self.rendered[0]['sound'])
        self.assertTrue(all(c['vol']==0 for c in self.rendered[0]['clips']))
        rec=status['records'][0]
        self.assertEqual([v['code'] for v in rec['versions']],list('ABCD'))
        self.assertEqual([v['duration'] for v in rec['versions']],[1.]*4)
        paths=[self.archive.media(self.p['id'],rec['id'],code) for code in 'ABCD']
        self.assertEqual(len(set(path.read_bytes() for path in paths)),4)
        plan=self.archive.plan(self.p['id'],rec['id'])
        self.assertNotIn('notes',plan['project'])
        self.assertEqual(plan['project']['clips'],original['clips'])
        self.assertEqual(plan['project']['sound'],original['sound'])
        self.assertEqual(sorted(plan['plans']),list('ABCD'))
        reopened=Styles(self.root,self.render,FF,FLAGS)
        self.assertEqual(reopened.start(original),status)
        self.assertEqual(len(self.rendered),1)
        self.assertEqual(reopened.list(dict(self.p,id='b'*32))['records'],[])
        for pid,rid,code in [('b'*32,rec['id'],'A'),('../',rec['id'],'A'),
                             (self.p['id'],'../','B'),(self.p['id'],rec['id'],'../plan.json')]:
            with self.assertRaises(ValueError):
                reopened.media(pid,rid,code)
        self.p['revision']+=1
        self.p['clips'][0]['protected']=True
        self.archive.start(self.p)
        status=self.wait()
        self.assertIsNone(status['job'],status)
        self.assertEqual([r['revision'] for r in status['records']],[8,7])
        plan=self.archive.plan(self.p['id'],status['records'][0]['id'])
        self.assertEqual(plan['protected'],[[0,.4]])

    def test_registration_and_silent_mux(self):
        files={k:self.source for k in 'ABCD'}
        lut=self.root/'fixture.cube'
        lut.write_text('LUT_3D_SIZE 2\n',encoding='ascii')
        rec=self.archive.register(self.p,files,{'A':{'value':2}},'previous',['custom'],
                                  luts={k:lut for k in files})
        self.assertEqual(rec,self.archive.start(self.p)['records'][0])
        self.assertEqual(self.rendered,[])
        out=self.archive.media(self.p['id'],rec['id'],'A')
        plan=self.archive.plan(self.p['id'],rec['id'])
        self.assertEqual(plan['plans']['A']['value'],2)
        self.assertTrue((out.parent/plan['luts']['A']).is_file())
        streams=subprocess.check_output([shutil.which('ffprobe'),'-v','error','-show_entries',
                      'stream=codec_type','-of','csv=p=0',str(out)],creationflags=FLAGS)
        self.assertEqual(streams.strip(),b'video')

    def test_concurrency_retry_and_no_partial_data(self):
        barrier=threading.Event()
        started=threading.Event()
        def hold(job,p,dest):
            job.update(progress=50,message='base')
            started.set()
            barrier.wait(5)
            job.update(status='error',message='expected failure')
        self.archive.render=hold
        self.archive.start(self.p)
        self.assertTrue(started.wait(2))
        self.assertTrue(self.archive.busy())
        self.assertEqual(self.archive.start(self.p)['job']['message'],'base')
        with self.assertRaises(ValueError):
            self.archive.start(dict(self.p,id='b'*32))
        with self.assertRaises(ValueError):
            self.archive.start(project(9))
        barrier.set()
        status=self.wait()
        self.assertEqual(status['job']['status'],'error')
        self.assertFalse(self.archive.busy())
        self.assertEqual(status['records'],[])
        self.archive.render=self.render
        self.archive.start(self.p)
        self.assertIsNone(self.wait()['job'])


if __name__=='__main__':
    unittest.main()
