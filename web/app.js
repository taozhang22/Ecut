'use strict';
const $=id=>document.getElementById(id), on=(id,fn)=>$(id).onclick=fn;
const icon=(name,size)=>'<svg class="'+name+'" aria-hidden="true" viewBox="0 0 24 24" '+(size?'style="--sz:'+size+'px"':'')+'>'+icons[name]+'</svg>';
document.querySelectorAll('[data-i]').forEach(el=>el.outerHTML=icon(el.dataset.i,el.dataset.size));
const esc=s=>String(s).replace(/[&<>"']/g,v=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[v]));
const clamp=(v,a,b)=>Math.min(b,Math.max(a,v)), pad=x=>String(x).padStart(2,'0');
function timecode(v,precise=true){
 const t=Math.round(v*100);
 return (t>=360000?pad(Math.floor(t/360000))+':':'')+pad(Math.floor(t/6000)%60)+':'+pad(Math.floor(t/100)%60)+(precise?'.'+pad(t%100):'');
}
let P,A,current=0,sel=0,busy=false,playing=false,muted=false,activeEl,activeIndex=-1,raf,stamp,toastTimer,drag=null,scale=1,canUndo=false,canRedo=false,eventKey='',folder='',savingView,polling=false,exporting=false;
const dialog=$('dialog'),menu=$('menu'),music=$('sound'),len=c=>(c.o-c.i)/c.rate,first=n=>P.clips.slice(0,n).reduce((a,c)=>a+len(c),0),duration=()=>first(P.clips.length),selected=()=>P.clips[sel];
const seekPosition=$('seekPosition'),jumps=[...document.querySelectorAll('.seekJump')];
let scrub=null;
function locate(t){
 let a=0;
 for(let i=0;i<P.clips.length;i++){a+=len(P.clips[i]);if(t<a-.000001)return i}
 return Math.max(0,P.clips.length-1)
}
function toast(msg,ms=2800){clearTimeout(toastTimer);$('toast').textContent=msg;$('toast').hidden=false;toastTimer=setTimeout(()=>$('toast').hidden=true,ms)}
function status(msg='已保存到本机',name='CircleCheck'){$('status').innerHTML=icon(name)+esc(msg)}
async function request(path,body){
 const r=await fetch(path,body!==undefined?{method:'POST',headers:{'X-Editor':'frame','Content-Type':'application/json'},body:JSON.stringify(body)}:{});
 const data=await r.json();if(!r.ok)throw new Error(data.error||'请求失败');return data
}
const rpc=(action,data={})=>request('/api/action',{action,...data});
const ver=()=>({id:P.id,expected:P.revision});
function sendView(){
 clearTimeout(savingView);if(!P||busy)return;
 const data={time:current,selection:sel+1,playing,...ver()};
 savingView=setTimeout(()=>rpc('view',data).catch(()=>{}),110)
}
function accept(state,reset=false){
 pause(false);
 const isNew=!P||state.id!==P.id;
 P=state.project;A=state.assets;canUndo=state.canUndo;canRedo=state.canRedo;
 eventKey=state.event.key;
 if(isNew||reset)$('zoom').value=0;
 if(isNew||!P.clips.length){preview.clear();$('players').replaceChildren();activeEl=null}
 if(isNew)closeLib();
 activeIndex=-1;
 current=clamp(state.view.time,0,duration());sel=clamp(state.view.selection-1,0,Math.max(0,P.clips.length-1));
 if(P.clips.length&&locate(current)!==sel)sel=locate(current);
 $('name').textContent=P.name;$('demoMark').hidden=!P.demo;
 $('import').title=P.demo?'导入视频或图片会自动新建项目，示例会保留':'导入视频、图片或音频（Ctrl I）';
 $('ratio').querySelector('span').textContent=P.ratio;
 $('undo').disabled=!canUndo;$('redo').disabled=!canRedo;
 $('num').textContent=$('mediaCount').textContent=P.assets.length;
 const blank=!P.clips.length;
 ['export','play','prev','next','volume','split','speed','scale','copy','remove','properties','titleTool','textLabel','videoLabel'].forEach(k=>$(k).disabled=blank);
 $('blank').hidden=!blank;$('screen').hidden=blank;
 if(!P.sound){music.pause();music.removeAttribute('src');delete music.dataset.id}
 else if(music.dataset.id!==P.sound.src){music.src='/media/'+P.sound.src;music.dataset.id=P.sound.src}
 review.load(isNew);library();sizeScreen();tracks();refreshPlayer(true);setControls();updateClock();status();
}
async function act(action,params={},reset=false){
 if(busy||!P)return false;
 pause(false);clearTimeout(savingView);busy=true;status('正在保存…','Save');
 try{const reply=await rpc(action,{...ver(),...params});accept(reply,reset);return true}
 catch(e){toast(e.message,4000);try{accept(await rpc('state'))}catch{status('连接已断开','Info')}return false}
 finally{busy=false}
}
function edit(operations,t=current,n=sel){
 return act('edit',{operations,time:t,selection:n+1})
}
function setClip(props,t=current){return edit([{op:'set_clip',clip:sel+1,...props}],t)}
async function sync(){
 if(!P||busy||polling||drag||scrub||dialog.open)return;
 polling=true;
 try{
  const prev=P;
  let state=await rpc('poll');
  if(prev!==P||busy||drag||scrub||dialog.open)return;
  if(state.id!==P.id||state.revision!==P.revision){
   state=await rpc('state');
   if(prev!==P||busy||drag||scrub||dialog.open)return;
   menu.hidden=true;accept(state);status('时间线已同步','CheckCheck');setTimeout(()=>{if(!busy)status()},1800);
   if(state.view.playing)play();
  }else if(state.event.key!==eventKey){
   eventKey=state.event.key;pause(false);seek(state.event.time,false);
   if(state.event.action==='play')play()
  }else if($('status').textContent.includes('断开'))status()
 }catch{status('本机连接已断开','Info')}finally{polling=false}
}
function sizeScreen(){
 if(!P)return;
 const [x,y]=P.ratio.split(':').map(Number),r=x/y;
 const room=innerHeight-(innerWidth-24)/r;
 const stack=innerWidth<=940&&innerHeight>840&&room>625;
 document.body.classList.toggle('roomy',stack);
 document.body.classList.toggle('extended',stack&&room>815);
 if(stack)closeLib();
 const av=$('stage'),w=Math.min(av.clientWidth-(av.clientWidth<540?20:36),Math.max(20,av.clientHeight-17)*r);
 $('screen').style.width=w+'px';$('screen').style.height=w/r+'px';
}
function subtitle(c){
 const e=$('caption'),[a,b]=P.ratio.split(':').map(Number);
 e.width=Math.round(a*1080/Math.min(a,b));e.height=Math.round(b*1080/Math.min(a,b));
 if(!c||!c.text.trim())return;
 const ctx=e.getContext('2d'),lines=c.text.split('\n');let size=Math.round(10.8*c.size);
 do{ctx.font='bold '+size+'px "Microsoft YaHei"';if(size<=8||lines.every(s=>ctx.measureText(s).width<e.width*.9)&&size*lines.length*1.3<e.height*.9)break;size--}while(size);
 ctx.textAlign='center';ctx.textBaseline='middle';ctx.strokeStyle='#141418';ctx.lineWidth=Math.max(2,size*.11);ctx.lineJoin='round';ctx.fillStyle=c.color;
 const y=clamp(e.height*c.pos/100,lines.length*size*.65,e.height-lines.length*size*.65);
 lines.forEach((s,j)=>{let p=[s,e.width/2,y+size*1.3*(j-(lines.length-1)/2)];ctx.strokeText(...p);ctx.fillText(...p)})
}
// A paused video surface can be discarded by the browser. Keep a separate
// frame across seeks and only hand the screen back once the player is ready.
const preview=(()=>{
 const still=$('still'),caption=$('caption'),message=$('previewStatus');
 const probe=document.createElement('canvas');
 probe.width=16;probe.height=16;
 const pixels=probe.getContext('2d',{willReadFrequently:true});
 const retry=new WeakSet();
 let pending=null,timer,loading=false,queued=null;
 function finish(){
  clearTimeout(timer);pending=queued=null;message.hidden=true
 }
 function clear(){
  finish();still.hidden=true;still.width=0;caption.hidden=false
 }
 function hasPicture(source){
  if(!pixels)return true;
  pixels.clearRect(0,0,16,16);pixels.drawImage(source,0,0,16,16);
  return pixels.getImageData(0,0,16,16).data.some((v,i)=>i%4!==3&&v>1)
 }
 function paint(source,fit,baked=false){
  const w=source.videoWidth||source.naturalWidth,h=source.videoHeight||source.naturalHeight;
  if(!w||!h)return false;
  const scale=Math.min(1,1920/Math.max(w,h)),width=Math.max(1,Math.round(w*scale)),height=Math.max(1,Math.round(h*scale));
  try{
   // Some decoders signal "ready" but return an empty surface after a seek.
   // Verify an all-black sample against the local frame, including real fades.
   if(source.tagName==='VIDEO'&&!playing&&!hasPicture(source))return false;
   if(still.width!==width)still.width=width;
   if(still.height!==height)still.height=height;
   still.getContext('2d',{alpha:false,willReadFrequently:true}).drawImage(source,0,0,width,height);
   still.style.objectFit=fit;still.hidden=false;caption.hidden=baked;
   return true
  }catch{return false}
 }
 function ready(el){
  return !el.error&&(el.tagName==='VIDEO'?el.readyState>=2&&!el.seeking&&el.videoWidth>0:el.complete&&el.naturalWidth>0)
 }
 function hold(){
  if(still.hidden&&activeEl&&ready(activeEl))paint(activeEl,activeEl.style.objectFit)
 }
 function present(el,started=false){
  if(el!==activeEl||!ready(el))return false;
  if(el.tagName==='VIDEO'&&!playing){
   if(!paint(el,el.style.objectFit))return false
   retry.delete(el)
  }else{
   if(el.tagName==='VIDEO'&&(!started||el.paused||el.readyState<3))return false;
   still.hidden=true;caption.hidden=false
  }
  finish();return true
 }
 // Only one local decode at a time. A late result must never replace a
 // newer seek, a different revision, or a video which has resumed playing.
 function valid(job){
  return pending===job&&job.project===P&&job.el===activeEl&&job.index===activeIndex&&job.time===current
 }
 async function fallback(job){
  if(!valid(job)||drag?.type==='trim')return;
  if(loading){queued=job;return}
  loading=true;
  try{
   const frame=await request('/api/frame',{time:job.time,...ver()});
   if(!valid(job))return;
   if(frame.clip!==job.index+1||!frame.data)throw Error();
   const img=new Image();
   img.src='data:image/jpeg;base64,'+frame.data;
   await img.decode();
   if(!valid(job))return;
   // The server has already composited the titles and letterboxing.
   if(!paint(img,'contain',true))throw Error();
   if(!playing&&job.el.tagName==='VIDEO'&&ready(job.el)&&hasPicture(img))retry.add(job.el);
   finish()
  }catch{
   if(valid(job)){message.textContent='当前画面加载失败，点播放重试';message.hidden=false}
  }finally{
   loading=false;
   if(queued){const next=queued;queued=null;fallback(next)}
  }
 }
 function update(){
  finish();
  if(!activeEl||present(activeEl))return;
  const job=pending={project:P,index:activeIndex,el:activeEl,time:current};
  message.textContent='正在加载画面…';message.hidden=!still.hidden;
  timer=setTimeout(()=>{
   if(pending!==job||present(job.el,true)||!valid(job))return;
   message.hidden=false;fallback(job)
  },activeEl.error?0:180)
 }
 function loaded(event){
  if(pending||caption.hidden)present(event.target,event.type==='playing')
 }
 still.addEventListener('contextrestored',update);
 document.addEventListener('visibilitychange',()=>{if(!document.hidden&&!playing&&(pending||still.hidden||caption.hidden))update()});
 function recover(el,src){
  if(!retry.delete(el)&&!el.error)return;
  // load() alone may reuse the same broken bytes from the media cache.
  el.src='/media/'+src+'?retry='+Date.now();
  el.load()
 }
 return {clear,hold,loaded,update,recover}
})();
function player(c){
 let el=$('p'+c.src);
 if(el)return el;
 el=document.createElement(A[c.src].type==='image'?'img':'video');
 el.id='p'+c.src;el.hidden=true;el.preload='auto';el.playsInline=true;el.draggable=false;
 for(const event of ['load','loadeddata','seeked','canplay','playing'])el.addEventListener(event,preview.loaded);
 el.onwaiting=()=>{if(el===activeEl&&playing)preview.update()};
 el.onerror=()=>{if(el===activeEl){pause();preview.update();toast('播放加载失败，已请求静帧预览，点播放重试',4000)}};
 el.src='/media/'+c.src;$('players').append(el);return el
}
function syncAudio(force=false){
 const s=P.sound;if(!s)return;
 music.volume=s.vol;music.muted=muted;
 const offset=current-s.at;
 if(offset<0||offset>=A[s.src].dur||current>=duration()){music.pause();return}
 if(force||Math.abs(music.currentTime-offset)>.23)music.currentTime=offset;
 if(playing&&music.paused)music.play().catch(()=>{});
 if(!playing)music.pause()
}
function refreshPlayer(force=false){
 const idx=locate(current),c=P.clips[idx];
 if(!c){if(activeEl)activeEl.hidden=true;return}
 if(idx!==activeIndex||force){
  const el=player(c);
  if(playing||el!==activeEl)preview.hold();
  if(activeEl&&activeEl!==el){activeEl.pause?.();activeEl.hidden=true}
  activeEl=el;activeIndex=idx;el.hidden=false;
  el.style.objectFit=c.fill?'cover':'contain';
  if(el.tagName==='VIDEO'){
   if(playing)preview.recover(el,c.src);
   el.muted=muted;el.volume=c.vol;el.playbackRate=c.rate;
   const target=clamp(c.i+(current-first(idx))*c.rate,c.i,Math.max(c.i,c.o-.001));
   if(Math.abs(el.currentTime-target)>.002||el.ended)el.currentTime=target;
   if(playing&&el.paused)el.play().catch(err=>{if(err.name!=='AbortError'&&activeEl===el){pause();toast('点击播放以继续预览')}})
  }
  const next=P.clips[idx+1];
  if(next)player(next);
  for(const old of [...$('players').children])if(old!==el&&old.id!=='p'+next?.src){old.pause?.();old.remove()}
  subtitle(c);preview.update();stamp=performance.now()
 }
 syncAudio(force)
}
function updateClock(follow=true){
 const total=duration(),now=timecode(current),end=timecode(total);
 $('time').textContent=now;$('duration').textContent=end;
 $('time').title='总时长 '+end;
 if(seekPosition.max!==String(total||1))seekPosition.max=total||1;
 seekPosition.disabled=!total;
 seekPosition.value=current;
 seekPosition.setAttribute('aria-valuetext',now+' / '+end);
 const fraction=total?clamp(current/total,0,1):0;
 seekPosition.style.setProperty('--played','calc('+fraction*100+'% + '+(6.5-fraction*13)+'px)');
 for(const b of jumps)b.disabled=!total||(+b.dataset.delta<0?current<=0:current>=total-.000001);
 const x=current*scale;
 $('needle').style.left=x+'px';
 review.clock();
 const scroll=$('scroll');
 if(follow&&(x<scroll.scrollLeft||x>scroll.scrollLeft+scroll.clientWidth-8))
   scroll.scrollLeft=x-scroll.clientWidth*.32
}
function seek(t,report=true,follow=true){
 if(!P)return;
 current=clamp(t,0,duration());
 const i=locate(current);
 if(sel!==i){sel=i;tracks();setControls()}
 refreshPlayer(true);updateClock(follow);if(report)sendView()
}
function pause(report=true){
 const wasPlaying=playing;
 playing=false;cancelAnimationFrame(raf);
 activeEl?.pause?.();music.pause();$('play').innerHTML=icon('Play');
 if(wasPlaying)preview.update();
 review.clock();
 if(report)sendView()
}
function tick(){
 if(!playing)return;
 let now=performance.now(),c=P.clips[activeIndex];
 if(!c){pause();return}
 let next=first(activeIndex)+len(c);
 if(activeEl.tagName==='VIDEO'){
  if(!activeEl.seeking&&activeEl.readyState>=2)current=clamp(first(activeIndex)+(activeEl.currentTime-c.i)/c.rate,first(activeIndex),next);
  if(activeEl.ended||current>=next-.006)current=next;
 }else current+=Math.max(0,now-stamp)/1000;
 stamp=now;
 if(current>=duration()-.00001){current=duration();pause();updateClock();return}
 if(locate(current)!==activeIndex){sel=locate(current);refreshPlayer(true);tracks();setControls()}
 syncAudio();updateClock();raf=requestAnimationFrame(tick)
}
function play(){
 if(!P?.clips.length||busy)return;
 if(playing){pause();return}
 if(current>=duration()-.01)seek(0);
 playing=true;$('play').innerHTML=icon('Pause');refreshPlayer(true);sendView();raf=requestAnimationFrame(tick)
}
on('play',play);on('tap',play);
function jumpSeconds(delta){
 if(!P?.clips.length||busy||drag||scrub)return;
 const target=clamp(Math.round((current+delta)*1e6)/1e6,0,duration());
 if(target>=duration()-.000001)pause(false);
 seek(target)
}
for(const b of jumps)b.onclick=()=>jumpSeconds(+b.dataset.delta);
function showSeekHint(e){
 if(!P||seekPosition.disabled)return;
 const rect=seekPosition.getBoundingClientRect(),hint=$('seekHint');
 const x=clamp(e.clientX-rect.left,6.5,rect.width-6.5);
 hint.textContent=timecode((x-6.5)/Math.max(1,rect.width-13)*duration());
 hint.style.left=clamp(x,Math.min(40,rect.width/2),Math.max(rect.width-40,rect.width/2))+'px';
 hint.hidden=false
}
seekPosition.onpointerdown=e=>{
 if(e.button!==0||busy||scrub||drag){e.preventDefault();return}
 scrub={id:e.pointerId,resume:playing};
 pause(false);showSeekHint(e)
};
seekPosition.onpointermove=showSeekHint;
seekPosition.onpointerleave=()=>{if(!scrub)$('seekHint').hidden=true};
seekPosition.oninput=()=>{
 if(!P||busy){if(P)updateClock();return}
 const t=seekPosition.valueAsNumber;
 if(t>=duration()-.000001)pause(false);
 seek(t,!scrub)
};
function finishScrub(e){
 if(!scrub||e.pointerId!=null&&e.pointerId!==scrub.id)return;
 const again=scrub.resume&&e.type==='pointerup'&&current<duration()-.01;
 scrub=null;$('seekHint').hidden=true;
 if(again)play();else sendView()
}
window.addEventListener('pointerup',finishScrub);
window.addEventListener('pointercancel',finishScrub);
window.addEventListener('blur',finishScrub);
on('prev',()=>{pause();const n=locate(current);seek(first(Math.max(0,n-(current-first(n)<.08?1:0))))});
on('next',()=>{pause();seek(first(locate(current)+1))});
on('mute',()=>{muted=!muted;$('mute').innerHTML=icon(muted?'VolumeX':'Volume2');if(activeEl)activeEl.muted=muted;music.muted=muted});
on('full',()=>{$('full').innerHTML=icon(document.body.classList.toggle('large')?'Minimize':'Maximize');sizeScreen()});
function setControls(){
 const c=selected();
 $('trimCommit').hidden=true;
 $('segmentName').textContent=c?A[c.src].name:'';
 $('editIn').disabled=$('editOut').disabled=!c;
 $('editIn').value=c?c.i.toFixed(3):'';
 $('editOut').value=c?c.o.toFixed(3):'';
 $('segmentDuration').value=c?timecode(len(c)):'—';
 $('shiftLeft').disabled=!c||sel<=0;
 $('shiftRight').disabled=!c||sel>=P.clips.length-1;
 $('clipName').textContent=c?A[c.src].name:'未选中片段';
 $('speed').querySelector('span').textContent=c?Number(c.rate.toFixed(2))+'×':'1×';
 $('volume').querySelector('span').textContent=Math.round((c?.vol??1)*100)+'%';
 $('volume').disabled=!c||!A[c.src].audio;
 $('volume').title=$('volume').disabled?'当前片段没有原声':'调整片段原声';
 $('scale').querySelector('span').textContent=c?.fill?'填充':'适应';
 $('details').textContent=P.clips.length+' 个片段　·　'+P.ratio+'　·　'+timecode(duration(),false)
}
function addRow(text,id){return '<button class="trackAdd" id="'+id+'">'+icon('Plus')+text+'</button>'}
function tracks(){
 if(!P)return;
 const d=duration(),width=Math.max(80,($('scroll').clientWidth-12)*Math.pow(2,+$('zoom').value/19));
 scale=width/(d||15);
 $('lane').style.width=width+'px';
 let step=[.05,.1,.2,.25,.5,1,2,3,4,5,10,15,20,30,60,120,180,300,600,1200,2400,3600,7200,14400,28800,86400].find(x=>x*scale>=60)||86400;
 let marks='';
 for(let n=0;n*step/5*scale<width&&n<50000;n++){
   const t=n*step/5,x=t*scale,major=n%5===0;
   marks+='<div class="tick '+(major?'major':'')+'" style="left:'+x+'px">'+(major&&x<width-36?'<span>'+timecode(t,step<1)+'</span>':'')+'</div>'
 }
 $('ticks').innerHTML=marks;
 review.markers();
 let x=0,clips='',subs='';
 P.clips.forEach((c,n)=>{
   const a=A[c.src],w=len(c)*scale,name=esc(a.name),style='left:'+x+'px;width:'+Math.max(1,w-2)+'px';
   clips+='<div data-index="'+n+'" title="'+name+' · '+timecode(len(c))+'" class="clip '+(n===sel?'selected':'')+'" style="'+style+'"><div class="clipThumb" style="background-image:url(/thumb/'+c.src+')"></div>'+
    (w>49?'<div class="clipCaption ellipsis">'+name+(c.rate!==1?' · '+c.rate+'×':'')+'</div>':'')+
    (n===sel&&w>25?'<div class="trim left" data-side="i"></div><div class="trim right" data-side="o"></div>':'')+'</div>';
   if(c.text)subs+='<div class="sub ellipsis" style="'+style+'" data-index="'+n+'">'+esc(c.text)+'</div>';
   x+=w
 });
 $('film').innerHTML=clips||addRow('导入画面','filmAdd');
 $('titles').innerHTML=subs||addRow('添加文字','subAdd');
 if(!clips)on('filmAdd',()=>choose());
 if(!subs)on('subAdd',textDialog);
 const s=P.sound;
 if(!s||s.at>=d){
  $('wave').innerHTML=addRow(s?'调整音频':'添加音频','waveAdd');on('waveAdd',soundDialog)
 }else{
  const asset=A[s.src],w=scale*Math.min(d-s.at,asset.dur);
  $('wave').innerHTML='<div id="audioBlock" style="left:'+s.at*scale+'px;width:'+w+'px"><canvas id="envelope"></canvas><span class="ellipsis">'+esc(asset.name)+'</span></div>';
  const canvas=$('envelope'),bars=asset.wave||[],h=canvas.height=84,cw=canvas.width=Math.min(12000,Math.ceil(w)*2),ctx=canvas.getContext('2d');
  ctx.fillStyle='#318b79';
  for(let i=0;i<cw;i+=4){
   const b=bars[Math.floor(i/cw*bars.length*Math.min(1,(d-s.at)/asset.dur))]||0;
   let v=Math.max(2,b*.44*s.vol**.5);ctx.fillRect(i,h*.68-v*.5,2.4,v)
  }
  on('audioBlock',soundDialog)
 }
 updateClock(false)
}
function zoom(v){$('zoom').value=clamp(v,0,100);tracks();$('scroll').scrollLeft=current*scale-$('scroll').clientWidth*.4}
$('zoom').oninput=e=>zoom(+e.target.value);
on('zoomIn',()=>zoom(+$('zoom').value+10));on('zoomOut',()=>zoom(+$('zoom').value-10));on('fit',()=>zoom(0));
function pointerTime(e){return clamp((e.clientX-$('lane').getBoundingClientRect().left)/scale,0,duration())}
let lastPress=null;
$('timeline').onpointerdown=e=>{
 if(busy||e.button!==0||!P.clips.length||e.target.closest('button')||!e.target.closest('#lane'))return;
 const clip=e.target.closest('.clip'),sub=e.target.closest('.sub');
 if(!clip&&!sub&&!e.target.closest('#ticks'))return;
 e.preventDefault();pause();
 if(sub){seek(first(+sub.dataset.index));textDialog();return}
 if(!clip){drag={type:'seek'};seek(pointerTime(e),false,false);return}
 const n=+clip.dataset.index,side=e.target.dataset.side;
 if(!side&&lastPress?.n===n&&performance.now()-lastPress.t<380&&Math.abs(e.clientX-lastPress.x)<6){
  sel=n;lastPress=null;seek(pointerTime(e));properties();return
 }
 lastPress=side?null:{n,t:performance.now(),x:e.clientX};
 const c=P.clips[n];
 sel=n;drag={type:side?'trim':'clip',n,side,x:e.clientX,scale,start:first(n),c:{...c},to:n};
 if(!side)seek(clamp(pointerTime(e),first(n),first(n+1)-.001),false,false);
 tracks();setControls()
};
document.addEventListener('pointermove',e=>{
 if(!drag)return;
 const b=drag;
 if(b.type==='seek'){seek(pointerTime(e),false,false);return}
 const dx=e.clientX-b.x;
 if(b.type==='trim'){
  const c=P.clips[b.n],a=A[c.src],delta=dx/b.scale*c.rate;
  if(b.side==='i')c.i=clamp(b.c.i+delta,0,c.o-.051*c.rate);
  else c.o=clamp(b.c.o+delta,c.i+.051*c.rate,a.type==='image'?3600:a.dur);
  current=b.start+(b.side==='i'?0:len(c)-.002);tracks();refreshPlayer(true);setControls();
  status('片段时长 '+timecode(len(c)),'Scissors')
 }else if(Math.abs(dx)>5||b.moved){
  b.moved=true;
  const to=locate(pointerTime(e));b.to=to;
  $('film').querySelectorAll('.clip').forEach((el,i)=>{
   el.classList.toggle('moving',i===b.n);
   el.classList.toggle('before',to===i&&to<b.n);
   el.classList.toggle('after',to===i&&to>b.n)
  })
 }
});
function dropDrag(e){
 if(!drag)return;
 const b=drag;drag=null;
 if(b.type==='trim'){
  const val=P.clips[b.n][b.side];P.clips[b.n]=b.c;
  if(e.type==='pointercancel'||val===b.c[b.side]){tracks();seek(b.start);status();return}
  return setClip({[b.side]:val},b.start)
 }
 if(b.type==='clip'&&b.moved&&b.n!==b.to&&e.type!=='pointercancel')return moveClip(b.to);
 if(b.type==='clip'&&b.moved)tracks();
 sendView()
}
document.addEventListener('pointerup',dropDrag);document.addEventListener('pointercancel',dropDrag);
function moveClip(to){
 const t=to>sel?first(to+1)-len(selected()):first(to);
 return edit([{op:'move',clip:sel+1,to:to+1}],t,to)
}
on('split',()=>{if(!selected())return;const i=locate(current);if(current-first(i)<.05||first(i+1)-current<.05)return toast('把播放头移到片段中间再分割');edit([{op:'split',time:current}],current,i+1)});
on('copy',()=>edit([{op:'duplicate',clip:sel+1}],first(sel+1),sel+1));
on('remove',()=>edit([{op:'delete',clip:sel+1}],first(sel),Math.max(0,Math.min(sel,P.clips.length-2))));
on('undo',()=>act('undo'));on('redo',()=>act('redo'));
on('scale',()=>setClip({fill:!selected().fill}));

function popup(anchor,items){
 menu.innerHTML=items.map((item,n)=>!item?'<div class="line"></div>':typeof item==='string'?'<div class="label">'+esc(item)+'</div>':'<button data-id="'+n+'" class="'+(item[3]?'chosen':'')+'">'+icon(item[3]?'Check':item[0])+'<span class="ellipsis">'+esc(item[1])+'</span></button>').join('');
 menu.querySelectorAll('button').forEach(b=>b.onclick=()=>{menu.hidden=true;items[+b.dataset.id][2]()});
 const r=$(anchor).getBoundingClientRect();menu.hidden=false;
 menu.style.top=(innerHeight-r.bottom<menu.offsetHeight+12?Math.max(7,r.top-menu.offsetHeight-6):r.bottom+6)+'px';
 menu.style.left=clamp(r.left,8,innerWidth-menu.offsetWidth-8)+'px'
}
document.addEventListener('pointerdown',e=>{if(!menu.contains(e.target))menu.hidden=true});
function modal(title,html,apply,label='确定',locked=false,keepLibrary=false){
 pause();menu.hidden=true;if(!keepLibrary)closeLib();
 dialog.innerHTML='<div class="row"><h2>'+esc(title)+'</h2>'+(locked?'':'<button id="xDlg" class="icon" title="关闭">'+icon('X')+'</button>')+'</div>'+html+(apply?'<div class="row end"><button id="closeDlg">取消</button><button class="primary" id="applyDlg">'+label+'</button></div>':'');
 dialog.oncancel=e=>{if(locked)e.preventDefault()};
 if(!locked)on('xDlg',()=>dialog.close());
 if(apply){
  on('closeDlg',()=>dialog.close());
  on('applyDlg',()=>{const done=apply();if(done!==false)dialog.close()})
 }
 if(!dialog.open)dialog.showModal()
}
const field=(label,html,cls='')=>'<label class="field '+cls+'">'+label+html+'</label>';
const input=(id,val,max=100000,min=0,step=.01)=>'<input type="number" id="'+id+'" step="'+step+'" min="'+min+'" max="'+max+'" value="'+val+'">';
const select=(id,items,value)=>'<select id="'+id+'">'+items.map(k=>'<option '+(String(k[0])===String(value)?'selected':'')+' value="'+esc(k[0])+'">'+esc(k[1])+'</option>').join('')+'</select>';
function slider(label,id,val,min=0,max=100){return field(label,'<input id="'+id+'" type="range" min="'+min+'" max="'+max+'" value="'+val+'"><output id="'+id+'Val">'+val+'%</output>','row')}
function listen(id,fn=()=>{}){$(id).oninput=()=>{$(id+'Val').value=$(id).value+'%';fn()}}
function num(id){return +$(id).value}
function itemName(mode){
 const initial=mode==='new'?'未命名项目':P.name;
 modal(mode==='new'?'新建项目':'重命名项目',field('项目名称','<input id="titleValue" maxlength="70" value="'+esc(initial)+'">'),()=>{
  const name=$('titleValue').value.trim();if(!name){$('titleValue').focus();return false}
  if(mode==='new')act('new',{name},true);else edit([{op:'rename',name}])
 });
 $('titleValue').select();$('titleValue').onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing)$('applyDlg').click()}
}
on('projects',async()=>{
 const info=await request('/api/projects');
 popup('projects',[['FilePlus2','新建空白项目',()=>itemName('new')],['Pencil','重命名',()=>itemName('name')],['Clapperboard','新建示例项目',()=>act('new',{demo:true},true)],null,'本机项目',...info.items.map(p=>['Film',p.name,()=>act('open',{projectId:p.id},true),P.id===p.id]),null,['Keyboard','操作指南',help]])
});
on('ratio',()=>popup('ratio',['画布比例',...['16:9','9:16','1:1','4:3','3:4'].map(r=>['RectangleHorizontal',r,()=>edit([{op:'ratio',ratio:r}]),P.ratio===r])]));
const speeds=[.5,.75,1,1.25,1.5,1.75,2];
on('speed',()=>popup('speed',['播放速度',...speeds.map(r=>['Gauge',r+'×',()=>setClip({rate:r},first(sel)),selected().rate===r])]));
function properties(){
 const c=selected();if(!c)return;const a=A[c.src],max=a.type==='image'?3600:a.dur;
 const choices=[...new Set([...speeds,c.rate])].sort((a,b)=>a-b).map(n=>[n,n+'×']);
 modal('片段调整','<div class="row"><div class="ellipsis">'+esc(a.name)+'</div><div class="spacer"></div><small>'+a.w+' × '+a.h+'</small></div>'+
 '<div class="row">'+field('入点（秒）',input('in',+c.i.toFixed(4),max))+field('出点（秒）',input('out',+c.o.toFixed(4),max))+'</div>'+
 '<div class="row">'+field('变速',select('rate',choices,c.rate))+field('画面',select('filling',[[0,'适应 · 保留全画面'],[1,'填充 · 居中裁切']],+c.fill))+'</div>'+
 (a.audio?slider('原声音量','vol',Math.round(c.vol*100)):'')+
 '<div class="row"><button id="moveL" class="secondary">'+icon('ArrowLeft')+'前移</button><button id="moveR" class="secondary">后移'+icon('ArrowRight')+'</button><div class="spacer"></div><small>第 '+(sel+1)+' 段</small></div><div id="warning" class="danger"></div>',()=>{
  const i=num('in'),o=num('out'),rate=num('rate');
  if((o-i)/rate<.05||i<0||o>max+.001){$('warning').textContent='入出点须在 0 到 '+max.toFixed(3)+' 秒内，片段至少 0.05 秒';return false}
  setClip({i,o,rate,vol:a.audio?num('vol')/100:c.vol,fill:!!num('filling')},first(sel))
 },'应用');
 if(a.audio)listen('vol');
 $('moveL').disabled=sel===0;$('moveR').disabled=sel===P.clips.length-1;
 on('moveL',()=>{dialog.close();moveClip(sel-1)});on('moveR',()=>{dialog.close();moveClip(sel+1)})
}
on('properties',properties);on('volume',properties);on('videoLabel',properties);
on('shiftLeft',()=>moveClip(sel-1));on('shiftRight',()=>moveClip(sel+1));
on('trimCancel',setControls);
on('trimSave',()=>{
 const c=selected(),a=A[c.src],i=num('editIn'),o=num('editOut');
 if(i<0||o>(a.type==='image'?3600:a.dur+.001)||(o-i)/c.rate<.04999)return toast('请检查入点和出点，片段至少保留 0.05 秒');
 setClip({i,o},first(sel))
});
for(const id of ['editIn','editOut']){
 $(id).oninput=()=>{pause();$('trimCommit').hidden=false;$('segmentDuration').value=timecode(Math.max(0,num('editOut')-num('editIn'))/selected().rate)};
 $(id).onkeydown=e=>{if(e.key==='Enter')$('trimSave').click();if(e.key==='Escape')setControls()}
}
function textDialog(){
 const c=selected();if(!c)return toast('请先添加画面');
 modal('片段文字',field('字幕内容','<textarea placeholder="输入字幕，可以换行" maxlength="300" id="words" rows="3">'+esc(c.text)+'</textarea>')+
 '<div class="row">'+field('时间轴开始（秒）',input('subIn',+first(sel).toFixed(5)))+field('时间轴结束（秒）',input('subOut',+first(sel+1).toFixed(5)))+'</div>'+
 '<div class="row">'+field('颜色','<input id="color" type="color" value="'+c.color+'">','short')+field('字号（画面短边 %）',input('size',c.size,15,2,.5))+field('垂直位置 %',input('pos',c.pos,95,5,1))+'</div>'+
 '<p class="splash">修改起止时间会在对应位置拆分片段。清空内容可移除文字。</p><div id="warning" class="danger"></div>',()=>{
  const start=num('subIn'),end=num('subOut');
  if(start<0||end-start<.04999||end>duration()+.00001||num('size')<2||num('size')>15||num('pos')<5||num('pos')>95){$('warning').textContent='请检查起止时间、字号和位置';return false}
  edit([{op:'caption_range',start,end,text:$('words').value.trim(),pos:num('pos'),color:$('color').value,size:num('size')}],start,locate(start))
 },'应用文字');
 $('words').focus()
}
on('textLabel',textDialog);on('titleTool',textDialog);
function soundDialog(){
 const s=P.sound,available=P.assets.map(id=>A[id]).filter(a=>a.audio);
 if(!available.length)return choose(true);
 modal('背景音频','<div class="row"><button class="secondary" id="pickAudio">'+icon('Plus')+'导入音频</button><div class="spacer"></div>'+(s?'<button id="delAudio" class="danger">移除音轨</button>':'')+'</div>'+
 field('音频素材',select('src',available.map(a=>[a.id,a.name]),s?.src))+
 field('从时间轴第几秒开始',input('at',s?.at||0,Math.max(0,duration())))+
 slider('音量','soundVol',Math.round((s?.vol??.65)*100))+'<p class="splash">支持一条背景音轨，超出画面的部分会在导出时自动截断。</p><div id="warning" class="danger"></div>',()=>{
  if(num('at')<0||duration()&&num('at')>=duration()){$('warning').textContent='请将音频起点设置在画面范围内';return false}
  edit([{op:'audio',src:$('src').value,vol:num('soundVol')/100,at:num('at')}])
 },'应用');
 listen('soundVol');
 on('pickAudio',()=>{dialog.close();choose(true)});
 if(s)on('delAudio',()=>{dialog.close();edit([{op:'remove_audio'}])})
}
on('soundTool',soundDialog);on('soundLabel',soundDialog);
function help(){
 modal('操作指南','<div class="splash">拖动时间尺定位，拖动片段两端裁剪，左右拖动片段换序。双击片段可精确填写入点和出点。</div>'+
 '<div class="shortcuts">'+[['导入素材','Ctrl + I'],['播放 / 暂停','空格'],['后退 / 前进 0.5 秒','逗号 / 句号'],['后退 / 前进 1 秒','Shift + ← / →'],['逐帧定位（30 fps）','← / →'],['上一个 / 下一个剪辑点','↑ / ↓'],['分割','S'],['打开视频批注','C'],['保存批注','Ctrl + Enter'],['添加文字','T'],['复制片段','Ctrl + D'],['删除片段','Delete'],['撤销 / 重做','Ctrl + Z / Ctrl + Shift + Z'],['放大预览 / 预览静音','F / M'],['导出视频','Ctrl + E']].map(([a,b])=>'<span>'+a+'</span><kbd>'+b+'</kbd>').join('')+'</div><div class="box">也可以在 Codex 对话里说「把第 1 段调成 1.5 倍速」，剪辑指令会同步到这里。</div>')
}
on('keymap',help);
function closeLib(){$('library').classList.remove('open');$('backdrop').hidden=true}
on('showLib',()=>{$('library').classList.add('open');$('backdrop').hidden=false});on('libClose',closeLib);on('backdrop',closeLib);
function removeAsset(src){
 if(busy||drag||scrub||dialog.open||!A[src])return;
 const ops=[],uses=[];
 let start=0,time=current;
 P.clips.forEach((clip,i)=>{
  const span=len(clip);
  if(clip.src===src){
   ops.push({op:'delete',clip:i+1});
   time-=clamp(current-start,0,span)
  }
  start+=span
 });
 // Delete from the end so clip numbers stay valid. Commit everything as one undo step.
 if(ops.length){uses.push(' '+ops.length+' 个片段');ops.reverse()}
 if(P.sound?.src===src){uses.push('背景音轨');ops.push({op:'remove_audio'})}
 ops.push({op:'remove_media',src});
 const impact=uses.length?'<p class="assetImpact">将同时删除时间轴上的'+uses.join('和')+'。</p>':'';
 modal('删除素材？','<p class="assetPrompt">从当前项目的素材库删除「'+esc(A[src].name)+'」？</p>'+impact+
  '<p class="splash">原文件和其他项目不受影响。可按 Ctrl + Z 撤销。</p>',async()=>{
   if(await edit(ops,Math.max(0,time)))toast('已删除素材，可按 Ctrl + Z 撤销')
  },uses.length?'一并删除':'删除素材',false,true);
 $('applyDlg').classList.add('deleteConfirm');
 $('closeDlg').focus()
}
function library(){
 $('assets').innerHTML='<button class="tile addTile" id="newAsset">'+icon('Plus',22)+'导入素材</button>'+P.assets.map((id,n)=>{
  const a=A[id];return '<div title="'+esc(a.name)+'" data-n="'+n+'" class="asset"><div class="tile '+a.type+'">'+
   (a.type==='audio'?icon('AudioLines',30):'<img src="/thumb/'+id+'" alt="">')+
   '<span>'+(a.type==='image'?'图片':timecode(a.dur,false))+'</span><button class="addAsset" title="添加到时间轴" aria-label="添加到时间轴">'+icon('Plus',15)+'</button></div>'+
   '<div class="assetName"><span class="ellipsis">'+esc(a.name)+'</span><button class="removeAsset" title="删除素材" aria-label="删除素材：'+esc(a.name)+'">'+icon('Trash2',15)+'</button></div></div>'
 }).join('');
 $('assets').querySelectorAll('.asset').forEach(el=>{
  function add(){
   const src=P.assets[+el.dataset.n],a=A[src];
   if(a.type==='audio')edit([{op:'audio',src,at:0,vol:.65}]);else edit([{op:'append',src}],duration(),P.clips.length);
   closeLib()
  }
  el.ondblclick=e=>{if(!e.target.closest('button'))add()};
  el.querySelector('.addAsset').onclick=add;
  el.querySelector('.removeAsset').onclick=()=>removeAsset(P.assets[+el.dataset.n])
 });
 on('newAsset',()=>choose())
}
const allTypes=$('files').accept;
function choose(audio=false){
 if(busy)return;
 pause();closeLib();
 $('files').value='';$('files').accept=audio?'audio/*,.wav,.mp3,.flac,.aac,.m4a':allTypes;$('files').multiple=!audio;$('files').click()
}
on('import',()=>choose());on('blank',()=>choose());
$('files').onchange=e=>loadFiles([...e.target.files]);
function upload(file){
 return new Promise((resolve,reject)=>{
  const xhr=new XMLHttpRequest();xhr.open('POST','/api/import');
  xhr.setRequestHeader('X-Editor','frame');xhr.setRequestHeader('X-Name',encodeURIComponent(file.name));
  xhr.upload.onprogress=e=>{if(e.lengthComputable){$('pct').style.width=Math.round(100*e.loaded/e.total)+'%';if(e.loaded===e.total)$('state').textContent='正在读取媒体并准备预览…'}};
  xhr.onload=()=>{try{const v=JSON.parse(xhr.responseText);if(!xhr.status||xhr.status!==200)throw new Error(v.error);resolve(v)}catch(e){reject(e)}};
  xhr.onerror=()=>reject(new Error('导入中断'));xhr.send(file)
 })
}
async function loadFiles(files){
 if(!files.length||busy||dialog.open)return;
 modal('正在导入','<div class="row"><div class="ellipsis" id="fileName"></div></div><div class="progress"><div id="pct"></div></div><p class="label" id="state"></p>',null,'',true);
 busy=true;
 const assets=[],errors=[];
 for(let i=0;i<files.length;i++){
  $('fileName').textContent=(i+1)+' / '+files.length+'　'+files[i].name;$('pct').style.width='0';$('state').textContent='正在复制到本机素材库…';
  try{assets.push(await upload(files[i]))}catch(e){errors.push(files[i].name+' · '+e.message)}
 }
 busy=false;
 if(assets.length){
  const visuals=assets.filter(a=>a.type!=='audio');
  if(P.demo&&visuals.length){
   if(!await act('new',{name:visuals[0].name.replace(/\.[^.]+$/,'').slice(0,65)||'我的剪辑'},true)){dialog.close();return}
  }
  let soundAdded=false;
  const edits=assets.map(a=>{
   let op='append';if(a.type==='audio'){if(soundAdded)op='add_media';soundAdded=true}
   return {op,src:a.id}
  });
  const ok=await edit(edits,visuals.length?duration():current,visuals.length?P.clips.length:sel);
  if(ok)toast('已导入 '+assets.length+' 项素材')
 }
 dialog.close();
 if(errors.length)toast(errors.join(' / '),5500)
}
let dragCount=0;
window.addEventListener('dragenter',e=>{if(!e.dataTransfer.types.includes('Files')||dialog.open)return;e.preventDefault();dragCount++;$('drop').hidden=false});
window.addEventListener('dragover',e=>e.preventDefault());
window.addEventListener('dragleave',()=>{if(--dragCount<=0){dragCount=0;$('drop').hidden=true}});
window.addEventListener('drop',e=>{e.preventDefault();dragCount=0;$('drop').hidden=true;loadFiles([...e.dataTransfer.files])});
function exportDialog(){
 if(exporting||!P.clips.length)return;
 const [a,b]=P.ratio.split(':').map(Number);
 const sizes=[540,720,1080,2160].map(h=>{
  const k=h/Math.min(a,b),w=Math.round(a*k/2)*2,v=Math.round(b*k/2)*2;
  return {h,label:Math.max(w,v)===3840?'4K':h+'p',pixels:w+' × '+v}
 });
 modal('导出视频','<div class="row"><b class="ellipsis">'+esc(P.name)+'</b><div class="spacer"></div><small>'+P.ratio+'　'+timecode(duration())+'</small></div><div class="row outputSettings">'+
 field('分辨率',select('resolution',sizes.map(s=>[s.h,s.label]),1080))+
 field('画面尺寸（像素）',select('pixelSize',sizes.map(s=>[s.h,s.pixels]),1080))+'</div>'+
 field('帧率',select('fps',[24,25,30,60].map(n=>[n,n+' fps']),30))+
 '<p class="splash">MP4　·　H.264 视频　·　AAC 音频</p><p id="qualityNote" class="splash" hidden>部分素材的分辨率较低，放大导出不会增加原始细节。</p><div class="box">'+esc(folder)+'</div>',()=>{
  const data={height:num('resolution'),fps:num('fps'),...ver()};
  setTimeout(()=>render(data),0)
 },'开始导出');
 function syncResolution(h){
  $('resolution').value=$('pixelSize').value=String(h);
  const k=h/Math.min(a,b);
  $('qualityNote').hidden=h!==2160||!P.clips.some(c=>{
   const asset=A[c.src];
   return (c.fill?Math.max:Math.min)(a*k/asset.w,b*k/asset.h)>1.001
  })
 }
 for(const id of ['resolution','pixelSize'])$(id).onchange=()=>syncResolution(num(id));
 syncResolution(num('resolution'))
}
on('export',exportDialog);
async function render(data){
 exporting=true;
 modal('导出中','<div class="row"><span id="renderText">正在准备…</span><div class="spacer"></div><span id="percentage">0%</span></div><div class="progress"><div id="bar"></div></div><div class="row end"><button id="stopRender">取消导出</button></div>',null,'',true);
 try{
  const {id}=await request('/api/export',data);
  on('stopRender',async()=>{$('stopRender').disabled=true;await request('/api/cancel',{id})});
  while(true){
   let v=await request('/api/job/'+id);
   if(v.status==='error')throw new Error(v.message);
   $('renderText').textContent=v.message;$('percentage').textContent=Math.floor(v.progress)+'%';$('bar').style.width=v.progress+'%';
   if(v.status==='done'){
    modal('已导出 MP4','<p class="splash">'+v.width+' × '+v.height+'　·　'+v.fps+' fps</p><video controls preload="metadata" src="/movie/'+id+'"></video><div class="box">'+esc(v.file)+'</div><div class="row end"><button id="finish">完成</button><button class="primary" id="reveal">'+icon('FolderOpen')+'打开文件夹</button></div>');
    on('finish',()=>dialog.close());on('reveal',()=>request('/api/folder',{}));break
   }
   await new Promise(resolve=>setTimeout(resolve,400))
  }
 }catch(e){dialog.close();toast(e.message,5000)}finally{exporting=false}
}
dialog.addEventListener('close',()=>{dialog.querySelector('video')?.pause()});
document.addEventListener('keydown',e=>{
 if(dialog.open||busy||!P||drag||scrub)return;
 const k=e.key.toLowerCase(),ctrl=e.ctrlKey||e.metaKey;
 if(review.key(e))return;
 if(k===' '&&e.target.closest('.asset button'))return;
 if(k==='escape'){menu.hidden=true;closeLib();if(document.body.classList.contains('large'))$('full').click();return}
 if(e.target.tagName==='INPUT'&&e.target.type!=='range')return;
 if(!ctrl&&!e.altKey&&!e.isComposing&&(e.code==='Comma'||e.code==='Period')){
  e.preventDefault();jumpSeconds(e.code==='Comma'?-.5:.5);return
 }
 let btn=(ctrl?{z:e.shiftKey?'redo':'undo',y:'redo',i:'import',d:'copy',e:'export'}:{' ':'play',arrowup:'prev',arrowdown:'next',s:'split',t:'titleTool',delete:'remove',backspace:'remove',m:'mute',f:'full','?':'keymap'})[k];
 if(btn){e.preventDefault();$(btn).click()}
 else if(k==='arrowright'||k==='arrowleft'){e.preventDefault();pause();seek(current+(k==='arrowright'?1:-1)*(e.shiftKey?1:1/30))}
});
window.addEventListener('resize',()=>{if(innerWidth>940)closeLib();menu.hidden=true;sizeScreen();tracks()});
async function start(){
 try{
  const [state,info]=await Promise.all([rpc('state'),request('/api/projects')]);
  folder=info.folder;accept(state);setInterval(sync,550);setInterval(()=>{if(playing)sendView()},800)
 }catch(e){status('载入出错','Info');toast(e.message,8000);console.error(e)}
}
review.init();
start();
