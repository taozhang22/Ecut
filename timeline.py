"""Shared timeline operations. Time values are seconds. Clip numbers start at 1."""
from copy import deepcopy
from pathlib import Path
import threading, math, re,uuid,json,time,os
import annotations
import changes
import screening
from live import LivePreview

def uid():return uuid.uuid4().hex
def length(c):return (c['o']-c['i'])/c['rate']
def total(p):return sum(map(length,p['clips']))
def can_join(parts):
    fields=('src','rate','vol','fill','text','pos','size','color','audioRef','audioOrigin')
    return all(abs(a['o']-b['i'])<1e-7 and all(a.get(k)==b.get(k) for k in fields)
               for a,b in zip(parts,parts[1:]))
def clip(a):
    return dict(src=a['id'],i=0,o=a['dur'],rate=1,vol=1,fill=False,text='',pos=83,size=6,color='#ffffff')
def num(v,a,b):
    v=float(v)
    if not a<=v<=b or not math.isfinite(v):raise ValueError(f'参数须在 {a:g} 至 {b:g} 之间')
    return v
def audio_target(p,o):
    """A detached asset may also be used as the soundtrack."""
    src,track=o.get('src'),o.get('track')
    if not isinstance(src,str) or not src or track not in (None,'sound','separated'):
        raise ValueError('请指定有效的音轨和素材')
    candidates=[('sound',p.get('sound'))]+[('separated',s) for s in p.get('separated',[])]
    found=[(kind,s) for kind,s in candidates if s and s['src']==src and track in (None,kind)]
    if not found:raise ValueError('找不到这条音轨，请重新选择')
    if len(found)>1:raise ValueError('该素材同时用于配乐和分离音频，请指定音轨')
    return found[0]
def audio_range(p,o,get):
    kind,s=audio_target(p,o)
    at=float(s['at'])
    duration=float(s['o'])-float(s['i']) if kind=='separated' else get(s['src'])['dur']
    start,end=o.get('start'),o.get('end')
    if any(type(t) not in (int,float) or not math.isfinite(t) for t in (start,end)):
        raise ValueError('请指定音频选区的起止秒数')
    if start<at-.001 or end>at+duration+.001:raise ValueError('选区超出音轨范围')
    start,end=max(at,start),min(at+duration,end)
    if end-start<.02-1e-7:raise ValueError('请选择至少 0.02 秒音频')
    return kind,s,start,end
def set_cuts(s,cuts,duration):
    """Store sorted, nonoverlapping half-open gaps relative to the track start."""
    if not isinstance(cuts,list) or len(cuts)>2001:raise ValueError('音频删除区间无效或过多')
    ranges=[]
    for pair in cuts:
        if not isinstance(pair,list) or len(pair)!=2 or any(type(t) not in (int,float) or not math.isfinite(t) for t in pair):
            raise ValueError('音频删除区间无效')
        a,b=pair
        if not 0<=a<b<=duration+1e-6 or a>=duration:raise ValueError('音频删除区间超出音轨范围')
        ranges.append((a,min(b,duration)))
    merged=[]
    for a,b in sorted(ranges):
        if merged and a<=merged[-1][1]+1e-7:merged[-1][1]=max(merged[-1][1],b)
        else:merged.append([a,b])
    if len(merged)>2000:raise ValueError('音频删除区间过多')
    if merged:s['cuts']=merged
    else:s.pop('cuts',None)
def split(p,t,edge=False):
    start=0
    for j,c in enumerate(p['clips']):
        end=start+length(c)
        if edge and abs(start-t)<.0001:return j
        if start+.05-1e-6<=t<=end-.05+1e-6:
            cut=c['i']+(t-start)*c['rate']
            p['clips'][j:j+1]=[dict(c,o=cut),dict(c,i=cut)]
            return j+1
        start=end
    if edge and abs(t-start)<.0001:return len(p['clips'])
    raise ValueError('分割点须距离片段边缘至少 0.05 秒')
