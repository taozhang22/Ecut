'use strict';
// One passive monitor for the current render. Never seek the editor or write its view.
window.livePreview=(()=>{
 let session=null;
 const competing=()=>window.stylePlayer?.active()||
  (typeof comparison!=='undefined'&&comparison.active)||
  document.body.classList.contains('comparing')||document.getElementById('viewer')?.classList.contains('styleReview');
 function occupied(){
  return competing()||(typeof playing!=='undefined'&&playing)||
   (typeof drag!=='undefined'&&drag)||(typeof scrub!=='undefined'&&scrub)||
   (typeof busy!=='undefined'&&busy)||document.querySelector('dialog[open]')||
   document.activeElement?.matches('input,textarea,select,[contenteditable=true]')||
   (typeof pendingEdit==='function'&&pendingEdit());
 }
 function clear(){
  const old=session;
  session=null;
  old?.dispose();
 }
 function hide(){session?.collapse()}
 function update(value){
  const project=typeof P!=='undefined'&&P?.id;
  if(!project||!value?.key||!document.getElementById('stage')){clear();return}
  if(session?.project!==project||session.key!==value.key){
   clear();
   session=create(project,value.key);
  }
  session.update(value);
 }
 function create(project,key){
  const controller=new AbortController(),{signal}=controller;
  const stage=document.getElementById('stage');
  const listen=(target,type,fn)=>target.addEventListener(type,fn,{capture:true,signal});
  function add(parent,tag,name){
   const el=document.createElement(tag);
   el.className=name;
   parent.append(el);
   return el;
  }
  const root=add(stage,'div','liveMonitor');
  root.id='livePreview';
  const picture=add(root,'div','livePicture');
  picture.hidden=true;
  const bar=add(root,'div','liveBar');
  const dot=add(bar,'span','liveDot');
  dot.setAttribute('aria-hidden','true');
  const heading=add(bar,'b','liveHeading');
  heading.textContent='实时预览';
  const message=add(bar,'span','liveMessage');
  const percent=add(bar,'span','livePercent');
  const button=add(bar,'button','liveSwitch');
  button.type='button';
  const meter=add(bar,'div','liveMeter');
  meter.setAttribute('role','progressbar');
  meter.setAttribute('aria-label','渲染进度');
  const fill=add(meter,'span','liveFill');
  let sequence=-1,target=0,shown=0,pending=null,timeout,retry,failures=0;
  let collapsed=!!occupied()||(typeof localViewUntil!=='undefined'&&performance.now()<localViewUntil);
  function setMode(){
   root.classList.toggle('liveCompact',collapsed);
   picture.hidden=collapsed||!shown;
   button.textContent=collapsed?'查看实时':'收起';
   button.setAttribute('aria-expanded',String(!collapsed));
   button.title=collapsed?'查看实时渲染画面':'收起实时预览，返回时间线画面';
  }
  function cancel(){
   clearTimeout(timeout);
   clearTimeout(retry);
   if(!pending)return;
   pending.onload=pending.onerror=null;
   pending.removeAttribute('src');
   pending=null;
  }
  function collapse(){
   if(collapsed)return;
   collapsed=true;
   cancel();
   setMode();
  }
  // Coalesce bursts while decoding one image. Keep the last good frame in place
  // until the next one is ready, even when the service is still writing it.
  function load(){
   if(signal.aborted||collapsed||pending||target<=shown||failures>=3)return;
   clearTimeout(retry);
   const frame=target,img=new Image();
   pending=img;
   img.alt='实时渲染画面';
   img.decoding='async';
   img.draggable=false;
   const fail=()=>{
    if(signal.aborted||pending!==img)return;
    cancel();
    if(frame!==target){load();return}
    failures++;
    retry=setTimeout(load,failures*350);
   };
   img.onerror=fail;
   img.onload=async()=>{
    try{if(img.decode)await img.decode()}catch{fail();return}
    if(signal.aborted||pending!==img)return;
    clearTimeout(timeout);
    img.onload=img.onerror=null;
    pending=null;
    if(P?.id!==project){clear();return}
    if(occupied()){collapse();return}
    shown=frame;
    failures=0;
    picture.replaceChildren(img);
    picture.hidden=false;
    load();
   };
   timeout=setTimeout(fail,5000);
   img.src='/api/live-frame?'+new URLSearchParams({project,key,frame});
  }
  function toggle(){
   if(!collapsed){collapse();return}
   if(occupied()){
    if(typeof toast==='function')toast(competing()?'请先结束对比，再查看实时画面':'请先暂停播放或完成当前编辑，再查看实时画面');
    return;
   }
   collapsed=false;
   failures=0;
   setMode();
   load();
  }
  listen(button,'click',e=>{
   toggle();
   // After a mouse click, Space belongs to the editor transport again.
   if(e.detail)button.blur();
  });
  // A captured gesture yields immediately and continues to the existing editor.
  const yieldView=e=>{if(!bar.contains(e.target))collapse()};
  for(const event of ['pointerdown','input','dragstart','drop','wheel'])listen(window,event,yieldView);
  listen(window,'focusin',e=>{
   if(e.target.matches?.('input,textarea,select,[contenteditable=true]'))collapse();
  });
  listen(window,'play',e=>{
   if(e.target.matches?.('#players video,#sound,#oldMedia video'))collapse();
  });
  listen(window,'keydown',e=>{
   if(e.target===button&&[' ','Enter'].includes(e.key)){
    e.preventDefault();e.stopPropagation();
    if(!e.repeat)toggle();
    return;
   }
   if(!['Control','Alt','Shift','Meta'].includes(e.key))collapse();
  });
  const watch=new MutationObserver(()=>{if(competing())collapse()});
  for(const el of [document.body,document.getElementById('viewer')]){
   if(el)watch.observe(el,{attributes:true,attributeFilter:['class']});
  }
  setMode();
  return {project,key,collapse,
   update(value){
    if(occupied())collapse();
    if(value.seq<=sequence)return;
    sequence=value.seq;
    const amount=Math.min(100,Math.max(0,Number(value.progress)||0));
    const label=String(value.message||'正在渲染');
    message.textContent=label;
    bar.title=label;
    percent.textContent=Math.floor(amount)+'%';
    meter.setAttribute('aria-valuenow',String(amount));
    fill.style.width=amount+'%';
    if(value.frame>target){
     target=value.frame;
     failures=0;
     load();
    }
   },
   dispose(){
    controller.abort();
    watch.disconnect();
    cancel();
    root.remove();
   }
  };
 }
 return {update,hide,clear};
})();
