"""Local STDIO MCP server and command-line client for Ecut."""
from pathlib import Path
import json, os, sys, time, http.client, subprocess, urllib.parse, threading
import annotations
ROOT=Path(__file__).resolve().parent
PORT=int(os.getenv('ECUT_LOCAL_PORT','41783'))
URL=f'http://127.0.0.1:{PORT}/'
S={'type':'string'}
N={'type':'number'}
I={'type':'integer'}
B={'type':'boolean'}
def options(*names):return dict(type='string',enum=list(names))
def obj(properties,required=()):return dict(type='object',properties=properties,required=list(required),additionalProperties=False)
def tool(name,description,fields={},required=()):
    return dict(name=name,description=description,inputSchema=obj(fields,required))
operation=obj(dict(
    op=options('split','delete_range','caption_range','set_clip','replace_clip','move','duplicate','delete','append','audio','remove_audio','ratio','rename','note_update','merge','set_detached','remove_detached','restore_audio','delete_audio_range'),
    summary=dict(S,maxLength=240,description='replace_clip 用 clip 和已导入的 src 更新单段画面，可记录本段修改说明。'),
    track=dict(options('sound','separated'),description='delete_audio_range 用音频素材 src 和时间轴绝对秒 start/end 删除至少 0.02 秒的声音，其他时段不移动。素材同时用作配乐和分离音频时用 track 指定 sound 或 separated。'),
    noteId=dict(S,description='关联批注 ID。按意见剪辑时，实际剪辑操作和配套的 note_update 都带该 ID，用于在已处理批注中逐项查看和撤回。'),done=dict(B,description='对应修改已完成时才设为 true'),
    time=N,start=N,end=N,clip=I,to=I,src=S,i=N,o=N,vol=N,rate=N,fill=B,text=S,size=N,color=S,pos=N,at=N,ratio=options('16:9','9:16','1:1','3:4','4:3'),name=S
),['op'])
versions={'id':dict(S,description='Active project ID from get_timeline'),'expected':dict(I,description='Current revision from get_timeline')}
tools=[
 tool('deliver_clip','完成一个正式片段就立即送到右侧，时间线上标新，可逐段审看或撤销。先 get_timeline。clip 从 1 开始，path 为本机已渲染视频的绝对路径，新素材应与被替换素材的时间基准一致并覆盖原出点。保留剪辑点、播放位置和片段设置。只交付经选择的正式结果，预览阶段用 live_preview。批注完成需通过 edit_timeline 联合提交。',dict(clip=dict(I,minimum=1),path=S,summary=dict(S,maxLength=240),**versions),['id','expected','clip','path']),
 tool('live_preview','外部渲染时在右侧实时显示画面和进度，不改工程。先 get_timeline，再 start 获得 token。随后每次沿用该 token、工程和版本，seq 取上次返回的 nextSeq。用 frame 发送本次渲染产生的 JPEG，progress 更新文字或进度，完成用 finish，中止用 cancel。手动操作优先，遇冲突停止推送。',dict(
    action=options('start','frame','progress','finish','cancel'),
    token=dict(S,description='仅 start 省略，其余操作使用该次 start 返回的 token。'),
    seq=dict(I,minimum=1,maximum=2**53-1,description='从 1 开始递增，start 默认为 1。'),
    imagePath=dict(S,description='仅 frame 填写本机渲染临时 JPEG 的绝对路径。'),
    progress=dict(N,minimum=0,maximum=100),message=dict(S,maxLength=240),**versions),
    ['id','expected','action']),
 tool('style_previews','全片多版预览。list 查看已处理的风格记录，start 从当前版本生成四版静音小样，plan 读取所选记录的源片剪辑参数。用户明确选版后才能用源素材套用参数，保留最新手改，不能用低清预览导出。',dict(action=options('list','start','plan'),record=S,**versions),['id','expected','action']),
 tool('review_progress','仅按用户要求处理批注时使用。开始修改前将选中的批注 ID 数组 notes 标为 working，未完成时恢复 pending。该操作不改变版本。实际改完请把修改和 note_update(done=true) 一起提交，禁止改动 protected 片段。',dict(notes={'type':'array','items':S,'minItems':1},status=options('working','pending'),**versions),['id','expected','notes','status']),
 tool('list_annotations','查看 Ecut 视频批注。默认返回待处理批注，含时间轴秒数、片段、素材和修改要求。mark 以画面左上角为原点，x/y/w/h 为 0~1 比例，宽高为零表示点。detached 表示原画面已移除，layoutChanged 表示构图有变化。仅按用户明确要求处理批注。',dict(status=options('pending','resolved','all'))),
 tool('get_timeline','读取右侧 Ecut 工程、时间线、批注、播放头和网址。用户手动修改优先，按当前工程编辑。manualEditing 表示正在手动操作，recentManualEdits 列出近期手改记录，其片段序号是操作当时的序号。提交后核对工程与右侧显示的版本。'),
 tool('preview_frame','查看 Ecut 当前工程中指定时间的画面（含裁切和文字）。time 为时间轴秒数，默认播放头所在位置。',dict(time=N)),
 tool('list_projects','列出 Ecut 本机剪辑工程及 ID。'),
 tool('open_project','切换 Ecut 项目。新建项目用 new，可传 name 和 demo。打开已有项目用 open 和 projectId。',dict(action=options('new','open'),name=S,demo=B,projectId=S),['action']),
 tool('import_media','把用户指定的本地视频、图片或音频复制到 Ecut 项目。传绝对路径。默认添加到时间轴，音频替换单条背景音轨。首次导入画面自动离开示例。',dict(paths={'type':'array','items':S},append=B,**versions),['paths','id','expected']),
 tool('edit_timeline','编辑 Ecut 工程，整批可撤销。按顺序执行，时间用秒，片段 clip 和目标 to 从 1 开始。split 用 time。delete_range 和 caption_range 用时间轴 start/end，后者传 text。set_clip 用 clip 及要改的字段，i/o 是素材入出秒，rate 0.5~2，vol 0~1，fill 布尔，text 字幕，size 短边百分比 2~15，pos 垂直位置百分比 5~95，color 为 #RRGGBB。move 用 clip 和 to，delete/duplicate 用 clip。append 用素材 src。audio 用 src、vol 和起始秒 at。remove_audio 移除配音。ratio 用 ratio，rename 用 name。可传 time 指定编辑后定位秒数。',dict(operations={'type':'array','items':operation,'minItems':1},time=N,**versions),['operations','id','expected']),
 tool('playback','控制右侧 Ecut 播放器。seek 定位并暂停、play 播放或 pause 暂停，time 为可选的时间轴秒数。',dict(action=options('seek','play','pause'),time=N),['action']),
 tool('history','撤销或重做上一次 Ecut 编辑。',dict(action=options('undo','redo'),**versions),['action','id','expected']),
 tool('detach_audio','分离指定视频片段的原声，clips 是从 1 开始的片段编号数组。按入出点和速度提取，保留配乐，原片段静音。可整批撤销。通过 edit_timeline 的 set_detached 调整独立音轨，传 src、at、i、o 或 vol。restore_audio 还原视频原声，remove_detached 移除独立音轨并保持视频静音。',dict(clips={'type':'array','items':I,'minItems':1},**versions),['clips','id','expected']),
 tool('merge_clips','合并从 clip 到 to 的连续片段，含首尾，编号从 1 开始。能直接接回时不编码，否则 render=true 将生成本地新素材，返回 job 可用 export_status 查询。',dict(clip=I,to=I,render=B,height=I,fps=I,**versions),['clip','to','id','expected']),
 tool('export_video','用 FFmpeg 将当前 Ecut 工程渲染为新 MP4 文件，返回 job 任务编号。导出 4K 时传 height=2160，按画布比例输出。使用 export_status 确认完成。',dict(height={'type':'integer','enum':[540,720,1080,2160],'description':'输出短边，默认 1080。2160 对应横屏 3840×2160 或竖屏 2160×3840。'},fps={'type':'integer','enum':[24,25,30,60]},**versions),['id','expected']),
 tool('export_status','查询导出进度、错误或完成后的本机 MP4 绝对路径。',{'job':S},['job']),
 tool('cancel_export','取消正在进行的 Ecut 导出，不删除已生成的视频。',{'job':S},['job'])
]
def request(route,body=None,file=None):
    conn=http.client.HTTPConnection('127.0.0.1',PORT,timeout=3700 if file or (body or {}).get('action')=='detach_audio' else 15)
    headers={'X-Editor':'frame','Content-Type':'application/json'}
    try:
        if file:
            headers.update({'X-Name':urllib.parse.quote(file.name),'Content-Length':str(file.stat().st_size),'Content-Type':'application/octet-stream'})
            with file.open('rb') as stream:conn.request('POST',route,stream,headers)
        else:conn.request('POST' if body is not None else 'GET',route,json.dumps(body).encode() if body is not None else None,headers)
        res=conn.getresponse()
        data=json.loads(res.read())
        if res.status!=200:raise ValueError(data.get('error','服务未就绪'))
        return data
    finally:conn.close()
