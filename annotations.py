"""Project review notes. Times are in the edited timeline, rectangles in canvas units."""
import math, uuid, re

def duration(c):
    return (c['o']-c['i'])/c['rate']

def stamp(p,t):
    base=0
    for i,c in enumerate(p['clips']):
        stop=base+duration(c)
        if t<stop-1e-7 or i==len(p['clips'])-1:
            return dict(clip=i+1,source=c['src'],sourceTime=round(c['i']+(t-base)*c['rate'],6),fill=c['fill'])
        base=stop
    return {}

def summary(p):
    result=[]
    for n in sorted(p.get('notes',[]),key=lambda n:(n.get('detached',False),n['time'])):
        if n.get('whole'):
            result.append(dict(n,clip=None,source=None,sourceTime=None,layoutChanged=False))
        elif n.get('detached'):
            result.append(dict(n,clip=None))
        else:
            at=stamp(p,n['time'])
            changed=bool(n.get('mark') and (p['ratio']!=n['ratio'] or n['fill']!=at.get('fill')))
            result.append(dict(n,**{'clip':at.get('clip'),'layoutChanged':changed}))
    return result

def validate(p):
    notes=p.get('notes',[])
    if not isinstance(notes,list) or len(notes)>3000:raise ValueError('批注数量过多')
    seen=set()
    limit=sum(map(duration,p['clips']))
    for n in notes:
        if not re.fullmatch('[a-f0-9]{32}',n['id']) or n['id'] in seen:raise ValueError('批注编号无效')
        seen.add(n['id'])
        if not isinstance(n['text'],str) or not n['text'].strip() or len(n['text'])>2000:raise ValueError('批注需包含 1 至 2000 个字符')
        if not isinstance(n['done'],bool):raise ValueError('批注状态无效')
        if n.get('reviewStatus') not in (None,'approved','review'):raise ValueError('批注状态无效')
        if n.get('whole'):
            n.update(time=0,end=None,clip=None,source=None,sourceTime=None,mark=None,detached=False)
            continue
        t=float(n['time'])
        end=n.get('end')
        if not math.isfinite(t) or t<0 or (end is not None and (not math.isfinite(end) or end<=t)):
            raise ValueError('批注结束时间须晚于开始时间')
        if not n.get('detached') and (not p['clips'] or (end if end is not None else t)>limit+.0001):
            raise ValueError('批注时间超出视频范围')
        if not n.get('detached'):
            position=stamp(p,t)
            n.update(clip=position['clip'],source=position['source'],sourceTime=position['sourceTime'])
        else:n['clip']=None
        mark=n.get('mark')
        if mark is not None:
            if not isinstance(mark,dict) or set(mark)!={'x','y','w','h'}:raise ValueError('批注区域格式不正确')
            x,y,w,h=(float(mark[k]) for k in ('x','y','w','h'))
            if not (0<=x<=x+w<=1.000001 and 0<=y<=y+h<=1.000001 and bool(w)==bool(h)):
                raise ValueError('批注位置须在画面内')
            n['mark']=dict(x=x,y=y,w=w,h=h)

def change_note(p,o):
    notes=p.setdefault('notes',[])
    op=o['op']
    if op=='note_add':
        n=dict(id=uuid.uuid4().hex,done=False,mark=None,end=None)
        if 'time' not in o:raise ValueError('请选择批注时间')
        notes.append(n)
    else:
        n=next((v for v in notes if v['id']==o.get('noteId')),None)
        if not n:raise ValueError('没有找到该条批注')
        if op=='note_delete':
            notes.remove(n)
            return
    if 'time' in o:
        if not p['clips']:raise ValueError('请先添加画面')
        t=float(o['time'])
        limit=sum(map(duration,p['clips']))
        if not 0<=t<=limit+.0001:raise ValueError('请选择视频中的时间')
        t=min(t,limit)
        n.update(time=t,ratio=p['ratio'],detached=False,**stamp(p,t))
    for k in ('text','mark','done'):
        if k in o:n[k]=o[k]
    if 'end' in o:n['end']=None if o['end'] is None else float(o['end'])
    if 'whole' in o:n['whole']=bool(o['whole'])
    if 'origin' in o and op=='note_add':n['origin']=o['origin']
    if 'updated' in o:n['updated']=o['updated']
    if 'batch' in o:n['batch']=o['batch']
    if o.get('again') and n.get('text') and o.get('priorText'):
        n['previous']=(n.get('previous',[])+[o['priorText']])[-8:]
    if 'done' in o:
        if o['done'] and 'reviewStatus' in o:n['reviewStatus']=o['reviewStatus']
        else:n.pop('reviewStatus',None)
    if 'text' not in n:raise ValueError('请填写批注')
    validate(p)

def remap(notes,before,after,o):
    """Follow existing media through edits without copying notes onto duplicates."""
    kind=o['op']
    if not notes or kind not in ('delete','delete_range','move','duplicate','set_clip'):return
    oldsum=sum(map(duration,before))
    newsum=sum(map(duration,after))
    if kind=='delete_range':
        left,right=float(o['start']),float(o['end'])
    else:
        ix=int(o['clip'])-1
        original=before[ix]
        left=sum(map(duration,before[:ix]))
        right=left+duration(original)
        if kind=='move':
            dest=sum(map(duration,after[:int(o['to'])-1]))
        if kind=='set_clip' and all(original[k]==after[ix][k] for k in ('rate','i','o')):return
    def move(t,is_end=False):
        # The end of an interval belongs to the left side of a cut.
        ref=t-1e-8 if is_end or t>=oldsum-1e-8 else t+1e-8
        if kind=='move':
            d=right-left
            if left<=ref<right:return dest+(t-left)
            if dest<left and dest<=ref<left:return t+d
            if dest>left and right<=ref<dest+d:return t-d
            return t
        if ref>=right:return t+newsum-oldsum
        if ref<left or kind=='duplicate':return t
        if kind=='set_clip':
            c=after[ix]
            source=original['i']+(t-left)*original['rate']
            if c['i']-1e-7<=source<=c['o']+1e-7:return left+(source-c['i'])/c['rate']
        return None
    for n in notes:
        if n.get('detached') or n.get('whole'):continue
        start=move(n['time'])
        end=n.get('end')
        if end is not None:
            stop=move(end,True)
            if kind in ('delete','delete_range'):
                if start is None and stop is not None:start=left
                if stop is None and start is not None:stop=left
            if kind=='set_clip':
                if start is None and (stop is not None or end>=right):start=left
                if stop is None and start is not None:stop=left+duration(after[ix])
            if start is None or stop is None or stop<=start+1e-7:start=None
            else:n['end']=min(stop,newsum)
        if start is None or not after:n['detached']=True
        else:n['time']=max(0,min(start,newsum))