def check(p,get):
    if p['ratio'] not in ['16:9','9:16','1:1','4:3','3:4']:raise ValueError('画幅无效')
    if not isinstance(p['name'],str) or not p['name'].strip() or len(p['name'])>80:raise ValueError('项目名需为 1 至 80 个字符')
    if len(p['clips'])>2000:raise ValueError('片段数量超过上限')
    media={k:get(k) for k in p['assets']}
    for c in p['clips']:
        a=media[c['src']]
        if a['type']=='audio':raise ValueError('主轨只支持视频或图片')
        c['i']=num(c['i'],0,3600 if a['type']=='image' else a['dur'])
        c['o']=num(c['o'],c['i']+.02,3600 if a['type']=='image' else a['dur']+.001)
        c['rate']=num(c['rate'],.5,2)
        c['vol']=num(c['vol'],0,1)
        c['size']=num(c['size'],2,15)
        c['pos']=num(c['pos'],5,95)
        if not isinstance(c['text'],str) or len(c['text'])>300 or not re.fullmatch('#[a-fA-F0-9]{6}',c['color']):raise ValueError('文字或颜色无效')
        if length(c)<.049999:raise ValueError('片段过短')
    tracks=p.get('separated',[])
    if not isinstance(tracks,list) or len(tracks)>2000:raise ValueError('分离音频数量过多')
    used=set()
    for s in tracks:
        a=media[s['src']]
        if a['type']!='audio' or not a.get('origin') or s['src'] in used:raise ValueError('分离音频素材无效')
        used.add(s['src'])
        s['vol']=num(s['vol'],0,1)
        s['originalVol']=num(s['originalVol'],0,1)
        s['at']=num(s['at'],0,86400*2000*2)
        s['i']=num(s['i'],0,a['dur'])
        s['o']=num(s['o'],s['i']+.01999,a['dur']+.00001)
        if 'cuts' in s:set_cuts(s,s['cuts'],s['o']-s['i'])
    for c in p['clips']:
        ref=c.get('audioRef')
        if ref and (ref not in used or c['vol'] or
                source_id(get(media[ref]['origin']['src']))!=c.get('audioOrigin',source_id(media[c['src']]))):
            raise ValueError('原声已分离，请在下方音轨调节音量或还原原声')
    if p.get('sound'):
        s=p['sound']
        if not media[s['src']]['audio']:raise ValueError('素材没有声音')
        s['vol']=num(s['vol'],0,1)
        s['at']=num(s['at'],0,86400)
        if 'cuts' in s:set_cuts(s,s['cuts'],media[s['src']]['dur'])
    annotations.validate(p)
    return p
def source_id(a):
    return a.get('portrait',{}).get('original',a['id'])

def _replace_clip(p,o,get):
    """Replace only the video reference. Timings are already in source seconds."""
    i,src=o.get('clip'),o.get('src')
    if type(i) is not int or not 1<=i<=len(p['clips']):
        raise ValueError('请选择有效的视频片段')
    if not isinstance(src,str) or not src:
        raise ValueError('请指定替换视频的素材编号')
    guard(p,o)
    c=p['clips'][i-1]
    try:
        original,a=get(c['src']),get(src)
    except (OSError,KeyError) as exc:
        raise ValueError('找不到替换视频所需的素材') from exc
    if original.get('type')!='video' or a.get('type')!='video' or a.get('id')!=src:
        raise ValueError('只能用视频素材替换视频片段')
    if src==c['src']:raise ValueError('替换视频和当前视频相同')
    duration=a.get('dur')
    if (type(duration) not in (int,float) or not 0<duration<=86400
            or any(type(a.get(k)) is not int or a[k]<=0 for k in ('w','h'))):
        raise ValueError('替换视频的时长或尺寸无效')
    if duration+1e-6<float(c['o']):
        raise ValueError('替换视频短于片段原出点，请提供完整视频')
    if c.get('audioRef'):
        # A detached track still belongs to the original take, even if its
        # silent graded replacement is a different imported video.
        origin=source_id(get(get(c['audioRef'])['origin']['src']))
        if origin!=source_id(a):c['audioOrigin']=origin
        else:c.pop('audioOrigin',None)
    if src not in p['assets']:p['assets'].append(src)
    c['src']=src
    # check() re-stamps attached annotations at their unchanged timeline points.

