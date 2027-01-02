"""Audio editing regression tests. Only synthetic media and temporary projects are used."""
import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from array import array
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import timeline


ROOT = Path(__file__).resolve().parents[1]


def cut(src='music', start=.54, end=1.26, **kwargs):
    return dict(op='delete_audio_range', src=src, start=start, end=end, **kwargs)


class AudioRanges(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        data = Path(directory.name)
        self.assets = {
            'video': dict(id='video', name='sample', type='video', audio=True, dur=2, w=160, h=90),
            'music': dict(id='music', name='test', type='audio', audio=True, dur=2),
            'voice': dict(id='voice', name='detached', type='audio', audio=True, dur=2,
                          origin=dict(src='video', i=0, o=2, rate=1))
        }
        self.t = timeline.Timeline(data, self.assets.__getitem__, ['video', 'music'],
                                   lambda p: json.loads(p.read_text('utf-8')),
                                   lambda p,v: p.write_text(json.dumps(v), 'utf-8'))
        self.edit(dict(op='audio', at=.15, vol=1))

    def act(self, action, **args):
        return self.t.action(dict(action=action, id=self.t.active['id'],
                                  expected=self.t.active['revision'], **args))

    def edit(self, *ops, actor='manual'):
        return self.act('edit', operations=list(ops), actor=actor)

    def test_invalid_ranges_are_atomic(self):
        before = deepcopy(self.t.active)
        for op in (cut(start=.14), cut(start=.534, end=.535), cut(start=2),
                   cut(end=2.4), cut(end=float('nan')), cut(start=True),
                   cut(src='video'), cut(track='wrong'), cut(track='separated')):
            with self.subTest(op=op), self.assertRaises(ValueError):
                self.edit(cut(), op)
            self.assertEqual(self.t.active, before)
        for bad in (None, 'bad', [-1,0], [[0,float('nan')]], [[.2,.2]], [[0,2.01]], [[True,1.2]]):
            project = deepcopy(before)
            project['sound']['cuts'] = bad
            with self.subTest(cuts=bad), self.assertRaises(ValueError):
                timeline.check(project, self.assets.__getitem__)

    def test_undo_redo_review_and_reload(self):
        before = deepcopy(self.t.active)
        self.edit(cut(), actor='codex')
        self.assertEqual(self.t.active['clips'], before['clips'])
        self.assertEqual(self.t.active['sound']['cuts'], [[.39,1.11]])
        item = self.act('changes')['batches'][0]
        self.assertEqual(item['units'][0]['time'], .54)
        self.assertEqual(item['units'][0]['end'], 1.26)
        self.act('undo')
        self.assertNotIn('cuts', self.t.active['sound'])
        self.act('redo')
        self.assertEqual(self.t.active['sound']['cuts'], [[.39,1.11]])
        self.act('select_changes', updates={item['id']:[0]})
        self.assertNotIn('cuts', self.t.active['sound'])
        self.act('select_changes', updates={item['id']:[]})
        self.assertEqual(self.t.active['sound']['cuts'], [[.39,1.11]])
        self.edit(cut(start=1.26,end=1.4), cut(start=.26,end=.32), cut(start=.3,end=.55))
        self.assertEqual(self.t.active['sound']['cuts'], [[.11,1.25]])
        self.edit(dict(op='audio', vol=.65, at=.2))
        other = timeline.Timeline(self.t.data, self.t.get, self.t.demo, self.t.read, self.t.write)
        self.assertEqual(other.active['sound']['cuts'], [[.11,1.25]])
        self.assertEqual(other.active['clips'], before['clips'])

    def test_detached_source_and_protection(self):
        self.edit(dict(op='detach_audio', src='voice', clip=1),
                  dict(op='set_detached', src='voice', at=.15, i=.2, o=1.95),
                  dict(op='protect', clip=1, value=True))
        self.assertEqual(self.t.active['clips'][0]['vol'], 0)
        with self.assertRaises(ValueError):
            self.edit(cut('voice'))
        self.edit(dict(op='protect', clip=1, value=False), cut('voice'))
        self.edit(dict(op='set_detached', src='voice', i=.4, o=1.4, at=.07))
        a,b = self.t.active['separated'][0]['cuts'][0]
        self.assertAlmostEqual(a,.19)
        self.assertAlmostEqual(b,.91)
        self.edit(dict(op='audio', src='voice', at=0))
        with self.assertRaises(ValueError):
            self.edit(cut('voice'))
        self.edit(cut('voice', start=.19, end=.43, track='sound'))
        self.assertEqual(self.t.active['sound']['cuts'], [[.19,.43]])
        self.assertEqual(self.t.active['separated'][0]['cuts'], [[a,b]])
        self.edit(dict(op='audio', src='music'))
        self.assertNotIn('cuts', self.t.active['sound'])

    def test_selective_undo_placement_keeps_source_samples(self):
        self.edit(dict(op='audio', at=.12), actor='codex')
        batch = self.act('changes')['batches'][0]['id']
        self.edit(cut(start=.32, end=.56))
        self.act('select_changes', updates={batch:[0]})
        self.assertEqual(self.t.active['sound']['cuts'], [[.2,.44]])
        self.assertEqual(self.t.active['sound']['at'], .15)


class AudioExport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Import editor from a disposable directory. Its normal startup writes a demo project.
        td = tempfile.TemporaryDirectory()
        cls.addClassCleanup(td.cleanup)
        root = Path(td.name) / 'app'
        media = root / '本地项目' / '素材'
        media.mkdir(parents=True)
        shutil.copyfile(ROOT / 'editor.py', root / 'editor.py')
        for key in ('lake0','lake1','lake2','water'):
            asset = dict(id=key,name=key,type='audio' if key=='water' else 'video',
                         audio=True,dur=2,w=160,h=90,example=True)
            (media / (key+'.json')).write_text(json.dumps(asset),'utf-8')
        spec = importlib.util.spec_from_file_location('isolated_editor', root/'editor.py')
        cls.app = importlib.util.module_from_spec(spec)
        path = os.pathsep.join((str(ROOT),str(ROOT/'.venv'/'bin'),os.getenv('PATH','')))
        with patch.dict(os.environ,PATH=path), patch('codex_notes.find_cli',return_value=None):
            if not all(shutil.which(f) for f in ('ffmpeg','ffprobe')):
                raise unittest.SkipTest('Requires FFmpeg and FFprobe')
            spec.loader.exec_module(cls.app)
        if cls.app.MEDIA != media or cls.app.EXPORT.parent != root.parent:
            raise AssertionError('Tests must use a temporary project')
        cls.video = cls.generate(True)
        cls.music = cls.generate(False)

    @classmethod
    def generate(cls,video):
        app = cls.app
        key = app.ident()
        out = app.MEDIA / (key + ('.mp4' if video else '.wav'))
        args = ['-f','lavfi','-i','aevalsrc=0.2*sin(2*PI*441*t)|0.1*sin(2*PI*739*t):s=48000:d=2']
        if video:
            args += ['-f','lavfi','-i','color=c=gray:s=320x180:r=30:d=2','-c:v','libx264','-c:a','aac']
        app.convert(args+[out])
        app.meta(key,out,out.name)
        return key

    def setUp(self):
        self.app.timeline.new('audio test')
        self.edit(dict(op='append', src=self.video))

    def state(self):
        p = self.app.timeline.active
        return dict(id=p['id'], expected=p['revision'])

    def edit(self,*ops):
        self.app.timeline.action(dict(action='edit',actor='manual',operations=list(ops),**self.state()))

    def decode(self,out):
        raw = self.app.convert(['-i',out,'-vn','-f','s16le','-ar','48000','-ac','2','pipe:1'])
        return array('h',raw)

    def render(self,height):
        app = self.app
        job = {}
        self.assertTrue(app.render_lock.acquire(False))
        app.render(job,dict(project=app.timeline.active,height=height,fps=30))
        self.assertEqual(job.get('status'),'done',job)
        streams = json.loads(app.run([app.probe,'-v','error','-show_streams','-of','json',job['file']]))
        video = next(s for s in streams['streams'] if s['codec_type']=='video')
        self.assertEqual((video['width'],video['height']),(round(height*16/9),height))
        self.assertAlmostEqual(float(video['duration']),2,places=2)
        decoded = self.decode(job['file'])
        self.assertLess(abs(len(decoded)/96000-2),.03)
        return decoded

    def assert_channels(self,z):
        # AAC uses overlapping blocks. Check inside each interval, away from boundaries.
        for a,b in [(0,.1),(.59,1.21)]:
            self.assertFalse(any(z[round(a*96000):round(b*96000)]))
        for a,b in [(.21,.42),(1.32,1.85)]:
            section = z[round(a*96000):round(b*96000)]
            left,right = (max(map(abs,section[i::2])) for i in range(2))
            self.assertGreater(left,4500)
            self.assertGreater(right,2200)
            self.assertLess(right,.8*left)

    def test_background_4k_and_full_deletion(self):
        self.edit(dict(op='set_clip',clip=1,vol=0),dict(op='audio',src=self.music,vol=1,at=.15),
                  cut(self.music))
        self.assert_channels(self.render(2160))
        self.edit(cut(self.music,start=.15,end=2.15))
        self.assertFalse(any(self.render(540)))

    def test_no_padded_aac_tail_after_track_end(self):
        app = self.app
        src = app.ident()
        path = app.MEDIA / (src+'.m4a')
        app.convert(['-i',app.mediafile(app.lookup(self.music)),'-t','1.017','-c:a','aac',path])
        audio = app.meta(src,path,path.name)
        self.edit(dict(op='set_clip',clip=1,vol=0),dict(op='audio',src=src,vol=1,at=.146),
                  cut(src,start=.146,end=.146+audio['dur']))
        self.assertFalse(any(self.render(540)))

    def test_detached_wav_exact_samples_and_muted_export(self):
        app = self.app
        app.audio_action(dict(action='detach_audio',actor='manual',clips=[1],**self.state()))
        src = app.timeline.active['separated'][0]['src']
        def export():
            return self.decode(app.audio_action(dict(action='export_audio',src=src,**self.state()))['file'])
        self.edit(dict(op='set_detached',src=src,at=.15,i=.2,o=1.99))
        reference = export()
        self.assertEqual(len(reference),2*85920)
        self.edit(cut(src,track='separated'))
        self.assert_channels(self.render(540))
        reference[2*18720:2*53280] = array('h',[0]) * (2*(53280-18720))
        self.assertEqual(export(),reference)
        self.edit(dict(op='set_detached',src=src,i=.4,o=1.4,at=.07))
        self.assertEqual(export(),reference[2*9600:2*57600])
        self.edit(dict(op='set_detached',src=src,vol=0))
        self.assertFalse(any(export()))
        self.assertFalse(any(self.render(540)))

    def test_long_filter_graphs(self):
        app = self.app
        cuts = [[i*.04,i*.04+.02] for i in range(500)]
        for simple in (True,False):
            graph = app.audio_filter(dict(at=0,vol=1,cuts=cuts))
            self.assertGreater(len(graph),6000)
            args = app.audio_graph_args(app.WORK,graph,simple)
            raw = app.convert(['-i',app.mediafile(app.lookup(self.music)),*args,'-f','s16le','pipe:1'])
            data = array('h',raw)
            self.assertEqual(len(data),192000)
            for n in range(0,len(data),3840):
                self.assertFalse(any(data[n:n+1920]))
                self.assertTrue(any(data[n+1920:n+3840]))


if __name__ == '__main__':
    unittest.main()