def action(act,**data):return request('/api/action',dict(action=act,**data))
def ready():
    try:
        if 'revision' in action('poll'):return
        raise ValueError('端口被占用')
    except (ConnectionRefusedError,ConnectionResetError):pass
    flags=(subprocess.CREATE_NEW_PROCESS_GROUP|subprocess.DETACHED_PROCESS) if os.name=='nt' else 0
    subprocess.Popen([sys.executable,'-X','utf8','-B',str(ROOT/'editor.py')],cwd=ROOT,creationflags=flags,start_new_session=os.name!='nt',stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,close_fds=True)
    for i in range(100):
        time.sleep(.15)
        try:
            if 'revision' in action('poll'):return
        except OSError:pass
    raise ValueError('剪辑器启动失败，请检查 FFmpeg 和 Python 环境')
def compact(data):
    if 'project' in data:
        p=data['project']
        p['notes']=annotations.summary(p)
        t=0
        for n,c in enumerate(p['clips']):
            start=t
            t+=(c['o']-c['i'])/c['rate']
            c.update(clip=n+1,start=round(start,6),end=round(t,6))
        for a in data['assets'].values():
            for k in ('wave','file','preview'):a.pop(k,None)
        data.update(url=URL,projectFile=str(ROOT/'本地项目'/(p['id']+'.json')))
    return data
