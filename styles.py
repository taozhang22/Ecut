"""Private, versioned full-movie proofs. The active timeline is never written here."""
from copy import deepcopy
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import threading
import time
import uuid


NAMES = {'A': '清透明亮', 'B': '奶油暖调', 'C': '冷调电影', 'D': '复古胶片'}
# RGB curves preserve the white point while shaping the toe and midtones.
# These filters are saved alongside the exact source edit, independent of later presets.
FILTERS = {
    'A': ("curves=master='0/0 .13/.14 .36/.421 .64/.715 .86/.91 1/1',"
          "eq=saturation=1.12,unsharp=5:5:0.36:3:3:0"),
    'B': ("curves=master='0/.048 .125/.18 .38/.475 .64/.747 .86/.922 1/.988',"
          "colorbalance=rs=.021:gs=.003:bs=.013:rm=.057:gm=.018:bm=-.022:rh=.013:bh=-.036,"
          "eq=saturation=.93,unsharp=5:5:.12:3:3:0"),
    'C': ("curves=master='0/.009 .13/.093 .38/.344 .64/.625 .86/.874 1/.985',"
          "colorbalance=rs=-.046:gs=.018:bs=.061:rm=-.025:gm=.012:bm=.037:rh=.012:bh=-.014,"
          "eq=saturation=1.04,unsharp=5:5:.39:3:3:0,vignette=PI/7:eval=init"),
    'D': ("curves=master='0/.074 .12/.158 .38/.412 .64/.657 .86/.867 1/.957',"
          "colorbalance=rs=-.027:gs=.015:rm=.047:gm=.018:bm=-.035:rh=.041:gh=.016:bh=-.046,"
          "eq=saturation=.89,vignette=PI/6:eval=init,noise=alls=3:allf=u+t:all_seed=17")
}
_ID = re.compile(r'[0-9a-f]{32}')


def _key(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError('无效的工程或记录编号')
    return value


def _save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False,
                               separators=(',', ':')), encoding='utf-8')


def _layout(project):
    total, protected = 0., []
    for c in project['clips']:
        stop = total + (c['o'] - c['i']) / c['rate']
        if not math.isfinite(stop) or stop <= total:
            raise ValueError('时间线片段时长无效')
        if c.get('protected'):
            if protected and protected[-1][1] == total:
                protected[-1][1] = stop
            else:
                protected.append([total, stop])
        total = stop
    if not total:
        raise ValueError('请先在时间线上添加画面')
    return total, protected


def _snapshot(project):
    _key(project['id'])
    if type(project['revision']) is not int or project['revision'] < 0:
        raise ValueError('无效的工程版本')
    _layout(project)
    # Keep all source IDs, ranges, positions, speeds, captions and audio cuts.
    # Exclude review notes, delivery status and any unrelated user metadata.
    fields = ('id','revision','name','ratio','assets','clips','sound','separated','demo')
    return deepcopy({k:project[k] for k in fields if k in project})