def change(p,o,get):
    kind=o['op']
    cs=p['clips']
    if kind in ('note_add','note_update','note_delete'):
        return annotations.change_note(p,o)
    if kind=='protect':
        c=cs[int(num(o['clip'],1,len(cs)))-1]
        if o['value']:c['protected']=True
        else:c.pop('protected',None)
        return
    if kind=='decision':
        if not re.fullmatch(r'[a-f0-9]{32}:[0-9]{1,8}',o['item']):raise ValueError('无效的修改项')
        if o['value']:p.setdefault('decisions',{})[o['item']]='approved'
        else:p.get('decisions',{}).pop(o['item'],None)
        return
    if kind=='delete_audio_range':
        track,s,start,end=audio_range(p,o,get)
        guard(p,dict(o,track=track))
        at=float(s['at'])
        duration=float(s['o'])-float(s['i']) if track=='separated' else get(s['src'])['dur']
        set_cuts(s,s.get('cuts',[])+[[round(start-at,9),round(end-at,9)]],duration)
        return
    if kind=='replace_clip':
        return _replace_clip(p,o,get)
    guard(p,o)
    if kind=='portrait':
        c=cs[int(num(o['clip'],1,len(cs)))-1]
        a=get(o['src'])
        if a.get('portrait',{}).get('original')!=source_id(get(c['src'])):
            raise ValueError('原素材已改变，请重新预览美颜调色')
        if a['id'] not in p['assets']:p['assets'].append(a['id'])
        c['src']=a['id']
        return
    if kind=='insert_favorite':
        for c in o['clips']:
            a=get(c['src'])
            if c['src'] not in p['assets']:p['assets'].append(c['src'])
            if not cs and a['h']>a['w']:p['ratio']='9:16'
            cs.append(dict(c))
        return
    if kind=='merge':
        first=int(num(o['clip'],1,len(cs)))-1
        last=int(num(o['to'],first+2,len(cs)))
        parts=cs[first:last]
        if o.get('src'):
            a=get(o['src'])
            if a.get('merged')!=dict(clips=parts,ratio=p['ratio']):
                raise ValueError('合并前的画面或设置已改变，请重新合并')
            if a['id'] not in p['assets']:p['assets'].append(a['id'])
            combined=clip(a)
        else:
            if not can_join(parts):raise ValueError('请在时间轴点「合并」，先生成合并素材')
            combined=dict(parts[0],o=parts[-1]['o'])
        cs[first:last]=[combined]
        return
    if kind=='detach_audio':
        index=int(num(o['clip'],1,len(cs)))-1
        c=cs[index]
        src=o['src']
        a=get(src)
        if c.get('audioRef'):raise ValueError('这段视频的原声已分离')
        if not get(c['src'])['audio'] or a.get('origin')!={k:c[k] for k in ('src','i','o','rate')}:
            raise ValueError('视频的裁剪或速度已改变，请重新分离音频')
        if src not in p['assets']:p['assets'].append(src)
        p.setdefault('separated',[]).append(dict(src=src,at=sum(map(length,cs[:index])),
            vol=c['vol'],originalVol=c['vol'],i=0,o=a['dur']))
        c.update(vol=0,audioRef=src)
        return
    if kind in ('set_detached','remove_detached','restore_audio'):
        s=next((s for s in p.get('separated',[]) if s['src']==o['src']),None)
        if not s:raise ValueError('分离的音频已不存在')
        if kind=='set_detached':
            old_in=float(s['i'])
            for k in ('vol','at','i','o'):
                if k in o:s[k]=o[k]
            if s.get('cuts') and ('i' in o or 'o' in o):
                # In/out trimming keeps existing deletions attached to their source samples.
                shift=old_in-float(s['i'])
                d=float(s['o'])-float(s['i'])
                set_cuts(s,[[max(0,a+shift),min(d,b+shift)] for a,b in s['cuts']
                            if b+shift>0 and a+shift<d],d)
        else:
            targets=[c for c in cs if c.get('audioRef')==s['src']]
            if kind=='restore_audio' and not targets:raise ValueError('原视频片段已移除')
            for c in targets:
                c.pop('audioRef')
                c.pop('audioOrigin',None)
                if kind=='restore_audio':c['vol']=s['originalVol']
            p['separated'].remove(s)
            if not p['separated']:p.pop('separated')
        return
    if kind=='remove_media':
        src=o['src']
        if src not in p['assets']:raise ValueError('该素材已不在当前项目中')
        if any(c['src']==src for c in cs+p.get('separated',[])) or (p.get('sound') or {}).get('src')==src:
            raise ValueError('该素材仍在时间轴上使用')
        # Keep the media files available to undo history and other projects.
        p['assets'].remove(src)
        return
    before=[dict(c) for c in cs] if p.get('notes') else []
    if kind=='split': split(p,float(o['time']))
    elif kind in ['delete_range','caption_range']:
        start=num(o['start'],0,total(p)+.00001)
        end=num(o['end'],start+.04999,total(p)+.00001)
        first=split(p,start,True)
        last=split(p,end,True)
        if kind=='delete_range':del cs[first:last]
        else:
            for c in cs[first:last]:
                c['text']=o['text']
                for k in ('color','size','pos'):
                    if k in o:c[k]=o[k]
    elif kind in ('delete','duplicate','move','set_clip'):
        index=int(num(o['clip'],1,len(cs)))-1
        if kind=='delete':cs.pop(index)
        elif kind=='duplicate':
            copy=dict(cs[index])
            copy.pop('audioRef',None)
            copy.pop('audioOrigin',None)
            cs.insert(index+1,copy)
        elif kind=='move':cs.insert(int(num(o['to'],1,len(cs)))-1,cs.pop(index))
        else:
            for k in ['i','o','vol','rate','text','size','pos','color','fill']:
                if k in o:cs[index][k]=o[k]
    elif kind=='ratio':p['ratio']=o['ratio']
    elif kind=='rename':p['name']=o['name'].strip()
    elif kind=='remove_audio':p['sound']=None
    elif kind in ('append','add_media','audio'):
        src=o.get('src') or (p.get('sound') or {}).get('src')
        a=get(src)
        if src not in p['assets']:p['assets'].append(src)
        if kind=='audio' or (kind=='append' and a['type']=='audio'):
            s=p.get('sound') or {}
            p['sound']={'src':src,'vol':o.get('vol',s.get('vol',.65)),'at':o.get('at',s.get('at',0))}
            if src==s.get('src') and s.get('cuts'):p['sound']['cuts']=s['cuts']
        elif kind=='append':
            if not cs and a['h']>a['w']:p['ratio']='9:16'
            cs.append(clip(a))
    else:raise ValueError('不支持的操作 '+str(kind))
    if before:annotations.remap(p['notes'],before,cs,o)