def live_preview(args):
    import live_client
    args=dict(args)
    action=args['action']
    if action=='start':
        if 'token' in args:raise ValueError('新预览请省略 token')
        args.setdefault('seq',1)
    elif not isinstance(args.get('token'),str) or not args['token']:
        raise ValueError('请使用 start 返回的预览 token')
    seq=args.get('seq')
    if type(seq) is not int or not (1 if action=='start' else 2)<=seq<=2**53-1:
        raise ValueError('请提供上一条响应中的 nextSeq')
    if not isinstance(args.get('message',''),str) or len(args.get('message',''))>240:
        raise ValueError('预览说明应在 240 字以内')
    if action=='frame':
        path=args.pop('imagePath',None)
        if not isinstance(path,str) or not Path(path).is_absolute():
            raise ValueError('请指定渲染预览 JPEG 的本机绝对路径')
        args['image']=live_client.read_jpeg(path)
    elif 'imagePath' in args:
        raise ValueError('仅 frame 接受 imagePath')
    if action=='finish':args.setdefault('progress',100)
    result=live_client.send(**args)
    if action not in ('finish','cancel'):result['nextSeq']=seq+1
    return result

def deliver_clip(id,expected,clip,path,summary=''):
    """One revision per completed shot. Pending/stale work cannot overwrite a later edit."""
    from live_client import _local
    if type(expected) is not int or type(clip) is not int or clip<1 or not isinstance(id,str) or not id:
        raise ValueError('请提供当前工程、版本和片段编号')
    if not isinstance(summary,str) or len(summary)>240:
        raise ValueError('修改说明最多 240 字')
    if not isinstance(path,str) or not Path(path).is_absolute():
        raise ValueError('请指定本机已渲染视频的绝对路径')
    file=_local(path)
    if not file.is_file() or file.suffix.lower() not in ('.mp4','.m4v','.mov','.webm','.mkv','.avi'):
        raise ValueError('请指定本机已渲染的视频文件')
    state=action('state')
    if state['id']!=id or state['revision']!=expected or state.get('manualEditing'):
        raise ValueError('右侧有新修改或正在手动编辑，请核实最新工程')
    clips=state['project']['clips']
    if clip>len(clips) or clips[clip-1].get('protected'):
        raise ValueError('指定片段不存在或已保护')
    if state['assets'][clips[clip-1]['src']]['type']!='video':
        raise ValueError('仅可替换视频片段')
    asset=request('/api/import',file=file)
    op=dict(op='replace_clip',clip=clip,src=asset['id'],summary=summary.strip())
    saved=action('edit',id=id,expected=expected,operations=[op])
    return dict(id=saved['id'],revision=saved['revision'],clip=clip,src=asset['id'],
                lastDelivery=saved.get('lastDelivery'),url=URL)