class Styles:
    """One instance per editor. render_callback(job, silent_project_copy, destination)."""
    def __init__(self, root, render_callback, ff, flags):
        self.root = Path(root).resolve() / '风格预览'
        self.render = render_callback
        self.ff = str(ff)
        self.flags = flags
        binary = Path(self.ff)
        name = 'ffprobe.exe' if binary.suffix.lower() == '.exe' else 'ffprobe'
        paths = (binary.with_name(name), Path(__file__).with_name(name))
        self.probe = next((str(p) for p in paths if p.is_file()), shutil.which(name))
        self._lock = threading.RLock()
        self._running = None
        self._errors = {}

    def busy(self):
        with self._lock:
            return self._running is not None

    def _folder(self, pid, rid=None):
        directory = self.root / _key(pid)
        if rid is not None:
            directory /= _key(rid)
        if directory.resolve() != directory:
            raise ValueError('预览目录不可用')
        return directory

    @staticmethod
    def _file(folder, filename):
        path = folder / filename
        if path.resolve() != path or not path.is_file():
            raise ValueError('预览文件不存在')
        return path

    def _record(self, folder):
        data = json.loads(self._file(folder, 'record.json').read_text('utf-8'))
        if (data['id'] != folder.name or type(data['revision']) is not int
                or not isinstance(data['created'], (int,float)) or not math.isfinite(data['created'])
                or [v['code'] for v in data['versions']] != list(NAMES)):
            raise ValueError('预览记录已损坏')
        for code in NAMES:
            self._file(folder, code+'.mp4')
        return data

    def _history(self, pid):
        directory = self._folder(pid)
        records = []
        if directory.is_dir():
            for item in directory.iterdir():
                if _ID.fullmatch(item.name):
                    try:
                        records.append(self._record(self._folder(pid,item.name)))
                    except (OSError,ValueError,KeyError,TypeError):
                        # A deleted or interrupted record must not hide other versions.
                        continue
        return sorted(records, key=lambda r:r['created'], reverse=True)

    def list(self, project):
        pid = _key(project['id'])
        with self._lock:
            records = self._history(pid)
            job = deepcopy(self._errors.get(pid))
            active = self._running
            if active and active['id'] == pid:
                base = active.get('base')
                if base:
                    percent = min(52, max(0, float(base.get('progress',0)) * .52))
                    message = base.get('message') or '正在渲染时间线'
                else:
                    percent, message = active['progress'], active['message']
                job = dict(status='running', progress=round(percent,1),
                           message=message, revision=active['revision'])
            return dict(records=records, job=job)

    def media(self, project_id, record_id, code):
        if not isinstance(code,str) or code not in NAMES:
            raise ValueError('无效的风格编号')
        folder = self._folder(project_id, record_id)
        self._file(folder,'record.json')
        return self._file(folder,code+'.mp4')

    def plan(self, project_id, record_id):
        """Private full-quality edit instructions. Never embed this in the web listing."""
        folder = self._folder(project_id,record_id)
        self._file(folder,'record.json')
        data = json.loads(self._file(folder,'plan.json').read_text('utf-8'))
        if data['project']['id'] != project_id or data['id'] != record_id:
            raise ValueError('此方案与工程不符')
        return data

    def _reserve(self, p):
        if self._running:
            raise ValueError('另一组预览正在生成，请稍后再试')
        self._errors.pop(p['id'], None)
        self._running = dict(id=p['id'],revision=p['revision'],progress=0,message='正在准备时间线')

    def start(self, project):
        p = _snapshot(project)
        with self._lock:
            status = self.list(p)
            if self._running and self._running['id']==p['id']:
                if self._running['revision'] != p['revision']:
                    raise ValueError('上一版仍在生成，完成后可为当前版本生成预览')
                return status
            if any(r['revision']==p['revision'] for r in status['records']):
                self._errors.pop(p['id'], None)
                return self.list(p)
            self._reserve(p)
            try:
                threading.Thread(target=self._worker,args=(p,),name='EcutStyles',daemon=True).start()
            except Exception:
                self._running=None
                raise
            return self.list(p)

    def _worker(self,p):
        try:
            self._build(p)
        except Exception as exc:
            with self._lock:
                msg = str(exc)[:240] if isinstance(exc,ValueError) else '生成预览失败，请检查磁盘空间和素材'
                self._errors[p['id']] = dict(status='error',progress=0,message=msg,revision=p['revision'])
        finally:
            with self._lock:
                self._running = None

    def register(self, project, files, plans=None, title=None, summary=None, luts=None):
        """Publish four local proof files as one immutable record (trusted local caller only)."""
        p = _snapshot(project)
        if set(files)!=set(NAMES) or (luts is not None and set(luts)!=set(NAMES)):
            raise ValueError('请提供 A、B、C、D 四个版本')
        with self._lock:
            existing = next((r for r in self._history(p['id']) if r['revision']==p['revision']),None)
            if existing:
                return existing
            self._reserve(p)
        try:
            return self._build(p,files,plans,title,summary,luts)
        finally:
            with self._lock:
                self._running=None

    def _duration(self, path):
        if not self.probe:
            raise ValueError('请检查 FFprobe 安装')
        result = subprocess.run([self.probe,'-v','error','-protocol_whitelist','file',
            '-show_entries','stream=codec_name,codec_type,duration:format=duration','-of','json',str(path)],
            capture_output=True, creationflags=self.flags, timeout=45)
        if result.returncode:
            raise ValueError('无法读取预览视频')
        info=json.loads(result.stdout)
        streams=info['streams']
        if len(streams)!=1 or streams[0]['codec_type']!='video' or streams[0]['codec_name']!='h264':
            raise ValueError('预览需要单条 H.264 视频流')
        value=float(streams[0].get('duration') or info['format']['duration'])
        if not math.isfinite(value) or value<=0:
            raise ValueError('无效的视频时长')
        return value

    def _build(self,p,files=None,plans=None,title=None,summary=None,luts=None):
        duration, protected = _layout(p)
        pid, rid = p['id'], uuid.uuid4().hex
        # Avoid resolving a half-created path from concurrent Windows status polls.
        with self._lock:
            parent=self._folder(pid)
            parent.mkdir(exist_ok=True,parents=True)
            self._folder(pid)
        job=self._running
        if not files and shutil.disk_usage(parent).free < 64*1024**2 + duration*700000:
            raise ValueError('磁盘空间不足，无法生成全片预览')
        with tempfile.TemporaryDirectory(prefix='.draft-',dir=parent) as work:
            temp=Path(work)
            result=temp/'complete'
            result.mkdir()
            source=temp/'timeline.mp4'
            if files is None:
                muted=deepcopy(p)
                muted['sound']=None
                muted.pop('separated',None)
                for clip in muted['clips']:
                    clip['vol']=0
                    clip.pop('audioRef',None)
                base=dict(status='rendering',progress=0,message='正在渲染当前时间线')
                job['base']=base
                self.render(base,muted,source)
                if base.get('status')=='error':
                    raise ValueError(base.get('message') or '时间线渲染失败')
                if not source.is_file():
                    raise ValueError('未能渲染完整时间线，请检查素材后重试')
                job.pop('base')
                plans={code:dict(filter=filters) for code,filters in FILTERS.items()}
            versions=[]
            for n,(code,name) in enumerate(NAMES.items()):
                job.update(progress=(52+11.5*n if files is None else 24*n),
                           message=f'正在生成 {n+1}/4 · {name}')
                dest=result/(code+'.mp4')
                original=Path(files[code]).resolve(strict=True) if files else source
                args=[self.ff,'-nostdin','-v','error','-y','-filter_threads','3','-filter_complex_threads','3',
                      '-protocol_whitelist','file','-i',str(original),'-an','-sn','-dn','-map_metadata','-1','-map_chapters','-1']
                if files is not None:
                    args+=['-map','0:V:0','-c:v','copy']
                else:
                    filt=FILTERS[code]+',format=yuv420p'
                    if protected:
                        enable='+'.join(f'gte(t,{a:.9f})*lt(t,{b:.9f})' for a,b in protected)
                        graph=("[0:V:0]split[clean][edit];[edit]"+filt+"[graded];"
                               "[graded][clean]overlay=enable='"+enable+"'[v]")
                        script=temp/'grade.txt'
                        script.write_text(graph,'ascii')
                        args+=['-/filter_complex',str(script),'-map','[v]']
                    else:
                        args+=['-map','0:V:0','-vf',filt]
                    args+=['-c:v','libx264','-crf','19','-preset','veryfast','-threads','4',
                           '-pix_fmt','yuv420p','-g','30','-sc_threshold','0']
                args+=['-movflags','+faststart',str(dest)]
                run=subprocess.run(args,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,
                                   creationflags=self.flags,timeout=max(240,duration*10))
                if run.returncode:
                    raise ValueError(name+'生成失败，请检查源视频和 FFmpeg 滤镜')
                seconds=self._duration(dest)
                if versions and abs(seconds-versions[0]['duration'])>.045:
                    raise ValueError('各版本的时长不同，无法同步对比')
                versions.append(dict(code=code,name=name,duration=seconds))
                if luts is not None:
                    shutil.copyfile(luts[code],result/(code+'.cube'))
            if summary is None:
                summary=[f"{len(p['clips'])} 个片段 · {p['ratio']} · {duration:.2f} 秒",
                         '沿用当前切点、速度和字幕，静音预览']
                if protected:summary.append('保留受保护片段的原色')
            if not isinstance(summary,list) or not all(isinstance(s,str) for s in summary):
                raise ValueError('预览摘要格式无效')
            record=dict(id=rid,revision=p['revision'],created=time.time(),
                        title=title or f"第 {p['revision']} 版 · 全片调色",summary=summary,versions=versions)
            plan=dict(schema=1,id=rid,project=p,plans=plans or {},protected=protected,
                      sourceDuration=duration,registered=files is not None,
                      luts={k:k+'.cube' for k in NAMES} if luts else {})
            _save(result/'plan.json',plan)
            _save(result/'record.json',record)
            # One rename on the same volume. No partially built proof is ever listed.
            with self._lock:
                result.rename(self._folder(pid,rid))
            return record