def guard(p,o):
    """Reject writes into a protected clip before changing any object, including replay."""
    kind=o['op']
    base=0
    for i,c in enumerate(p['clips'],1):
        end=base+length(c)
        if c.get('protected'):
            hit=kind=='ratio' and o['ratio']!=p['ratio']
            if kind in ('delete','move','portrait','set_clip','replace_clip','detach_audio'):
                hit=int(o['clip'])==i
            if kind=='merge':hit=o['clip']<=i<=o['to']
            if kind in ('set_detached','remove_detached','restore_audio'):hit=c.get('audioRef')==o.get('src')
            if kind=='delete_audio_range' and o.get('track')!='sound':hit=c.get('audioRef')==o.get('src')
            if kind=='split':hit=base+1e-6<o['time']<end-1e-6
            if kind in ('delete_range','caption_range'):hit=o['start']<end-1e-6 and o['end']>base+1e-6
            if hit:raise ValueError(f'第 {i} 段已保护。请先在片段设置中解除保护，或只调整其他片段。')
        base=end

class RevisionConflict(ValueError):
    """The caller must refresh the timeline before it can safely edit."""

def delivery_indices(current,p,history,state):
    """Compare by stable history keys. Insertions must not light up every later clip."""
    prior=changes.active(history)
    old=dict(zip(prior['keys'],current['clips']))
    moved=set()
    if state['batches'] and state['batches'][-1] not in prior['batches']:
        batch=history['review']['batches'][state['batches'][-1]]
        moved={s['refs']['clip'] for s in batch['steps'] if s['op']['op']=='move'}
    return [i for i,(key,c) in enumerate(zip(state['keys'],p['clips']),1)
            if old.get(key)!=c or key in moved or current['ratio']!=p['ratio']]

