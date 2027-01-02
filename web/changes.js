'use strict';
// Detailed history belongs to the completed annotation, not a second workspace.
const changePanel=(()=>{
 let groups=[],loaded=null,refreshing=false,inflight=false,error='',nextFocus=null,scrolled=0;
 const expanded=new Set();
 const groupKey=(n)=>n.id+'\n'+n.text;
 function collect(batches){
  const all=new Map();
  for(const b of batches){
   if(b.actor!=='codex')continue;
   const claimed=new Set(),frequency=new Map();
   for(const n of b.opinions)for(const i of n.indices)frequency.set(i,(frequency.get(i)||0)+1);
   function add(note,units){
    if(!units.length)return;
    const k=note?groupKey(note):b.id;
    let g=all.get(k);
    if(!g){
     g={note,key:b.id+'-'+(note?.id||'loose'),batches:[],count:0,kept:0};
     all.set(k,g)
    }
    const kept=units.filter(u=>!b.off.includes(u.index)).length;
    g.batches.push({b,units,kept,inferred:note?.inferred,shared:units.some(u=>frequency.get(u.index)>1)});
    g.kept+=kept;g.count+=units.length
   }
   for(const n of b.opinions){
    const units=b.units.filter(u=>n.indices.includes(u.index));
    for(const u of units)claimed.add(u.index);
    add(n,units)
   }
   add(null,b.units.filter(u=>!claimed.has(u.index)))
  }
  return [...all.values()]
 }
 function load(isNew,rerender,hasChanges=true){
  if(isNew){groups=[];expanded.clear();nextFocus=null;scrolled=0;error=''}
  if(loaded===P)return;
  const project=loaded=P;
  error='';refreshing=hasChanges;
  if(!refreshing){groups=[];return}
  rpc('changes',ver()).then(result=>{
   if(project!==P)return;
   groups=collect(result.batches);refreshing=false;rerender()
  }).catch(e=>{
   if(project!==P)return;
   groups=[];refreshing=false;error=e.message;rerender()
  })
 }
 function items(notes,global){
  const done=notes.filter(n=>n.done),matches=new Set();
  const linked=[],loose=[];
  for(const g of groups){
   if(!g.note){
    if(global)loose.push({g});
    continue
   }
   const n=done.find(n=>groupKey(n)===groupKey(g.note));
   if(n)matches.add(n.id);
   if(n||global)linked.push({n,g})
  }
  return [...linked,...done.filter(n=>!matches.has(n.id)).map(n=>({n})),...loose]
 }
 const included=(g,n)=>g.note&&groupKey(g.note)===groupKey(n);
 const has=n=>groups.some(g=>included(g,n));
 function remember(){
  const list=$('noteList');
  if(!nextFocus)scrolled=list.scrollTop;
  for(const d of list.querySelectorAll('details[data-change]')){
   if(d.open)expanded.add(d.dataset.change);else expanded.delete(d.dataset.change)
  }
 }
 function after(){
  const list=$('noteList');
  for(const d of list.querySelectorAll('details[data-change]'))d.open=expanded.has(d.dataset.change);
  for(const el of list.querySelectorAll('[data-partial]'))el.indeterminate=true;
  list.scrollTop=scrolled;
  if(nextFocus&&!refreshing){
   const focus=[...list.querySelectorAll('[data-selection]')].find(b=>b.dataset.selection===nextFocus);
   nextFocus=null;
   if(focus){focus.focus({preventScroll:true});focus.scrollIntoView({block:'nearest'})}
  }
 }
 function box(g,b,units,kept,name){
  const indices=units.map(u=>u.index).join(',');
  const key=g.key+'-'+b.id+'-'+indices;
  return '<input type="checkbox" data-selection="'+esc(key)+'" data-batch="'+esc(b.id)+'" data-indices="'+indices+'" aria-label="保留'+esc(name)+'" title="取消勾选可撤回，重新勾选可恢复"'+
   (kept===units.length?' checked':kept?' data-partial':'')+(refreshing?' disabled':'')+'>'
 }
 function body(g,{b,units,kept,shared,inferred}){
  const span=units.find(u=>Number.isFinite(u.time))?.time??g.note?.time??0;
  const clickable=b.hasPreview?'<button class="compareChange" data-before="'+esc(b.id)+'" data-start="'+span+'" title="同步播放当前版和这次修改前的画面">对比修改前'+icon('ChevronRight',12)+'</button>':'';
  let html='<div class="changeRound"><div class="changeMeta"><span>Codex · 第 '+b.revision+' 版</span>'+clickable+'</div>';
  if(shared||inferred)html+='<p class="changeNotice">'+(shared?'这组修改中有项目关联了多条意见，勾选状态会同步。':'此记录根据当时的批注时间与修改范围匹配。')+'</p>';
  if(units.length>1)html+='<label class="changeGroup">'+box(g,b,units,kept,'这条意见的全部修改')+'保留这 '+units.length+' 项修改</label>';
  for(const u of units){
   const on=!b.off.includes(u.index);
   html+='<div class="changeUnit'+(on?'':' reverted')+'"><label>'+box(g,b,[u],Number(on),u.title)+
    '<strong>'+esc(u.title)+'</strong>'+(on?'':'<small>已撤回</small>')+'</label>'+
    '<div class="changeDetail">'+esc(u.detail)+'</div></div>'
  }
  return html+'</div>'
 }
 function card(g,n,header,timing){
  const historical=g.note&&!n;
  const label=g.note?.text||(g.batches[0].units.length===1?g.batches[0].units[0].title:'第 '+g.batches[0].b.revision+' 版的修改');
  const status=g.kept===g.count?'共 '+g.count+' 项':g.kept?'保留 '+g.kept+' / '+g.count+' 项':'已全部撤回';
  if(!header){
   const tag=historical?(g.note.excerpt?'原批注摘录':'原批注'):'未关联批注';
   header='<div class="reviewLine historyHead">'+icon('MessageSquareText',14)+'<span>'+tag+'</span>'+
    (historical&&g.note.time!=null?'<small>'+esc(timing(g.note))+'</small>':'')+'</div>'
  }
  const original=n&&g.note&&g.note.time!=null&&timing(g.note)!==timing(n)?'<div class="changeNotice">原批注位置　'+esc(timing(g.note))+'</div>':'';
  return '<article class="noteItem done codexItem'+(n?'':' archived')+'" role="listitem" data-id="'+esc(n?.id||'')+'">'+header+
   '<details data-change="'+esc(g.key)+'"><summary><span class="opinion">'+esc(label)+'</span>'+
   '<span class="changeHint"><span>Codex 修改</span><span>'+status+'</span>'+icon('ChevronDown',14)+'</span></summary>'+
   original+'<div class="changeTip">取消勾选撤回修改，重新勾选恢复。</div>'+
   g.batches.map(item=>body(g,item)).join('')+'</details></article>'
 }
 function init(showDone){
  const root=$('noteList');
  root.addEventListener('click',e=>{
   const b=e.target.closest('[data-before],[data-history],[data-reload]');
   if(!b||busy)return;
   if(b.dataset.before){comparison.open(b.dataset.before,+b.dataset.start);return}
   if(b.hasAttribute('data-reload')){loaded=null;load(false,showDone);return}
   const g=groups.find(g=>g.note?.id===b.dataset.history&&P.notes.some(n=>included(g,n)));
   if(!g)return;
   remember();expanded.add(g.key);showDone();
   const d=[...root.querySelectorAll('details')].find(d=>d.dataset.change===g.key);
   if(d){d.open=true;d.scrollIntoView({block:'start'})}
  });
  root.addEventListener('change',async e=>{
   const check=e.target.closest('[data-selection]');
   if(!check)return;
   const {batch,indices,selection}=check.dataset;
   const b=groups.flatMap(g=>g.batches).find(row=>row.b.id===batch)?.b;
   if(!b||busy||refreshing||inflight){check.checked=!check.checked;return}
   const chosen=indices.split(',').map(Number),on=check.checked;
   const off=new Set(b.off);
   for(const i of chosen)if(on)off.delete(i);else off.add(i);
   remember();nextFocus=selection;inflight=true;
   for(const el of root.querySelectorAll('[data-selection]'))el.disabled=true;
   try{
    const ok=await act('select_changes',{updates:{[batch]:[...off]},time:current,selection:sel+1},false,msg=>toast(msg,6500));
    if(ok)toast((on?'已恢复':'已撤回')+' '+chosen.length+' 项修改');
    else if(root.contains(check)){nextFocus=null;check.checked=!on;for(const el of root.querySelectorAll('[data-selection]'))el.disabled=false}
   }finally{inflight=false}
  })
 }
 function message(){
  return error?'<div class="historyNotice">修改明细加载失败 <button data-reload>重试</button></div>':refreshing&&!groups.length?'<div class="historyNotice">正在读取 Codex 修改…</div>':''
 }
 return {init,load,items,card,has,remember,after,message}
})();
