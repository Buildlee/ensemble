// Preferences, model assignments and detection use the worker's single catalog.
let preferencesPane="engines";
let pageScale=100;
const scaleValues=[75,80,90,100,110,125,140,150,175,200];
function updateAppearance(){
  const dark=theme==="dark"||theme==="auto"&&matchMedia("(prefers-color-scheme:dark)").matches;
  host.dataset.mode=dark?"dark":"light";
  host.style.colorScheme=host.dataset.mode;
  if(desktopPort){ post(host.dataset.mode);post(displayLanguage.read()); }
  for(const n of ui.querySelectorAll("[data-theme]"))n.setAttribute("aria-pressed",String(n.dataset.theme===theme));
  for(const n of ui.querySelectorAll("[data-lang]"))n.setAttribute("aria-pressed",String(n.dataset.lang===displayLanguage.read()));
}
function showZoom(value){
  if(!scaleValues.includes(value))return;
  pageScale=value;
  pref("scale",String(value));
  const label=$("#pageScale");
  if(label){
    label.textContent=value+"%";
    $('[data-act="pageLarger"]').disabled=value===scaleValues.at(-1);
    $('[data-act="pageSmaller"]').disabled=value===scaleValues[0];
    $('[data-act="pageReset"]').disabled=value===100;
  }
}
function changeScale(value){
  const scale=scaleValues.includes(value)?value:100;
  showZoom(scale);
  if(desktopPort)post("scale:"+scale);
  if(!$("#pageScale")&&state)toast(displayLanguage.text("页面缩放")+" · "+scale+"%");
}
function zoomBy(amount){
  const i=scaleValues.indexOf(pageScale);
  const next=scaleValues[Math.min(scaleValues.length-1,Math.max(0,i+amount))];
  if(next!==pageScale)changeScale(next);
}
function setupShortcuts(){
  window.addEventListener("keydown",e=>{
    if(e.isComposing||e.altKey||!(e.ctrlKey||e.metaKey))return;
    if(["+","=","-","0","_"].includes(e.key)||["NumpadAdd","NumpadSubtract","Numpad0"].includes(e.code)){
      e.preventDefault();e.stopImmediatePropagation();
      if(e.key==="0"||e.code==="Numpad0")changeScale(100);
      else zoomBy(e.key==="-"||e.key==="_"||e.code==="NumpadSubtract"?-1:1);
      return;
    }
    if(busy||$("#drawer").open||$("#closeCheck").open)return;
    if(e.key===","){e.preventDefault();openPreferences()}
    if(e.key.toLowerCase()==="b"){e.preventDefault();sidebar($("#sidebar").hidden)}
  },true);
  let last=-Infinity;
  window.addEventListener("wheel",e=>{
    if(!e.ctrlKey&&!e.metaKey)return;
    e.preventDefault();e.stopImmediatePropagation();
    if(e.deltaY&&e.timeStamp-last>=85){last=e.timeStamp;zoomBy(e.deltaY<0?1:-1)}
  },{passive:false,capture:true});
}
function generalSettings(){
  const themeButtons=[["auto","auto","跟随系统"],["dark","moon","深色"],["light","sun","浅色"]].map(([value,symbol,name])=>
    '<button data-act="setTheme" data-theme="'+value+'">'+icon(symbol,16)+name+'</button>').join("");
  return '<div class="prefs-form"><h3>界面</h3>'+
    '<section><div><b>语言</b><p>保留对话、代码和项目原文。</p></div><div class="segments" role="group" aria-label="界面语言">'+
    '<button data-act="setLanguage" data-lang="zh-CN" translate="no">简体中文</button><button data-act="setLanguage" data-lang="en" translate="no">English</button></div></section>'+
    '<section><b>主题</b><div class="segments" role="group" aria-label="主题">'+themeButtons+'</div></section>'+
    '<section><div><b>页面缩放</b><p>调整整个窗口的内容大小。</p></div>'+
      '<div class="scaling">'+iconButton("pageSmaller","minus","缩小页面")+
      '<output id="pageScale" aria-live="polite">'+pageScale+'%</output>'+iconButton("pageLarger","plus","放大页面")+
      '<button data-act="pageReset">重置</button></div></section>'+
    '<h3>快捷键</h3><dl class="keys">'+[["放大或缩小页面","Ctrl + / −"],["恢复页面大小","Ctrl 0"],["显示或收起侧栏","Ctrl B"],["设置","Ctrl ,"],["关闭面板","Esc"]].map(([label,keys])=>
      '<div><dt>'+label+'</dt><dd><kbd>'+keys+'</kbd></dd></div>').join("")+'</dl>'+
    '<p class="fine sub">按住 Ctrl 滚动可缩放整页。在关系图上直接滚动只缩放画布。</p>'+
    '<h3>网络代理</h3>'+ensembleSetup.proxySection("setProxy")+
    '<h3>数据与存储</h3>'+ensembleSetup.storageSection()+
    '<div style="margin-top:16px"><button type="button" data-act="openOnboarding">'+icon("ensemble",15)+'打开快速开始引导</button></div></div>';
}
function engineRow(engine){
  const members=state.team.members.filter(p=>p.engine===engine.id);
  const actual=members.map(p=>({p,info:roleInfo(p)}));
  const next=editTeam||state.nextTeam||state.team;
  const assigned=next.members.find(p=>p.engine===engine.id);
  const unavailable=!engine.ready;
  const frozen=state.status==="running"||state.status==="applying";
  const details=actual.map(({p,info})=>{
    const reported=info.last?.observed;
    const value=reported||p.model;
    return '<div class="assignment">'+(p.id===state.lead?'<span class="lead-mark">'+icon("crown",13)+'负责人</span>':'')+
      (p.name!==engine.label?'<strong translate="no">'+esc(p.name)+'</strong>':"")+
      (reported?'<span>最近回执</span>':value?'<span>已配置</span>':"")+
      (value?'<span class="model-code" translate="no">'+esc(value)+'</span>':'<span>'+modelName(p)+'</span>')+'</div>';
  }).join("");
  const id=esc(engine.id);
  const label=assigned?(state.id?"下轮配置":"设置模型"):(state.id?"加入下轮":"加入团队");
  const protoTag=engine.source==="api"?"API":engine.kind==="acp"?"ACP":"CLI";
  const pathLabel=engine.source==="api"?"接口地址":"本机入口";
  const readyLabel=engine.source==="api"?(unavailable?"需配置密钥/模型":"已就绪"):(unavailable?"未找到":"已找到");
  return '<article class="catalog-row" data-engine="'+id+'">'+avatar({engine:engine.source==="api"?"api":engine.id},34)+
    '<div class="engine-summary"><div class="engine-heading"><b translate="no">'+esc(engine.label)+'</b>'+
    '<small class="protocol" translate="no">'+protoTag+'</small>'+
    (unavailable?'<small class="unavailable">'+readyLabel+'</small>':'<small class="available">'+readyLabel+'</small>')+
    '<small class="engine-count">'+modelSummary(engine)+'</small></div>'+(details||'<div class="assignment">'+(assigned?'<span>已加入下轮团队</span>':'<span>未加入团队</span>')+'</div>')+
    '<details class="engine-path"><summary>'+pathLabel+'</summary><code>'+esc(engine.path||"未检测到")+'</code>'+
      (engine.args?.length?'<code>'+esc(engine.args.join(" "))+'</code>':"")+
      (engine.digest?'<small translate="no">SHA-256 · '+esc(engine.digest.slice(0,16))+'…</small>':"")+
    '</details></div>'+
    '<div class="engine-actions">'+
    (engine.source==="api"?'<button type="button" data-act="editApiProvider" data-id="'+id+'" '+(frozen?"disabled":"")+'>编辑</button>':
      (!engine.builtin?iconButton("forget","trash","移除此引擎配置",'data-key="'+id+'" '+(frozen?"disabled":"")):""))+
    '<button data-act="configureEngine" data-engine-id="'+id+'" '+(unavailable||state.status==="applying"?"disabled":"")+'>'+label+icon("right",14)+'</button></div></article>';
}
function sortedEngines(){
  const priority=new Map();
  const lead=state.roles[state.lead];
  if(lead)priority.set(lead.engine,0);
  for(const p of state.team.members)if(!priority.has(p.engine))priority.set(p.engine,priority.size);
  const rank=e=>priority.get(e.id)??(e.ready?100:200);
  return Object.values(state.engines).sort((a,b)=>rank(a)-rank(b)||a.label.localeCompare(b.label));
}
function engineSettings(){
  if(!state)return '<p>正在连接</p>';
  const engines=sortedEngines();
  const locked=["applying","running"].includes(state.status);
  return '<div class="catalog"><div class="catalog-tools"><h3>引擎与模型</h3><span class="spacer"></span>'+
    '<button data-act="detect">'+icon("refresh",15)+'重新检测</button>'+
    '<button data-act="addApiProvider" class="primary" '+(locked?'disabled title="暂停任务后可添加 API"':"")+'>'+icon("plus",15)+'添加 API 服务商</button>'+
    '<button data-act="register" '+(locked?'disabled title="暂停任务后可接入新引擎"':"")+'>'+icon("plus",15)+'接入本地 CLI</button></div>'+
    '<p class="sub">可使用任意 OpenAI 兼容 API（密钥存系统凭据库）或本机已安装的 CLI / ACP 工具。实际模型以运行回执为准。</p>'+
    (state.id?'<p class="next-info">本次任务保留原团队。更改成员或模型会在下一轮生效。</p>':"")+
    '<div id="catalogRows">'+engines.map(engineRow).join("")+'</div></div>';
}
function updateEngineSummary(){
  const list=$("#catalogRows");
  if(!list||!state)return;
  const key=JSON.stringify([state.engines,state.team,state.nextTeam,state.id,state.status,
    state.turns.map(t=>[t.role,t.observed])]);
  if(key===catalogKey)return;
  catalogKey=key;
  const opened=new Set([...list.querySelectorAll("details[open]")].map(n=>n.closest("article").dataset.engine));
  const previous=document.activeElement;
  const focusId=previous?.closest("article")?.dataset.engine;
  const scroll=$("#drawerBody").scrollTop;
  $("#prefsContent").innerHTML=engineSettings();
  $("#drawerBody").scrollTop=scroll;
  for(const row of ui.querySelectorAll(".catalog-row")){
    const id=row.dataset.engine;
    if(opened.has(id))row.querySelector("details").open=true;
    if(focusId===id)row.querySelector(previous.tagName==="SUMMARY"?"summary":"[data-act=configureEngine]").focus({preventScroll:true});
  }
}
let catalogKey="";
function openPreferences(pane=preferencesPane){
  const showResources=!!state?.hasResources;
  preferencesPane=(pane==="resources"&&showResources)||pane==="general"?pane:"engines";
  const entries=[["engines","engines","引擎与模型"],...(showResources?[["resources","network","Skill 与 MCP"]]:[]),["general","sliders","通用"]];
  const side=entries.map(([value,ico,label])=>
    '<button type="button" id="settings-'+value+'" data-act="pane" data-pane="'+value+'" '+(value===preferencesPane?'aria-current="page"':"")+'>'+icon(ico,16)+label+'</button>').join("");
  const content=preferencesPane==="engines"?engineSettings():preferencesPane==="resources"?studioResources.preferences():generalSettings();
  const bottom=preferencesPane==="engines"&&state?'<button data-act="backTeam">'+icon("team",16)+'团队与分工'+icon("right",14)+'</button>':"";
  modal("设置","settings",'<div class="prefs-layout"><nav aria-label="设置分类">'+side+bottom+'</nav>'+
    '<section id="prefsContent">'+content+'</section></div>',"","preferences",true);
  catalogKey="";
  updateAppearance();
  if($("#pageScale"))showZoom(pageScale);
}
function configureEngine(key){
  if(!state?.engines[key]?.ready)throw Error("所选引擎不可用");
  if(!editTeam)editTeam=nextConfiguration();
  const group=editTeam.members;
  let i=group.findIndex(p=>p.id===editTeam.lead&&p.engine===key);
  if(i<0)i=group.findIndex(p=>p.engine===key);
  if(i<0)changeTeam("addMember",{dataset:{engine:key}});
  else editMembers(i);
  $("#memberModel")?.focus({preventScroll:true});
  $("#memberModel")?.scrollIntoView({block:"nearest"});
}
async function preferenceAction(b){
  switch(b.dataset.act){
    case "sidebar":sidebar($("#sidebar").hidden);return;
    case "preferences":openPreferences();return;
    case "openEngines":openPreferences("engines");return;
    case "pane":openPreferences(b.dataset.pane);$('[data-pane="'+preferencesPane+'"]').focus({preventScroll:true});return;
    case "setLanguage":displayLanguage.choose(b.dataset.lang);updateAppearance();return;
    case "setTheme":theme=b.dataset.theme;pref("theme",theme);updateAppearance();return;
    case "pageReset":changeScale(100);return;
    case "pageLarger":zoomBy(1);return;
    case "pageSmaller":zoomBy(-1);return;
    case "configureEngine":configureEngine(b.dataset.engineId);return;
    case "configureLead":{
      if(!state)throw Error("正在连接");
      editTeam=nextConfiguration();
      editMembers(Math.max(0,editTeam.members.findIndex(p=>p.id===editTeam.lead)));
      return;
    }
    case "detect":await command("detect");toast("检测完成");return;
  }
}
const preferenceActions=new Set(["sidebar","preferences","openEngines","pane","setLanguage","setTheme",
  "pageReset","pageLarger","pageSmaller","configureEngine","configureLead","detect"]);

