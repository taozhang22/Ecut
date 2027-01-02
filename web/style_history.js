'use strict';
// Proofs have their own history. Viewing or dismissing them never edits the project.
const styleHistory=(()=>{
 let records=[],job=null,timer=0,serial=0,wanted=null,currentKey='',stamp='';
 const expanded=new Set();
 function label(){
  const b=$('portraitTool'),running=job?.status==='running',ready=records.some(x=>x.revision===P.revision);
  const state=running?'正在生成 '+Math.floor(job.progress)+'%':ready?'对比本版全片的四种风格':'生成四版全片预览';
  b.title='美颜调色 · '+state+(typeof portraitPanel==='function'?'，右键查看单帧调色':'');
  b.querySelector('span').textContent=running?Math.floor(job.progress)+'%':'美颜调色';
  b.setAttribute('aria-busy',String(running))
 }
 function compare(id){
  const record=records.find(x=>x.id===id);
  if(!record)return toast('记录已更新，请重新选择');
  if(dialog.open||busy||drag||scrub||review.editing)return toast('请先完成当前编辑');
  window.stylePlayer.open(record,P.id);
  if(record.revision!==P.revision)toast('正在对比第 '+record.revision+' 版，当前时间线保持不变',3500)
 }
 function schedule(ms){
  clearTimeout(timer);timer=setTimeout(()=>update('list'),ms)
 }
 async function update(action){
  const seq=++serial,version=ver(),explicit=action==='start';
  clearTimeout(timer);
  try{
   const data=await request('/api/styles',{...version,action});
   if(seq!==serial||P.id!==version.id||P.revision!==version.expected)return;
   records=data.records;job=data.job;
   const changed=stamp!==JSON.stringify(data);
   if(changed||explicit){
    stamp=JSON.stringify(data);label();review.refreshStyles()
   }
   const target=wanted===currentKey&&records.find(x=>x.revision===P.revision);
   if(target){
    wanted=null;
    // A background completion must not interrupt a subsequent manual edit.
    if(explicit&&!review.editing&&!busy&&!drag&&!scrub&&!dialog.open){
     compare(target.id)
    }else toast('四版预览已就绪，打开「已处理」点「对比」',4500)
   }
   if(job?.status==='error'&&wanted){wanted=null;toast(job.message,5000)}
   schedule(job?.status==='running'?700:5500)
  }catch(e){
   if(seq!==serial)return;
   if(explicit){wanted=null;toast(e.message,5000)}
   schedule(3500)
  }
 }
 function load(reset){
  const key=P.id+'/'+P.revision;
  if(key===currentKey&&!reset)return;
  currentKey=key;wanted=null;stamp='';
  if(reset){records=[];expanded.clear();job=null}
  label();update('list')
 }
 function start(){
  if(!P?.clips.length||drag||scrub||busy||dialog.open)return;
  if(review.editing||!review.showStyles())return toast('请先保存或取消正在写的批注');
  const match=records.find(r=>r.revision===P.revision);
  if(match)return compare(match.id);
  wanted=currentKey;
  update('start')
 }
 function cards(filter){
  for(const d of $('noteList').querySelectorAll('details[data-proof]')){
   if(d.open)expanded.add(d.dataset.proof);else expanded.delete(d.dataset.proof)
  }
  let head='';
  if(job){
   const running=job.status==='running';
   head='<article class="proofCard proofJob" role="status"><b>'+(running?'正在生成全片预览':'这次预览未完成')+'</b>'+
    '<div>'+esc(job.message)+'</div>'+(running?'<progress max="100" value="'+Number(job.progress)+'"></progress>':'<button data-style-retry>重试</button>')+'</article>'
  }
  return head+records.map((r,i)=>{
   const isNow=r.revision===P.revision;
   const tag=isNow?'当前时间线':'第 '+r.revision+' 版';
   const date=new Date(r.created*1000).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
   return '<article class="proofCard" role="listitem">'+
    '<div class="proofMeta"><span>'+esc(tag)+'</span><time>'+esc(date)+'</time></div>'+
    '<div class="proofTitle"><b>'+esc(r.title)+'</b><button class="proofCompare" data-style-record="'+esc(r.id)+'" title="同步对比全部风格">'+icon('Columns2',14)+'对比</button></div>'+
    '<div class="proofLooks">'+r.versions.map(v=>'<span>'+esc(v.code+' '+v.name)+'</span>').join('')+'</div>'+
    '<details data-proof="'+esc(r.id)+'" '+(expanded.has(r.id)?'open':'')+'><summary>查看修改明细 · '+r.summary.length+' 项</summary>'+
    '<ul>'+r.summary.map(x=>'<li>'+esc(x)+'</li>').join('')+'</ul></details>'+
    '<small>仅供预览 · 选好后告诉 Codex 风格字母</small></article>'
  }).join('')
 }
 return {load,start,compare,cards,count:()=>records.length}
})();
