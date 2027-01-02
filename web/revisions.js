'use strict';
// Per-tab review marks are local to this viewer, never part of a saved edit.
window.revisionReview=(()=>{
 const cache=new Map();
 const bar=document.getElementById('revisionBar');
 const jump=document.getElementById('revisionJump');
 const done=document.getElementById('revisionDone');
 const clear=document.getElementById('revisionClear');
 const count=document.getElementById('revisionCount');
 let project='',seen=-1,pending=[],active=null,liveKey=null;
 let ids=[],positions=new Map();
 const storageKey=()=> 'ecut.reviewClips.'+project;
 const indexOf=id=>positions.get(id);
 function restore(){
  let state=cache.get(project);
  if(!state)try{state=JSON.parse(sessionStorage.getItem(storageKey()))}catch{}
  seen=Number.isSafeInteger(state?.seen)?state.seen:-1;
  pending=Array.isArray(state?.pending)?state.pending.slice():[];
  active=null;
  liveKey=null;
 }
 function save(){
  const state={seen,pending:pending.slice()};
  cache.set(project,state);
  try{sessionStorage.setItem(storageKey(),JSON.stringify(state))}catch{}
 }
 function target(){
  if(!active)return pending[0];
  return pending[(pending.indexOf(active)+1)%pending.length];
 }
 function show(){
  const n=pending.length;
  bar.hidden=!n;
  if(!n)return;
  const next=indexOf(target())+1;
  count.textContent=n+' 段待审';
  jump.textContent='审看第 '+next+' 段';
  jump.title='跳到第 '+next+' 段开头';
  done.hidden=!active||n<2;
  if(!done.hidden)done.textContent='第 '+(indexOf(active)+1)+' 段审完';
  clear.textContent=n===1?'已审完':'全部审完';
  clear.title='清除全部待审标记，不修改时间线';
 }
 function load(state,previous){
  const p=state.project;
  if(project!==p.id){project=p.id;restore()}
  // A single camera file may occur more than once. Distinguish its uses without
  // binding a badge to a timeline position that can be occupied by another file.
  const occurrences=new Map(),prior=positions;
  ids=p.clips.map(c=>{
   const ordinal=occurrences.get(c.src)||0;
   occurrences.set(c.src,ordinal+1);
   return c.src+'/'+ordinal;
  });
  positions=new Map(ids.map((id,i)=>[id,i]));
  const delivery=state.lastDelivery;
  const delivered=delivery?.revision===p.revision&&p.revision>seen&&Array.isArray(delivery.indices);
  const inPlace=delivered&&previous?.id===p.id&&p.clips.length===previous.clips.length;
  if(inPlace){
   // Replacing one occurrence of a repeated source renumbers later uses.
   // Carry only the marks whose source still occupies the same position.
   const carry=id=>{
    const i=prior.get(id);
    return i!==undefined&&p.clips[i]?.src===previous.clips[i].src?ids[i]:null;
   };
   pending=pending.map(carry).filter(Boolean);
   if(active)active=ids[prior.get(active)];
  }
  pending=pending.filter(id=>positions.has(id));
  if(delivered){
   seen=p.revision;
   const indices=new Set(delivery.indices);
   // Several in-place renders can finish between polls. Only infer gaps on
   // a confirmed delivery and never interpret ordinary manual changes as one.
   if(inPlace&&p.revision>previous.revision+1){
    p.clips.forEach((c,i)=>{if(previous.clips[i].src!==c.src)indices.add(i+1)});
   }
   for(const i of [...indices].sort((a,b)=>a-b)){
    const id=ids[i-1];
    if(Number.isInteger(i)&&id&&!pending.includes(id))pending.push(id);
   }
  }
  if(!pending.includes(active))active=null;
  save();
  show();
 }
 function decorate(){
  const film=document.getElementById('film');
  for(const flag of film.querySelectorAll('.revisionFlag')){
   flag.parentElement.classList.remove('revNew','revNarrow','revTiny','revWatching');
   flag.remove();
  }
  for(const id of pending){
   const n=indexOf(id),clip=film.querySelector('.clip[data-index="'+n+'"]');
   if(!clip)continue;
   const w=parseFloat(clip.style.width);
   clip.classList.add('revNew');
   clip.classList.toggle('revNarrow',w<84);
   clip.classList.toggle('revTiny',w<49);
   clip.classList.toggle('revWatching',id===active);
   const flag=document.createElement('button');
   flag.type='button';
   flag.className='revisionFlag';
   flag.textContent=w<84?'':'新';
   flag.title='审看第 '+(n+1)+' 段 · 跳到开头';
   flag.setAttribute('aria-label',flag.title);
   flag.onclick=e=>{if(!e?.ctrlKey&&!e?.metaKey&&!e?.shiftKey)inspect(id)};
   clip.append(flag);
  }
 }
 function observe(n){
  if(!pending.includes(ids[n]))return;
  active=ids[n];
  window.livePreview?.hide();
  show();
  decorate();
 }
 function inspect(id){
  const n=indexOf(id);
  if(n===undefined||!pending.includes(id)||P?.id!==project)return;
  if(busy||drag||scrub||dialog.open||pendingEdit())return toast('请先完成当前编辑，再审看片段');
  window.stylePlayer?.close();
  pause(false);
  if(picked.size){clearPick();tracks();setControls()}
  seek(first(n));
  review.previewTarget();
  observe(n);
 }
 function finish(all){
  pending=all?[]:pending.filter(id=>id!==active);
  active=null;
  save();
  show();
  decorate();
  if(bar.hidden)sizeScreen();
 }
 function live(value){
  const key=value?.key||null;
  const comparing=document.getElementById('compare')?.getAttribute('aria-busy')==='true';
  if((active||comparing)&&key&&key!==liveKey)window.livePreview?.hide();
  liveKey=key;
 }
 jump.onclick=()=>inspect(target());
 done.onclick=()=>finish(false);
 clear.onclick=()=>finish(true);
 return {load,decorate,observe,live};
})();
