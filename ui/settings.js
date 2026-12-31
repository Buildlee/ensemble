let editTeam, editIndex=0, trustKey=null, engineDraft, dialogMode="", diffIndex=0, diffText=false;
const teamEdited=()=>dialogMode==="team"||dialogMode==="engines";
function modal(title,iconName,body,footer="",mode="",wide=false){
  releaseModelPicker?.();
  clearNotice();
  const dlg=$("#drawer");
  dialogMode=mode;dlg.dataset.mode=mode;
  dlg.className=wide?"large":"";
  $("#drawerTitle").innerHTML=icon(iconName,20)+esc(title);
  $("#drawerBody").innerHTML=body;
  $("#drawerFoot").innerHTML=footer;
  $("#dialogError").textContent="";
  if(!dlg.open)dlg.showModal();
  else if(!dlg.contains(ui.activeElement))$("#drawer .dialog-head button").focus({preventScroll:true});
  $("#drawerBody").scrollTop=0;
}
function dismiss(){
  releaseModelPicker?.();
  $("#drawer").close();inspection=null;
  dialogMode="";trustKey=null;engineDraft=null;editTeam=null;editIndex=0;
}
function locked(){
  if(["running","applying"].includes(state.status))throw Error("先暂停本次开发，再切换项目或团队。");
}
function openProjects(projects=[]){
  locked();
  const recent=[...state.recent];
  for(const p of projects){
    if(p.path&&!recent.some(a=>a.path===p.path))recent.push(p);
  }
  modal("打开本地项目","project",`<p class="sub">选择一个你信任的项目目录。选取时只在本机建立文件清单，发送需求后才会将相关材料交给团队。</p>
    <div class="pickbox"><div class="row" style="flex-wrap:wrap"><button data-act="pick" class="primary">${icon("project")}在 Windows 中选择文件夹</button><button data-act="createPlayground">${icon("code")}一键创建示例练习项目</button></div>
      <label>或粘贴项目完整路径<input id="folderInput" spellcheck="false" placeholder="D:\\Projects\\my-app" value="${esc(state.project?.path||"")}"></label>
      <button id="usePath" data-act="usePath">打开此路径${icon("arrow")}</button>
    </div><h3>最近项目</h3>
    ${recent.length?recent.slice(0,20).map(p=>`<button class="list-entry" data-act="choose" data-path="${esc(p.path)}">${icon("project",19)}
      <span><b>${esc(p.name||p.path)}</b><small>${esc(p.path)}</small></span>${icon("right",16)}</button>`).join(""):'<p class="sub">打开过的项目会保存在这里。</p>'}
    <p class="sub fine">支持普通文件夹和 Git 项目。会过滤依赖、构建目录和常见敏感文件。可在根目录写入 .studioignore，每行一条需要排除的相对路径或匹配规则。</p>`,"","project");
}
async function chooseProject(path){
  if(!path?.trim())throw Error("请选择或输入项目路径");
  // A slow native dialog can outlast one status poll. Recheck the current
  // session before switching projects, without retrying a write.
  if(!online){
    const before=targetKey(state);
    await refresh();
    if(before!==targetKey(state))throw Error("会话已切换，请重新选择项目");
  }
  locked();
  await command("select",{path:path.trim()});
  dismiss();

  chatMode("chat");$("#prompt").focus();
}
function openHistory(){
  locked();
  modal("开发记录","history",`<label class="search"><input type="search" id="historyFilter" placeholder="搜索项目或需求"></label>
    <div id="historyRows">${state.history.length?state.history.map(r=>`<button class="list-entry" data-act="openRun" data-id="${r.id}">
      <span><b>${esc(r.title)}</b><small>${esc(r.name)} · ${new Date(r.updated).toLocaleString("zh-CN")}</small></span>${badge(r.status,statusNames[r.status])}
      </button>`).join(""):'<p class="sub">发送第一条需求后，这里会保留每次分工、协商和验收记录。</p>'}</div>`,"","history");
  $("#historyFilter").oninput=e=>ui.querySelectorAll("#historyRows button").forEach(b=>b.hidden=!b.textContent.toLowerCase().includes(e.target.value.toLowerCase()));
}
function option(value,title,selected,disabled=false){
  return `<option value="${esc(value)}" ${value===selected?"selected":""} ${disabled?"disabled":""}>${esc(title)}</option>`;
}
function captureMember(){
  if(dialogMode!=="team"||!editTeam||!$("#memberName"))return;
  const p=editTeam.members[editIndex];
  Object.assign(p,{name:$("#memberName").value.trim(),skill:$("#memberSkill").value.trim(),model:$("#memberModel").value.trim(),
     effort:$("#memberEffort")?.value.trim()||"",readonly:$("#memberRO").checked});
  editTeam.budget=Number($("#budget").value);
  editTeam.rounds=Number($("#rounds").value);
  editTeam.parallel=Number($("#parallel").value);
  editTeam.lookups=Number($("#lookupLimit").value);
}
function memberNameFor(label,person=null){
  const taken=new Set(editTeam.members.filter(m=>m!==person).map(m=>m.name.toLowerCase()));
  let value=label.slice(0,32);
  for(let n=2;taken.has(value.toLowerCase());n++){
    const suffix=" "+n;
    value=label.slice(0,32-suffix.length)+suffix;
  }
  return value;
}
function memberCaption(p){
  const engine=engineName(p);
  if(p.name!==engine)return `<small translate="no" title="${esc(engine)}">${esc(engine)}</small>`;
  if(!p.model)return "<small>"+modelName(p)+"</small>";
  return `<small translate="no" title="${esc(p.model)}">${esc(p.model.split("/").at(-1))}</small>`;
}
function editMembers(index=0,reset=false){
  const running=["running","applying"].includes(state.status);
  if(reset||!editTeam)editTeam=nextConfiguration();
  editIndex=Math.max(0,Math.min(index,editTeam.members.length-1));
  const p=editTeam.members[editIndex], e=p&&state.engines[p.engine];
  const menu=editTeam.members.map((person,i)=>`<button id="team-member-${esc(person.id)}" data-act="member" class="member-entry ${editIndex===i?"on":""}" aria-pressed="${editIndex===i}" data-index="${i}">
    ${avatar(person)}<span><b>${esc(person.name||"未命名")}</b>${memberCaption(person)}</span>${person.id===editTeam.lead?icon("crown",16):""}</button>`).join("");
  const form=p?`<div class="row"><h3>成员设置</h3><div class="spacer"></div>${editTeam.lead===p.id?`<span class="chief-tag">${icon("crown",15)}负责人</span>`:
    `<button data-act="lead">${icon("crown")}设为负责人</button>`}${editTeam.members.length>1?iconButton("removeMember","minus","从本次团队移除"):""}</div>
    <div class="formPair"><label>显示名称<input id="memberName" value="${esc(p.name)}" maxlength="32" placeholder="例如 交互设计师"></label>
    <label>引擎<select id="memberEngine">${!e?option(p.engine,"引擎已移除",p.engine):""}${sortedEngines().map(s=>option(s.id,s.label+(s.ready?"":" · 未找到"),p.engine,!s.ready)).join("")}</select></label></div>
    <label>专长与职责<textarea rows="3" id="memberSkill" maxlength="560" placeholder="职责、技术栈或工作范围">${esc(p.skill)}</textarea></label>
    <div id="modelFields">${modelFields(p,e,running)}</div>
    ${studioResources.summary(p)}
    <label class="tick"><input type="checkbox" id="memberRO" ${p.readonly?"checked":""}>仅分析和审查，不提交文件修改</label>`:
    `<p>请添加第一位成员。</p>`;
  modal("团队与模型","team",`<p class="sub">${state.id?"此处配置下一轮团队。当前任务仍由原团队继续。":"指定一名负责人。成员各自使用独立会话，可重复使用同一引擎。"}</p>
    ${templatesUI()}
    <div class="team-layout"><div class="team-menu">${menu}<button data-act="addMember" class="add">${icon("plus")}添加成员</button>
    <button data-act="manage" ${running?'disabled title="暂停任务后可接入新引擎"':""} class="inline">${icon("engines")}接入新引擎</button></div><div class="teamFields">${form}</div></div>
    <div class="limits"><div><b>协作限额</b><small>达到调用上限时暂停，保留当前进度。</small></div>
      <label>并行上限<input type="number" id="parallel" min="1" max="8" value="${editTeam.parallel??3}" title="可同时执行独立任务的成员数，设为 1 即顺序执行">人</label>
      <label>每次协商最多<input type="number" id="rounds" min="1" max="5" value="${editTeam.rounds}">轮</label>
      <label>连续查阅上限<input type="number" id="lookupLimit" min="2" max="12" value="${editTeam.lookups??5}" title="单项分工连续获取材料的次数，达到上限后归纳结果">次</label>
      <label>每次开发最多<input type="number" id="budget" min="4" max="120" value="${editTeam.budget}">次调用</label></div>`,
    `<button data-act="dismiss">取消</button><button class="primary" id="saveTeam" data-act="saveTeam">${icon("check")}保存团队</button>`,"team",true);
  $("#template").onchange=ev=>{
    const preset=(state.templates||[]).find(t=>t.id===ev.target.value);
    if(!preset)return;
    editTeam=structuredClone(preset.team);
    editMembers(0);
  };
  if(!p)return;
  const rail=$(".team-menu"), selected=rail.querySelector(".member-entry.on");
  if(selected){
    const item=selected.getBoundingClientRect(),bounds=rail.getBoundingClientRect();
    if(rail.scrollWidth>rail.clientWidth)rail.scrollLeft+=item.left-bounds.left-(rail.clientWidth-item.width)/2;
    if(rail.scrollHeight>rail.clientHeight)rail.scrollTop+=item.top-bounds.top-(rail.clientHeight-item.height)/2;
  }
  $("#memberName").oninput=ev=>{
    p.name=ev.target.value.trim();
    selected.querySelector("b").textContent=p.name||"未命名";
    selected.querySelector("small").outerHTML=memberCaption({...p,model:$("#memberModel").value.trim()});
  };
  $("#memberEngine").onchange=ev=>{
    captureMember();
    const next=state.engines[ev.target.value];
    const previousName=engineName(p);
    if(p.name===previousName)p.name=memberNameFor(next.label,p);
    p.engine=next.id;p.model=initialModel(next);
    p.effort="";
    editMembers(editIndex);
    $("#memberEngine").focus({preventScroll:true});
    $("#memberEngine").scrollIntoView({block:"nearest"});
  };
  setupModelPicker(p,e);
  studioResources.paintChips();
}
function changeTeam(act,b){
  captureMember();
  let i=editIndex, list=editTeam.members;
  if(act==="member")i=Number(b.dataset.index);
  if(act==="lead")editTeam.lead=list[i].id;
  if(act==="addMember"){
    if(list.length>=16)throw Error("最多 16 位成员");
    const available=sortedEngines().filter(e=>e.ready);
    const engine=b?.dataset?.engine?available.find(e=>e.id===b.dataset.engine):available.find(e=>!list.some(p=>p.engine===e.id))||available[0];
    if(!engine)throw Error("请先接入可用引擎");
    const id="m"+crypto.getRandomValues(new Uint32Array(1))[0].toString(36);
    i=list.length;
    list.push({id,engine:engine.id,name:memberNameFor(engine.label),
      skill:"",model:initialModel(engine),readonly:false,effort:""});
    if(!editTeam.lead)editTeam.lead=id;
  }
  if(act==="removeMember"&&list.length>1){
    if(list.splice(i,1)[0].id===editTeam.lead)editTeam.lead=list[0].id;
    i=Math.max(0,i-1);
  }
  editMembers(i);
}
function manageEngines(){
  openPreferences("engines");
}
function extensionForm(){
  const e=engineDraft||{};
  modal("接入本地引擎","engines",`<div class="teamFields">
    <div class="formPair"><label>名称<input id="toolLabel" maxlength="32" value="${esc(e.label)}" placeholder="自定义名称"></label>
    <label>通信协议<select id="toolKind">${option("acp","ACP · 标准输入输出",e.kind)}${option("cli","CLI · JSON 事件流",e.kind)}</select></label></div>
    <label>本机入口文件<input spellcheck="false" id="toolPath" placeholder="D:\\Agents\\my-agent.exe" value="${esc(e.path)}"></label>
    <small>填写绝对路径。支持 .exe、.py、.js、.mjs、.cjs。不要填写命令行或密钥。</small>
    <label>固定参数，每行一项<textarea id="toolArgs" spellcheck="false" rows="2" placeholder="acp">${esc((e.args||[]).join("\n"))}</textarea></label>
    <label>常用模型 ID，每行一项，可留空<textarea id="toolModels" spellcheck="false" rows="2">${esc((e.models||[]).join("\n"))}</textarea></label>
    <div id="cliOptions" class="teamFields"><label>CLI 输出格式<select id="toolParser">${["jsonl","claude","opencode","cursor"].map(v=>option(v,v,e.parser)).join("")}</select></label>
    <div class="formPair"><label>模型参数<input id="toolModel" value="${esc(e.modelFlag??"--model")}"></label>
    <label>恢复会话参数<input id="toolResume" value="${esc(e.resumeFlag??"--resume")}"></label></div>
    <small>通过 stdin 接收提示词。CLI 须返回会话编号，并支持下一轮用同一编号恢复。</small></div></div>`,
    '<button data-act="manage">返回</button><button class="primary" data-act="preview">核对入口和权限</button>',"extension");
  $("#toolKind").onchange=()=>$("#cliOptions").hidden=$("#toolKind").value!=="cli";
  $("#toolKind").onchange();
}
async function previewExtension(){
  const value=s=>$("#tool"+s).value.trim(), list=s=>value(s).split(/\r?\n/).map(v=>v.trim()).filter(Boolean);
  engineDraft={label:value("Label"),path:value("Path"),kind:value("Kind"),args:list("Args"),models:list("Models"),
      parser:value("Parser"),modelFlag:value("Model"),resumeFlag:value("Resume")};
  const {engine:e,confirm}=await command("enginePreview",{engine:engineDraft});
  trustKey=confirm;
  modal("确认信任本机程序","lock",`<h3>${esc(e.label)}</h3><pre>${esc([e.path,...e.args].join("\n"))}</pre>
    <small>SHA-256</small><pre>${esc(e.digest)}</pre>
    <p class="sub">保存后，可由团队调用此程序读取分派给它的项目材料。它以本机用户权限启动，第三方程序可以独立访问文件和网络。工作台不会替它授予额外的工具权限。入口文件变化后需重新核对。</p>`,
    '<button data-act="register">返回修改</button><button class="primary" data-act="trust">信任并保存</button>',"trust");
}
