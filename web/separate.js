'use strict';
const separated=(()=>{
 const players=new Map();
 const sources=()=>P?.separated||[];
 const ready=i=>{const c=P.clips[i];return c&&!c.audioRef&&A[c.src].type==='video'&&A[c.src].audio};
 const fresh=()=>selectedClips().filter(ready);
 function pauseAll(){for(const audio of players.values())audio.pause()}
 function load(){
  for(const el of players.values()){el.pause();el.removeAttribute('src');el.load()}
  players.clear();
  $('soundLabel').title=sources().length?'查看分离音频':'音轨'
 }
 function sync(force=false){
  if(!sources().length)return;
  const total=duration();
  for(const s of sources()){
   const offset=current-s.at,position=s.i+offset;
   let el=players.get(s.src);
   if(position>=s.o||offset<-.8||current>=total||!s.vol){
    if(el){el.pause();players.delete(s.src);el.removeAttribute('src');el.load()}
    continue
   }
   if(!el){
    el=new Audio();players.set(s.src,el);
    el.preload='auto';el.src='/media/'+s.src;
    el.onerror=()=>{if(players.get(s.src)===el)toast('无法播放分离音频，请检查素材')};
    el.ontimeupdate=()=>{if(el.currentTime>=s.o)el.pause()}
   }
   el.muted=muted||comparison.listening||audioRanges.silent(s,current);el.volume=s.vol;
   const t=Math.max(s.i,position);
   if(force||!el.seeking&&Math.abs(el.currentTime-t)>(s.cuts?.length ? .04 : .085))el.currentTime=t;
   if(playing&&offset>=0){if(el.paused)el.play().catch(()=>{})}
   else el.pause()
  }
 }
 function controls(c){
  const b=$('detachTool'),linked=!picked.size&&c?.audioRef,n=fresh().length;
  $('mergeTool').disabled=P.clips.length<2;
  b.disabled=!n&&!linked;
  b.querySelector('span').textContent=linked?'已分离':n>1?'分离 '+n+' 段':'分离音频';
  b.title=linked?'调整分离音频':n?'分离选中视频原声（Shift + A）':'没有可分离的原声';
  b.setAttribute('aria-label',linked?'调整分离音频':'分离音频');
  if(linked){
   $('volume').title='原声已转到独立音轨，点击调整';
   $('volume').querySelector('span').textContent='已分离'
  }
 }
 async function detach(){
  if(busy||drag||scrub||!selected())return;
  if(!picked.size&&selected().audioRef)return open(selected().audioRef);
  const ids=fresh(),skipped=selectedClips().length-ids.length;
  if(!ids.length)return toast('没有可分离的原声');
  modal('正在分离音频','<p class="splash">按原片段的裁剪和速度提取 '+ids.length+' 段原声，配乐保持不变。</p><div class="progress extracting"><div></div></div>',null,'',true);
  const ok=await act('detach_audio',{clips:ids.map(n=>n+1),time:current,actor:'manual'});
  dialog.close();
  if(ok)toast('已分离 '+ids.length+' 段原声，拖选波形可删除区间，双击调整'+(skipped?'，跳过 '+skipped+' 段无原声或已分离的片段':''),4000)
 }
 function draw(d){
  const wave=$('wave'),wrap=$('separated'),bg=P.sound;
  wave.querySelectorAll('.voice').forEach(b=>b.remove());
  const tracks=bg?[bg,...sources()]:[...sources()];
  // Interval partitioning includes music. Keep the row containing music in the original lane.
  const rows=[];
  for(const s of tracks.sort((a,b)=>a.at-b.at)){
   const dur=Math.min(s===bg?A[s.src].dur:s.o-s.i,d-s.at);
   if(dur<=0)continue;
   let row=rows.find(r=>r.end<=s.at+.0001);
   if(!row){row={clips:[]};rows.push(row)}
   row.end=s.at+dur;
   if(s===bg)row.music=true;
   else row.clips.push({s,dur})
  }
  const musicRow=rows.findIndex(r=>r.music);
  if(musicRow>0)[rows[0],rows[musicRow]]=[rows[musicRow],rows[0]];
  $('separatedLabel').hidden=wrap.hidden=rows.length<=1;
  $('timeline').style.setProperty('--voiceRows',Math.min(2,Math.max(1,rows.length-1)));
  wrap.replaceChildren();
  if(rows.length)$('waveAdd')?.remove();
  for(const [row,lane] of rows.entries())for(const {s,dur} of lane.clips){
   const b=document.createElement('button'),a=A[s.src];
   b.className='voice'+(!s.vol?' silent':'');b.dataset.src=s.src;
   b.style.left=s.at*scale+'px';b.style.width=Math.max(3,dur*scale-1)+'px';
   b.style.top='calc('+Math.max(0,row-1)+' * var(--audio))';
   b.title=a.name+' · '+timecode(s.at)+' – '+timecode(s.at+dur)+' · 音量 '+Math.round(s.vol*100)+'%　拖选波形删除区间，拖动名称移动音轨，双击调整';
   b.setAttribute('aria-label',b.title);
   b.innerHTML='<canvas height="92"></canvas><span class="ellipsis">'+icon(s.vol?'AudioLines':'VolumeX',12)+esc(a.name)+'</span>';
   const canvas=b.firstChild,w=canvas.width=Math.min(8192,Math.max(2,Math.round(dur*scale*2))),ctx=canvas.getContext('2d'),v=a.wave||[];
   ctx.fillStyle='#327b8d';
   for(let j=0;j<w;j+=3){
    const y=(v[Math.floor((s.i+j/w*dur)/a.dur*v.length)]||0)*.27;
    ctx.fillRect(j,61-y,2,Math.max(2,y*2))
   }
   (row?wrap:wave).append(b)
  }
  if(!rows.length&&sources().length&&$('waveAdd')){
   $('waveAdd').textContent='音频在画面范围外 · 调整位置';on('waveAdd',manage)
  }
 }
 function manage(){
  if(sources().length===1)return open(sources()[0].src);
  modal('分离音频',sources().map((s,i)=>'<button class="voiceList" data-voice="'+i+'">'+icon('AudioLines')+'<span class="ellipsis">'+esc(A[s.src].name)+'</span><small>'+timecode(s.at)+'</small></button>').join(''));
  dialog.querySelectorAll('[data-voice]').forEach(b=>b.onclick=()=>open(sources()[+b.dataset.voice].src))
 }
 function open(src){
  const s=sources().find(t=>t.src===src);
  if(!s||busy)return;
  const a=A[src],linked=P.clips.some(c=>c.audioRef===src);
  modal('分离音频','<div class="voiceFile">'+icon('AudioLines')+'<span class="ellipsis">'+esc(a.name)+'</span></div>'+
   field('时间轴起点（秒）',input('voiceAt',+s.at.toFixed(6),Math.max(s.at,duration())))+
   '<div class="row">'+field('音频入点（秒）',input('voiceIn',+s.i.toFixed(6),a.dur))+field('音频出点（秒）',input('voiceOut',+s.o.toFixed(6),a.dur))+'</div>'+
   slider('音量','voiceVol',Math.round(s.vol*100))+
   '<div class="row audioChoices"><button class="secondary" id="saveWave">'+icon('Download',14)+'保存为 WAV</button><button id="starVoice" class="secondary">收藏</button></div>'+
   '<p class="splash">WAV 保留已应用的裁剪、音量和静音区间。移除音频后，视频保持静音。</p>'+
   '<div class="row audioChoices">'+(linked?'<button id="restoreVoice" class="secondary">还原视频原声</button>':'')+'<button id="removeVoice" class="danger">移除音频</button></div><div id="voiceError" class="danger"></div>',()=>{
    const at=num('voiceAt'),i=num('voiceIn'),o=Math.min(num('voiceOut'),a.dur);
    if(['voiceAt','voiceIn','voiceOut'].some(id=>!$(id).value)||at<0||at>=duration()&&Math.abs(at-s.at)>.000001||i<0||o-i<.01999||num('voiceOut')>a.dur+.00001){
     $('voiceError').textContent='检查音频起点、入点和出点，至少保留 0.02 秒。';return false
    }
    const op={op:'set_detached',src};
    for(const [k,v] of Object.entries({at,i,o,vol:num('voiceVol')/100}))if(Math.abs(v-s[k])>.000001)op[k]=v;
    if(Object.keys(op).length>2)return edit([op])
   },'应用');
  listen('voiceVol');
  on('removeVoice',()=>{dialog.close();edit([{op:'remove_detached',src}])});
  if(linked)on('restoreVoice',()=>{dialog.close();edit([{op:'restore_audio',src}])});
  on('starVoice',()=>favorite(src));
  on('saveWave',async()=>{
   const button=$('saveWave');button.disabled=true;
   try{
    const data=await rpc('export_audio',{...ver(),src,actor:'manual'});
    if(!button.isConnected)return toast('已保存 WAV 到成片文件夹');
    modal('已保存 WAV','<p class="box">'+esc(data.file)+'</p><div class="row end"><button class="primary" id="showWave">打开文件夹</button></div>');
    on('showWave',()=>request('/api/folder',{}))
   }catch(e){button.disabled=false;if($('voiceError'))$('voiceError').textContent=e.message}
  })
 }
 function bindTrack(panel){
  panel.onpointerdown=e=>{
   const b=e.target.closest('.voice');if(!b||busy||drag||e.button!==0)return;
   pause();const s=sources().find(t=>t.src===b.dataset.src);
   drag={type:'separated',x:e.clientX,at:s.at,next:s.at,b,id:e.pointerId};
   b.setPointerCapture(e.pointerId)
  };
  panel.onpointermove=e=>{
   const m=drag;if(m?.type!=='separated'||m.id!==e.pointerId)return;
   if(!m.moved&&Math.abs(e.clientX-m.x)<4)return;
   m.moved=true;m.next=clamp(m.at+(e.clientX-m.x)/scale,0,Math.max(0,duration()-.02));
   m.b.style.left=m.next*scale+'px';m.b.classList.add('moving');status('音频起点 '+timecode(m.next),'AudioLines')
  };
  function finish(e){
   const m=drag;if(m?.type!=='separated'||e.pointerId!=null&&e.pointerId!==m.id)return;
   drag=null;const src=m.b.dataset.src;
   if(e.type!=='pointerup'){tracks();status();return}
   if(m.moved&&m.next!==m.at)edit([{op:'set_detached',src,at:m.next}]);
   else {m.b.classList.remove('moving');status();if(!m.moved)audioRanges.selectBlock(m.b,e.clientX)}
  }
  panel.onpointerup=panel.onpointercancel=finish;
  window.addEventListener('blur',finish);
  panel.onclick=e=>{if(!e.detail&&e.target.closest('.voice'))open(e.target.closest('.voice').dataset.src)}
 }
 function merge(){
  if(busy||drag||P.clips.length<2)return;
  const ids=selectedClips(),many=ids.length>1,n=P.clips.length;
  if(many&&ids.at(-1)-ids[0]+1!==ids.length)return toast('仅可合并连续片段。按住 Shift 选择首尾两段。',4200);
  const start=many?ids[0]:Math.min(sel,n-2),last=many?ids.at(-1):start+1;
  const options=P.clips.map((c,i)=>[i+1,'第 '+(i+1)+' 段 · '+timecode(len(c))]);
  modal('合并片段','<div class="row">'+field('从',select('mergeFrom',options.slice(0,-1),start+1))+field('到',select('mergeTo',options.slice(1),last+1))+'</div>'+
   '<div class="row audioChoices">'+(sel?'<button id="joinPrev" class="secondary">与前段合并</button>':'')+(sel<n-1?'<button id="joinNext" class="secondary">与后段合并</button>':'')+'<button id="joinAll">全部片段</button></div>'+
   '<div class="box" id="mergeInfo"></div><p class="splash" id="mergeHint"></p>'+
   '<div class="row" id="mergeFormat">'+field('新素材分辨率',select('mergeSize',[[720,'720p'],[1080,'1080p'],[2160,'4K']],1080))+field('帧率',select('mergeRate',[[24,'24 fps'],[25,'25 fps'],[30,'30 fps'],[60,'60 fps']],30))+'</div>',()=>{
    const i=num('mergeFrom'),j=num('mergeTo');
    if(i>=j)return false;
    runMerge({clip:i,to:j,render:!$('mergeFormat').hidden,height:num('mergeSize'),fps:num('mergeRate'),actor:'manual',time:clamp(current,first(i-1),first(j)-.001)});
    return false
   },'合并');
  function update(){
   const i=num('mergeFrom')-1,j=num('mergeTo'),bad=i+1>=j;
   const simple=P.clips.slice(i+1,j).every((c,k)=>Math.abs(P.clips[i+k].o-c.i)<1e-7&&['src','vol','rate','fill','text','color','size','pos','audioRef'].every(key=>c[key]===P.clips[i+k][key]));
   $('mergeFormat').hidden=simple||bad;$('applyDlg').disabled=bad;
   $('mergeInfo').textContent=bad?'请选择至少两个连续片段':(j-i)+' 段 → 1 段　'+timecode(first(i))+' – '+timecode(first(j));
   $('mergeHint').textContent=bad?'':simple?'直接移除切点，不重新编码。':'将生成新视频素材，片段的文字、画面和音量会写入新视频。配乐和已分离的音频仍独立保留。可撤销合并。'
  }
  $('mergeFrom').onchange=$('mergeTo').onchange=update;
  const range=(i,j)=>{$('mergeFrom').value=i;$('mergeTo').value=j;update()};
  if($('joinPrev'))on('joinPrev',()=>range(sel,sel+1));
  if($('joinNext'))on('joinNext',()=>range(sel+1,sel+2));
  on('joinAll',()=>range(1,n));update()
 }
 async function runMerge(data){
  busy=true;clearTimeout(savingView);
  modal('正在合并片段','<div id="joinProgress">准备中…</div><div class="progress"><div id="joinBar"></div></div><div class="row end"><button id="cancelMerge" disabled>取消合并</button></div>',null,'',true);
  try{
   let state=await rpc('merge_clips',{...ver(),...data});
   if(state.job){
    const id=state.job;
    $('cancelMerge').disabled=false;
    on('cancelMerge',async()=>{$('cancelMerge').disabled=true;await request('/api/cancel',{id})});
    while(true){
     const v=await request('/api/job/'+id);
     if(v.status==='error')throw new Error(v.message);
     if(v.status==='done')break;
     $('joinBar').style.width=v.progress+'%';$('joinProgress').textContent=v.message+'　'+Math.round(v.progress)+'%';
     await new Promise(r=>setTimeout(r,350))
    }
    state=await rpc('state')
   }
   accept(state);toast('已合并为一个片段，可按 Ctrl + Z 撤销')
  }catch(e){toast(e.message,5500)}finally{dialog.close();busy=false}
 }
 const fav=(action,args={})=>request('/api/favorites',{...ver(),action,...args});
 const kinds={clips:'片段',video:'视频',image:'图片',audio:'音频'};
 let libraryItems=null,requestId=0;
 function displayStars(){
  if(!libraryItems||!P)return;
  const saved=new Set(libraryItems.filter(s=>s.kind!=='clips').map(s=>s.src));
  for(const b of document.querySelectorAll('.saveFavorite')){
   const src=P.assets[+b.closest('.asset').dataset.n],active=saved.has(src);
   b.classList.toggle('starred',active);
   b.title=active?'已收藏，点此查看':'收藏素材';
   b.setAttribute('aria-label',(active?'查看已收藏素材':'收藏素材')+' '+A[src].name)
  }
 }
 function rememberItems(items){
  requestId++;libraryItems=items;
  $('favCount').textContent=items.length>99?'99+':items.length;
  $('favCount').hidden=false;
  $('favorites').title='查看我的收藏，共 '+items.length+' 项';
  displayStars()
 }
 async function refreshCount(){
  if(!P)return;
  const id=++requestId;
  try{const items=await fav('list');if(id===requestId)rememberItems(items)}catch{if(id===requestId)$('favCount').hidden=true}
 }
 async function favorite(src){
  if(libraryItems?.some(s=>s.src===src&&s.kind!=='clips')&&!dialog.open)return favorites();
  try{rememberItems(await fav('save',{src}));if(dialog.open)dialog.close();toast('已收藏 · 点顶部「收藏」查看全部 '+libraryItems.length+' 项')}
  catch(e){if($('voiceError'))$('voiceError').textContent=e.message;else toast(e.message);refreshCount()}
 }
 async function favorites(){
  if(!P||busy||drag||dialog.open)return;
  pause();
  const ids=selectedClips(),version=ver();
  let items,kind='all';
  try{items=await fav('list')}catch(e){toast(e.message);return}
  if(dialog.open||P.id!==version.id||P.revision!==version.expected)return;
  modal('我的收藏','<div id="favTools"><span id="favTotal"></span><input type="search" id="favSearch" aria-label="搜索收藏" placeholder="搜索名称或来源工程"></div>'+
   '<div id="favKinds" aria-label="按类型筛选"></div><div id="favList" role="list" aria-label="已收藏的内容"></div>'+
   '<div id="favNotice" role="status"></div>'+
   (ids.length?'<div id="favForm"><input maxlength="80" id="favName" aria-label="收藏名称" value="'+esc((P.name+' · 第 '+ids.map(n=>n+1).join('、')+' 段').slice(0,80))+'"><button class="primary" id="saveClips">收藏选中片段</button></div>':''));
  const info=$('favNotice'),wrap=$('favList'),search=$('favSearch'),tabs=$('favKinds');
  function render(){
   const query=search.value.trim().toLowerCase();
   const rows=items.map((s,i)=>({s,i})).filter(({s})=>(kind==='all'||kind===s.kind)&&
    (s.name+' '+s.project).toLowerCase().includes(query));
   wrap.innerHTML=rows.map(({s,i})=>'<div role="listitem" class="savedItem" data-n="'+i+'">'+
    (s.kind==='audio'?icon('AudioLines',24):'<img loading="lazy" alt="" src="/thumb/'+s.src+'">')+
    '<div><b title="'+esc(s.name)+'">'+esc(s.name)+'</b><small>'+(s.kind==='clips'?s.count+' 个片段':kinds[s.kind])+' · '+timecode(s.duration)+'</small><small title="'+esc(s.project)+'">来自 '+esc(s.project)+'</small></div>'+
    '<button class="secondary" data-use>'+ (s.kind==='audio'?'加入素材库':'添加到时间轴')+'</button><button class="icon" title="取消收藏" aria-label="取消收藏" data-unstar>'+icon('X',14)+'</button></div>').join('')||
    (items.length?'<p class="emptyFav">没有符合条件的收藏</p>':'<div class="emptyFav">'+$('favorites').querySelector('svg').outerHTML+'<b>还没有收藏</b><p>点素材左上角的星标，或选中时间轴片段后点「收藏选中片段」。</p></div>');
   wrap.scrollTop=0
  }
  function show(){
   rememberItems(items);
   $('favTotal').textContent='所有工程 · '+items.length+' 项';
   tabs.innerHTML=Object.entries({all:'全部',...kinds}).map(([key,text])=>
    '<button data-kind="'+key+'" aria-pressed="'+(kind===key)+'">'+text+' '+(key==='all'?items.length:items.filter(s=>s.kind===key).length)+'</button>').join('');
   render()
  }
  tabs.onclick=e=>{
   const b=e.target.closest('button');if(!b)return;
   kind=b.dataset.kind;
   for(const btn of tabs.children)btn.setAttribute('aria-pressed',String(b===btn));
   render()
  };
  search.oninput=render;
  if(ids.length)on('saveClips',async()=>{
   if(busy)return;
   busy=true;
   try{
    items=await fav('save',{...version,name:$('favName').value,clips:ids.map(n=>n+1)});
    if(!wrap.isConnected)return rememberItems(items);
    kind='all';search.value='';show();info.textContent='已收藏选中片段，独立音轨可另行收藏。'
   }catch(e){info.textContent=e.message}finally{busy=false}
  });
  wrap.onclick=async e=>{
   const b=e.target.closest('button');if(!b||busy)return;
   const item=items[+b.closest('.savedItem').dataset.n];
   busy=true;
   try{
    if(b.hasAttribute('data-unstar')){
     if(b.dataset.confirm!=='yes'){b.dataset.confirm='yes';b.className='danger';b.textContent='确认移除';return}
     items=await fav('remove',{key:item.key});
     if(!wrap.isConnected)return rememberItems(items);
     show();info.textContent='已取消收藏，原素材仍保留'
    }else{
     const state=await fav('use',{key:item.key});accept(state);dialog.close();
     toast(item.kind==='audio'?'音频已加入素材库，可在「音频」中选用':'已添加到时间轴末尾')
    }
   }catch(e){info.textContent=e.message}finally{busy=false}
  };
  show()
 }
 function init(){
  on('detachTool',detach);on('mergeTool',merge);on('separatedLabel',manage);
  on('soundLabel',()=>sources().length?manage():soundDialog());
  on('favorites',favorites);bindTrack($('separated'));bindTrack($('wave'))
  window.addEventListener('focus',refreshCount)
 }
 return {init,controls,load,sync,draw,open,pauseAll,favorite,refreshCount,displayStars}
})();