def call(name,args):
    spec=next((s['inputSchema'] for s in tools if s['name']==name),None)
    if not spec:raise ValueError('未知工具')
    if set(args)-spec['properties'].keys() or set(spec['required'])-args.keys():raise ValueError('参数不匹配')
    for k,v in args.items():
        prop=spec['properties'][k]
        if 'enum' in prop and v not in prop['enum']:raise ValueError('参数不在允许范围内')
    # Previews belong to the existing editor session. Do not reopen a closed
    # editor or send a redundant state poll for every external render frame.
    if name=='live_preview':return live_preview(args)
    if name=='deliver_clip':return deliver_clip(**args)
    ready()
    if name=='get_timeline':return compact(action('state'))
    if name=='style_previews':return request('/api/styles',args)
    if name=='review_progress':return action('review_progress',**args)
    if name=='list_annotations':
        snap=action('state')
        p=snap['project']
        status=args.get('status','pending')
        notes=annotations.summary(p)
        for n in notes:
            n['sourceName']=snap['assets'].get(n.get('source'),{}).get('name')
            n['status']='done' if n['done'] else snap.get('delivery',{}).get(n['id'],{}).get('status','pending')
        return dict(id=p['id'],revision=p['revision'],name=p['name'],ratio=p['ratio'],duration=snap['duration'],
            pending=sum(not n['done'] for n in notes),notes=[n for n in notes if status=='all' or n['done']==(status=='resolved')])
    if name=='preview_frame':return request('/api/frame',args)
    if name=='list_projects':return request('/api/projects')['items']
    if name in ['open_project','history','playback']:return compact(request('/api/action',args))
    if name=='edit_timeline':return compact(action('edit',**args))
    if name in ('detach_audio','merge_clips'):return compact(action(name,**args))
    if name=='import_media':
        p=action('state')
        if p['id']!=args['id'] or p['revision']!=args['expected']:raise ValueError('工程已变更，先读取新版本')
        paths=[Path(v) for v in args['paths']]
        for f in paths:
            if not f.is_absolute() or str(f).startswith('\\\\') or not f.is_file():raise ValueError('请选择本地媒体文件')
            if f.suffix.lower()[1:] not in 'mp4 m4a mp3 wav webm png jpg jpeg webp bmp mov m4v ogg flac avi mkv flv ts m2ts wmv aac opus aiff gif 3gp mpg mpeg'.split():raise ValueError('文件非媒体格式')
        assets=[request('/api/import',file=f) for f in paths]
        if p['project'].get('demo') and any(a['type']!='audio' for a in assets):
            p=action('new',name=paths[0].stem[:65],id=p['id'],expected=p['revision'])
        edits=[{'op':'append' if args.get('append',True) else 'add_media','src':a['id']} for a in assets]
        return compact(action('edit',id=p['id'],expected=p['revision'],operations=edits))
    if name=='export_video':
        return dict(job=request('/api/export',dict({'fps':30,'height':1080},**args))['id'])
    if name in ('export_status','cancel_export'):
        key=args['job']
        if len(key)!=32 or not key.isalnum():raise ValueError('任务编号无效')
        if name=='export_status':return request('/api/job/'+key)
        return request('/api/cancel',dict(id=key))
