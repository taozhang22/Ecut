"""Read-only comparison snapshots, annotation links and local delivery receipts."""
from copy import deepcopy
import time


def duration(clip):
    return (clip['o'] - clip['i']) / clip['rate']


def visual(p):
    # A protection flag or an opinion is not a new cut of the movie.
    return (p['ratio'], [{k:v for k,v in c.items() if k!='protected'} for c in p['clips']],
            p.get('sound'), p.get('separated') or [])


def span(p, op):
    clips = p['clips']
    def start(i):
        return sum(map(duration,clips[:i]))
    total = start(len(clips))
    kind = op['op']
    if kind in ('delete_range','caption_range','delete_audio_range'):
        return [op['start'], op['end']]
    if 'clip' in op:
        i = int(op['clip'])-1
        return [start(i),start(int(op['to']) if kind=='merge' else i+1)]
    if kind in ('append','insert_favorite'):
        return [total,total]
    if kind in ('audio','remove_audio','set_detached','remove_detached','restore_audio'):
        s = next((s for s in p.get('separated',[]) if s['src']==op.get('src')),None)
        t = op.get('at',(s or p.get('sound') or {}).get('at',0))
        return [t,t+((s['o']-s['i']) if s else max(0,total-t))]
    if kind=='split':
        return [op['time'],op['time']]
    return [0,total]


def related(note, step):
    if note.get('whole') or step['op']['op'] in ('ratio','audio','remove_audio'):
        return True
    left, right = step['span']
    t = note['time']
    if right-left<1e-6:
        return abs(t-left)<.05 or t<=left<=(note.get('end') or t)
    if note.get('end') is not None:
        return t<right-1e-6 and note['end']>left+1e-6
    return left-1e-6<=t<right-1e-6


def attach(batch, project):
    edits = [s for s in batch['steps'] if not s['op']['op'].startswith('note_')]
    completed = [s for s in batch['steps'] if s['op']['op']=='note_update' and s['op'].get('done')]
    for step in batch['steps']:
        if step not in completed or batch['actor']!='codex':
            continue
        note=next((n for n in project.get('notes',[]) if n['id']==step['op']['noteId']),None)
        if note:
            step['opinion']=deepcopy({k:note[k] for k in ('id','text','time','end','whole','mark','detached','clip') if k in note})
        direct = [s for s in edits if note and s['op'].get('noteId')==note['id']]
        free = [s for s in edits if not s['op'].get('noteId')]
        linked = direct or [s for s in free if note and related(note,s)]
        if len(completed)==1 and not direct:
            linked=free
        if not direct and note and not note.get('whole') and len(linked)>1:
            local=[s for s in linked if s['op']['op'] not in ('ratio','audio','remove_audio')]
            if local:linked=local
        step['linked'] = [u['index'] for s in linked for u in s['units']]
        if linked and not direct and len(completed)>1:
            step['inferred']=True


def versions(h,p):
    """Only presentation changes create a comparison. Never undo or switch projects."""
    snapshots = h['undo'] + [p]
    states = h.get('review',{}).get('states') or [None]*len(snapshots)
    result = []
    for i in range(len(snapshots)-1,0,-1):
        before,after = snapshots[i-1:i+1]
        if not before['clips'] or visual(before)==visual(after):
            continue
        # IDs also let an expanded Codex item point at its own original cut.
        bids = (states[i] or {}).get('batches',[])
        new = bids and bids[-1] not in (states[i-1] or {}).get('batches',[])
        key = bids[-1] if new else 'snapshot-'+str(before['revision'])
        result.append((key,before))
    return result


def media_snapshot(p,get):
    # A/B needs only the presentation, never old messages or library entries.
    keys=list(dict.fromkeys([c['src'] for c in p['clips']]+[s['src'] for s in p.get('separated',[])]+
                            ([p['sound']['src']] if p.get('sound') else [])))
    assets={k:{a:b for a,b in get(k).items() if a not in ('wave','file','preview','merged')} for k in keys}
    project={k:p[k] for k in ('id','name','clips','ratio','sound','revision','separated','demo') if k in p}
    project.update(assets=keys,notes=[])
    return dict(project=project,assets=assets)


def guide(h,p,get,batch_id=None):
    choices=versions(h,p)
    if not choices:
        return dict(versions=[],previous=None)
    key,prev=next((c for c in choices if c[0]==batch_id),choices[0])
    try:
        old=media_snapshot(prev,get)
    except (KeyError,ValueError,OSError):
        old=None
    return dict(versions=[dict(id=k,before=v['revision']) for k,v in choices],
                previous=old,batch=key,revision=prev['revision'])


def can_keep(current, result, keys, newkeys):
    for i,c in enumerate(current['clips']):
        if c.get('protected'):
            if i>=len(keys) or keys[i] not in newkeys or result['clips'][newkeys.index(keys[i])]!=c or result['ratio']!=current['ratio']:
                raise ValueError('这项修改会改变受保护的片段。请先在片段设置中解除保护。')


class Delivery:
    """Receipts stay out of project history. Appending a receipt never invalidates a queued revision."""
    def __init__(self,timeline):
        self.timeline=timeline
        self.path=timeline.data/'.review-delivery.json'
        try:
            self.data=timeline.read(self.path)
        except (OSError,ValueError):
            self.data={}
        self.serial=0

    def mark(self,project,notes,status):
        with self.timeline.lock:
            now=int(time.time())
            store=self.data.setdefault(project['id'],{})
            for n in notes:
                store[n['id']]=dict(text=n['text'],stamp=n.get('updated',''),status=status,at=now,
                                     revision=project['revision'])
            self.serial+=1
            if hasattr(self.timeline,'notify_views'):self.timeline.notify_views()
            try:
                self.timeline.write(self.path,self.data)
            except OSError:
                return False
            return True

    def read(self,p):
        result={}
        for n in p.get('notes',[]):
            r=self.data.get(p['id'],{}).get(n['id'])
            if not n['done'] and r and r['revision']<=p['revision'] and n.get('updated','')==r['stamp'] and n['text']==r['text']:
                result[n['id']]={k:r[k] for k in ('status','at','revision')}
        return result
