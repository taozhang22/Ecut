"""Ecut — local project storage, media preparation and offline MP4 export."""
import base64, contextlib, datetime, json, math, os, re, shutil, subprocess as sp, tempfile, threading, time, uuid, webbrowser
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit, unquote, parse_qs
from copy import deepcopy
from styles import Styles
import sys
from timeline import Timeline, length, total, can_join, RevisionConflict
from codex_notes import CodexNotes
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
PORT = int(os.getenv('ECUT_LOCAL_PORT','41783'))
HOST = '127.0.0.1'
URL = f'http://{HOST}:{PORT}'
DATA = ROOT/'本地项目'
MEDIA = DATA/'素材'
EXPORT = ROOT.parent/'成片'
WORK = DATA/'临时文件'
for folder in (DATA, MEDIA, WORK, EXPORT):
    folder.mkdir(exist_ok=True,parents=True)

def findbin(name,hints):
    if sys.platform=='darwin':
        # GUI clients may not inherit Homebrew's shell PATH.
        hints=[base/name for base in (ROOT/'.venv/bin',ROOT,Path('/opt/homebrew/bin'),Path('/usr/local/bin'))]
    for f in [*hints,shutil.which(name)]:
        if f and Path(f).is_file() and os.access(f,os.X_OK): return str(f)
    raise RuntimeError(f'找不到 {name}，请将其放在剪辑器文件夹中')
ff = findbin("ffmpeg",[ROOT/"ffmpeg.exe"])
probe = findbin("ffprobe",[ROOT/"ffprobe.exe"])
flags=sp.CREATE_NO_WINDOW if os.name=='nt' else 0
jobs={}
render_lock=threading.Lock()
kindmap={'mp4':'video/mp4','m4a':'audio/mp4','mp3':'audio/mpeg','wav':'audio/wav','webm':'video/webm','png':'image/png','jpg':'image/jpeg','jpeg':'image/jpeg','webp':'image/webp','bmp':'image/bmp','mov':'video/quicktime','m4v':'video/mp4','ogg':'audio/ogg','flac':'audio/flac'}
formats='mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,flv,mpegts,mpeg,mp3,flac,wav,ogg,aac,image2,png_pipe,jpeg_pipe,bmp_pipe,webp_pipe,gif,asf,opus,aiff,ac3'
secure=['-protocol_whitelist','file','-format_whitelist',formats]
def ident():return uuid.uuid4().hex
def valid(s):return isinstance(s,str) and re.fullmatch('[0-9a-f]{32}',s)
def read(p):return json.loads(p.read_text('utf-8'))
def write(p,v):
    tmp=p.with_suffix('.'+ident()+'.tmp')
    tmp.write_text(json.dumps(v,ensure_ascii=False,allow_nan=False),'utf-8')
    tmp.replace(p)
def run(args,limit=240):
    p=sp.run([str(s) for s in args],capture_output=True,creationflags=flags,timeout=limit)
    if p.returncode:
        raise ValueError(p.stderr.decode('utf-8','replace')[-650:] or '无法读取素材')
    return p.stdout
def convert(args,limit=3600):return run([ff,'-nostdin','-v','error','-y']+args,limit)
def waveform(path,dur):
    # A compact envelope for the entire sound track
    from array import array
    try:
        # Rectify before downsampling so frequencies above 300 Hz remain visible.
        b=convert([*secure,'-i',path,'-vn','-map','0:a:0','-af',
                   'aresample=24000,aformat=channel_layouts=mono,aeval=abs(val(0))',
                   '-ac','1','-ar','600','-f','s16le','pipe:1'],120)
        a=array('h',b)
        n=min(2200,max(160,round(dur*55)))
        part=max(1,len(a)/n)
        v=[math.sqrt(sum(x*x for x in a[int(j*part):int((j+1)*part)])/part) for j in range(n)]
        m=max(1,max(v))
        return [round((s/m)**.77*100) for s in v]
    except Exception:return []