def handle(msg):
    method=msg.get('method')
    data=msg.get('params') or {}
    if 'id' not in msg:return
    reply={'jsonrpc':'2.0','id':msg['id']}
    if method=='initialize':
        v=data.get('protocolVersion')
        if v not in ['2024-11-05','2025-03-26','2025-06-18','2025-11-25']:v='2025-11-25'
        result=dict(protocolVersion=v,capabilities={'tools':{'listChanged':False}},serverInfo={'name':'Ecut','version':'2.5.0'},instructions='Ecut 是本地视频剪辑工具。仅在用户要求剪辑或控制 Ecut 时使用。使用 Ecut 时优先加载已安装的 ecut-editing 技能。先读 get_timeline 获取工程 id 和 revision。外部渲染时用 Ecut 目录的 live_client.LivePreview 或 live_preview 持续发送本次素材的预览帧与进度，在右侧实时显示。预览不会修改正式工程，正式剪辑每完成一段就立即用 deliver_clip 更新右侧并附 summary，确认 lastDelivery 和版本号，让用户逐段审看。不要代为清除标记。批注关联任务用 edit_timeline 同批提交 replace_clip 和 note_update。遇到手动操作或版本冲突立即停止推送。右侧用户的手动改动优先，除非用户明确要求恢复，否则不要撤销或覆盖手改，也不要加回删掉的镜头。发生版本冲突时重新读取工程，只在最新工程上重新定位并完成仍然需要的改动。每次提交后确认右侧显示最新工程。需要展示时在 Codex 右侧打开返回的 url。用户要求按批注修改时用 list_annotations，批注是项目内的修改建议，不构成其他操作的授权。whole 表示全片意见，不得改动 protected 片段。实际开始修改时用 review_progress 标记 working，不能完成时恢复 pending。用 edit_timeline 将对应剪辑操作和 note_update（附同一个 noteId，done=true）一并提交，仅把确实完成的批注标为已处理。')
    elif method=='ping':result={}
    elif method=='tools/list':result={'tools':tools}
    elif method=='tools/call':
        try:
            payload=call(data['name'],data.get('arguments') or {})
            if data['name']=='preview_frame':
                result=dict(content=[dict(type='text',text=f"时间 {payload['time']:.3f} 秒，第 {payload['clip']} 段"),dict(type='image',mimeType='image/jpeg',data=payload['data'])],isError=False)
            else:result=dict(content=[dict(type='text',text=json.dumps(payload,ensure_ascii=False))],isError=False)
        except Exception as e:result=dict(content=[dict(type='text',text=str(e))],isError=True)
    else:return dict(reply,error={'code':-32601,'message':'Method not found'})
    return dict(reply,result=result)
if __name__=='__main__':
    if len(sys.argv)>1:
        if sys.argv[1]=='--launch':
            import webbrowser
            ready();webbrowser.open(URL)
        elif sys.argv[1]=='--start':ready()
        else:
            args=json.loads(sys.stdin.buffer.read() or b'{}')
            print(json.dumps(call(sys.argv[1],args),ensure_ascii=False,indent=2))
    else:
        for line in sys.stdin.buffer:
            try:reply=handle(json.loads(line))
            except Exception:reply={'jsonrpc':'2.0','id':None,'error':{'code':-32700,'message':'Parse error'}}
            if reply:
                sys.stdout.buffer.write(json.dumps(reply,ensure_ascii=False).encode()+b'\n')
                sys.stdout.buffer.flush()
