'use strict';
// Two presentations share a single transport. The live timeline, its notes, and
// the edit position always refer to P. The reference never replaces P or A.
const comparison=(()=>{
 let reference=null,chosen=null,pinned=null,version=0,sourceOld=false;
 let index=-1,el=null,starts=[],tail=null,previousTime=null,oldEnd=0,frameJob=0,frameTimer;
 const audios=new Map();
 const active=()=>!!reference;
 const now=()=>tail??current;
 const total=()=>Math.max(duration(),oldEnd);
 const past=()=>active()&&(!P.clips.length||current>=duration()&&oldEnd>duration());
 function stop(){
  el?.pause?.();for(const a of audios.values())a.pause()
 }
 function dispose(){
  stop();clearTimeout(frameTimer);frameJob++;
  for(const a of [...audios.values(),...$('oldMedia').children]){
   a.removeAttribute('src');a.load?.()
  }
  $('oldMedia').replaceChildren();audios.clear();$('oldStill').hidden=true;$('oldStill').removeAttribute('src');
  $('oldStatus').hidden=true;el=reference=chosen=tail=previousTime=null;index=-1;starts=[];oldEnd=0;
 }
 function soundButtons(){
  for(const [id,old] of [['hearCurrent',false],['hearOld',true]]){
   const audible=sourceOld===old&&!muted;
   $(id).innerHTML=icon(audible?'Volume2':'VolumeX',14);
   $(id).setAttribute('aria-pressed',String(audible))
  }
  $('hearCurrent').disabled=!P.clips.length
 }
 function audio(old){
  sourceOld=old;muted=false;$('mute').innerHTML=icon('Volume2');
  applySound()
 }
 function applySound(){
  const silent=muted||active()&&sourceOld;
  if(activeEl)activeEl.muted=silent;
  music.muted=silent||audioRanges.silent(P?.sound,current);separated.sync();
  if(reference){soundButtons();sync()}
 }
 function display(){
  const on=active();
  document.body.classList.toggle('comparing',on);
  $('compare').setAttribute('aria-pressed',String(on));
  $('compare').title=on?'关闭同步对比':$('compare').disabled?'暂无可对比的上一版画面':'与上一版同步对比';
  $('compare').setAttribute('aria-label',$('compare').title);
  for(const id of ['oldLabel','oldPreview','currentLabel'])$(id).hidden=!on;
  $('currentEmpty').hidden=true;
  $('screen').hidden=!on&&!P.clips.length;
  $('blank').hidden=on||!!P.clips.length;
  for(const id of ['play','prev','next'])$(id).disabled=!total();
  if(!on){
   $('screen').style.removeProperty('top');$('screen').style.removeProperty('left');
   return
  }
  $('currentVersion').textContent='当前版 · 第 '+P.revision+' 版';
  const prev=reference.versions[0].id===chosen;
  $('versionPick').querySelector('span').textContent=(prev?'上一版 · ':'')+'第 '+reference.revision+' 版';
  $('versionPick').disabled=reference.versions.length===1;
  soundButtons()
 }
 function close(){
  const resume=playing&&!past();pause(false);version++;pinned=null;sourceOld=false;
  dispose();$('compare').disabled=!P.clips.length&&!canUndo;display();sizeScreen();applySound();updateClock();tracks();
  if(resume)play();else sendView()
 }
 async function open(key=null,time=null,keepSound=false){
  if(!P)return;
  const seq=++version,snapshot=P;
  $('compare').setAttribute('aria-busy','true');
  try{
   const result=await rpc('comparison',{...ver(),batch:key});
   if(seq!==version||P!==snapshot)return;
   if(!result.previous){
    if(!reference){$('compare').disabled=!result.versions.length;display()}
    return toast(result.versions.length?'这个版本的素材暂时不可用':'还没有可对比的上一版画面')
   }
   const resume=playing&&time==null,t=time??now();
   pause(false);dispose();
   reference=result;chosen=result.batch;pinned=key&&key===chosen?key:null;
   sourceOld=!P.clips.length||keepSound&&sourceOld;
   starts=[0];for(const c of result.previous.project.clips)starts.push(starts.at(-1)+len(c));
   oldEnd=starts.at(-1);
   display();sizeScreen();seek(t);tracks();applySound();
   if(key&&key!==chosen)toast('该次修改的原画面已不在历史中，已显示最近版本');
   if(resume&&now()<total())play()
  }catch(e){if(seq===version)toast('无法读取对比版本。'+e.message,4800)}
  finally{if(seq===version)$('compare').removeAttribute('aria-busy')}
 }
 function load(state,isNew){
  const was=active()&&!isNew,key=was?pinned:null;
  version++;dispose();$('compare').removeAttribute('aria-busy');
  if(!was){sourceOld=false;pinned=null}
  $('compare').disabled=!(state.hasComparison??state.canUndo);display();
  if(was&&!$('compare').disabled)open(key,null,true)
 }
 function fit(){
  if(!reference)return;
  const w=$('stage').clientWidth,h=$('stage').clientHeight,gap=12,label=27;
  const ratio=p=>{const [a,b]=p.ratio.split(':');return a/b};
  const r=[ratio(P),ratio(reference.previous.project)];
  // Pick the layout with the larger usable pair, including mixed aspect ratios.
  const side=Math.max(1,Math.min((w-24-gap)/(r[0]+r[1]),h-label-12));
  const vertical=Math.max(1,Math.min(w-24,(h-2*label-gap-10)/(1/r[0]+1/r[1])));
  const stack=vertical*vertical/(r[0]*r[1])>side*side*1.12;
  const widths=r.map(k=>stack?vertical:k*side),heights=r.map((k,i)=>widths[i]/k);
  let x=stack?w/2:(w-widths[0]-widths[1]-gap)/2;
  let y=(h-(stack?heights[0]+heights[1]+gap+2*label:side+label))/2;
  for(let i=0;i<2;i++){
   const screen=$(i?'oldPreview':'screen'),tag=$(i?'oldLabel':'currentLabel');
   const cx=stack?x:x+widths[i]/2;
   Object.assign(screen.style,{width:widths[i]+'px',height:heights[i]+'px',left:cx+'px',top:(y+label+heights[i]/2)+'px'});
   const tagWidth=stack?w-8:Math.min(158,(w-gap)/2);
   const left=stack?cx:i?clamp(cx,w/2+tagWidth/2+2,w-tagWidth/2):clamp(cx,tagWidth/2,w/2-tagWidth/2-2);
   Object.assign(tag.style,{left:left+'px',top:y+'px',width:Math.max(1,tagWidth)+'px'});
   if(stack)y+=heights[i]+gap+label;else x+=widths[i]+gap
  }
 }
 function media(c){
  const holder=$('oldMedia');
  let a=[...holder.children].find(a=>a.dataset.id===c.src);
  if(a)return a;
  a=document.createElement(reference.previous.assets[c.src].type==='image'?'img':'video');
  a.hidden=true;a.dataset.id=c.src;a.draggable=false;
  if(a.tagName==='VIDEO'){a.playsInline=true;a.muted=true;a.preload='auto'}
  const ready=()=>{
   if(el!==a||a.seeking||a.readyState<2)return;
   $('oldStill').hidden=true;$('oldStatus').hidden=true;clearTimeout(frameTimer);frameJob++
  };
  for(const name of ['load','seeked','playing','loadeddata'])a.addEventListener(name,ready);
  a.onerror=()=>{if(el===a)still(true)};
  a.src='/media/'+c.src;holder.append(a);return a
 }
 function still(error=false){
  clearTimeout(frameTimer);const ticket=++frameJob;
  if(!reference||!el)return;
  const t=now();
  frameTimer=setTimeout(async()=>{
   if(ticket!==frameJob||!reference||playing&&!error)return;
   try{
    const res=await request('/api/frame',{time:t,...ver(),comparison:chosen});
    if(ticket!==frameJob||!reference||!res.data)return;
    $('oldStill').src='data:image/jpeg;base64,'+res.data;$('oldStill').hidden=false;
    if(error){$('oldStatus').textContent='此素材仅能预览静帧';$('oldStatus').hidden=false}
   }catch{if(ticket===frameJob){$('oldStatus').textContent='对比画面加载失败';$('oldStatus').hidden=false}}
  },error?0:420)
 }
 function syncTracks(t,force){
  const p=reference.previous.project,assets=reference.previous.assets,used=new Set();
  if(sourceOld&&!muted&&playing&&t<oldEnd){
   for(const s of [p.sound,...(p.separated||[])]){
    if(!s||!s.vol)continue;
    const offset=t-s.at+(s.i||0);
    if(offset<(s.i||0)||offset>=(s.o??assets[s.src].dur))continue;
    used.add(s);
    let a=audios.get(s);
    if(!a){a=new Audio('/media/'+s.src);audios.set(s,a)}
    a.volume=s.vol;a.muted=audioRanges.silent(s,t);
    if(force||!a.seeking&&Math.abs(a.currentTime-offset)>(s.cuts?.length ? .04 : .08))a.currentTime=offset;
    if(a.paused)a.play().catch(()=>{})
   }
  }
  for(const [s,a] of audios)if(!used.has(s)&&!a.paused)a.pause()
 }
 function sync(force=false){
  if(!reference)return;
  const t=now(),cs=reference.previous.project.clips;
  const ended=t>=oldEnd&&oldEnd<duration();
  const empty=past();
  if(empty!==!$('currentEmpty').hidden){
   $('currentEmpty').hidden=!empty;
   $('currentEmpty').textContent=P.clips.length?'当前版已结束':'当前版没有画面'
  }
  if(empty){activeEl?.pause?.();music.pause();separated.pauseAll()}
  if(ended){
   stop();$('oldStatus').textContent='对比版本已结束';$('oldStatus').hidden=false;
   $('oldPreview').classList.add('ended');previousTime=null;return
  }
  if($('oldPreview').classList.contains('ended')){
   $('oldPreview').classList.remove('ended');$('oldStatus').hidden=true;force=true
  }
  let i=index<0?0:index;
  while(i<cs.length-1&&t>=starts[i+1]-1e-6)i++;
  while(i>0&&t<starts[i]-1e-6)i--;
  const c=cs[i];
  if(i!==index){
   index=i;force=true;
   const next=media(c);
   if(el&&next!==el){el.pause?.();el.hidden=true}
   el=next;el.hidden=false;el.style.objectFit=c.fill?'cover':'contain';
   $('oldStill').hidden=true;$('oldStatus').hidden=true;
   subtitle(c,$('oldCaption'),reference.previous.project.ratio);
   const ahead=cs[i+1]?media(cs[i+1]):null;
   for(const child of [...$('oldMedia').children])if(child!==el&&child!==ahead){child.pause?.();child.remove()}
  }
  if(el.tagName==='VIDEO'){
   const target=clamp(c.i+(t-starts[i])*c.rate,c.i,Math.max(c.i,c.o-.001));
   const diff=target-el.currentTime,stalled=playing&&!empty&&activeEl?.tagName==='VIDEO'&&(activeEl.seeking||activeEl.readyState<2);
   el.muted=muted||!sourceOld;el.volume=c.vol;
   if((force||!playing)&&Math.abs(diff)>.002||!el.seeking&&Math.abs(diff)>.09*c.rate){
    el.currentTime=target
   }
   const rate=c.rate*(Math.abs(diff)>.021&&Math.abs(diff)<=.09*c.rate?1+Math.sign(diff)*.055:1);
   if(el.playbackRate!==rate)el.playbackRate=rate;
   if(playing&&!stalled&&t<oldEnd&&!el.error){
    if(el.paused)el.play().catch(()=>{})
   }else if(!el.paused)el.pause()
  }
  if(!playing&&(force||previousTime!==t)&&(el.seeking||el.readyState<2||el.error))still(!!el.error);
  previousTime=t;syncTracks(t,force)
 }
 function seekTime(t){
  tail=active()&&t>duration()?clamp(t,duration(),total()):null;
  if(reference)sync(true)
 }
 function advance(dt){
  if(!past())return false;
  tail=Math.min(total(),now()+dt);
  if(tail>=total()-.00001){tail=total();pause();updateClock();return true}
  updateClock();raf=requestAnimationFrame(tick);return true
 }
 function cut(dir){
  if(!active())return false;
  const t=now(),points=[...starts,...P.clips.map((c,i)=>first(i)),duration()].sort((a,b)=>a-b);
  pause();seek(dir<0?(points.filter(v=>v<t-.08).at(-1)??0):(points.find(v=>v>t+.001)??total()));review.previewTarget();return true
 }
 function init(){
  on('compare',()=>active()?close():open());
  on('oldTap',()=>play());on('currentEmpty',()=>play());
  on('hearOld',()=>audio(true));on('hearCurrent',()=>audio(false));
  on('versionPick',()=>popup('versionPick',['选择对比画面',...reference.versions.map((v,i)=>['Film',(i?'':'上一版 · ')+'第 '+v.before+' 版',()=>open(i?v.id:null,null,true),v.id===chosen])]));
 }
 return {init,load,open,fit,sync,stop,seekTime,advance,cut,now,total,past,applySound,
  get active(){return active()},get listening(){return active()&&sourceOld}}
})();
