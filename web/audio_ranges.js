'use strict';
// Coordinates in the inspector and edit command are timeline seconds. Saved cuts
// are relative to the visible track start, including on a trimmed detached track.
const audioRanges=(()=>{
 let focus=null,lastTap=null,scrollFrame=0,inputDirty=false;
 const blockSelector='#audioBlock,.voice';
 const inputSelector='#audioRangeIn,#audioRangeOut';
 const pending=()=>drag?.type==='audioRange'||inputDirty&&!!document.activeElement?.matches(inputSelector);
 const millis=x=>Math.round(x*1000)/1000;
 const changed=()=>{if(typeof updateActivity==='function')updateActivity()};
 function silent(s,t){
  if(!s?.cuts?.length)return false;
  const point=t-s.at,cuts=s.cuts;
  let lo=0,hi=cuts.length;
  while(lo<hi){
   const i=(lo+hi)>>1;
   if(cuts[i][1]<=point+1e-8)lo=i+1;else hi=i
  }
  return lo<cuts.length&&point+1e-8>=cuts[lo][0]
 }
 function audioOf(el){
  return el.id==='audioBlock'?P.sound:P.separated?.find(s=>s.src===el.dataset.src)
 }
 function audio(){
  if(!focus||!P||P.id!==focus.id)return null;
  const s=focus.track==='sound'?P.sound:P.separated?.find(s=>s.src===focus.src);
  return s?.src===focus.src?s:null
 }
 const end=s=>Math.min(duration(),s.at+(s===P.sound?A[s.src].dur:s.o-s.i));
 const position=(s,x)=>clamp((x-$('lane').getBoundingClientRect().left)/scale,s.at,end(s));
 const trackName=s=>s===P.sound?'配乐':'分离原声';
 const locked=s=>s!==P.sound&&P.clips.some(c=>c.protected&&c.audioRef===s.src);
 function block(s){
  if(s===P.sound)return $('audioBlock');
  return [...$('lane').querySelectorAll('.voice')].find(b=>b.dataset.src===s.src)
 }
 function layer(parent,cls,a,b,s){
  const node=document.createElement('i'),len=end(s)-s.at;
  node.className=cls;node.setAttribute('aria-hidden','true');
  node.style.left=(a-s.at)/len*100+'%';
  node.style.width=(b-a)/len*100+'%';
  parent.append(node);return node
 }
 function draw(){
  const s=audio();
  if(focus&&(!s||end(s)<=s.at||!block(s)))exit();
  if(focus&&focus.revision!==P.revision){
   // A cut, undo, or external update may have moved this track. Never apply a
   // previous selection to new material, even when the asset ID is unchanged.
   focus.revision=P.revision;inputDirty=false;
   focus.start=focus.finish=clamp(current,s.at,end(s));
   lastTap=null
  }
  for(const b of $('lane').querySelectorAll(blockSelector)){
   const t=audioOf(b);if(!t)continue;
   if(t===P.sound){
    b.tabIndex=0;b.setAttribute('role','button');
    b.title=A[t.src].name+' · 拖选波形删除区间，双击调整';
    b.setAttribute('aria-label','配乐 '+b.title)
   }else{
    b.querySelector('.ellipsis').title='拖动名称移动音轨，也可按住 Alt 拖动波形';
   }
   for(const [lo,hi] of t.cuts||[]){
    const a=Math.max(t.at,t.at+lo),z=Math.min(end(t),t.at+hi);
    if(z>a)layer(b,'audioGap',a,z,t)
   }
  }
  if(focus)paint(true)
 }
 function paint(writeInputs){
  const s=audio();if(!s)return;
  const b=block(s);if(!b)return;
  const a=focus.start,z=focus.finish;
  $('editing').classList.add('audioFocus');
  $('audioRangeBar').hidden=$('audioRangeHint').hidden=false;
  const lane=$('lane');
  lane.querySelectorAll('.rangeActive').forEach(v=>{if(v!==b)v.classList.remove('rangeActive')});
  lane.querySelectorAll('.audioHighlight').forEach(v=>v.remove());
  b.classList.add('rangeActive');
  const valid=Number.isFinite(a)&&Number.isFinite(z)&&a>=s.at-.000999&&z<=end(s)+.000999&&Math.min(end(s),z)-Math.max(s.at,a)>=.02-1e-7;
  const gap=valid&&(s.cuts||[]).some(([lo,hi])=>a>=s.at+lo-.000001&&z<=s.at+hi+.000001);
  if(valid){
   const left=Math.max(s.at,a),right=Math.min(end(s),z);
   const hi=layer(b,'audioHighlight',left,right,s);
   hi.innerHTML='<i data-bound="start"></i><i data-bound="finish"></i>';
   if((right-left)*scale<17)hi.classList.add('narrow')
  }
  for(const [id,val] of [['audioRangeIn',a],['audioRangeOut',z]]){
   const input=$(id);
   if(writeInputs&&(!inputDirty||document.activeElement!==input))input.value=Number.isFinite(val)?millis(val).toFixed(3):'';
   input.min=millis(s.at);input.max=millis(end(s));
   input.setAttribute('aria-invalid',String(!valid&&a!==z))
  }
  $('audioRangeTrack').textContent=trackName(s);
  $('audioRangeName').textContent=A[s.src].name;
  $('audioRangeName').title=A[s.src].name;
  $('audioRangeLength').textContent=valid?(z-a).toFixed(3)+' 秒':'拖选波形';
  const info=locked(s)?'对应视频已保护，无法删除原声区间':gap?'这段音频已留空':!valid&&a!==z?
    '可选 '+millis(s.at)+' – '+millis(end(s))+' 秒，至少 0.02 秒':
    '拖选波形或输入起止秒数，删除后留空，其余片段不移动';
  $('audioRangeInfo').textContent=info;
  $('audioRangeDelete').disabled=!valid||gap||locked(s);
  $('audioRangeDelete').title=$('audioRangeDelete').disabled?info:'删除 '+timecode(a)+' 至 '+timecode(z)+' 的音频（Delete / Backspace）'
 }
 function exit(){
  focus=null;lastTap=null;inputDirty=false;
  $('audioRangeBar').hidden=$('audioRangeHint').hidden=true;
  $('editing').classList.remove('audioFocus');
  $('lane').querySelectorAll('.rangeActive').forEach(v=>v.classList.remove('rangeActive'));
  $('lane').querySelectorAll('.audioHighlight').forEach(v=>v.remove());
  changed()
 }
 function select(s,a,z){
  focus={id:P.id,revision:P.revision,track:s===P.sound?'sound':'separated',src:s.src,start:a,finish:z};
  paint(true)
 }
 function continuous(s,t){
  let a=s.at,z=end(s);
  for(const [lo,hi] of s.cuts||[]){
   if(t<s.at+lo){z=Math.min(z,s.at+lo);break}
   if(t<s.at+hi)return [t,t];
   a=s.at+hi
  }
  return [a,z]
 }
 function settings(){
  const s=audio();if(!s||busy||drag)return;
  if(s===P.sound)soundDialog();else separated.open(s.src)
 }
 function selectBlock(b,x){
  const s=audioOf(b);if(!s||busy)return;
  const point=position(s,x),now=performance.now();
  const dbl=lastTap?.track===s&&now-lastTap.at<410&&Math.abs(x-lastTap.x)<6;
  lastTap=dbl?null:{track:s,x,at:now};
  pause(false);
  if(picked.size){clearPick();tracks();setControls()}
  select(s,...continuous(s,point));
  seek(point,true,false);
  if(dbl)settings()
 }
 function start(e){
  if(e.button!==0||!P||busy||drag||scrub||dialog.open)return;
  const b=e.target.closest(blockSelector);
  if(!b){
   if(focus&&e.target.closest('#film,#titles,#videoLabel,#textLabel,#inspector'))exit();
   return
  }
  const s=audioOf(b);if(!s)return;
  const handle=e.target.dataset.bound;
  // The detached audio title remains a drag grip; Alt+drag also moves its track.
  if(s!==P.sound&&!handle&&(e.altKey||e.target.closest('.ellipsis')))return;
  e.preventDefault();e.stopPropagation();pause(false);menu.hidden=true;
  if(document.activeElement?.matches('input,textarea'))document.activeElement.blur();
  const prev=focus&&{...focus};
  const startAt=handle&&audio()===s?(handle==='start'?focus.finish:focus.start):position(s,e.clientX);
  drag={type:'audioRange',id:e.pointerId,handle,s,prev,x:e.clientX,lastX:e.clientX,anchor:startAt,moved:false};
  // Capture the stable lane: scrubbing, zoom and a video cut can rebuild its children.
  try{$('lane').setPointerCapture(e.pointerId)}catch{}
  if(picked.size){clearPick();tracks();setControls()}
  if(!handle)select(s,startAt,startAt);
  changed()
 }
 function preview(d){
  if(d!==drag||!d.moved)return;
  const area=$('scroll'),rect=area.getBoundingClientRect();
  const delta=d.lastX<rect.left+12?d.lastX-rect.left-12:d.lastX>rect.right-12?d.lastX-rect.right+12:0;
  const before=area.scrollLeft;
  if(delta)area.scrollLeft+=clamp(delta,-30,30);
  const t=position(d.s,d.lastX);
  focus.start=Math.min(d.anchor,t);focus.finish=Math.max(d.anchor,t);
  paint(true);
  if(before!==area.scrollLeft)scrollFrame=requestAnimationFrame(()=>preview(d))
 }
 function move(e){
  const d=drag;if(d?.type!=='audioRange'||d.id!==e.pointerId)return;
  if(!d.moved&&Math.abs(e.clientX-d.x)<3)return;
  d.moved=true;d.lastX=e.clientX;lastTap=null;
  cancelAnimationFrame(scrollFrame);preview(d)
 }
 function cancelDrag(e){
  const d=drag;if(d?.type!=='audioRange'||e?.pointerId!=null&&d.id!==e.pointerId)return;
  drag=null;cancelAnimationFrame(scrollFrame);
  if($('lane').hasPointerCapture(d.id))$('lane').releasePointerCapture(d.id);
  if(d.prev&&P.id===d.prev.id&&P.revision===d.prev.revision){focus=d.prev;paint(true)}
  else exit();
  changed()
 }
 function finish(e){
  const d=drag;if(d?.type!=='audioRange'||d.id!==e.pointerId)return;
  if(typeof insideTimeline==='function'&&!insideTimeline(e))return cancelDrag(e);
  move(e);cancelAnimationFrame(scrollFrame);drag=null;
  if(d.moved){
   if(focus.finish-focus.start<.019999)toast('选区至少需要 0.02 秒，可放大时间轴再拖动');
   seek(focus.start,true,false)
  }else if(!d.handle)selectBlock(block(d.s),e.clientX);
  changed()
 }
 async function erase(){
  const s=audio();if(busy||drag||scrub||!s||dialog.open)return;
  if(focus.revision!==P.revision)return toast('音轨已更新，请重新选择区间');
  if($('audioRangeDelete').disabled)return toast($('audioRangeDelete').title);
  const start=clamp(focus.start,s.at,end(s)),finish=clamp(focus.finish,s.at,end(s));
  const op={op:'delete_audio_range',track:focus.track,src:s.src,start,end:finish};
  if(await edit([op],start,locate(start)))toast('已删除 '+(finish-start).toFixed(3)+' 秒音频，原位留空 · Ctrl + Z 撤销');
  changed()
 }
 function key(e){
  if(!P||dialog.open||e.isComposing)return;
  const editable=e.target.closest('textarea,select,input:not([type=range]),[contenteditable=true]');
  if(editable){
   if(e.target.matches(inputSelector)&&['Enter','Escape'].includes(e.key)){
    e.preventDefault();e.stopPropagation();e.target.blur();
    if(e.key==='Escape')exit();else if(audio()&&!$('audioRangeDelete').disabled)seek(focus.start,true)
   }
   return
  }
  const b=e.target.closest(blockSelector);
  if(b&&(e.key==='Enter'||e.key===' ')){
   e.preventDefault();e.stopPropagation();
   if(e.repeat||busy||drag)return;
   const s=audioOf(b);if(!s)return;
   if(e.key==='Enter'){select(s,s.at,end(s));settings()}
   else if(audio()===s)play();
   else selectBlock(b,b.getBoundingClientRect().left+1);
   return
  }
  if(!focus&&!b)return;
  const k=e.key.toLowerCase(),ctrl=e.ctrlKey||e.metaKey;
  if(k==='backspace'||k==='delete'){
   e.preventDefault();e.stopPropagation();
   if(!e.repeat&&focus&&(!b||audioOf(b)===audio()))erase();
   return
  }
  if(!focus||busy)return;
  if(k==='escape'){
   e.preventDefault();e.stopPropagation();if(drag?.type==='audioRange')cancelDrag();else if(!drag)exit();
   return
  }
  if(ctrl&&k==='a'){
   e.preventDefault();e.stopPropagation();
   const s=audio();if(s&&!drag)select(s,s.at,end(s));
   return
  }
  if(ctrl&&k==='d'||!ctrl&&(k==='s'||k==='t'||e.shiftKey&&(k==='a'||k==='m'))){
   e.preventDefault();e.stopPropagation();toast('先点视频片段或按 Esc 退出音频选区')
  }
 }
 function init(){
  on('audioRangeDelete',erase);on('audioRangeExit',exit);on('audioRangeSettings',settings);
  for(const id of ['audioRangeIn','audioRangeOut']){
   const input=$(id);
   input.onfocus=()=>pause(false);
   input.oninput=()=>{
    if(!audio())return;
    inputDirty=true;
    focus[id==='audioRangeIn'?'start':'finish']=input.valueAsNumber;
    paint(false);changed()
   };
   input.onblur=()=>{inputDirty=false;if(focus)paint(true);changed()}
  }
  document.addEventListener('pointerdown',start,true);
  document.addEventListener('pointermove',move,true);
  document.addEventListener('pointerup',finish,true);
  document.addEventListener('pointercancel',cancelDrag,true);
  $('lane').addEventListener('lostpointercapture',cancelDrag);
  window.addEventListener('blur',cancelDrag);
  document.addEventListener('keydown',key,true);
  $('remove').addEventListener('click',e=>{if(focus){e.stopImmediatePropagation();erase()}},true)
 }
 return {init,draw,silent,selectBlock,pending,cancelDrag}
})();
