"""Reversible edit batches. Keep operation metadata in history, never in media or project clips."""
from copy import deepcopy
from datetime import datetime
from uuid import uuid4


def uid():
    return uuid4().hex


def stamp(t):
    t = round(t * 100)
    return f'{t//6000:02}:{t//100%60:02}.{t%100:02}'


def short(s):
    v=str(s).replace('\n', ' ')
    return v[:300]+'…' if len(v)>300 else v


def duration(c):
    return (c['o']-c['i'])/c['rate']


def bounds(a,b):
    return f'{stamp(a)} – {stamp(b)}（{b-a:.2f} 秒）'


def note_info(n):
    time=n.get('time',0)
    where=bounds(time,n['end']) if n.get('end') is not None else stamp(time)
    if n.get('whole'):where='全片'
    if n.get('detached'):where+=' · 原画面已移除'
    if n.get('mark'):
        m=n['mark']
        where+=f" · 标记位置 {m['x']:.0%}, {m['y']:.0%}"
        if m['w']:where+=f" · 选区 {m['w']:.0%} × {m['h']:.0%}"
    return where+'　'+short(n.get('text',''))


def describe(p, o, get):
    """One selectable item per operation, or per independent set_clip property."""
    kind = o['op']
    def asset(src):
        try:
            return short(get(src)['name'])
        except (KeyError, ValueError, OSError):
            return '素材'
    def item(title, detail='', fields=None):
        return dict(title=title, detail=detail, fields=fields)
    cs=p['clips']
    def start(i):return sum(map(duration,cs[:i]))
    def track(s):
        return f"{asset(s['src'])} · 从 {stamp(s['at'])} 开始 · 音量 {s['vol']:.0%}"
    if kind=='delete_audio_range':
        label='配乐' if o['track']=='sound' else '分离音频'
        return [item('删除'+label+'选区',asset(o['src'])+' · '+bounds(o['start'],o['end'])+
                     '\n选区留空，画面与其他声音的时间位置不变。')]
    if kind=='protect':
        i=o['clip']-1
        return [item(('保护' if o['value'] else '解除保护')+f' · 第 {i+1} 段',bounds(start(i),start(i+1)))]
    if kind=='decision':
        return [item('通过修改' if o['value'] else '撤回通过',short(o.get('title','')))]
    if kind=='replace_clip':
        if type(o.get('clip')) is not int or not 1<=o['clip']<=len(cs):
            raise ValueError('请指定要更新的片段编号')
        i=o['clip']-1
        summary=o.get('summary','')
        if not isinstance(summary,str) or len(summary)>240:
            raise ValueError('修改说明最多 240 字')
        return [item(f'更新第 {i+1} 段 · '+asset(o['src']),
                     bounds(start(i),start(i+1))+' · 保留当前剪辑点和片段设置'+
                     ('\n'+summary.strip() if summary.strip() else ''))]
    if kind=='portrait':
        i=o['clip']-1
        cfg=get(o['src'])['portrait']
        previous=get(cs[i]['src']).get('portrait')
        def preset(v):
            return f"{v['name']} {v['amount']}%" if v else '原画面'
        delta=preset(previous)+' → '+preset(cfg)
        if previous and previous['name']==cfg['name']:
            diff=cfg['amount']-previous['amount']
            summary=('强度降低' if diff<0 else '强度提高')+f' {abs(diff):g} 个百分点。' if diff else '沿用原有强度。'
        else:
            summary='调整肤色亮度、背景高光和画面对比度。' if cfg['name']=='柔白' else '调整肤色、皮肤细节和画面色彩。'
        return [item(f"第 {i+1} 段 · 美颜调色",
            bounds(start(i),start(i+1))+' · '+asset(cs[i]['src'])+'\n'+delta+'\n'+summary+'保留原有切点、速度和声音。')]
    if kind=='insert_favorite':
        at=start(len(cs))
        return [item('从收藏添加 '+str(len(o['clips']))+' 段',short(o['name'])+'\n'+bounds(at,at+sum(map(duration,o['clips'])))+' · '+
                     '、'.join(dict.fromkeys(asset(c['src']) for c in o['clips'])))]
    if kind=='merge':
        i,j=o['clip']-1,o['to']
        names='、'.join(dict.fromkeys(asset(c['src']) for c in cs[i:j]))
        method='移除连续切点，沿用原素材'
        if o.get('src'):
            a=get(o['src'])
            method=f"生成 {asset(o['src'])} · {a['w']}×{a['h']} · {a['fps']} fps，保留画面和片段原声"
        return [item(f'合并第 {i+1}–{j} 段为一段',
                     f"{bounds(start(i),start(j))} · {names}\n{method}。片段总数 {len(cs)} → {len(cs)-j+i+1}，总时长不变。")]
    if kind in ('set_detached','remove_detached','restore_audio'):
        s=next((s for s in p.get('separated',[]) if s['src']==o['src']),None)
        if not s:raise ValueError('找不到这条分离音频')
        desc=track(s)+'\n音频入出点 '+bounds(s['i'],s['o'])
        if kind!='set_detached':
            restore=kind=='restore_audio'
            return [item('还原视频原声' if restore else '移除分离音频',desc+'\n'+(
                f"移除独立音轨，原声音量恢复至 {s['originalVol']:.0%}" if restore else '视频保持静音，保留音频素材'))]
        delta=[]
        if 'at' in o and s['at']!=o['at']:delta.append('开始位置 '+stamp(s['at'])+' → '+stamp(o['at']))
        if 'vol' in o and s['vol']!=o['vol']:delta.append(f"音量 {s['vol']:.0%} → {o['vol']:.0%}")
        t={**s,**o}
        if any(t[k]!=s[k] for k in ('i','o')):delta.append('入出点 '+bounds(s['i'],s['o'])+' → '+bounds(t['i'],t['o']))
        return [item('调整分离音频',asset(s['src'])+'\n'+'\n'.join(delta))]
    if kind in ('set_clip','move','delete','duplicate','detach_audio'):
        i = int(o['clip']) - 1
        c = p['clips'][i]
        label = f'第 {i+1} 段'
        at = sum((v['o']-v['i'])/v['rate'] for v in p['clips'][:i])
        d=duration(c)
        loc = bounds(at,at+d)+' · '+asset(c['src'])
        if kind=='detach_audio':
            return [item(label+' · 分离音频',loc+'\n素材区间 '+bounds(c['i'],c['o'])+
                         f" · {c['rate']:g}×\n生成 {asset(o['src'])}，从 {stamp(at)} 开始。原声 {c['vol']:.0%} → 静音，独立音轨音量 {c['vol']:.0%}。")]
        if kind != 'set_clip':
            action = {'delete':'删除','duplicate':'复制','move':'移动'}[kind]
            if kind=='move':
                target=o['to']-1
                new=start(target) if target<i else start(target+1)-d
                loc+='\n移动后 '+bounds(new,new+d)
            else:
                total=start(len(cs))
                loc+='\n工程时长 '+stamp(total)+' → '+stamp(total+(-d if kind=='delete' else d))
            return [item(action+label+(f" 到第 {o['to']} 位" if kind=='move' else ''), loc)]
        rows = []
        for keys, title, fmt in (
            (('i','o'), '裁剪', lambda k,v:stamp(v)),
            (('rate',), '变速', lambda k,v:f'{v:g}×'),
            (('vol',), '原声音量', lambda k,v:f'{v:.0%}'),
            (('fill',), '画面适配', lambda k,v:'填充画布并居中裁切' if v else '保留完整画面'),
            (('text',), '字幕内容', lambda k,v:'「'+v+'」' if v else '无字幕'),
            (('size','pos','color'), '字幕样式', lambda k,v: {'size':'字号 ','pos':'距画面顶部 ','color':'颜色 '}[k]+(str(v) if k=='color' else f'{v:g}%'))
        ):
            fields = [k for k in keys if k in o and c[k]!=o[k]]
            if not fields:
                continue
            show = keys if title=='裁剪' else fields
            old = ' / '.join(fmt(k,c[k]) for k in show)
            new = ' / '.join(fmt(k,o.get(k,c[k])) for k in show)
            detail=f'{loc}\n{old} → {new}'
            if title in ('变速','裁剪'):
                after=duration({**c,**{k:o[k] for k in fields}})
                detail+=f'\n单独应用此项，片段时长 {d:.2f} 秒 → {after:.2f} 秒。'
            elif title=='字幕样式' and 'pos' in fields:
                delta=o['pos']-c['pos']
                detail+='\n字幕向'+('下' if delta>0 else '上')+f'移动了画面高度的 {abs(delta):g}%。'
            elif title=='原声音量':
                detail+='\n'+('关闭这段的原声。' if o['vol']==0 else '仅调整这段的原声，背景音轨音量不变。')
            rows.append(item(label+' · '+title, detail, fields))
        return rows
    if kind=='split':
        t=o['time']
        i=anchor(p,range(len(cs)),t)[0]
        return [item(f'在 {stamp(t)} 分割第 {i+1} 段',asset(cs[i]['src'])+'\n左段 '+bounds(start(i),t)+'\n右段 '+bounds(t,start(i+1)))]
    if kind in ('delete_range','caption_range'):
        a,b=o['start'],o['end']
        i=anchor(p,range(len(cs)),a)[0]
        j=anchor(p,range(len(cs)),b,True)[0]
        span=bounds(a,b)+' · '+('第 '+str(i+1)+' 段' if i==j else f'第 {i+1}–{j+1} 段')
        span+='\n'+'、'.join(dict.fromkeys(asset(c['src']) for c in cs[i:j+1]))
        if kind=='delete_range':
            return [item('删除画面区间',span+'\n工程时长 '+stamp(start(len(cs)))+' → '+stamp(start(len(cs))-b+a))]
        old=' / '.join(dict.fromkeys(short(c['text']) or '无' for c in cs[i:j+1]))
        style=' · '.join(f'{name} {o[k]}{unit}' for k,name,unit in [('size','字号','%'),('color','颜色',''),('pos','垂直位置','%')] if k in o)
        return [item('设置区间文字',span+'\n'+old+' → '+(short(o['text']) or '清除文字')+('\n'+style if style else ''))]
    if kind in ('append','add_media','remove_media'):
        a=get(o['src'])
        loc=asset(o['src'])+f" · {a['dur']:.2f} 秒"
        if kind=='append':
            t=start(len(cs))
            if a['type']=='audio':
                return describe(p,dict(o,op='audio'),get)
            loc+=f"\n第 {len(cs)+1} 段 · "+bounds(t,t+a['dur'])
        return [item({'append':'添加到时间轴','add_media':'导入素材','remove_media':'移除素材'}[kind],loc)]
    if kind in ('audio','remove_audio'):
        s = p.get('sound') or {}
        if kind=='remove_audio':
            return [item('移除背景音轨',track(s) if s else '')]
        new=dict({'at':0,'vol':.65},**s)
        new.update(o)
        return [item('调整背景音轨' if s else '添加背景音轨',(track(s)+'\n→ ' if s else '')+track(new))]
    if kind in ('rename','ratio'):
        key = 'name' if kind=='rename' else 'ratio'
        return [item('项目名称' if kind=='rename' else '画布比例',p[key]+' → '+o[key])]
    if kind.startswith('note_'):
        n = next((n for n in p.get('notes',[]) if n['id']==o.get('noteId')), {})
        title = {'note_add':'添加批注','note_delete':'删除批注','note_update':'编辑批注'}[kind]
        if 'done' in o:
            title = '标为已处理' if o['done'] else '恢复为待处理'
            if o.get('reviewStatus')=='review':title='已改，待确认'
            if o.get('reviewStatus')=='approved':title='通过修改'
            if o.get('again'):title='要求再改'
        after=note_info({**n,**o})
        if n and note_info(n)!=after:after=note_info(n)+'\n→ '+after
        return [item(title,after)]
    return [item('编辑工程')]


