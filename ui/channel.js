// The WebView is a local-only document. No authentication values, command
// line arguments or arbitrary paths are passed through a browser URL.
const desktopPort=window.chrome?.webview;
let nextCommand=0, folderCallback=null, transportLost=false;
const requests=new Map();
function post(value){
  if(!desktopPort)throw Error("请从 Ensemble 打开此页面");
  desktopPort.postMessage(value);
}
function chooseFolder(){
  if(folderCallback)throw Error("已打开目录选择窗口");
  return new Promise(resolve=>{folderCallback=resolve;post("choose")});
}
function command(action,args={}){
  if((!online||!state)&&action!=="snapshot")throw Error("工作台暂未连接");
  const seq=++nextCommand;
  const raw=JSON.stringify({...args,action,seq,id:state?.id||""});
  if(raw.length>3900000)throw Error("附件过大，请压缩后重试");
  return new Promise((resolve,reject)=>{
    requests.set(seq,{resolve,reject});
    try{post("cmd:"+raw)}
    catch(err){requests.delete(seq);reject(err)}
  });
}
async function refresh(){await command("snapshot")}
function connect(ok,note=""){
  online=ok;
  if(desktopPort)post(ok?"online":"offline");
  host.dataset.connected=ok?"yes":"no";
  $("#connection").innerHTML=badge(ok?"done":"waiting",ok?"已连接":"未连接");
  $("#alert").textContent=note;
  resizePrompt();
}
function lost(message){
  transportLost=true;
  connect(false,message);
  for(const job of requests.values())job.reject(new Error(message));
  requests.clear();
}
function onHostMessage(event){
  const m=event.data;
  if(m.requestClose){requestClose();return}
  if(m.fatal){lost(m.fatal);return}
  if(m.picker){const finish=folderCallback;folderCallback=null;finish?.(m.path);return}
  // Fast zoom gestures can enqueue more than one request before the host replies.
  if(m.scale){if(m.requested===pageScale)showZoom(m.scale);return}
  if(m.state){
    try {
      if(!state||m.state.version>state.version)paint(m.state);
      if(!online)connect(true);
    } catch(e){
      connect(false,"界面加载失败 · "+e.message);
      console.error(e);
    }
  }
  if(m.patch){
    try {
      if(state&&m.patch.id===state.id&&(m.patch.generation||1)===(state.generation||1)&&m.patch.version>state.version){
        applyPatch(m.patch);
      } else if(m.patch.version>(state?.version||0)){
        command("snapshot").catch(()=>{});
      }
      if(!online)connect(true);
    } catch(e){
      console.error(e);
    }
  }
  if(m.ack){
    const job=requests.get(m.ack);
    if(!job)return;
    requests.delete(m.ack);
    if(m.ok)job.resolve(m.value||{});
    else job.reject(new Error(m.error||"操作未完成"));
  }
}
function startDesktop(){
  if(!desktopPort){lost("请从 Ensemble 打开此页面");return}
  desktopPort.addEventListener("message",onHostMessage);
  post("ready");
  updateAppearance();
  changeScale(pageScale);
  setTimeout(()=>{if(!state&&!transportLost)connect(false,"正在连接本机调度进程…")},7000);
}