function requestClose(){
  const box=$("#closeCheck");
  // A close request is an explicit signal. Never discard a form, draft, or
  // running task from a stray window click or a page-size shortcut.
  post("cancel-close");
  if(box.open)return;
  const working=state?.status==="running"&&!transportLost;
  const saving=state?.status==="applying"||busy;
  const unsent=!!($("#prompt").value.trim()||materials.has()||drafts.size||
    ["team","revision","extension","template","inquiry","api-provider"].includes(dialogMode)||$("#verdict")?.value.trim());
  if(!working&&!saving&&!unsent){post("quit");return}
  const title=saving?"操作尚未完成":working?"任务正在进行":"仍有未保存的内容";
  const body=saving?"操作完成后可退出，当前可以最小化窗口。":
    working?"最小化后继续运行。暂停并退出会保留任务记录，未发送的内容不会保存。":
    "退出后，未发送的消息和未保存的设置将丢失。";
  box.innerHTML='<h2 id="closeTitle">'+title+'</h2><p>'+body+'</p><div>'+
    '<button data-exit="cancel" autofocus>取消</button>'+
    (saving?"":'<button data-exit="exit">'+(working?"暂停并退出":"放弃并退出")+'</button>')+
    (working||saving?'<button class="primary" data-exit="minimize">最小化</button>':"")+'</div>';
  box.showModal();
}
function installClose(){
  const box=$("#closeCheck");
  box.addEventListener("click",async e=>{
    const button=e.target.closest("[data-exit]");
    if(!button||button.disabled)return;
    const act=button.dataset.exit;
    if(act==="cancel"){box.close();return}
    if(act==="minimize"){box.close();post("minimize");return}
    if(busy||state?.status==="applying"){box.close();requestClose();return}
    if(state?.status==="running"&&!transportLost){
      for(const b of box.querySelectorAll("button"))b.disabled=true;
      try{await command("pause")}
      catch(err){box.close();toast(err.message,true);return}
    }
    if(!["running","applying"].includes(state?.status)||transportLost)post("quit");
    else {box.close();requestClose()}
  });
}