def anchor(p, keys, t, right=False):
    """Store the original media point, including which side of a cut it belongs to."""
    start = 0
    for i, c in enumerate(p['clips']):
        end = start+(c['o']-c['i'])/c['rate']
        if t < end+(1e-7 if right else -1e-7) or i==len(keys)-1:
            return [keys[i],c['i']+(t-start)*c['rate']]
        start = end
    raise ValueError('时间轴没有可定位的片段')


def locate(p, keys, point):
    key, sec = point
    i = keys.index(key)
    c = p['clips'][i]
    if not c['i']-1e-7 <= sec <= c['o']+1e-7:
        raise ValueError('依赖的画面已被裁剪')
    return sum((v['o']-v['i'])/v['rate'] for v in p['clips'][:i])+(sec-c['i'])/c['rate']


def execute(p, keys, step, excluded, get, change, recording=False, keep_done=False):
    o = dict(step['op'])
    if not recording:
        if step.get('approval') and not any(n['id']==o.get('noteId') and n['done'] for n in p.get('notes',[])):
            return
        if step.get('completion') and not keep_done and excluded and ('linked' not in step or set(step['linked']).intersection(excluded)):
            return
        remaining = [u for u in step['units'] if u['index'] not in excluded]
        if not remaining and not step.get('completion'):
            return
        if o['op']=='set_clip':
            o = dict(op='set_clip',clip=o['clip'],**{k:o[k] for u in remaining for k in u['fields']})
    refs = step.setdefault('refs',{})
    if o['op']=='delete_audio_range':
        from timeline import audio_target
        _,s=audio_target(p,o)
        # Selective undo may move the track or change its in point. Anchor gaps to media.
        offset=float(s['at'])-float(s.get('i',0))
        if recording:refs['audioOffset']=offset
        else:
            delta=offset-refs['audioOffset']
            o.update(start=o['start']+delta,end=o['end']+delta)
    if o['op']=='merge':
        if recording:
            refs['parts']=keys[o['clip']-1:o['to']]
        else:
            i=keys.index(refs['parts'][0])
            j=i+len(refs['parts'])
            if keys[i:j]!=refs['parts']:raise ValueError('合并范围已变更')
            o.update(clip=i+1,to=j)
    if o['op'] in ('set_clip','replace_clip','delete','duplicate','move','detach_audio','portrait','protect'):
        for k in (('clip','to') if o['op']=='move' else ('clip',)):
            if recording:
                refs[k] = keys[int(o[k])-1]
            else:
                o[k] = keys.index(refs[k])+1
    detached = o['op']=='note_update' and 'time' not in o and any(
        n['id']==o.get('noteId') and n.get('detached') for n in p.get('notes',[]))
    if not detached and not o.get('whole') and o['op'] in ('split','delete_range','caption_range','note_add','note_update'):
        for k in ('time','start','end'):
            if o.get(k) is None:
                continue
            if not recording and k not in refs:
                raise ValueError('原批注的画面已更改')
            if recording:
                refs[k] = anchor(p,keys,o[k],k=='end')
            else:
                # Leave the original float intact whenever its target is unchanged.
                pos = locate(p,keys,refs[k])
                if abs(pos-o[k])>1e-8:
                    o[k] = pos
                if anchor(p,keys,o[k],k=='end')[0]!=refs[k][0]:
                    raise ValueError('剪辑点已改变')
        if 'end' in refs and ('time' in refs or 'start' in refs):
            a,b = refs.get('time',refs.get('start'))[0],refs['end'][0]
            affected = keys[keys.index(a):keys.index(b)+1]
            if recording:
                refs['span'] = affected
            elif refs['span']!=affected:
                raise ValueError('区间内的片段已经改变')
    if detached and 'end' in refs:
        raise ValueError('原批注的画面已移除')
    if o['op'] in ('remove_audio','audio') and not o.get('src'):
        src = (p.get('sound') or {}).get('src')
        if recording:
            refs['sound'] = src
        elif src!=refs['sound']:
            raise ValueError('背景音轨已经改变')
    # Retain actual object references during change. Splits and duplicates create new clips.
    original = list(p['clips'])
    old = {id(c):k for c,k in zip(original,keys)}
    change(p,o,get)
    if o['op']=='note_add':
        note = p['notes'][-1]
        if recording:
            step['note'] = note['id']
        else:
            note['id'] = step['note']
    created = 0
    keys.clear()
    for c in p['clips']:
        key = old.get(id(c))
        if not key:
            key = step['key']+'-'+str(created)
            created += 1
        keys.append(key)
    if recording:
        step['created'] = created
    elif created!=step['created']:
        raise ValueError('分割结果已改变')


