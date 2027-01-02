'use strict';
// A comparison has its own clock. It never seeks, saves or edits the timeline.
window.stylePlayer=(()=>{
 let dispose=null;
 function close(){
  const release=dispose;
  dispose=null;
  release?.();
 }
 function open(record,projectId){
  const versions=record?.versions?.filter(v=>v?.code);
  if(!projectId||!record?.id||!versions?.length){toast('暂无可预览的样片');return false}
  close();
  pause(false);
  const viewer=$('viewer'),stage=$('stage'),previous=document.activeElement;
  const controller=new AbortController(),{signal}=controller;
  const listen=(el,event,handler,capture=false)=>el.addEventListener(event,handler,{signal,capture});
  function add(parent,tag,cls,content){
   const el=document.createElement(tag);
   el.className=cls;
   if(content!==undefined)el.textContent=content;
   if(tag==='button')el.type='button';
   parent.append(el);
   return el;
  }
  function label(el,text,symbol,caption=''){
   el.title=text;
   el.setAttribute('aria-label',text);
   if(symbol)el.innerHTML=icon(symbol,16)+caption;
  }
  const root=add(stage,'section','stylePlayer');
  root.id='stylePreview';
  root.setAttribute('aria-label',record.title||'全片风格对比');
  viewer.classList.add('styleReview');
  const grid=add(root,'div','styleGrid'),bar=add(root,'div','styleBar');
  const count=versions.length,cols=Math.ceil(Math.sqrt(count));
  grid.style.setProperty('--style-cols',cols);
  grid.style.setProperty('--style-rows',Math.ceil(count/cols));
  const toggle=add(bar,'button','styleToggle');
  const clock=add(bar,'span','styleClock');
  const seek=add(bar,'input','styleSeek');
  seek.type='range';
  seek.min=0;
  seek.step='any';
  label(seek,'同步拖动进度');
  const total=add(bar,'span','styleTotal');
  const hint=add(bar,'span','styleHint');
  hint.innerHTML=icon('VolumeX',14)+(count>1?'静音对比':'静音预览');
  hint.title=record.title||'静音预览';
  const back=add(bar,'button','styleBack'),full=add(bar,'button','styleFull'),exit=add(bar,'button','styleExit');
  back.hidden=true;
  label(back,'返回分屏（Esc）','Columns2','<span>分屏</span>');
  label(full,'放大预览（F）','Maximize');
  label(exit,'关闭对比（Esc）','X','<span>关闭</span>');
  const items=[];
  let solo=null,expanded=false,desired=true,running=false,dragging=false;
  let pos=0,frame=0,epoch=0;
  let length=Math.max(0,...versions.map(v=>Number(v.duration)||0));
  function focusTile(item){
   solo=item;
   back.hidden=!item;
   for(const it of items){
    const selected=it===item;
    it.tile.classList.toggle('styleSolo',selected);
    it.tile.inert=!!item&&!selected;
    if(count>1)it.tile.setAttribute('aria-pressed',String(selected));
    label(it.tile,it.failed?'点击重试 '+it.name:selected?'返回分屏':(count>1?'放大 ':'')+it.name);
   }
  }
  function expand(){
   expanded=viewer.classList.toggle('styleExpanded');
   label(full,expanded?'还原大小（F）':'放大预览（F）',expanded?'Minimize':'Maximize');
  }
  function paint(){
   const shown=timecode(pos);
   if(clock.textContent!==shown)clock.textContent=shown;
   seek.value=pos;
   seek.style.setProperty('--progress',(length?pos*100/length:0)+'%');
  }
  function updateLength(){
   const values=items.filter(it=>!it.failed).map(it=>it.video.duration);
   if(values.length&&values.every(n=>isFinite(n)&&n>0))length=Math.min(...values);
   seek.max=length;
   total.textContent=timecode(length,false);
   pos=Math.min(pos,length);
   paint();
  }
  function showPlay(){
   label(toggle,desired?'暂停对比（空格）':'播放对比（空格）',desired?'Pause':'Play');
  }
  function stop(){
   epoch++;
   cancelAnimationFrame(frame);
   running=false;
   for(const {video} of items)video.pause();
  }
  function align(video){
   if(video.readyState>0&&Math.abs(video.currentTime-pos)>.001)video.currentTime=pos;
  }
  function move(seconds){
   stop();
   pos=Math.min(length,Math.max(0,seconds));
   if(pos>=length){desired=false;showPlay()}
   for(const it of items)if(!it.failed)align(it.video);
   paint();
   start();
  }
  function setPlay(wanted){
   desired=wanted;
   showPlay();
   if(!desired)move(pos);
   else if(pos>=length)move(0);
   else start();
  }
  // Wait for the whole group after every user seek. One failed sample must
  // not keep the other versions from playing.
  function start(){
   if(signal.aborted||running||dragging||!desired)return;
   const group=items.filter(it=>!it.failed).map(it=>it.video);
   if(!group.length){desired=false;showPlay();return}
   if(group.some(v=>v.readyState<3||v.seeking))return;
   running=true;
   const token=++epoch;
   for(const video of group){
    video.play().catch(err=>{
     if(token!==epoch||signal.aborted||video.error)return;
     setPlay(false);
     if(err.name!=='AbortError')toast('请点击播放按钮继续预览');
    });
   }
   const master=group[0];
   function tick(){
    if(token!==epoch||signal.aborted)return;
    pos=Math.min(length,master.currentTime);
    if(group.some(v=>v.ended)||pos>=length){move(length);return}
    for(const v of group){
     if(v!==master&&!v.seeking&&Math.abs(v.currentTime-pos)>.06)align(v);
    }
    paint();
    frame=requestAnimationFrame(tick);
   }
   frame=requestAnimationFrame(tick);
  }
  for(const version of versions){
   const tile=add(grid,'button','styleTile');
   const video=add(tile,'video','styleVideo');
   video.defaultMuted=true;
   video.muted=true;
   video.playsInline=true;
   video.preload='auto';
   video.disablePictureInPicture=true;
   video.tabIndex=-1;
   const badge=add(tile,'span','styleBadge');
   add(badge,'b','styleCode',version.code);
   add(badge,'span','styleName',version.name||'');
   const status=add(tile,'span','styleStatus','加载中…');
   const item={tile,video,name:version.code+' '+(version.name||''),failed:false};
   items.push(item);
   listen(video,'loadedmetadata',()=>{updateLength();align(video)});
   listen(video,'loadeddata',()=>{status.hidden=true});
   listen(video,'canplay',()=>{status.hidden=true;start()});
   listen(video,'seeked',start);
   listen(video,'waiting',()=>{
    if(!running||video.seeking||video.readyState>=3||video.ended)return;
    status.textContent='缓冲中…';
    status.hidden=false;
    move(pos);
   });
   listen(video,'error',()=>{
    item.failed=true;
    status.textContent='加载失败，点击重试';
    status.hidden=false;
    focusTile(solo);
    updateLength();
    move(pos);
   });
   listen(tile,'click',()=>{
    if(item.failed){
     stop();
     item.failed=false;
     status.textContent='加载中…';
     focusTile(solo);
     video.load();
    }else if(count>1)focusTile(solo?null:item);
    else setPlay(!desired);
   });
   video.src='/api/style-video?'+new URLSearchParams({project:projectId,record:record.id,code:version.code});
  }
  listen(toggle,'click',()=>setPlay(!desired));
  listen(exit,'click',close);
  listen(back,'click',()=>{const target=solo?.tile;focusTile(null);target?.focus({preventScroll:true})});
  listen(full,'click',expand);
  listen(seek,'pointerdown',e=>{if(e.button===0){dragging=true;stop()}});
  listen(seek,'input',()=>move(Number(seek.value)));
  function releaseSlider(){if(dragging){dragging=false;start()}}
  listen(window,'pointerup',releaseSlider,true);
  listen(window,'pointercancel',releaseSlider,true);
  listen(window,'blur',releaseSlider);
  listen(window,'pointerdown',e=>{
   if(e.target.closest('#editing,#library .asset,#reviewComposer,#reviewPanel .noteItem,#allNotes'))close();
  },true);
  listen(window,'keydown',e=>{
   if(e.isComposing||document.querySelector('dialog[open]')||e.altKey)return;
   if(!root.contains(e.target)&&e.target.closest('input,textarea,select,[contenteditable=true]'))return;
   const key=e.key.toLowerCase();
   if(e.ctrlKey||e.metaKey){
    if(root.contains(e.target)&&['d','a'].includes(key)){e.preventDefault();e.stopImmediatePropagation()}
    return;
   }
   if(key===' '&&!root.contains(e.target)&&e.target.closest('button,summary'))return;
   if(key==='escape'){if(solo)focusTile(null);else if(expanded)expand();else close()}
   else if(key===' '){if(!e.repeat)setPlay(!desired)}
   else if(key==='f'){if(!e.repeat)expand()}
   else if(['arrowright','arrowleft',',','.','home','end'].includes(key)){
    desired=false;showPlay();
    const delta=key===',' ? -0.5 : key==='.' ? 0.5 : (key==='arrowright'?1:-1)*(e.shiftKey?1:1/30);
    move(key==='home'?0:key==='end'?length:pos+delta);
   }else if(!['delete','backspace','s','t','m','a','arrowup','arrowdown'].includes(key))return;
   e.preventDefault();
   e.stopImmediatePropagation();
  },true);
  dispose=()=>{
   const restore=root.contains(document.activeElement);
   controller.abort();
   stop();
   root.remove();
   viewer.classList.remove('styleReview','styleExpanded');
   for(const {video} of items){video.removeAttribute('src');video.load()}
   if(restore&&previous?.isConnected)previous.focus({preventScroll:true});
   sizeScreen();
  };
  focusTile(null);
  updateLength();
  showPlay();
  toggle.focus({preventScroll:true});
  start();
  return true;
 }
 return {open,close,active:()=>!!dispose};
})();
