"""Shared timeline operations. Time values are seconds. Clip numbers start at 1."""
from copy import deepcopy
from pathlib import Path
import threading, math, re,uuid,json,time,os
import annotations

def uid():return uuid.uuid4().hex
def length(c):return (c['o']-c['i'])/c['rate']
def total(p):return sum(map(length,p['clips']))
def clip(a):
    return dict(src=a['id'],i=0,o=a['dur'],rate=1,vol=1,fill=False,text='',pos=83,size=6,color='#ffffff')
def num(v,a,b):
    v=float(v)
    if not a<=v<=b or not math.isfinite(v):raise ValueError(f'参数须在 {a:g} 至 {b:g} 之间')
    return v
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
    if p.get('sound'):
        s=p['sound']
        if not media[s['src']]['audio']:raise ValueError('素材没有声音')
        s['vol']=num(s['vol'],0,1)
        s['at']=num(s['at'],0,86400)
    annotations.validate(p)
    return p
def change(p,o,get):
    kind=o['op']
    cs=p['clips']
    if kind in ('note_add','note_update','note_delete'):
        return annotations.change_note(p,o)
    if kind=='remove_media':
        src=o['src']
        if src not in p['assets']:raise ValueError('该素材已不在当前项目中')
        if any(c['src']==src for c in cs) or (p.get('sound') or {}).get('src')==src:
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
        elif kind=='duplicate':cs.insert(index+1,dict(cs[index]))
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
        elif kind=='append':
            if not cs and a['h']>a['w']:p['ratio']='9:16'
            cs.append(clip(a))
    else:raise ValueError('不支持的操作 '+str(kind))
    if before:annotations.remap(p['notes'],before,cs,o)

class Timeline:
    def __init__(self,data,lookup,demo,read,write):
        self.data,self.get,self.demo,self.read,self.write=data,lookup,demo,read,write
        self.lock=threading.RLock()
        self.current=data/'active.txt'
        self.history=data/'历史'
        self.history.mkdir(exist_ok=True)
        self.view={'time':0,'playing':False,'selection':1}
        self.event={'key':'','action':'pause'}
        self.active=None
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
    def switch(self,p):
        tmp=self.data/'active.tmp'
        tmp.write_text(p['id'],'ascii')
        tmp.replace(self.current)
        self.active=p
    def stacks(self):
        f=self.history/(self.active['id']+'.json')
        return f,self.read(f) if f.exists() else {'undo':[],'redo':[]}
    def commit(self,p,record=True):
        check(p,self.get)
        if record:
            file,h=self.stacks()
            h['undo']=(h['undo']+[self.active])[-60:]
            h['redo']=[]
            self.write(file,h)
        p['revision']+=1
        self.write(self.data/(p['id']+'.json'),p)
        self.switch(p)
    def state(self,full=True):
        p=self.active
        out={'id':p['id'],'revision':p['revision'],'view':self.view,'event':self.event,'duration':round(total(p),6)}
        if full:
            _,hist=self.stacks()
            out.update(project=p,assets={key:self.get(key) for key in p['assets']},canUndo=bool(hist['undo']),canRedo=bool(hist['redo']))
        return out
    def action(self,data):
        with self.lock:
            op=data['action']
            current=self.active
            if op=='state':return self.state()
            if op=='poll':return self.state(False)
            if 'expected' in data and data['expected']!=current['revision'] or 'id' in data and data['id']!=current['id']:
                raise ValueError('工程已在其他窗口变更，已保留较新版本。请刷新后重试。')
            if op in ['play','pause','seek','view']:
                t=num(data.get('time',self.view['time']),0,total(current)+.001)
                self.view={'time':t,'selection':data.get('selection',1),'playing':data.get('playing',op=='play')}
                if op!='view':self.event={'key':uid(),'action':op,'time':t}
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
                h['redo' if op=='undo' else 'undo'].append(current)
                prev['revision']=current['revision']
                self.write(f,h)
                self.commit(prev,False)
            elif op=='save':
                p=data['project']
                if p['id']!=current['id'] or p['revision']!=current['revision']:raise ValueError('版本不一致')
                self.commit(p)
            elif op=='edit':
                p=deepcopy(current)
                for edit in data['operations']:change(p,edit,self.get)
                self.commit(p)
            else:raise ValueError('无法识别命令')
            self.view=dict(time=max(0,min(data.get('time',self.view['time']),total(self.active))),selection=data.get('selection',1),playing=False)
            return self.state()
