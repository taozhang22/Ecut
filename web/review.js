'use strict';
// Review marks are DOM overlays only. Never draw them into the subtitle canvas.
const review=(()=>{
 let opened=false,notes=[],filter='all',chosen='',draft=null,stroke=null,previous='',submitting=false;
 const pending=()=>notes.filter(n=>!n.done);
 let destination=null,sending=false,receipt=null;
 const codex=(action,args={})=>request('/api/codex',{action,...args});
 function sendState(){
  const count=pending().length,text=$('noteText').value.trim();
  const finished=draft?.id&&find(draft.id)?.done;
  const unsaved=!!(draft&&(draft.id||draft.mark||draft.end!=null||text||draft.stale));
  const ready=unsaved?text&&!finished&&!draft.stale:count>0;
  const sent=receipt&&receipt.id===P?.id&&receipt.rev===P?.revision&&receipt.thread===destination?.thread&&!unsaved;
  const recent=sent&&Date.now()-receipt.at<20000;
  const hint=$('sendHint'),button=$('sendNotes');
  $('sendLabel').textContent=sending?'正在发送…':recent?'已发送给 Codex':unsaved?'保存并发送给 Codex':'发送给 Codex';
  button.disabled=sending||submitting||!ready||recent;
  $('codexTarget').disabled=sending||submitting;
  hint.classList.toggle('sent',!!sent&&!sending);
  hint.textContent=sending?'正在提交批注':sent?receipt.label:finished?'请先恢复为待处理':draft?.stale?'请先重新定位':
   unsaved&&!text?'请先填写批注':ready?'待发送 '+(count+Number(!!unsaved&&!draft.id))+' 条':'暂无待处理批注';
  button.title=(destination?.thread?'发到本机会话 …'+destination.thread.slice(-6)+'，':'')+'将全部待处理批注交给 Codex 修改';
  $('codexTarget').title='设置 Codex 会话'+(destination?.thread?' · …'+destination.thread.slice(-6):'')
 }
 async function targetInfo(){
  destination=await codex('info');sendState();return destination
 }
 async function configure(){
  if(sending||submitting||busy)return;
  try{await targetInfo()}catch{toast('无法连接本机 Ecut 服务，请重启后重试');return}
  if(dialog.open)return;
  modal('接收批注的 Codex 会话',
   field('本机会话 ID 或链接','<input id="codexRoom" autocomplete="off" spellcheck="false" maxlength="120" value="'+esc(destination.thread)+'" placeholder="粘贴 Codex 会话 ID">')+
   '<p class="splash">发送时，Codex 会按当前工程的全部待处理批注修改视频。此设置适用于本机 Ecut 的所有工程。</p><div class="danger" id="targetWarning"></div>',
   ()=>{
    const input=$('codexRoom'),apply=$('applyDlg'),warning=$('targetWarning');
    apply.disabled=true;
    codex('bind',{thread:input.value}).then(info=>{
     destination=info;receipt=null;sendState();
     if(apply.isConnected)dialog.close();
     toast(info.available?'已保存接收批注的会话':'会话已保存，未找到 Codex CLI')
    }).catch(e=>{warning.textContent=e.message;apply.disabled=false});
    return false
   },'保存会话');
  $('codexRoom').select()
 }
 async function send(){
  if(busy||sending||submitting||$('sendNotes').disabled)return;
  if(!destination?.thread)return configure();
  if(!destination.available)return toast('未找到 Codex CLI，请用复制按钮发送待处理清单',5000);
  const room=destination.thread;
  sending=true;sendState();
  try{
   if(draft&&$('noteText').value.trim()&&!await save())return;
   if(!pending().length)return;
   const state=ver();
   const result=await codex('send',{...state,thread:room});
   const label=result.count+' 条已加入队列';
   receipt={id:state.id,rev:state.expected,label,thread:room,at:Date.now()};
   setTimeout(sendState,20100);
   toast(result.warning?'已加入队列，请打开对应的 Codex 会话查看':result.count+' 条批注已加入 Codex 队列',4200)
  }catch(e){
   toast(e.message,6000);targetInfo().catch(()=>{})
  }finally{sending=false;buttons()}
 }
 const find=id=>notes.find(n=>n.id===id);
 const timing=n=>n.detached?'原画面已移除':timecode(n.time)+(n.end!=null?' – '+timecode(n.end):'');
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
  on('noteToggle',()=>toggle(!opened));on('reviewClose',()=>toggle(false));
  on('noteReset',()=>{reset();clock()});
  on('noteAnchor',()=>{
   if(!draft)return;
   if(draft.detached||draft.stale){
    draft.time=current;draft.detached=false;draft.stale=false;draft.mark=null;draft.relocated=true;
    draft.end=null;warn();composer();clock();return
   }
   pause();seek(draft.time)
  });
  on('noteRange',()=>{
   pause();let d=ensure();
   if(d.detached||d.stale)return warn('请先点「重新定位」绑定当前画面');
   if(d.end==null){
    if(d.time>=duration()-.001)d.time=Math.max(0,duration()-2);
    d.end=Math.min(duration(),d.time+2);
   }else d.end=null;
   warn();composer();clock()
  });
  on('noteUntil',()=>{
   if(!draft)return;
   pause();
   if(current<=draft.time)return warn('请把播放头移到起点之后，再点「到此处」');
   draft.end=current;warn();composer();clock()
  });
  on('markClear',()=>{if(draft){draft.mark=null;draft.relocated=true;composer();clock()}});
  for(const [id,k] of [['noteStart','time'],['noteEnd','end']]){
   $(id).oninput=()=>{
    if(!draft)return;
    draft[k]=num(id);draft.relocated=true;warn();clock()
   };
   $(id).onchange=()=>{
    if(!draft)return;
    if(k==='time'&&draft.time>=0&&draft.time<=duration()){pause();seek(draft.time)}
   }
  }
  $('noteText').onfocus=()=>{if(playing)pause()};
  $('noteText').oninput=()=>{
   if(playing)pause();ensure();warn();buttons();clock()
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
   const n=find(b.closest('.noteItem').dataset.id);if(!n)return;
   if(b.dataset.do==='open')jump(n);
   if(b.dataset.do==='write'){
    if(draft&&(draft.id||draft.mark||draft.end!=null||$('noteText').value.trim()))return warn('请先保存或取消当前批注');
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
   if(key&&find(key)){if(!opened)toggle(true);jump(find(key))}
  });
 }
 function toggle(next){
  if(!P||busy)return;
  if(next&&!P.clips.length&&!notes.length)return toast('请先导入视频或图片');
  pause();menu.hidden=true;closeLib();opened=next;
  document.body.classList.toggle('reviewing',opened);
  $('reviewPanel').hidden=!opened;$('reviewSurface').hidden=!opened;
  $('noteToggle').setAttribute('aria-expanded',String(opened));
  if(!opened)stroke=null;
  if(opened){list();composer();targetInfo().catch(()=>{destination=null})}
  sizeScreen();tracks();updateClock();
 }
 function ensure(){
  if(!draft)draft={time:current,end:null,mark:null,mediaVersion:JSON.stringify(P.clips)};
  return draft
 }
 function reset(){
  draft=null;stroke=null;$('noteText').value='';warn();composer()
 }
 function buttons(){
  const input=$('noteText'),has=!!input.value.trim();
  $('noteReset').hidden=!draft;
  $('noteTips').hidden=!!draft;
  $('noteSubmit').disabled=!has||sending||submitting||!!draft?.stale||(!P.clips.length&&!draft?.id);
  $('noteSubmit').textContent=draft?.id?'保存修改':'保存批注';
  $('noteRange').disabled=!P.clips.length;
  input.disabled=submitting||(!P.clips.length&&!draft?.id);
  sendState()
 }
 function composer(){
  buttons();
  const ranged=draft?.end!=null;
  $('noteRange').setAttribute('aria-pressed',String(ranged));
  $('noteBounds').hidden=!ranged;
  if(ranged){
   $('noteStart').value=+draft.time.toFixed(4);$('noteEnd').value=+draft.end.toFixed(4);
   $('noteStart').max=$('noteEnd').max=duration()
  }
  $('markClear').hidden=!draft?.mark;
  if(draft?.mark)$('markClear').querySelector('span').textContent=label(draft);
  $('noteAnchor').title=draft?.detached||draft?.stale?'重新定位到当前帧':'返回批注时间';
  previous=''
 }
 function load(isNew){
  const old=find(draft?.id);
  notes=[...(P.notes||[])].sort((a,b)=>Number(!!a.detached)-Number(!!b.detached)||a.time-b.time);
  if(isNew){filter='all';chosen='';reset()}
  else if(draft&&!submitting){
   const fresh=find(draft.id);
   if(draft.id&&(!fresh||!old||fresh.text!==old.text||old.time!==fresh.time||old.detached!==fresh.detached)){
    draft.id=null;draft.stale=true;warn('原批注已变更，文字已保留。请重新定位后另存。')
   }else if(!draft.id&&draft.mediaVersion!==undefined&&draft.mediaVersion!==JSON.stringify(P.clips)){
    draft.stale=true;warn('时间线已变更，请重新定位后再保存。')
   }
  }
  const count=pending().length;
  $('noteCount').textContent=count>99?'99+':count;$('noteCount').hidden=count===0;
  $('noteToggle').disabled=!P.clips.length&&!notes.length;
  $('noteToggle').title='视频批注（C）'+(count?' · '+count+' 条待处理':'');
  if(!find(chosen))chosen='';
  if(opened){composer();list()}
  previous=''
 }
 function markers(){
  const layer=document.createDocumentFragment(),occupied=new Map(),width=duration()*scale;
  for(const n of notes){
   if(n.detached||n.done&&!opened)continue;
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
  $('noteStamp').textContent=draft?.detached||draft?.stale?'重新定位':timecode(draft?.time??current);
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
  if(e.button!==0||!P.clips.length||busy||stroke)return;
  e.preventDefault();pause();const d=ensure();
  if(d.stale||d.detached)return warn('请先点「重新定位」绑定当前画面');
  if(!here(d)){
   if(d.end!=null)return warn('当前画面不在批注时间段内，请点时间码返回');
   d.time=current
  }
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
  const rows=notes.filter(n=>filter==='all'||n.done===(filter==='done'));
  const todo=pending().length;
  document.querySelectorAll('.reviewFilter').forEach(b=>{
   const key=b.dataset.state;
   b.setAttribute('aria-pressed',String(filter===key));
   b.textContent=({all:'全部 '+notes.length,todo:'待处理 '+todo,done:'已处理 '+(notes.length-todo)})[key]
  });
  $('copyNotes').disabled=!todo;
  sendState();
  const btn=(k,title,i)=>'<button class="icon" data-do="'+k+'" title="'+title+'" aria-label="'+title+'">'+icon(i,15)+'</button>';
  $('noteList').innerHTML=rows.length?rows.map(n=>{
   const active=n.id===chosen;
   const tag=changedLayout(n)?'构图已变':label(n);
   return '<article class="noteItem'+(n.done?' done':'')+(active?' current':'')+'" role="listitem" data-id="'+n.id+'">'+
    '<div class="reviewLine">'+btn('status',n.done?'恢复为待处理':'标为已处理',n.done?'CircleCheck':'Circle')+
    '<button class="noteTime" data-do="open">'+timing(n)+'</button>'+(tag?'<small>'+tag+'</small>':'')+
    '<span class="spacer"></span>'+btn('write','编辑批注','Pencil')+btn('delete','删除批注','Trash2')+'</div>'+
    '<button class="noteBody" data-do="open">'+esc(n.text)+'</button></article>'
  }).join(''):'<div class="noNotes">'+icon('MessageSquareText',23)+'<span>'+(notes.length?'这里还没有批注':'在预览画面上留下第一条修改意见')+'</span></div>'
 }
 function jump(n){
  pause();chosen=n.id;
  if(!n.detached){seek(n.time);if(changedLayout(n))toast('画幅或填充方式已改变，请重新核对标记位置')}
  else toast('原画面已被剪掉，仍可编辑文字或重新定位');
  if(filter!=='all'&&n.done!==(filter==='done'))filter='all';
  list();clock();
  $('noteList').querySelector('.current')?.scrollIntoView({block:'nearest'})
 }
 async function save(){
  if(busy||submitting)return;
  const d=ensure(),text=$('noteText').value.trim();
  if(!text||d.stale)return;
  if(d.end!=null&&(!d.detached&&d.end>duration()+.0001||d.time<0||d.end<=d.time||!$('noteStart').value||!$('noteEnd').value))
   return warn('请检查时间段，结束时间应晚于起点，且不超过视频时长。');
  const op={op:d.id?'note_update':'note_add',text,end:d.end,mark:d.mark};
  if(d.id)op.noteId=d.id;
  if(!d.id||d.relocated)op.time=d.time;
  const time=d.detached?current:d.time;
  const existing=new Set(notes.map(n=>n.id));
  submitting=true;buttons();
  const ok=await edit([op],time,locate(time));
  submitting=false;buttons();
  if(!ok){warn('保存失败，文字已保留。请核对时间和当前工程后再试。');return}
  const n=d.id?find(d.id):notes.find(x=>!existing.has(x.id));
  $('noteText').blur();reset();if(n)jump(n);else list();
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
  if(e.target.closest('#reviewPanel')&&e.target.matches('textarea,input')){
   if(!e.isComposing&&e.key==='Enter'&&(e.ctrlKey||e.metaKey)){e.preventDefault();save()}
   else if(!e.isComposing&&e.key==='Escape')e.target.blur();
   return true
  }
  if(e.target.matches('input,select,textarea'))return false;
  if(e.key==='Escape'&&opened&&menu.hidden){e.preventDefault();toggle(false);return true}
  if(e.key.toLowerCase()==='c'&&!e.ctrlKey&&!e.altKey&&!e.metaKey&&!e.repeat){
   e.preventDefault();if(!opened)toggle(true);else pause();
   if(opened)focusInput();return true
  }
  return false
 }
 return {init,load,markers,clock,key}
})();
