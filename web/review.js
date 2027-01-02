'use strict';
// Review marks are DOM overlays only. Never draw them into the subtitle canvas.
const review=(()=>{
 let hasChanges=false,opened=false,notes=[],filter='all',chosen='',draft=null,stroke=null,previous='',submitting=false;
 // A clip comment is a regular range annotation with both edges on the same clip.
 // Keep full-precision edit times. Never infer the range from the playhead or a displayed timecode.
 let scope=null,ranges=[],intent='frame';
 const parked=[];
 const draftsByProject=new Map();
 const hasWork=()=>!!(draft&&(draft.id||draft.mark||draft.stale||$('noteText').value.trim()||draft.end!=null&&!draft.auto));
 function leave(){
  // park() needs the old project's clip list and note identities.
  park();
  if(parked.length)draftsByProject.set(P.id,parked.splice(0))
 }
 function editing(){
  return opened&&(!!stroke||submitting||sending||dictation.active||
   hasWork()&&$('reviewComposer').contains(document.activeElement))
 }
 function adjust(show){
  $('noteModes').hidden=!show;
  $('noteAdjust').setAttribute('aria-expanded',String(show))
 }
 function park(cycle=false){
  if(hasWork()){
   const item={draft,scope,text:$('noteText').value,version:JSON.stringify(P.clips),original:find(draft.id)};
   if(cycle)parked.unshift(item);else parked.push(item)
  }
  draft=null;stroke=null;$('noteText').value='';warn();adjust(false)
 }
 function resume(){
  if(!parked.length||busy||submitting||sending)return;
  const item=parked.pop();
  pause();park(true);draft=item.draft;$('noteText').value=item.text;
  if(item.version!==JSON.stringify(P.clips)||draft.id&&JSON.stringify(item.original)!==JSON.stringify(find(draft.id))){
   draft.id=null;draft.stale=true;warn('原位置或批注已变更，请重新定位后另存。')
  }
  intent=item.scope===null&&!draft.auto?'frame':'timeline';
  setScope(draft.stale?null:item.scope);
  if(!draft.stale&&!draft.detached)seek(draft.time);
  focusInput()
 }
 function target(i=null,group=null){
  const range=group?{time:ranges[group[0]].time,end:ranges[group.at(-1)].end}:ranges[i];
  const same=draft&&!draft.detached&&!draft.stale&&scope===i&&
   (range?draft.time===range.time&&draft.end===range.end:draft.end==null&&Math.abs(current-draft.time)<.000001);
  if(same){adjust(false);composer();return}
  park();
  if(group)draft={...range,auto:group.length,mark:null,mediaVersion:JSON.stringify(P.clips)};
  setScope(i)
 }
 function timelineTarget(){
  if(submitting||sending||!selected())return;
  intent='timeline';
  const ids=selectedClips();
  if(ids.at(-1)-ids[0]+1!==ids.length){
   intent='gap';park();setScope(null);
   if(opened)warn('请选择连续片段，或直接点预览画面批注当前帧。');
   return
  }
  if(ids.length>1)target(null,ids);else target(sel)
 }
 function previewTarget(direct=false){
  if(submitting||sending)return;
  const gap=intent==='gap';
  intent='frame';
  // Seeking is also used to set a custom end time. Only an explicit mark retargets that draft.
  if(direct||gap||!hasWork()&&(scope!==null||draft))target()
 }
 function openComposer(){
  if(!draft&&intent!=='frame'&&selected()){
   const ids=selectedClips();
   if(ids.at(-1)-ids[0]+1!==ids.length)return toast('批注范围须连续，请用 Shift 连选片段');
   timelineTarget()
  }
  toggle(true);if(opened)focusInput()
 }
 const scopedNotes=()=>scope===null?notes:ranges[scope].notes;
 function indexClips(){
  let end=0;
  ranges=P.clips.map(c=>{const time=end;end+=len(c);return {time,end,notes:[]}});
  for(const n of notes){
   const r=ranges[n.clip-1];
   if(!n.detached&&r&&n.end!=null&&Math.abs(n.time-r.time)<1e-6&&Math.abs(n.end-r.end)<1e-6)r.notes.push(n)
  }
 }
 function clipBadge(i,width){
  const items=ranges[i]?.notes||[],count=items.length;
  if(width<62||!count)return '';
  const done=count&&items.every(n=>n.done);
  const title='第 '+(i+1)+' 段 · '+count+' 条批注'+(done?'，已全部处理':'');
  const label=count>99?'99+':count;
  return '<button class="clipComment'+(count?' hasNotes':'')+(done?' resolved':'')+'" title="'+title+'" aria-label="'+title+'" aria-controls="reviewPanel">'+
   icon(count?'MessageSquareText':'MessageSquarePlus',14)+label+'</button>'
 }
 function setScope(i){
  scope=i;filter='all';chosen='';$('noteList').scrollTop=0;
  if(opened){composer();list();clock()}
 }
 function followSelection(){
  if(scope!==null&&!draft&&scope!==sel)setScope(sel)
 }
 function allowSwitch(){
  if(!hasWork())return true;
  if(!opened)toggle(true);
  warn('请先保存或取消当前批注，再切换范围。');focusInput();return false
 }
 function comment(i){
  if(!P?.clips[i]||busy||drag||scrub||sending||submitting)return;
  intent='timeline';target(i);
  pause();lastPress=null;
  if(sel!==i)seek(first(i));
  if(!opened)toggle(true);
  $('reviewPanel').scrollTop=0;focusInput()
 }
 const pending=()=>notes.filter(n=>!n.done);
 let destination=null,sending=false,receipt=null,serverInfo=null;
 // Keep an explicitly chosen room for this tab. On a new Codex session do not
 // silently route the user's edits to a conversation saved by a previous launch.
 function resolveTarget(info){
  serverInfo=info;
  const choice=info.session&&sessionStorage.getItem('ecut.destination.'+info.session);
  const useSession=!!info.session&&(!info.thread||choice!==info.thread);
  return {...info,thread:useSession?info.session:info.thread,useSession}
 }
 const codex=(action,args={})=>request('/api/codex',{action,...args});
 function sendState(){
  const count=pending().length,text=$('noteText').value.trim();
  const finished=draft?.id&&find(draft.id)?.done;
  const unsaved=hasWork();
  const ready=unsaved?text&&!finished&&!draft.stale:count>0;
  const sent=receipt&&receipt.id===P?.id&&receipt.rev===P?.revision&&receipt.thread===destination?.thread&&!unsaved;
  const recent=sent&&Date.now()-receipt.at<20000;
  const hint=$('sendHint'),button=$('sendNotes');
  $('sendLabel').textContent=sending?'正在发送…':recent?'已加入队列':unsaved&&ready?'保存并发送给 Codex':'发送给 Codex';
  button.disabled=sending||submitting||recent;
  $('codexTarget').disabled=sending||submitting;
  hint.classList.toggle('sent',!!sent&&!sending);
  hint.textContent=sending?'正在提交批注':sent?receipt.label:finished?'请先恢复为待处理':draft?.stale?'请先重新定位':
   unsaved&&!text?'请先填写批注':ready?(scope===null?'':'全项目')+'待发送 '+(count+Number(!!unsaved&&!draft.id))+' 条':'暂无待处理批注';
  if(!ready&&!sending&&!sent&&!unsaved)hint.textContent='先填写一条批注';
  if(ready&&!sent&&!sending&&destination?.thread)hint.textContent+=' · '+(destination.useSession?'本次':'指定')+'会话 …'+destination.thread.slice(-6);
  button.title=ready?(destination?.thread?'发到本机会话 …'+destination.thread.slice(-6)+'，':'')+'将全部待处理批注交给 Codex 修改':'点击填写批注，再发送给 Codex';
  $('codexTarget').title='设置 Codex 会话'+(destination?.thread?' · …'+destination.thread.slice(-6):'')
 }
 async function targetInfo(){
  destination=resolveTarget(await codex('info'));sendState();return destination
 }
 async function configure(){
  if(sending||submitting||busy)return;
  try{await targetInfo()}catch{toast('无法连接本机 Ecut 服务，请重启后重试');return}
  if(dialog.open)return;
  modal('接收批注的 Codex 会话',
   (serverInfo.session?field('接收位置',select('roomMode',[['session','本次 Codex 会话 …'+serverInfo.session.slice(-6)],['bound','指定本机会话']],destination.useSession?'session':'bound')):'')+
   field('本机会话 ID 或链接','<input id="codexRoom" autocomplete="off" spellcheck="false" maxlength="120" value="'+esc(serverInfo.thread||'')+'" placeholder="粘贴 Codex 会话 ID">')+
   '<p class="splash">发送时仅提交当前工程的待处理批注。切换目标后请核对会话尾号。</p><div class="danger" id="targetWarning"></div>',
   ()=>{
    const input=$('codexRoom'),apply=$('applyDlg'),warning=$('targetWarning');
    if($('roomMode')?.value==='session'){
     sessionStorage.removeItem('ecut.destination.'+serverInfo.session);
     destination=resolveTarget(serverInfo);receipt=null;sendState();return true
    }
    apply.disabled=true;
    codex('bind',{thread:input.value}).then(info=>{
     if(info.session)sessionStorage.setItem('ecut.destination.'+info.session,info.thread);
     destination=resolveTarget(info);receipt=null;sendState();
     if(apply.isConnected)dialog.close();
     toast(info.available?'已保存接收批注的会话':'会话已保存，未找到 Codex CLI')
    }).catch(e=>{warning.textContent=e.message;apply.disabled=false});
    return false
   },'保存会话');
  const refresh=()=>{$('codexRoom').closest('label').hidden=$('roomMode')?.value==='session';if(!$('codexRoom').closest('label').hidden)$('codexRoom').select()};
  if($('roomMode'))$('roomMode').onchange=refresh;
  refresh()
 }
 async function send(){
  if(busy||sending||submitting||$('sendNotes').disabled)return;
  if(!hasWork()&&!pending().length||hasWork()&&!$('noteText').value.trim()){
   if(!P.clips.length)return toast('请先添加要批注的视频');
   if(filter==='done'){filter='all';list()}
   if(!draft){intent='frame';ensure()}
   buttons();focusInput();warn('请填写修改意见，再点击「保存并发送给 Codex」。');
   return
  }
  if(draft?.id&&find(draft.id)?.done)return toast('这条批注已处理，请先恢复为待处理。');
  if(draft?.stale)return toast('画面已变化，请先重新定位这条批注。');
  if(!destination)try{await targetInfo()}catch{return toast('本机服务暂时不可用，请稍后重试。')}
  if(!destination?.thread)return configure();
  if(!destination.available)return toast('未找到 Codex CLI，请用复制按钮发送待处理清单',5000);
  const room=destination.thread;
  sending=true;sendState();
  try{
   if(draft&&$('noteText').value.trim()&&!await save())return;
   if(!pending().length)return;
   const state=ver();
   const result=await codex('send',{...state,thread:room,useSession:!!destination.useSession,notes:pending().map(n=>n.id)});
   const label=result.count+' 条已加入队列 · …'+room.slice(-6)+(result.warning?'，请打开该会话查看':'');
   receipt={id:state.id,rev:state.expected,label,thread:room,at:Date.now()};
   setTimeout(sendState,20100);
   toast(result.warning?'已加入队列，请打开对应的 Codex 会话查看':result.count+' 条批注已加入 Codex 队列',4200)
  }catch(e){
   warn(e.message);toast(e.message,6000);targetInfo().catch(()=>{})
  }finally{sending=false;buttons()}
 }
 const find=id=>notes.find(n=>n.id===id);
 const timing=n=>n.whole?'全片':n.detached?'原画面已移除':timecode(n.time)+(n.end!=null?' – '+timecode(n.end):'');
 const label=n=>n.mark?(n.mark.w?'框选':'标点'):'';
 const here=n=>!n.detached&&(n.end==null?Math.abs(current-n.time)<.045:current>=n.time-.001&&current<n.end+.001);
 const focusInput=()=>$('noteText').focus({preventScroll:true});
 function warn(text=''){
  $('noteError').textContent=text;$('noteError').hidden=!text
 }
 function changedLayout(n){
  return n.mark&&!n.detached&&(n.ratio!==P.ratio||n.fill!==P.clips[locate(n.time)]?.fill)
 }
 function init(){
  changePanel.init(()=>{filter='done';list()});
  on('noteWhole',()=>mode('whole'));
  if(!/Win/i.test(navigator.platform))$('wMic').hidden=true;
  on('wMic',()=>{
   if($('noteText').disabled)return;
   pause();ensure();
   dictation.start(text=>{
    const input=$('noteText');
    input.value=(input.value+(input.value?'\n':'')+text).slice(0,input.maxLength);
    input.dispatchEvent(new Event('input'));focusInput()
   })
  });
  on('noteAdjust',()=>{adjust($('noteModes').hidden);composer()});
  on('resumeDraft',resume);
  on('noteFrame',()=>mode('frame'));
  on('noteClip',()=>mode('clip'));
  on('noteRange',()=>mode('range'));
  $('film').addEventListener('click',e=>{
   const b=e.target.closest('.clipComment');
   if(b)comment(+b.closest('.clip').dataset.index)
  });
  $('film').addEventListener('contextmenu',e=>{
   const c=e.target.closest('.clip');if(!c)return;
   e.preventDefault();comment(+c.dataset.index)
  });
  on('allNotes',()=>{if(allowSwitch()){intent='frame';reset();setScope(null)}});
  on('noteToggle',()=>opened?toggle(false):openComposer());
  on('reviewClose',()=>toggle(false));
  on('noteReset',()=>{reset();followSelection();clock()});
  on('noteAnchor',()=>{
   if(scope!==null){pause();seek(ranges[scope].time);return}
   if(!draft)return;
   if(draft.detached||draft.stale){
    draft.time=current;draft.detached=false;draft.stale=false;draft.mark=null;draft.relocated=true;draft.auto=false;draft.mediaVersion=JSON.stringify(P.clips);
    draft.end=null;warn();composer();clock();return
   }
   pause();seek(draft.time)
  });
  on('noteUntil',()=>{
   if(!draft)return;
   pause();
   if(current<=draft.time)return warn('请把播放头移到起点之后，再点「到此处」');
   draft.end=current;draft.auto=false;draft.relocated=true;warn();composer();clock()
  });
  on('markClear',()=>{if(draft){draft.mark=null;draft.relocated=true;composer();clock()}});
  for(const [id,k] of [['noteStart','time'],['noteEnd','end']]){
   $(id).oninput=()=>{
    if(!draft)return;
    draft[k]=num(id);draft.auto=false;draft.relocated=true;warn();clock()
   };
   $(id).onchange=()=>{
    if(!draft)return;
    if(k==='time'&&draft.time>=0&&draft.time<=duration()){pause();seek(draft.time)}
   }
  }
  $('noteText').onfocus=()=>{if(playing)pause()};
  $('noteText').oninput=()=>{
   if(playing)pause();ensure();
   if(scope!==null&&!draft.id&&!draft.mark&&!$('noteText').value){draft=null;followSelection()}
   warn();buttons();clock()
  };
  on('noteSubmit',save);on('copyNotes',copy);
  on('sendNotes',send);on('codexTarget',configure);
  $('reviewSurface').onpointerdown=begin;
  $('reviewSurface').onpointermove=draw;
  $('reviewSurface').onpointerup=end;
  $('reviewSurface').onpointercancel=()=>{
   if(stroke){draft.mark=stroke.original;stroke=null;composer();clock()}
  };
  document.querySelectorAll('.reviewFilter').forEach(b=>b.onclick=()=>{
   filter=b.dataset.state;list();$('noteList').scrollTop=0
  });
  $('noteList').onclick=e=>{
   const b=e.target.closest('button');if(!b||busy)return;
   if(b.dataset.styleRecord){styleHistory.compare(b.dataset.styleRecord);return}
   if(b.hasAttribute('data-style-retry')){styleHistory.start();return}
   if(b.hasAttribute('data-more')){filter='done';list();$('noteList').scrollTop=0;return}
   if(!b.dataset.do)return;
   const n=find(b.closest('.noteItem')?.dataset.id);if(!n)return;
   if(b.dataset.do==='open')jump(n);
   if(b.dataset.do==='write'){
    if(hasWork())return warn('请先保存或取消当前批注');
    if(intent==='gap')intent='frame';
    jump(n);draft={...n};$('noteText').value=n.text;composer();clock();focusInput()
   }
   if(b.dataset.do==='status')update(n,!n.done);
   if(b.dataset.do==='delete'){
    if(draft?.id===n.id)return warn('请先取消这条批注的编辑');
    modal('删除这条批注？','<div class="box">'+esc(n.text.slice(0,220))+'</div>',()=>{
     edit([{op:'note_delete',noteId:n.id}])
    },'删除批注')
   }
  };
  $('ticks').addEventListener('click',e=>{
   const key=e.target.closest('[data-note]')?.dataset.note;
   if(!key||!find(key)||busy)return;
   if(scope!==null&&!scopedNotes().includes(find(key))){
    if(!allowSwitch())return;
    reset();setScope(null)
   }
   if(!opened)toggle(true);jump(find(key))
  });
 }
 function mode(kind){
  if(!P?.clips.length||busy||submitting)return;
  if(draft?.detached||draft?.stale)return warn('请先点「重新定位」绑定当前画面');
  pause();warn();
  const d=ensure();d.auto=false;intent=kind==='clip'?'timeline':'frame';
  adjust(false);
  if(kind==='whole'){
   d.whole=true;d.mark=null;d.time=0;d.end=null;d.relocated=true;setScope(null);focusInput();return
  }
  if(kind==='range'){
   if(d.end==null){d.time=Math.min(d.time,Math.max(0,duration()-.05));d.end=Math.min(duration(),d.time+2)}
  }else{
   d.time=kind==='frame'?current:ranges[sel].time;
   d.end=kind==='frame'?null:ranges[sel].end
  }
  d.relocated=true;
  if(d.whole)d.whole=false;
  if(kind!=='range'&&!d.id&&!d.mark&&!$('noteText').value)draft=null;
  setScope(kind==='clip'?sel:null);focusInput()
 }
 function toggle(next){
  if(!P||busy)return;
  if(next&&!P.clips.length&&!notes.length&&!hasChanges)return toast('请先导入视频或图片');
  pause();menu.hidden=true;opened=next;
  document.body.classList.toggle('reviewing',opened);
  $('reviewPanel').hidden=!opened;$('reviewSurface').hidden=!opened;
  $('noteToggle').setAttribute('aria-expanded',String(opened));
  if(!opened){
   dictation.cancel();stroke=null;adjust(false);
   if(draft?.auto&&!draft.mark&&!draft.id&&!$('noteText').value.trim())reset();
   if(!draft)setScope(null)
  }
  if(opened){list();composer();targetInfo().catch(()=>{destination=null})}
  sizeScreen();tracks();updateClock();
 }
 function ensure(){
  if(!draft){
   const {time,end}=scope===null?{time:current,end:null}:ranges[scope];
   draft={time,end,mark:null,mediaVersion:JSON.stringify(P.clips)}
  }
  return draft
 }
 function reset(){
  dictation.cancel();draft=null;stroke=null;$('noteText').value='';adjust(false);warn();composer()
 }
 function buttons(){
  const input=$('noteText'),has=!!input.value.trim();
  const folded=filter==='done'&&!draft&&!has||!P.clips.length&&!draft?.id;
  $('reviewComposer').hidden=folded;
  $('resumeDraft').hidden=!parked.length;
  $('resumeDraft').querySelector('span').textContent='返回草稿'+(parked.length>1?' ('+parked.length+')':'');
  $('noteReset').hidden=!draft;
  $('noteTips').hidden=!!draft;
  $('noteSubmit').disabled=!has||sending||submitting||!!draft?.stale||(!P.clips.length&&!draft?.id);
  $('noteSubmit').textContent=draft?.id?'保存修改':'保存批注';
  $('noteSubmit').title=$('noteSubmit').textContent+'（Ctrl + Enter）';
  $('noteWhole').disabled=$('noteFrame').disabled=$('noteClip').disabled=$('noteRange').disabled=!P.clips.length;
  input.disabled=submitting||intent==='gap'||(!P.clips.length&&!draft?.id);
  sendState()
 }
 function composer(){
  buttons();
  const clip=scope!==null,ranged=!clip&&draft?.end!=null;
  $('scopeText').textContent=draft?.whole?'全片':intent==='gap'?'片段不连续':clip?'整个片段':ranged?(draft.auto?'所选 '+draft.auto+' 段':'时间段'):'当前画面';
  $('noteAnchor').hidden=intent==='gap'||!!draft?.whole;
  $('reviewTitle').textContent=clip?'第 '+(scope+1)+' 段的批注':'视频批注';
  $('reviewPanel').setAttribute('aria-label',$('reviewTitle').textContent);
  $('allNotes').hidden=!clip;
  $('noteFrame').setAttribute('aria-pressed',String(!clip&&!ranged&&!draft?.whole));
  $('noteWhole').setAttribute('aria-pressed',String(!!draft?.whole));
  $('noteClip').setAttribute('aria-pressed',String(clip));
  $('noteText').placeholder=clip?'写下对第 '+(scope+1)+' 段的修改意见…':'写下你想怎么改…';
  $('noteTips').textContent=clip?'批注覆盖整个片段':'点击标记，拖动框选';
  $('noteRange').setAttribute('aria-pressed',String(ranged));
  $('noteBounds').hidden=!ranged||!!draft.auto&&$('noteModes').hidden;
  if(ranged){
   $('noteStart').value=+draft.time.toFixed(4);$('noteEnd').value=+draft.end.toFixed(4);
   $('noteStart').max=$('noteEnd').max=duration()
  }
  $('markClear').hidden=!draft?.mark;
  if(draft?.mark)$('markClear').querySelector('span').textContent=label(draft);
  $('noteAnchor').title=clip?'跳到片段开头':draft?.detached||draft?.stale?'重新定位到当前帧':'返回批注时间';
  previous=''
 }
 function load(isNew,hasCodexChanges){
  hasChanges=hasCodexChanges;
  if(isNew){dictation.cancel();$('noteList').replaceChildren()}
  changePanel.load(isNew,()=>{if(opened)list()},hasChanges);
  const old=find(draft?.id);
  notes=[...(P.notes||[])].sort((a,b)=>Number(!!a.detached)-Number(!!b.detached)||a.time-b.time);
  indexClips();
  if(intent==='gap'){intent='frame';warn()}
  if(isNew){
   scope=null;filter='all';chosen='';intent='frame';
   parked.splice(0,parked.length,...(draftsByProject.get(P.id)||[]));draftsByProject.delete(P.id);reset()
  }
  else if(draft?.auto&&!hasWork()){reset();intent='frame'}
  else if(draft&&!submitting){
   const fresh=find(draft.id);
   if(draft.id&&(!fresh||!old||fresh.text!==old.text||old.time!==fresh.time||old.end!==fresh.end||old.detached!==fresh.detached||
    scope!==null&&!ranges[scope]?.notes.includes(fresh))){
    draft.id=null;draft.stale=true;warn('原批注已变更，文字已保留。请重新定位后另存。')
   }else if(!draft.id&&!draft.whole&&draft.mediaVersion!==undefined&&draft.mediaVersion!==JSON.stringify(P.clips)){
    draft.stale=true;warn('时间线已变更，请重新定位后再保存。')
   }
  }
  if(draft?.stale||!ranges[scope])scope=null;
  if(scope!==null&&!draft)followSelection();
  const count=pending().length;
  $('noteCount').textContent=count>99?'99+':count;$('noteCount').hidden=count===0;
  $('noteToggle').disabled=!P.clips.length&&!notes.length&&!hasChanges;
  $('noteToggle').title='点画面批注当前帧，选片段批注整段（C）'+(count?' · '+count+' 条待处理':'');
  if(!find(chosen))chosen='';
  if(opened){composer();list()}
  previous=''
 }
 function markers(){
  const layer=document.createDocumentFragment(),occupied=new Map(),width=duration()*scale;
  for(const n of notes){
   if(n.detached||n.whole||n.done&&!opened)continue;
   const x=clamp(n.time*scale,5,Math.max(5,width-5));
   const slot=Math.round(x/13);
   if(occupied.has(slot)){
    const b=occupied.get(slot);
    b.title+='\n'+timing(n)+'  '+n.text;b.classList.add('stacked');continue
   }
   const b=document.createElement('button');
   b.className='noteTick'+(n.done?' done':'');b.dataset.note=n.id;
   b.style.left=x+'px';b.title=timing(n)+'  '+n.text;b.setAttribute('aria-label','查看批注 '+b.title);
   occupied.set(slot,b);layer.appendChild(b)
  }
  $('ticks').appendChild(layer)
 }
 function shape(mark,live=false){
  const bounds='left:'+mark.x*100+'%;top:'+mark.y*100+'%;';
  const wh=mark.w?'width:'+mark.w*100+'%;height:'+mark.h*100+'%;':'';
  return '<div class="'+(mark.w?'noteRect':'notePin')+(live?' draftMark':'')+'" style="'+bounds+wh+'"></div>'
 }
 function clock(){
  if(!opened||!P)return;
  $('noteStamp').textContent=scope!==null?timing(ranges[scope]):draft?.detached||draft?.stale?'重新定位':draft?timing(draft):timecode(current);
  if(playing){
   if(previous!=='play'){$('reviewShapes').replaceChildren();previous='play'}
   return
  }
  const focus=find(chosen),showDraft=draft?.mark&&here(draft);
  const visible=focus&&here(focus)?[focus]:notes.filter(n=>!n.done&&here(n));
  const html=showDraft?shape(draft.mark,true):visible.filter(n=>n.mark&&n.id!==draft?.id&&!changedLayout(n)).map(n=>shape(n.mark)).join('');
  if(previous!==html||(!html&&$('reviewShapes').childElementCount)){
   $('reviewShapes').innerHTML=html;previous=html
  }
 }
 function point(e){
  const r=$('reviewSurface').getBoundingClientRect();
  return {x:clamp((e.clientX-r.left)/r.width,0,1),y:clamp((e.clientY-r.top)/r.height,0,1)}
 }
 function begin(e){
  if(e.button!==0||!P.clips.length||busy||stroke||sending||submitting)return;
  e.preventDefault();pause();intent='frame';target();
  const d=ensure();
  const a=point(e);
  stroke={...a,id:e.pointerId,original:d.mark,x0:e.clientX,y0:e.clientY};
  $('reviewSurface').setPointerCapture(e.pointerId);
  d.mark={...a,w:0,h:0};d.relocated=true;warn();composer();clock()
 }
 function draw(e){
  if(!stroke||stroke.id!==e.pointerId)return;
  const a=point(e),b=stroke;
  draft.mark=Math.abs(e.clientX-b.x0)>4&&Math.abs(e.clientY-b.y0)>4?
   {x:Math.min(a.x,b.x),y:Math.min(a.y,b.y),w:Math.abs(a.x-b.x),h:Math.abs(a.y-b.y)}:
   {x:b.x,y:b.y,w:0,h:0};
  clock()
 }
 function end(e){
  if(!stroke||stroke.id!==e.pointerId)return;
  draw(e);stroke=null;composer();clock();focusInput()
 }
 function list(){
  changePanel.remember();
  const styleCount=scope===null?styleHistory.count():0;
  const group=scopedNotes(),todo=group.filter(n=>!n.done).length;
  const done=changePanel.items(group,scope===null);
  const extra=done.length+todo-group.length;
  const rows=filter==='done'?done:group.filter(n=>filter==='all'||!n.done).map(n=>({n}));
  document.querySelectorAll('.reviewFilter').forEach(b=>{
   const key=b.dataset.state;
   b.setAttribute('aria-pressed',String(filter===key));
   b.textContent=({all:'全部 '+(done.length+todo+styleCount),todo:'待处理 '+todo,done:'已处理 '+(done.length+styleCount)})[key]
  });
  $('reviewPanel').classList.toggle('showDone',filter==='done');
  $('copyNotes').disabled=!pending().length;
  $('copyNotes').title=scope===null?'复制待处理清单':'复制全项目待处理清单';
  buttons();
  const btn=(k,title,i)=>'<button class="icon" data-do="'+k+'" title="'+title+'" aria-label="'+title+'">'+icon(i,15)+'</button>';
  function header(n){
   const tag=changedLayout(n)?'构图已变':label(n);
   return '<div class="reviewLine">'+btn('status',n.done?'恢复为待处理':'标为已处理',n.done?'CircleCheck':'Circle')+
    '<button class="noteTime" data-do="open">'+timing(n)+'</button>'+(tag?'<small>'+tag+'</small>':'')+
    '<span class="spacer"></span>'+btn('write','编辑批注','Pencil')+btn('delete','删除批注','Trash2')+'</div>'
  }
  let html=(scope===null&&filter!=='todo'?styleHistory.cards(filter):'')+rows.map(({n,g})=>{
   if(g)return changePanel.card(g,n,n?header(n):'',timing);
   const active=n.id===chosen;
   return '<article class="noteItem'+(n.done?' done':'')+(active?' current':'')+'" role="listitem" data-id="'+n.id+'">'+header(n)+
    '<button class="noteBody" data-do="open">'+esc(n.text)+'</button>'+
    (n.done&&changePanel.has(n)?'<button class="historyLink" data-history="'+n.id+'">查看 Codex 修改'+icon('ChevronRight',12)+'</button>':'')+'</article>'
  }).join('');
  if(extra>0&&filter==='all')html+='<button class="historyLink extraChanges" data-more>另有 '+extra+' 组 Codex 修改，查看已处理'+icon('ChevronRight',13)+'</button>';
  if(filter!=='todo')html+=changePanel.message();
  const empty=filter==='done'?'还没有已处理的批注或 Codex 修改':filter==='todo'?'没有待处理的批注':scope!==null?'这段还没有批注':'在预览画面上留下第一条修改意见';
  $('noteList').innerHTML=html||'<div class="noNotes">'+icon('MessageSquareText',23)+'<span>'+empty+'</span></div>';
  changePanel.after()
 }
 function jump(n,keepPosition=false){
  pause();chosen=n.id;
  if(n.whole){/* whole-project opinions don't move the playhead */}
  else if(!n.detached){if(!keepPosition)seek(n.time);if(changedLayout(n))toast('画幅或填充方式已改变，请重新核对标记位置')}
  else toast('原画面已被剪掉，仍可编辑文字或重新定位');
  if(filter!=='all'&&n.done!==(filter==='done'))filter='all';
  list();clock();
  $('noteList').querySelector('.current')?.scrollIntoView({block:'nearest'})
 }
 async function save(){
  if(busy||submitting||intent==='gap')return;
  const d=ensure(),text=$('noteText').value.trim();
  if(!text||d.stale)return;
  if(d.end!=null&&(!d.detached&&d.end>duration()+.0001||d.time<0||d.end<=d.time||scope===null&&(!$('noteStart').value||!$('noteEnd').value)))
   return warn('请检查时间段，结束时间应晚于起点，且不超过视频时长。');
  const op={op:d.id?'note_update':'note_add',text,end:d.end,mark:d.mark};
  if(d.id)op.noteId=d.id;
  if(!d.id||d.relocated)op.time=d.time;
  if(d.whole||d.id&&d.relocated)op.whole=!!d.whole;
  const time=d.whole||d.detached||scope===sel?current:d.time;
  const existing=new Set(notes.map(n=>n.id));
  submitting=true;buttons();
  const ok=await edit([op],time,locate(time));
  submitting=false;buttons();
  if(!ok){warn('保存失败，文字已保留。请核对时间和当前工程后再试。');return}
  const n=d.id?find(d.id):notes.find(x=>!existing.has(x.id));
  $('noteText').blur();reset();if(n)jump(n,scope!==null);else list();
  status('批注已保存','CircleCheck');return true
 }
 async function update(n,done){
  if(draft?.id===n.id)return warn('请先保存或取消这条批注的编辑');
  await edit([{op:'note_update',noteId:n.id,done}])
 }
 async function copy(){
  const data=pending().map((n,i)=>{
   const m=n.mark,pc=v=>Math.round(v*100)+'%';
   let area=m?'，左 '+pc(m.x)+'、上 '+pc(m.y)+(m.w?'、宽 '+pc(m.w)+'、高 '+pc(m.h):''):'';
   return (i+1)+'. '+timing(n)+area+'　'+n.text
  }).join('\n');
  const content='请按 Ecut 项目《'+P.name+'》的待处理批注修改。\n'+data;
  try{await navigator.clipboard.writeText(content);toast('已复制 '+pending().length+' 条待处理批注')}
  catch{modal('复制待处理清单',field('选中文本后按 Ctrl + C','<textarea id="notesCopy" readonly rows="8">'+esc(content)+'</textarea>'));$('notesCopy').select()}
 }
 function key(e){
  if(e.target.matches('[data-selection]')&&!e.ctrlKey&&!e.metaKey)return true;
  if(e.target.closest('#reviewPanel')&&e.target.matches('textarea,input:not([type=checkbox])')){
   if(!e.isComposing&&e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();save()}
   else if(!e.isComposing&&e.key==='Escape')e.target.blur();
   return true
  }
  if(e.target.matches('input,select,textarea'))return false;
  if(e.key==='Escape'&&opened&&menu.hidden){e.preventDefault();toggle(false);return true}
  if(e.key.toLowerCase()==='c'&&!e.ctrlKey&&!e.altKey&&!e.metaKey&&!e.repeat){
   if(e.shiftKey){e.preventDefault();comment(sel);return true}
   e.preventDefault();if(!opened){openComposer();return true}else pause();
   if(opened){if($('reviewComposer').hidden){filter='all';list()}focusInput()}return true
  }
  return false
 }
 function showStyles(){
  if(hasWork()||sending||submitting||dictation.active)return false;
  if(!opened)toggle(true);
  if(!opened)return false;
  scope=null;intent='frame';filter='done';chosen='';composer();list();$('noteList').scrollTop=0;return true
 }
 return {init,load,leave,showStyles,refreshStyles(){if(opened)list()},get editing(){return editing()},markers,clock,key,clipBadge,followSelection,timelineTarget,previewTarget,configure,copy,close:()=>{if(opened)toggle(false)}}
})();
