'use strict';
// Capture only after an explicit click. Send mono PCM to Ecut's same-origin recognizer.
const dictation=(()=>{
 let job=null;
 function display(title,recording=false,pending=false){
  const b=$('wMic');
  b.disabled=pending;b.setAttribute('aria-pressed',String(recording));
  b.querySelector('span').textContent=title;
  b.title=recording?'停止录音并在本机转写':'语音转文字，在本机识别普通话';
  b.setAttribute('aria-label',recording?'停止录音':'语音批注')
 }
 function release(j){
  clearInterval(j.timer);clearTimeout(j.cutoff);
  j.stream?.getTracks().forEach(track=>track.stop());
  j.input?.disconnect();j.node?.disconnect();j.ac?.close().catch(()=>{})
 }
 function cancel(){
  if(!job)return;
  const j=job;job=null;j.abort.abort();release(j);display('语音')
 }
 async function finish(){
  const j=job;
  if(!j||!j.recording)return;
  j.recording=false;release(j);display('识别中',false,true);
  try{
   if(j.count/j.hz<.2)throw Error('录音过短，请再说一次');
   const samples=new Float32Array(j.count);
   let offset=0;
   for(const chunk of j.chunks){samples.set(chunk,offset);offset+=chunk.length}
   const ratio=j.hz/16000;
   const pcm=new Int16Array(Math.min(960000,Math.floor(samples.length/ratio)));
   for(let n=0;n<pcm.length;n++){
    const a=Math.floor(n*ratio),b=Math.max(a+1,Math.floor((n+1)*ratio));
    let v=0;for(let k=a;k<b;k++)v+=samples[k];
    pcm[n]=Math.round(clamp(v/(b-a),-1,1)*32767)
   }
   const response=await fetch('/api/dictate',{method:'POST',headers:{'X-Editor':'frame','Content-Type':'application/octet-stream'},body:pcm.buffer,signal:j.abort.signal});
   const result=await response.json();
   if(job!==j||j.id!==P.id)return;
   if(!response.ok)throw Error(result.error||'未能识别语音');
   j.accept(result.text);toast('已转为文字，请核对后再保存')
  }catch(e){if(j===job)toast(e.message,6000)}
  finally{if(j===job){job=null;display('语音')}}
 }
 async function start(accept){
  if(job)return finish();
  if(!navigator.mediaDevices?.getUserMedia||!window.AudioContext)return unavailable();
  const j=job={chunks:[],count:0,abort:new AbortController(),accept,id:P.id};
  display('等待授权',false,true);
  try{
   const ctx=j.ac=new AudioContext({sampleRate:16000});
   await ctx.resume();
   if(j!==job)return;
   const stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true},video:false});
   if(job!==j){stream.getTracks().forEach(t=>t.stop());return}
   j.stream=stream;j.hz=ctx.sampleRate;
   j.input=ctx.createMediaStreamSource(stream);j.node=ctx.createScriptProcessor(2048,1,1);
   j.node.onaudioprocess=e=>{
    if(job!==j||!j.recording)return;
    const chunk=e.inputBuffer.getChannelData(0).slice();
    j.chunks.push(chunk);j.count+=chunk.length
   };
   j.recording=true;j.input.connect(j.node);j.node.connect(ctx.destination);
   display('停止 0s',true);
   j.timer=setInterval(()=>display('停止 '+Math.floor(j.count/j.hz)+'s',true),500);
   j.cutoff=setTimeout(finish,60000)
  }catch{if(j===job){cancel();unavailable()}}
 }
 function unavailable(){
  $('noteText').focus();toast('请允许本机页面使用麦克风，也可以按 Win + H 听写或直接输入。',6000)
 }
 window.addEventListener('pagehide',cancel);
 document.addEventListener('visibilitychange',()=>{if(document.hidden&&job?.recording)finish()});
 return {start,cancel,get active(){return !!job}}
})();