def meta(uid,path,name,example=False):
    info=json.loads(run([probe,'-v','error',*secure,'-show_streams','-show_format','-of','json',path],35))
    video=next((s for s in info['streams'] if s['codec_type']=='video' and not s.get('disposition',{}).get('attached_pic')),None)
    audio=next((s for s in info['streams'] if s['codec_type']=='audio'),None)
    ext=path.suffix.lower()[1:]
    typ='image' if video and ext in ('jpeg','jpg','png','webp','bmp') else 'video' if video else 'audio' if audio else ''
    if not typ: raise ValueError('素材没有可用的画面或音轨')
    dur=4.0 if typ=='image' else float((video or audio).get('duration') or info['format'].get('duration') or 0)
    if not (.02 if typ=='audio' else .1)<=dur<=(172800 if typ=='audio' else 86400):raise ValueError('无法确定素材时长，或素材过短')
    w,h=(video or {}).get('width',0),(video or {}).get('height',0)
    if video and any(abs(i.get('rotation',0))==90 for i in video.get('side_data_list',[])):w,h=h,w
    if w*h>100000000:raise ValueError('画面尺寸过大')
    asset=dict(id=uid,name=name,type=typ,dur=dur,w=w,h=h,audio=bool(audio),file=path.name,preview=path.name,example=example)
    if typ!='audio':
        convert([*secure,'-i',path,'-map','0:V:0','-frames:v','1','-vf','scale=360:240:force_original_aspect_ratio=decrease','-q:v','3',MEDIA/(uid+'.jpg.thumb.jpg')],60)
    if typ=='audio':asset['wave']=waveform(path,dur)
    if typ=='video' and (video['codec_name']!='h264' or ext not in ('mp4','m4v','mov') or video.get('pix_fmt') not in ('yuv420p','yuvj420p') or (audio and audio['codec_name'] not in ('aac','mp3'))):
        asset['preview']=uid+'.view.mp4'
        convert([*secure,'-i',path,'-map','0:V:0','-map','0:a:0?','-vf','scale=1280:1280:force_original_aspect_ratio=decrease:force_divisible_by=2,format=yuv420p','-c:v','libx264','-preset','veryfast','-crf','21','-threads','4','-c:a','aac','-movflags','+faststart',MEDIA/asset['preview']])
    if typ=='audio' and ext not in ('mp3','wav','m4a','ogg','flac'):
        asset['preview']=uid+'.view.m4a'
        convert([*secure,'-i',path,'-map','0:a:0','-c:a','aac',MEDIA/asset['preview']])
    write(MEDIA/(uid+'.json'),asset)
    return asset

demo={}
for key,name,ext in [('lake0','轻舟','mp4'),('lake1','落霞','mp4'),('lake2','远山','mp4'),('water','湖畔 · 环境声','m4a')]:
    f=MEDIA/(key+'.json')
    demo[key]=read(f) if f.is_file() else meta(key,ROOT/'demo'/(key+'.'+ext),name,True)
def lookup(uid):
    if uid in demo:return demo[uid]
    if valid(uid) and (MEDIA/(uid+'.json')).is_file():return read(MEDIA/(uid+'.json'))
    raise ValueError("找不到对应素材，请重新导入")
def mediafile(asset,preview=False):
    return (ROOT/'demo' if asset['example'] else MEDIA)/asset['preview' if preview else 'file']
def number(x,lo,hi):
    x=float(x)
    if not math.isfinite(x) or not lo<=x<=hi:raise ValueError('参数超出范围')
    return x
def ratios(r,h):
    a,b={'16:9':(16,9),'9:16':(9,16),'1:1':(1,1),'4:3':(4,3),'3:4':(3,4)}[r]
    return (round(a*h/min(a,b)/2)*2,round(b*h/min(a,b)/2)*2)
def subtitle_font(size):
    fonts=[os.environ.get('ECUT_FONT')]
    if sys.platform=='darwin':
        fonts.extend(['/System/Library/Fonts/PingFang.ttc','/System/Library/Fonts/STHeiti Medium.ttc',
                      '/System/Library/Fonts/Hiragino Sans GB.ttc','/System/Library/Fonts/Supplemental/Songti.ttc'])
        fonts.extend(str(p) for p in Path('/System/Library/AssetsV2').glob('com_apple_MobileAsset_Font*/**/PingFang*.ttc'))
    else:fonts.append('msyhbd.ttc')
    for filename in fonts:
        if not filename:continue
        try:return ImageFont.truetype(filename,size)
        except OSError:continue
    raise ValueError('找不到可用的中文字幕字体，请用 ECUT_FONT 指定字体文件路径')

def drawtitle(c,W,H,path):
    size=max(10,round(min(W,H)*c['size']/100))
    img=Image.new('RGBA',(W,H))
    d=ImageDraw.Draw(img)
    while True:
        font=subtitle_font(size)
        lines=c['text'].split('\n')
        if size<=8 or (max(font.getlength(line) for line in lines)<W*.9 and len(lines)*size*1.3<H*.9):break
        size-=1
    yc=max(size*len(lines)*.65,min(H*c['pos']/100,H-size*len(lines)*.65))
    for n,line in enumerate(lines):
        d.text((W/2,yc+size*1.3*(n-(len(lines)-1)/2)),line,font=font,anchor='mm',fill=c['color'],stroke_width=max(1,round(size*.055)),stroke_fill='#141418')
    img.save(path)