def replay(log, state, get, change, check):
    base = log['bases'][state['base']]
    p, keys = deepcopy(base['project']), list(base['keys'])
    for bid in state['batches']:
        batch = log['batches'][bid]
        skip = set(state['off'].get(bid,[]))
        try:
            for step in batch['steps']:
                execute(p,keys,step,skip,get,change,keep_done=bid in state.get('keepDone',[]))
            check(p,get)
        except (ValueError, IndexError, KeyError, TypeError) as err:
            title = (step['units'] or [{'title':'批注'}])[0]['title']
            raise ValueError(f"第 {batch['revision']} 版的「{title}」需要前面的修改。请一起保留或一起取消，工程未更改。") from err
    return p,keys


def active(h):
    return h.get('review',{}).get('states',[None]*(len(h['undo'])+1))[len(h['undo'])]


def record(h, current, p, operations, actor, get, change, check):
    import screening
    log = h.setdefault('review',dict(bases={},batches={},states=[None]*(len(h['undo'])+1+len(h['redo']))))
    state = deepcopy(active(h))
    if state is None:
        keys = [uid() for _ in p['clips']]
        base = uid()
        log['bases'][base] = dict(project=current,keys=list(keys))
        state = dict(base=base,keys=keys,batches=[],off={})
        log['states'][len(h['undo'])] = deepcopy(state)
    if len(state['batches'])>=60:
        first = state['batches'].pop(0)
        project, keys = replay(log,dict(state,batches=[first]),get,change,check)
        state['base'] = uid()
        log['bases'][state['base']] = dict(project=project,keys=keys)
        state['off'].pop(first,None)
        state.get('recall',{}).pop(first,None)
        if first in state.get('keepDone',[]):state['keepDone'].remove(first)
    batch = dict(id=uid(),actor=actor,revision=current['revision']+1,format=4,
                 date=datetime.now().isoformat(timespec='seconds'),steps=[])
    count = 0
    auto = actor=='codex' and any(not o['op'].startswith('note_') for o in operations)
    for raw in operations:
        o=dict(raw)
        completion = auto and o['op']=='note_update' and o.get('done') is True and set(o)<= {'op','noteId','done'}
        if o['op'] in ('note_add','note_update'):
            previous=next((n for n in p.get('notes',[]) if n['id']==o.get('noteId')),None)
            if o.get('again') and previous:o['priorText']=previous['text']
            if 'text' in o or 'time' in o or o.get('done') is False:o['updated']=uid()
            if actor=='codex' and o.get('done') is True:
                o.update(batch=batch['id'])
            if actor=='codex' and previous and previous['done'] and o.get('done') is True:
                raise ValueError('这条批注已处理，请勿重复标记。')
        if actor=='codex' and o['op'] in ('protect','decision'):
            raise ValueError('仅用户可以调整片段保护或批注确认状态。')
        if o['op']=='delete_audio_range':
            from timeline import audio_range
            kind,_,start,end=audio_range(p,o,get)
            o.update(track=kind,start=start,end=end)
        if o['op'] in ('portrait','replace_clip','detach_audio','merge') and any(c.get('protected') for c in p['clips']):
            from timeline import guard
            guard(p,o)
        units = describe(p,o,get)
        if not units and o['op']=='set_clip':
            continue
        for u in units:
            u['index'] = count
            if not completion:
                count += 1
        step = dict(op=o,key=uid(),units=units,completion=completion)
        if actor=='manual' and o.get('reviewStatus') and o['op']=='note_update':
            if not previous or not previous['done']:raise ValueError('这条批注尚未处理')
            step['approval']=True
        if not o['op'].startswith('note_'):
            step['span']=screening.span(p,o)
        execute(p,state['keys'],step,(),get,change,True)
        batch['steps'].append(step)
    if not count:
        for step in batch['steps']:
            step['completion'] = False
            for unit in step['units']:
                unit['index'] = count
                count += 1
    batch['count'] = count
    screening.attach(batch,current)
    if count or batch['steps']:
        log['batches'][batch['id']] = batch
        state['batches'].append(batch['id'])
    return state