class Timeline:
    def __init__(self,data,lookup,demo,read,write):
        self.data,self.get,self.demo,self.read,self.write=data,lookup,demo,read,write
        self.lock=threading.RLock()
        self.updates=threading.Condition(self.lock)
        self.current=data/'active.txt'
        self.history=data/'历史'
        self.history.mkdir(exist_ok=True)
        self.view={'time':0,'playing':False,'selection':1}
        self.event={'key':'','action':'pause'}
        self.active=None
        self.last_delivery=None
        self.sync_serial=time.time_ns()//1_000_000
        self.live=LivePreview()
        self.live_serial=self.sync_serial
        self._showing_live=False
        # These are transient UI gestures, never project data or undo state.
        self.manual_activity={}
        self.delivery=screening.Delivery(self)
        if self.current.exists():
            path=data/(self.current.read_text('ascii').strip()+'.json')
            if path.parent==data and path.exists():self.active=read(path)
        if not self.active:self.new('暮色航行',True)
        if self.active.get('demo'): self.view['time']=2.4
    def new(self,name,example=False):
        p=dict(id=uid(),name=name or ('暮色航行' if example else '未命名项目'),demo=example,ratio='16:9',assets=[],clips=[],sound=None,revision=0)
        if example:
            for key in self.demo:change(p,dict(op='append',src=key),self.get)
            p['sound']['vol']=.6
        self.commit(p,False)
        self.view=dict(time=2.4 if example else 0,playing=False,selection=1)
    def switch(self,p,delivered=None):
        tmp=self.data/'active.tmp'
        tmp.write_text(p['id'],'ascii')
        tmp.replace(self.current)
        self.active=p
        self.sync_serial=max(self.sync_serial+1,time.time_ns()//1_000_000)
        self.last_delivery=(dict(revision=p['revision'],indices=delivered,at=time.time_ns()//1_000_000)
                            if delivered is not None else None)
        # All commits (including undo and redo) also go through switch.
        self.live.clear()
        self._showing_live=False
        self.live_serial=max(self.live_serial+1,time.time_ns()//1_000_000)
        self.notify_views()

    def notify_views(self):
        with self.updates:
            self.updates.notify_all()

    def update_live(self,data):
        # Separate from action(): only the desktop-only endpoint may publish.
        with self.lock:
            if not isinstance(data,dict):raise ValueError('实时预览请求无效')
            p=self.active
            if (type(data.get('expected')) is not int or data.get('id')!=p['id']
                    or data['expected']!=p['revision']):
                raise RevisionConflict('时间线已更新，请重新读取工程再预览。')
            result=self.live.update(p,data)
            self._showing_live=bool(result)
            self.live_serial=max(self.live_serial+1,time.time_ns()//1_000_000)
            self.notify_views()
            return result

    def live_state(self):
        with self.lock:
            status=self.live.view(self.active)
            if self._showing_live and status is None:
                # Inactivity expires an image without a final message from the renderer.
                self._showing_live=False
                self.live_serial=max(self.live_serial+1,time.time_ns()//1_000_000)
                self.notify_views()
            return dict(liveSerial=self.live_serial,live=status)

    def view_signal(self):
        # No media payloads or writer credentials are included in this notification.
        return dict(id=self.active['id'],revision=self.active['revision'],syncSerial=self.sync_serial,
                    lastDelivery=deepcopy(self.last_delivery),
                    deliveryVersion=self.delivery.serial,eventKey=self.event['key'],**self.live_state())

    def wait_for_views(self,previous,timeout=12):
        with self.updates:
            if self.updates.wait_for(lambda: self.view_signal()!=previous,timeout):
                return self.view_signal()
    def stacks(self):
        f=self.history/(self.active['id']+'.json')
        return f,self.read(f) if f.exists() else {'undo':[],'redo':[]}
    def commit(self,p,record=True,history=None,review=None,delivered=None):
        check(p,self.get)
        if record:
            file,h=history or self.stacks()
            changes.push(h,review)
            h['undo']=(h['undo']+[self.active])[-60:]
            h['redo']=[]
            self.write(file,h)
        p['revision']+=1
        self.write(self.data/(p['id']+'.json'),p)
        self.switch(p,delivered)
    def manual_busy(self):
        now=time.monotonic()
        self.manual_activity={k:v for k,v in self.manual_activity.items() if v[2]+60>now}
        return any(project==self.active['id'] and expires>now
                   for project,seq,expires in self.manual_activity.values())

    def set_activity(self,data):
        key=data.get('clientId')
        seq=data.get('serial')
        if (not isinstance(key,str) or not 1<=len(key)<=100 or type(seq)!=int
                or type(data.get('active'))!=bool or data.get('actor')!='manual'):
            raise ValueError('无效的编辑状态')
        now=time.monotonic()
        self.manual_busy()
        if seq>self.manual_activity.get(key,(None,-1,0))[1]:
            # Even after a save or project switch, a release must cancel its own lease.
            # Remember its sequence so a late heartbeat cannot reactivate it.
            active=data['active'] and data.get('id')==self.active['id']
            self.manual_activity[key]=(data.get('id'),seq,now+8 if active else now)
        return dict(syncSerial=self.sync_serial,revision=self.active['revision'])

    def state(self,full=True):
        p=self.active
        out={'id':p['id'],'revision':p['revision'],'view':self.view,'event':self.event,'duration':round(total(p),6),'deliveryVersion':self.delivery.serial}
        out['syncSerial']=self.sync_serial
        out['lastDelivery']=deepcopy(self.last_delivery)
        out.update(self.live_state())
        out['manualEditing']=self.manual_busy()
        if full:
            _,hist=self.stacks()
            # Supply context on the most recent manual changes even after an import.
            state=changes.active(hist) or {}
            history=hist.get('review',{}).get('batches',{})
            recent=[]
            for bid in reversed(state.get('batches',[])):
                b=history.get(bid,{})
                if b.get('actor')!='manual':continue
                ops=[s['op'] for s in b.get('steps',[]) if not s['op']['op'].startswith('note_')]
                if not ops:continue
                recent.append({'revision':b['revision'],'operations':[
                    {k:v for k,v in op.items() if k in ('op','clip','to','i','o','rate','vol','start','end','fill','ratio')}
                    for op in ops[:10]]})
                if len(recent)>=5:break
            if recent:out['recentManualEdits']=recent
            out['hasComparison']=bool(screening.versions(hist,p))
            out['delivery']=self.delivery.read(p)
            out.update(project=p,assets={key:self.get(key) for key in p['assets']},canUndo=bool(hist['undo']),canRedo=bool(hist['redo']),codexBatch=changes.latest(hist))
        return out
    def action(self,data):
        with self.lock:
            op=data['action']
            current=self.active
            if op=='state':return self.state()
            if op=='poll':return self.state(False)
            if op=='manual_activity':return self.set_activity(data)
            if op in ('edit','undo','redo','save','select_changes') and not ('id' in data and 'expected' in data):
                raise RevisionConflict('请先读取右侧工程和版本号，再提交修改。')
            if 'expected' in data and data['expected']!=current['revision'] or 'id' in data and data['id']!=current['id']:
                raise RevisionConflict('右侧工程已更新，请重新读取当前时间线并保留手动修改。')
            if (data.get('actor')=='codex' and op in ('edit','save','select_changes','undo','redo','open','new','play','pause','seek')
                    and self.manual_busy()):
                raise RevisionConflict('用户正在右侧手动编辑。请等操作完成后重新读取工程，保留用户修改。')
            if op in ('changes','select_changes','comparison','screening','review_progress') and ('expected' not in data or 'id' not in data):
                raise ValueError('请先刷新工程')
            if op in ('comparison','screening'):
                return screening.guide(self.stacks()[1],current,self.get,data.get('batch'))
            if op=='review_progress':
                ids=data.get('notes',[])
                status=data.get('status')
                if status not in ('working','pending'):raise ValueError('无效的处理状态')
                pending=[n for n in current.get('notes',[]) if not n['done'] and n['id'] in ids]
                if not isinstance(ids,list) or not pending or len(pending)!=len(ids):raise ValueError('请核对待处理批注编号')
                self.delivery.mark(current,pending,status)
                return dict(count=len(pending),status=status)
            if op=='changes':
                return changes.listing(self.stacks()[1],current,self.get,change)
            if op in ['play','pause','seek','view']:
                t=num(data.get('time',self.view['time']),0,total(current)+.001)
                self.view={'time':t,'selection':data.get('selection',1),'playing':data.get('playing',op=='play')}
                if op!='view':
                    self.event={'key':uid(),'action':op,'time':t}
                    self.notify_views()
                return self.state(False)
            if op=='new':self.new(data.get('name',''),data.get('demo',False))
            elif op=='open':
                key=data['projectId']
                if not re.fullmatch('[0-9a-f]{32}',key):raise ValueError('项目编号错误')
                self.switch(check(self.read(self.data/(key+'.json')),self.get))
                self.view=dict(time=0,playing=False,selection=1)
            elif op in ['undo','redo']:
                f,h=self.stacks()
                if not h[op]:raise ValueError('没有可以恢复的操作')
                prev=h[op].pop()
                if data.get('actor')=='codex' and any(c.get('protected') for c in current['clips']):
                    now=changes.active(self.stacks()[1]) or {}
                    target=h.get('review',{}).get('states',[])
                    idx=len(h['undo'])+(op=='redo')
                    screening.can_keep(current,prev,now.get('keys',[]),(target[idx] or {}).get('keys',[]) if idx<len(target) else [])
                h['redo' if op=='undo' else 'undo'].append(current)
                prev['revision']=current['revision']
                self.write(f,h)
                self.commit(prev,False)
            elif op=='save':
                p=data['project']
                if any(c.get('protected') for c in current['clips']):raise ValueError('请使用逐项编辑以保留片段保护')
                if p['id']!=current['id'] or p['revision']!=current['revision']:raise ValueError('版本不一致')
                self.commit(p)
            elif op in ('edit','select_changes'):
                history=self.stacks()
                delivered=None
                if op=='edit':
                    p=deepcopy(current)
                    state=changes.record(history[1],current,p,data['operations'],data.get('actor','manual'),self.get,change,check)
                    if data.get('actor')=='codex':
                        delivered=delivery_indices(current,p,history[1],state)
                else:
                    p,state=changes.select(history[1],current,data['updates'],self.get,change,check)
                self.commit(p,history=history,review=state,delivered=delivered)
            else:raise ValueError('无法识别命令')
            keep=op=='edit' and data.get('actor')=='codex'
            selected=self.view['selection'] if keep else 1
            if keep and type(selected) is int:selected=max(1,min(selected,len(self.active['clips'])))
            self.view=dict(time=max(0,min(data.get('time',self.view['time']),total(self.active))),
                           selection=data.get('selection',selected),playing=False)
            return self.state()