timeline=Timeline(DATA,lookup,demo,read,write)
codex_notes=CodexNotes(DATA,timeline)
def favorites(data):
    # The library points to Ecut's persistent local copies, independent of any project.
    file=DATA/'收藏.json'
    with timeline.lock:
        items=read(file) if file.exists() else []
        action=data['action']
        def listing():
            return [{k:v for k,v in item.items() if k!='clips'} for item in items]
        if action=='list':return listing()
        p=timeline.active
        if (data.get('id'),data.get('expected'))!=(p['id'],p['revision']):
            raise ValueError('工程已更新，请重新打开收藏')
        if action=='save':
            if data.get('src'):
                src=data['src']
                if src not in p['assets']:raise ValueError('请先选择项目内的素材')
                a=lookup(src)
                item=dict(src=src,kind=a['type'],duration=a['dur'],name=a['name'])
            else:
                ids=data.get('clips')
                if not isinstance(ids,list) or not ids or len(ids)>len(p['clips']) or any(type(n)!=int or not 1<=n<=len(p['clips']) for n in ids):
                    raise ValueError('请先选择片段')
                clips=[dict(p['clips'][i-1]) for i in sorted(set(ids))]
                for c in clips:
                    c.pop('audioRef',None)
                    c.pop('audioOrigin',None)
                item=dict(src=clips[0]['src'],kind='clips',duration=sum(map(length,clips)),clips=clips,
                          name=str(data.get('name','')).strip()[:80] or p['name'],count=len(clips))
            if any(all(s.get(k)==v for k,v in item.items()) for s in items):raise ValueError('已在收藏中')
            items.insert(0,dict(item,key=ident(),project=p['name']))
            write(file,items)
            return listing()
        item=next((v for v in items if v['key']==data.get('key')),None)
        if not item:raise ValueError('收藏已变更，请重新打开')
        if action=='remove':
            items.remove(item)
            write(file,items)
            return listing()
        if action=='use':
            n=len(p['clips'])
            if item['kind']=='clips':
                op=dict(op='insert_favorite',clips=item['clips'],name=item['name'])
            elif item['kind']=='audio':
                op=dict(op='add_media',src=item['src'])
            else:op=dict(op='append',src=item['src'])
            return timeline.action(dict(action='edit',actor='manual',operations=[op],id=p['id'],expected=p['revision'],
                       selection=n+1,time=timeline.view['time'] if op['op']=='add_media' else total(p)))
        raise ValueError('未知收藏操作')

def audio_filter(s,delay=0):
    """Mask exact 48 kHz sample ranges before placement, never ripple later samples."""
    gain=number(s['vol'],0,1)
    filt=f'asetpts=PTS-STARTPTS,aresample=48000,volume={gain}'
    if not gain or not s.get('cuts'):return filt
    at=s['at'] if delay else 0
    ranges=[(round((at+a)*48000)-delay,round((at+b)*48000)-delay) for a,b in s['cuts']]
    # A balanced expression avoids testing every cut at every sample of a long track.
    def mask(lo,hi):
        if lo==hi:return '1'
        i=(lo+hi)//2
        a,b=ranges[i]
        return f'if(lt(n,{a}),{mask(lo,i)},if(lt(n,{b}),0,{mask(i+1,hi)}))'
    return filt+f",aeval='val(ch)*{mask(0,len(ranges))}':c=same"

def audio_graph_args(tmp,graph,simple=False):
    option='filter:a' if simple else 'filter_complex'
    if len(graph)<6000:return ['-'+option,graph]
    # Read long graphs from a temporary file instead of the Windows command line.
    path=Path(tmp)/'audio-graph.txt'
    path.write_text(graph,'ascii')
    return ['-/'+option,path]