def push(h, state):
    log = h.get('review')
    if not log:
        return
    log['states'] = (log['states'][:len(h['undo'])+1]+[state])[-61:]
    used = [s for s in log['states'] if s]
    log['batches'] = {i:log['batches'][i] for i in {k for s in used for k in s['batches']}}
    log['bases'] = {i:log['bases'][i] for i in {s['base'] for s in used}}


def select(h, p, updates, get, change, check):
    log = h.get('review')
    state = deepcopy(active(h))
    if not state or not isinstance(updates,dict) or not updates:
        raise ValueError('请先选择要调整的记录')
    old, keys = replay(log,state,get,change,check)
    if dict(old,revision=p['revision'])!=p or keys!=state['keys']:
        raise ValueError('记录和当前工程不一致，请用普通撤销还原。')
    for bid, indices in updates.items():
        if bid not in state['batches'] or not isinstance(indices,list):
            raise ValueError('找不到这组修改，请重新打开已处理批注')
        if log['batches'][bid]['actor']!='codex':
            raise ValueError('只能在批注中调整 Codex 的修改')
        count = log['batches'][bid]['count']
        if any(type(i)!=int or not 0<=i<count for i in indices):
            raise ValueError('选项已改变，请重新打开已处理批注')
        # Explicitly opting out of a change is not a request to resend this opinion.
        # Leave old undo states untouched so historical partial selections still replay.
        if bid not in state.setdefault('keepDone',[]):
            state['keepDone'].append(bid)
        if len(set(indices))==count and len(state['off'].get(bid,[]))<count:
            state.setdefault('recall',{})[bid] = state['off'].get(bid,[])
        if indices:
            state['off'][bid] = sorted(set(indices))
        else:
            state['off'].pop(bid,None)
    if state['off']==active(h)['off']:
        raise ValueError('选择没有变化')
    result,state['keys'] = replay(log,state,get,change,check)
    from screening import can_keep
    can_keep(p,result,keys,state['keys'])
    result['revision'] = p['revision']
    return result,state