def audio_action(data):
    # Work from an immutable revision. Check it again before committing the new file.
    with timeline.lock:
        project=timeline.active
        if (data.get('id'),data.get('expected'))!=(project['id'],project['revision']):
            raise ValueError('工程已更新，请重新选择片段')
        if data['action']=='detach_audio':
            indices=data.get('clips',[data.get('clip')])
            if not isinstance(indices,list) or not indices or any(type(n)!=int or not 1<=n<=len(project['clips']) for n in indices) or len(set(indices))!=len(indices):
                raise ValueError('请选择有效的视频片段')
            for n in indices:
                c=project['clips'][n-1]
                if c.get('protected'):raise ValueError(f'第 {n} 段已保护，请先解除保护')
                a=lookup(c['src'])
                if a['type']!='video' or not a['audio']:raise ValueError('所选片段没有原声')
                if c.get('audioRef'):raise ValueError('原声已分离，请直接编辑下方音轨')
        else:
            s=next((s for s in project.get('separated',[]) if s['src']==data.get('src')),None)
            if not s:raise ValueError('找不到这条分离音频')
            a=lookup(s['src'])
    if data['action']=='export_audio':
        name=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',Path(a['name']).stem)[:68].strip(' .') or '分离音频'
        out=EXPORT/(name+'_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+ident()[:6]+'.wav')
        with tempfile.TemporaryDirectory(dir=WORK) as tmp:
            wave=Path(tmp)/'audio.wav'
            convert([*secure,'-ss',s['i'],'-t',s['o']-s['i'],'-i',mediafile(a),'-vn','-map','0:a:0',
                     *audio_graph_args(tmp,audio_filter(s),True),'-ar',48000,'-ac',2,'-c:a','pcm_s16le','-rf64','auto',wave])
            shutil.move(str(wave),str(out))
        return {'file':str(out)}
    def extract(n,uid):
        c=project['clips'][n-1]
        a=lookup(c['src'])
        dest=MEDIA/(uid+'.flac')
        d=length(c)
        if shutil.disk_usage(MEDIA).free<d*192000+100*1024**2:raise ValueError('磁盘空间不足，无法分离音频')
        filt='asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo'
        if c['rate']!=1:filt+=f",atempo={c['rate']}"
        filt+=f",apad,atrim=duration={d}"
        convert([*secure,'-ss',c['i'],'-t',c['o']-c['i'],'-i',mediafile(a),'-vn','-map','0:a:0',
                 '-af',filt,'-c:a','flac','-sample_fmt','s16','-compression_level','3',dest])
        audio=meta(uid,dest,f"原声 · 第 {n} 段 · {Path(a['name']).stem[:64]}.flac")
        if abs(audio['dur']-d)>.001:raise ValueError('提取的音频长度异常，请检查片段原声')
        audio['origin']={k:c[k] for k in ('src','i','o','rate')}
        write(MEDIA/(uid+'.json'),audio)
    ops=[dict(op='detach_audio',clip=n,src=ident()) for n in indices]
    try:
        for o in ops:extract(o['clip'],o['src'])
        n=indices[0]
        return timeline.action(dict(action='edit',id=data['id'],expected=data['expected'],
            actor=data['actor'],operations=ops,
            time=data.get('time',sum(map(length,project['clips'][:n-1]))),selection=n))
    except Exception:
        # Only clean up this request's unused files. Undo and redo retain committed assets.
        with timeline.lock:
            for o in ops:
                uid=o['src']
                if uid not in timeline.active['assets']:
                    for ext in ('.flac','.json'):(MEDIA/(uid+ext)).unlink(missing_ok=True)
        raise

def resize_filter(c,W,H):
    flags=':flags=lanczos' if min(W,H)>=2160 else ''
    if c['fill']:
        return f'scale={W}:{H}:force_original_aspect_ratio=increase:force_divisible_by=2:reset_sar=1{flags},crop={W}:{H}'
    return f'scale={W}:{H}:force_original_aspect_ratio=decrease:force_divisible_by=2:reset_sar=1{flags},pad={W}:{H}:(ow-iw)/2:(oh-ih)/2:black'
def snapshot(project,t):
    from io import BytesIO
    if not project['clips']:raise ValueError('请先添加画面')
    t=number(t,0,total(project)+.001)
    base=0
    for idx,c in enumerate(project['clips']):
        if base+length(c)>t or idx==len(project['clips'])-1:break
        base+=length(c)
    a=lookup(c['src'])
    W,H=ratios(project['ratio'],540)
    sec=max(c['i'],min(c['o']-.035,c['i']+(t-base)*c['rate']))
    with tempfile.TemporaryDirectory(dir=WORK) as d:
        d=Path(d)
        for source_time in (sec,max(c['i'],sec-.25),c['i']):
            seek=['-ss',source_time] if a['type']!='image' else []
            convert([*secure,*seek,'-i',mediafile(a),'-map','0:V:0','-frames:v','1','-vf',resize_filter(c,W,H),d/'frame.png'],45)
            if (d/'frame.png').exists():break
        with Image.open(d/'frame.png') as image:
            preview=image.convert('RGBA')
        if c['text'].strip():
            drawtitle(c,W,H,d/'words.png')
            with Image.open(d/'words.png') as title:preview.alpha_composite(title)
        buf=BytesIO()
        preview.convert('RGB').save(buf,format='JPEG',quality=92)
        return {'time':t,'clip':idx+1,'data':base64.b64encode(buf.getvalue()).decode()}
def execute(job,args,base,span,seconds,folder):
    if job.get('cancel'): raise ValueError('已取消导出')
    with open(folder/'encoder.log','wb') as log:
        proc=sp.Popen([ff,'-nostdin','-hide_banner','-loglevel','error','-y','-progress','pipe:1',*map(str,args)],stdout=sp.PIPE,stderr=log,creationflags=flags,cwd=folder)
        job['_proc']=proc
        for line in proc.stdout:
            if job.get('cancel'):
                proc.terminate()
                break
            if line.startswith(b'out_time_us='):
                with contextlib.suppress(ValueError):
                    job['progress']=round(base+span*min(1,max(0,int(line.split(b'=')[1])/1000000/seconds)),1)
        code=proc.wait()
        proc.stdout.close()
        job.pop('_proc',None)
    if job.get('cancel'): raise ValueError('已取消导出')
    if code:
        shutil.copyfile(folder/'encoder.log',WORK/'last-error.log')
        raise ValueError('编码失败，请检查素材能否播放或尝试降低分辨率')
def mix_sources(job,p,tmp,seconds):
    sources=[s for s in [p.get('sound'),*p.get('separated',[])] if s and s['vol'] and s['at']<seconds]
    args=['-f','concat','-safe','1','-i','clips.txt']
    if not sources:return args+['-map','0:v','-map','0:a']
    # Limit the number of simultaneous decoders and the Windows command line length.
    # Intermediate mixes stay in floating point. Apply the limiter just once.
    for start in range(0,len(sources),32):
        chain=[]
        inputs=['[0:a]']
        for i,s in enumerate(sources[start:start+32],1):
            args.extend(secure)
            if 'i' in s:args+=['-ss',s['i'],'-t',s['o']-s['i']]
            source=lookup(s['src'])
            if s.get('cuts') and 'i' not in s:args+=['-t',source['dur']]
            args+=['-i',mediafile(source)]
            delay=round(number(s['at'],0,seconds)*48000)
            chain.append(f'[{i}:a:0]{audio_filter(s,delay)},adelay={delay}S:all=1[s{i}]')
            inputs.append(f'[s{i}]')
        mix=''.join(inputs)+f'amix=inputs={len(inputs)}:duration=first:normalize=0'
        final=start+32>=len(sources)
        if final:mix+=',alimiter=limit=0.97:level=false:latency=1'
        chain.append(mix+'[mix]')
        args+=[*audio_graph_args(tmp,';'.join(chain)),'-map','0:v','-map','[mix]']
        if final:return args
        name=f'mix-{start}.mov'
        execute(job,args+['-c:v','copy','-c:a','pcm_f32le',name],91,0,seconds,tmp)
        if start:(tmp/f'mix-{start-32}.mov').unlink()
        args=['-i',name]

def render(job,data,destination=None):
    try:
        p=data['project']
        h=int(data['height'])
        rate=int(data['fps'])
        if h not in [540,720,1080,2160] or rate not in [24,25,30,60]:raise ValueError('格式不支持')
        W,H=ratios(p['ratio'],h)
        job.update(width=W,height=H,fps=rate)
        if not p['clips']:raise ValueError('请添加画面')
        clips=[]
        total=0
        for index,c in enumerate(p['clips']):
            a=lookup(c['src'])
            speed=number(c['rate'],.5,2)
            start=number(c['i'],0,a['dur'] if a['type']!='image' else 3600)
            stop=number(c['o'],start+.019,(a['dur']+.01 if a['type']!='image' else 3600))
            d=(stop-start)/speed
            total+=d
            clips.append((a,c,start,stop,speed,d))
        name=re.sub(r'[<>:"/\\|?*\x00-\x1f]','_',str(p.get('name','')).strip())[:52].strip(' .') or '我的剪辑'
        suffix=f'_{W}x{H}' if h==2160 else ''
        output=destination or EXPORT/(name+suffix+'_'+datetime.datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+ident()[:4]+'.mp4')
        with tempfile.TemporaryDirectory(dir=WORK) as tmp:
            tmp=Path(tmp)
            done=0
            for j,(a,c,start,stop,speed,d) in enumerate(clips):
                job['message']=f'正在渲染片段 {j+1} / {len(clips)}'
                args=[*secure,*(['-loop','1','-framerate',rate] if a['type']=='image' else ['-ss',start]),'-t',stop-start,'-i',mediafile(a)]
                scale=resize_filter(c,W,H)
                filt=f'[0:V:0]setpts=(PTS-STARTPTS)/{speed},fps={rate},{scale},setsar=1,format=yuv420p,tpad=stop_mode=clone:stop_duration={d},trim=duration={d}'
                if c['text'].strip():
                    drawtitle(c,W,H,tmp/'title.png')
                    args+=['-i','title.png']
                    filt+='[pic];[pic][1:v]overlay=0:0:format=auto,format=yuv420p'
                filt+='[v];'
                if a['audio'] and c['vol']:
                    v=number(c['vol'],0,1)
                    filt+=f'[0:a:0]asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,atempo={speed},volume={v},apad,atrim=duration={d}[a]'
                else:filt+=f'anullsrc=r=48000:cl=stereo,atrim=duration={d}[a]'
                # 60,000 ticks represents every supported video frame interval exactly.
                args+=['-filter_complex',filt,'-map','[v]','-map','[a]','-c:v','libx264','-preset','veryfast','-crf','18','-threads','6','-c:a','pcm_s16le','-ar','48000','-video_track_timescale','60000','-t',d,f'{j}.mov']
                execute(job,args,done/total*91,91*d/total,d,tmp)
                done+=d
            job['message']='合并画面与音频'
            (tmp/'clips.txt').write_text(''.join(f"file '{j}.mov'\n" for j in range(len(clips))),'ascii')
            args=mix_sources(job,p,tmp,total)
            args+=['-c:v','copy','-c:a','aac','-b:a','192k','-t',total,'-movflags','+faststart','final.mp4']
            execute(job,args,91,8.9,total,tmp)
            if h==2160:
                stream=json.loads(run([probe,'-v','error','-select_streams','v:0','-show_entries','stream=width,height','-of','json',tmp/'final.mp4']))['streams'][0]
                if (stream['width'],stream['height'])!=(W,H):
                    raise ValueError('成片分辨率与所选尺寸不一致，请重新导出')
            if job.get('cancel'):raise ValueError('已取消')
            shutil.move(str(tmp/'final.mp4'),str(output))
            if destination:return
            job.update(progress=100,status='done',file=str(output),message='导出完成')
    except Exception as e:
        job.update(status='error',message=str(e))
    finally:render_lock.release()

def render_proof(job,project,destination):
    if not render_lock.acquire(False):
        raise ValueError('请等待当前导出或合并完成后重试')
    # render releases the shared lock in its finally block.
    render(job,dict(project=project,height=540,fps=30),destination)

style_library=Styles(DATA,render_proof,ff,flags)

def style_action(data,desktop):
    with timeline.lock:
        p=timeline.active
        if data.get('id')!=p['id'] or data.get('expected')!=p['revision']:
            raise RevisionConflict('时间线已更新，请在最新工程上重新预览')
        op=data.get('action')
        if op=='start':
            return style_library.start(deepcopy(p))
        if op=='list':
            return style_library.list(p)
        if op=='plan' and desktop:
            rid=data.get('record')
            plan=style_library.plan(p['id'],rid)
            return dict(plan=plan,folder=str(DATA/'风格预览'/p['id']/rid),
                        sameRevision=plan['project']['revision']==p['revision'])
    raise ValueError('无法读取风格记录')

def merge_action(data):
    with timeline.lock:
        p=timeline.active
        if (data.get('id'),data.get('expected'))!=(p['id'],p['revision']):
            raise ValueError('工程已更新，请重新选择合并范围')
        first,last=data.get('clip'),data.get('to')
        if type(first)!=int or type(last)!=int or not 1<=first<last<=len(p['clips']):
            raise ValueError('请至少选择两个连续片段')
        parts=p['clips'][first-1:last]
        if any(c.get('protected') for c in parts):raise ValueError('所选片段中有受保护的画面，无法合并。')
        op=dict(op='merge',clip=first,to=last)
        cmd=dict(action='edit',actor=data['actor'],id=p['id'],expected=p['revision'],
                 operations=[op],selection=first,time=data.get('time',sum(map(length,p['clips'][:first-1]))))
        if can_join(parts):return timeline.action(cmd)
        if not data.get('render'):raise ValueError('这些片段需要生成新的合并素材')
        if not render_lock.acquire(False):raise ValueError('请先等待当前导出或合并结束')
        key=ident()
        job=jobs[key]=dict(message='正在准备合并',progress=0,status='rendering')
    def worker():
        uid=ident()
        path=MEDIA/(uid+'.mp4')
        label=f'合并 · 第 {first}–{last} 段'
        project=dict(name=label,clips=parts,ratio=p['ratio'])
        try:
            render(job,dict(project=project,height=data.get('height',1080),fps=data.get('fps',30)),path)
            if job['status']=='error':return
            job['message']='正在生成合并素材'
            a=meta(uid,path,label+'.mp4')
            a.update(merged=dict(clips=parts,ratio=p['ratio']),dur=total(project),
                     audio=any(lookup(c['src'])['audio'] and c['vol']>0 for c in parts),
                     fps=int(data.get('fps',30)))
            write(MEDIA/(uid+'.json'),a)
            if job.get('cancel'):raise ValueError('已取消合并')
            op['src']=uid
            timeline.action(cmd)
            job.update(status='done',progress=100,message='已合并片段')
        except Exception as e:
            job.update(status='error',message=str(e))
        finally:
            if job['status']!='done':
                for f in (path,MEDIA/(uid+'.json'),MEDIA/(uid+'.jpg.thumb.jpg')):
                    f.unlink(missing_ok=True)
    threading.Thread(target=worker,daemon=True).start()
    return {'job':key}

def projects():
    result=[]
    for f in sorted(DATA.glob('*.json'),key=lambda p:p.stat().st_mtime,reverse=True):
        if valid(f.stem):
            with contextlib.suppress(Exception):
                p=read(f)
                result.append({'id':f.stem,'name':p['name'],'updated':int(f.stat().st_mtime*1000)})
    return result
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def send(self,value,code=200):
        b=json.dumps(value,ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header('Content-Type','application/json; charset=utf-8')
        self.send_header('Content-Length',str(len(b)))
        self.send_header('Cache-Control','no-store')
        self.end_headers()
        self.wfile.write(b)
    def validhost(self):
        return self.headers.get('Host')==f'{HOST}:{PORT}' and self.headers.get('Origin',URL)==URL
    def live_frame(self):
        jpeg=None
        try:
            q=parse_qs(urlsplit(self.path).query,strict_parsing=True,keep_blank_values=True,max_num_fields=3)
            pid,key,frame=q['project'][0],q['key'][0],q['frame'][0]
            if valid(pid) and valid(key) and re.fullmatch('[1-9][0-9]{0,15}',frame):
                with timeline.lock:
                    if pid==timeline.active['id']:
                        jpeg=timeline.live.image(timeline.active,key,int(frame))
        except (KeyError,ValueError):
            pass
        self.send_response(200 if jpeg else 404)
        self.send_header('Content-Type','image/jpeg' if jpeg else 'application/octet-stream')
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('Content-Length',str(len(jpeg) if jpeg else 0))
        self.end_headers()
        if jpeg:self.wfile.write(jpeg)
    def stream(self,path,kind,cache=True):
        size=path.stat().st_size
        r=re.fullmatch(r'bytes=(\d*)-(\d*)',self.headers.get('Range',''))
        a,b=0,size-1
        if r:
            if r[1]:
                a=int(r[1])
                if r[2]:b=min(int(r[2]),size-1)
            elif r[2]:a=max(0,size-int(r[2]))
            if a>b:return self.send_error(416)
        self.send_response(206 if r else 200)
        self.send_header('Content-Type',kind)
        self.send_header('Accept-Ranges','bytes')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('X-Frame-Options','DENY')
        self.send_header('Content-Security-Policy',"default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'")
        self.send_header('Cache-Control','private, max-age=3600' if cache else 'no-store')
        if r:self.send_header('Content-Range',f'bytes {a}-{b}/{size}')
        count=b-a+1
        self.send_header('Content-Length',str(count))
        self.end_headers()
        with path.open('rb') as f:
            f.seek(a)
            while count:
                buf=f.read(min(count,512*1024))
                if not buf:break
                self.wfile.write(buf)
                count-=len(buf)
    def push_updates(self):
        # One-way server events notify the browser after the commit lock is released.
        self.send_response(200)
        self.send_header('Content-Type','text/event-stream; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Cross-Origin-Resource-Policy','same-origin')
        self.end_headers()
        self.close_connection=True
        previous=None
        try:
            self.wfile.write(b'retry: 900\n\n')
            while True:
                state=timeline.wait_for_views(previous)
                if state is None:
                    self.wfile.write(b': keepalive\n\n')
                else:
                    self.wfile.write(b'data: '+json.dumps(state).encode('utf8')+b'\n\n')
                    previous=state
                self.wfile.flush()
        except OSError:
            return
    def do_GET(self):
        try:
            if not self.validhost():return self.send_error(403)
            p=urlsplit(self.path).path
            if p=='/api/events':return self.push_updates()
            if p=='/api/live-frame':return self.live_frame()
            if p=='/api/style-video':
                q=parse_qs(urlsplit(self.path).query,max_num_fields=3)
                pid=q['project'][0]
                with timeline.lock:
                    if timeline.active['id']!=pid:return self.send_error(404)
                video=style_library.media(pid,q['record'][0],q['code'][0])
                return self.stream(video,'video/mp4')
            static={'/':('index.html','text/html; charset=utf-8'),'/app.js':('app.js','text/javascript; charset=utf-8'),'/style.css':('style.css','text/css; charset=utf-8'),'/icons.js':('icons.js','text/javascript; charset=utf-8'),'/logo.svg':('logo.svg','image/svg+xml')}
            if p in static:
                name,kind=static[p]
                return self.stream(ROOT/'web'/name,kind,False)
            if p in ('/screening.js','/screening.css','/dictate.js','/audio_ranges.js','/audio_ranges.css',
                     '/styles.js','/styles.css','/style_history.js','/style_history.css','/live.js','/live.css',
                     '/revisions.js','/revisions.css'):
                return self.stream(ROOT/'web'/p[1:],('text/css' if p.endswith('.css') else 'text/javascript')+'; charset=utf-8',False)
            if p=='/api/health':
                return self.send({'version':'2.5','activities':sum(j.get('status')=='rendering' for j in list(jobs.values()))+int(style_library.busy()),
                                  'manualEditing':timeline.action({'action':'poll'})['manualEditing']})
            if p=='/review.js':return self.stream(ROOT/'web'/'review.js','text/javascript; charset=utf-8',False)
            if p=='/review.css':return self.stream(ROOT/'web'/'review.css','text/css; charset=utf-8',False)
            if p=='/changes.js':return self.stream(ROOT/'web'/'changes.js','text/javascript; charset=utf-8',False)
            if p=='/changes.css':return self.stream(ROOT/'web'/'changes.css','text/css; charset=utf-8',False)
            if p=='/separate.js':return self.stream(ROOT/'web'/'separate.js','text/javascript; charset=utf-8',False)
            if p=='/separate.css':return self.stream(ROOT/'web'/'separate.css','text/css; charset=utf-8',False)
            if p=='/api/projects':return self.send({'items':projects(),'demo':demo,'folder':str(EXPORT)})
            uid=p.split('/')[-1]
            if p.startswith('/api/project/') and valid(uid):
                v=read(DATA/(uid+'.json'))
                return self.send({'project':v,'assets':{k:lookup(k) for k in v['assets']}})
            if p.startswith('/media/'):
                path=mediafile(lookup(uid),True)
                return self.stream(path,kindmap[path.suffix[1:]])
            if p.startswith('/thumb/'):
                lookup(uid)
                return self.stream(MEDIA/(uid+'.jpg.thumb.jpg'),'image/jpeg')
            if p.startswith('/api/job/') and uid in jobs:
                return self.send({k:v for k,v in jobs[uid].copy().items() if k[0]!='_'})
            if p.startswith('/movie/') and uid in jobs and jobs[uid]['status']=='done':
                return self.stream(Path(jobs[uid]['file']),'video/mp4')
            self.send_error(404)
        except OSError:pass
        except Exception as e:self.send({'error':str(e)},400)
    def do_POST(self):
        try:
            if not self.validhost() or self.headers.get('X-Editor')!='frame':return self.send_error(403)
            n=int(self.headers.get('Content-Length',0))
            p=urlsplit(self.path).path
            if p=='/api/live':
                if 'Origin' in self.headers:return self.send_error(403)
                if n>3*1024*1024:return self.send({'error':'预览请求过大'},413)
                if n<=0 or len(self.headers.get_all('Content-Length',[]))!=1 or 'Transfer-Encoding' in self.headers:
                    raise ValueError('预览请求长度无效')
                return self.send(timeline.update_live(json.loads(self.rfile.read(n))))
            if p=='/api/import':
                name=unquote(self.headers.get('X-Name','')).split('/')[-1].split('\\')[-1][:255]
                ext=Path(name).suffix.lower()[1:]
                if ext not in {*kindmap,'avi','mkv','flv','ts','m2ts','wmv','aac','opus','aiff','gif','3gp','mpg','mpeg'}:raise ValueError('暂不支持这个格式，请尝试 MP4、MOV、MP3、PNG 或 JPG')
                if not n or n>shutil.disk_usage(MEDIA).free-1024**2*150:raise ValueError('文件为空或磁盘空间不足')
                uid=ident()
                dest=MEDIA/(uid+'.'+ext)
                try:
                    with dest.open('xb') as f:
                        while n:
                            block=self.rfile.read(min(n,1024**2))
                            if not block:raise ValueError('导入中断')
                            f.write(block)
                            n-=len(block)
                    asset=meta(uid,dest,name)
                except Exception as e:
                    for item in MEDIA.glob(uid+'.*'):item.unlink(missing_ok=True)
                    raise ValueError('文件无法解码或格式不支持，请换用常见的视频、图片或音频文件') from e
                return self.send(asset)
            if p=='/api/dictate':
                if self.headers.get('Origin')!=URL or self.headers.get('Content-Type')!='application/octet-stream' or not 6400<=n<=1952000:
                    raise ValueError('请录一段不超过 60 秒的语音。')
                from dictation import recognize
                return self.send(recognize(self.rfile.read(n)))
            if n>48*1024*1024:raise ValueError('工程内容过大')
            data=json.loads(self.rfile.read(n))
            if p=='/api/styles':return self.send(style_action(data,not self.headers.get('Origin')))
            if p=='/api/codex':
                if self.headers.get('Origin')!=URL or self.headers.get('Sec-Fetch-Site','same-origin')!='same-origin':
                    return self.send_error(403)
                if data.get('action')=='info':return self.send(codex_notes.info())
                if data.get('action')=='bind':return self.send(codex_notes.bind(data.get('thread')))
                if data.get('action')=='send':return self.send(codex_notes.send(data))
                raise ValueError('不支持的批注操作')
            if p=='/api/favorites':return self.send(favorites(data))
            if p=='/api/action':
                # The desktop MCP client posts locally with no browser Origin.
                if data.get('action') in ('undo','redo','manual_activity','open','new','save','select_changes','seek','pause','play'):
                    data['actor']='manual' if self.headers.get('Origin') else 'codex'
                if data.get('action') in ('edit','detach_audio','export_audio','merge_clips'):
                    data['actor']='manual' if self.headers.get('Origin') else 'codex'
                    if data['action']=='merge_clips':return self.send(merge_action(data))
                    if data['action']!='edit':return self.send(audio_action(data))
                return self.send(timeline.action(data))
            if p=='/api/frame':
                with timeline.lock:
                    project=timeline.active
                    if data.get('comparison'):
                        result=timeline.action(dict(action='comparison',id=data['id'],expected=data['expected'],batch=data['comparison']))
                        if not result.get('previous') or result['batch']!=data['comparison']:raise ValueError('上一版已更新')
                        project=result['previous']['project']
                    t=data.get('time',timeline.view['time'])
                return self.send(snapshot(project,t))
            if p=='/api/export':
                with timeline.lock:
                    data['project']=timeline.active
                    if data.get('id')!=timeline.active['id'] or data.get('expected')!=timeline.active['revision']:
                        raise ValueError('项目版本已更新，请重新导出')
                if not render_lock.acquire(False):return self.send({'error':'已有导出任务正在进行中'},409)
                uid=ident()
                jobs[uid]=job=dict(message='准备导出',progress=0,status='rendering')
                threading.Thread(target=render,args=(job,data),daemon=True).start()
                return self.send({'id':uid})
            if p=='/api/cancel':
                job=jobs[data['id']]
                job['cancel']=True
                if proc:=job.get('_proc'):proc.terminate()
                return self.send({})
            if p=='/api/folder':
                if sys.platform=='darwin':sp.Popen(['/usr/bin/open',str(EXPORT)])
                elif os.name=='nt':os.startfile(str(EXPORT))
                else:raise ValueError('请在文件管理器打开导出目录')
                return self.send({})
            self.send_error(404)
        except RevisionConflict as e:
            status=timeline.action({'action':'poll'})
            self.send({'error':str(e),'id':status['id'],'revision':status['revision'],'refresh':True},409)
        except Exception as e:self.send({'error':str(e)},400)

if __name__=='__main__':
    server=ThreadingHTTPServer((HOST,PORT),Handler)
    server.daemon_threads=True
    if '--open' in sys.argv:webbrowser.open(URL)
    server.serve_forever()