def latest(h):
    state = active(h)
    if state:
        for bid in reversed(state['batches']):
            batch = h['review']['batches'][bid]
            if batch['actor']=='codex' and batch['count']:
                return dict(id=bid,count=batch['count'],off=state['off'].get(bid,[]),
                            restore=state.get('recall',{}).get(bid,[]),revision=batch['revision'])


def listing(h,p,get=None,change=None):
    """Only expose Codex work. Manual steps remain in the private replay chain."""
    state=active(h)
    if not state:
        return dict(batches=[])
    log=h['review']
    snapshots=h['undo']+[p]
    versions=log['states']
    prior={}
    for i,v in enumerate(versions[1:len(snapshots)],1):
        if v and v['batches'] and v['batches'][-1] not in (versions[i-1] or {}).get('batches',[]):
            prior[v['batches'][-1]]=snapshots[i-1]
    rows=[]
    for bid in reversed(state['batches']):
        batch=log['batches'][bid]
        if batch['actor']!='codex':
            continue
        before=prior.get(bid)
        # Older records need the exact state preceding each operation, not a later frame.
        cursor=deepcopy(before) if before and get and change and batch.get('format',0)<4 else None
        original={n['id']:n for n in (before or {}).get('notes',[])}
        units=[]
        targets={}
        for step in batch['steps']:
            o=step['op']
            visible=not o['op'].startswith('note_') and o['op'] not in ('decision','protect')
            details=step['units']
            at=step.get('span')
            if cursor is not None:
                try:
                    if visible:
                        import screening
                        rich=describe(cursor,o,get)
                        if len(rich)==len(details):details=rich
                        at=screening.span(cursor,o)
                    change(cursor,dict(o),get)
                    if o['op']=='note_add':cursor['notes'][-1]['id']=step['note']
                except (KeyError,TypeError,ValueError,IndexError,OSError):
                    cursor=None
            if not visible:
                continue
            for u,desc in zip(step['units'],details):
                units.append(dict(index=u['index'],title=desc['title'],detail=desc['detail'],
                                  time=at[0] if at else None,end=at[1] if at else None))
                if o.get('noteId'):
                    targets.setdefault(o['noteId'],[]).append(u['index'])
        if not units:
            continue
        all_ids=[u['index'] for u in units]
        opinions=[]
        completed=[s for s in batch['steps'] if s['op']['op']=='note_update' and s['op'].get('done')]
        for step in completed:
            note_id=step['op']['noteId']
            n=step.get('opinion') or original.get(note_id)
            linked=targets.get(note_id) or step.get('linked')
            inferred=bool(step.get('inferred'))
            if linked is None:
                # Unattributed legacy batches with multiple opinions share the batch.
                linked=all_ids
                inferred=len(completed)>1
            if not n and step.get('completion') and step['units']:
                # Pre-snapshot logs may only have the short label from the old display.
                label=step['units'][0].get('detail','').partition('　')[2]
                if label:n=dict(id=note_id,text=label,excerpt=True)
            if n and linked:
                item={k:n[k] for k in ('id','text','time','end','whole','mark','detached','clip','excerpt') if k in n}
                item.update(indices=[i for i in linked if i in all_ids],inferred=inferred)
                opinions.append(item)
        rows.append(dict(id=bid,date=batch.get('date',''),actor='codex',revision=batch['revision'],
                         hasPreview=bool(before and before['clips'] and any(u['time'] is not None for u in units)),
                         units=units,off=state['off'].get(bid,[]),opinions=opinions))
    return dict(batches=rows)
