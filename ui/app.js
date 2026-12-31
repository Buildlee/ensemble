"use strict";
const ui=document,host=document.documentElement;
const $=selector=>ui.querySelector(selector);
for(const item of ui.querySelectorAll("[data-icon]"))item.insertAdjacentHTML("afterbegin",icon(item.dataset.icon,item.tagName==="I"?13:17));
let state=null,online=false,busy=false,member="",bottom="activity",filter="all",follow=true;
let toastTimer, theme="dark";
let inputKey="", drafts=new Map();

function pref(k,val){
  try{
    if(val===undefined)return localStorage.getItem("studio."+k);
    localStorage.setItem("studio."+k,val);
  }catch{}
}
function clearNotice(){
  clearTimeout(toastTimer);
  $("#toast").textContent="";
  $("#dialogStatus").textContent="";
}
function toast(value,bad=false){
  clearNotice();
  const dialog=$("#drawer").open;
  if(dialog&&bad){$("#dialogError").textContent=value;return}
  const box=$(dialog?"#dialogStatus":"#toast");
  box.textContent=value;
  box.classList.toggle("bad",bad);
  toastTimer=setTimeout(()=>box.textContent="",bad?7800:3600);
}
async function copyText(path,notice="路径已复制",fallback="请选中路径后复制"){
  if(!path)throw Error("没有可复制的路径");
  try{await navigator.clipboard.writeText(path);toast(notice);return}
  catch{
    const box=document.createElement("textarea");
    box.value=path;box.style.cssText="position:fixed;top:0;left:0;opacity:0";
    const old=document.activeElement;
    ($("#drawer").open?$("#drawer"):document.body).append(box);
    try{box.focus();box.select();if(!document.execCommand("copy"))throw Error(fallback);toast(notice)}
    finally{box.remove();old?.focus({preventScroll:true})}
  }
}
function targetKey(s){return (s?.id||s?.folder||"none")+"|"+(s?.generation||0)}
function paint(s){
  const switched=state?.id!==s.id||state?.folder!==s.folder;
  const statusChanged=s.status!==state?.status;
  if(switched||state?.gate?.id&&state.gate.id!==s.gate?.id)clearNotice();
  const newQuestion=openQuestion(s)&&s.gate.id!==state?.gate?.id;
  const input=$("#prompt"), k=targetKey(s);
  if(inputKey!==k){
    if(inputKey){if(input.value)drafts.set(inputKey,input.value);else drafts.delete(inputKey)}
    input.value=drafts.get(k)||"";
    inputKey=k;
  }
  if(switched){$("#mapPane").classList.remove("has-details");member="";bottom="activity";filter="all";follow=true;flowFollow=true}
  if(newQuestion||statusChanged&&["review","done","error"].includes(s.status)){
    member="";filter="all";follow=true;
  }
  const firstPlan=!workIndex?.jobs.length;
  state=s;
  workIndex=collectWork(s);
  if((switched||statusChanged)&&["review","done","archived"].includes(s.status)){
    bottom=workIndex.deliveries.length?"deliveries":s.checks?.length?"files":"activity";
  }else if((switched||firstPlan)&&workIndex.jobs.length&&bottom==="activity")bottom="jobs";
  if(switched)showTaskView(!!s.id);
  paintHeader(s);paintContext(s);
  if(statusChanged&&s.status==="error")chatMode("chat");
  paintGraph(switched);paintTimeline();paintBottom();paintGate();paintFeed();tick();
  studioResources.updateLog();validationPanel.reconcile();deliveryPreview.reconcile();
  ensembleSetup.maybeAutoOpen(s);
  if(statusChanged)syncClock();
}
function applyPatch(p){
  const prevActivity=JSON.stringify(state.activity||null);
  const prevValidation=JSON.stringify(state.validation||null);
  state.version=p.version;
  if("runtime" in p)state.runtime=p.runtime;else delete state.runtime;
  if("activity" in p)state.activity=p.activity;else delete state.activity;
  if("validation" in p)state.validation=p.validation;else delete state.validation;
  if(JSON.stringify(state.activity||null)!==prevActivity){paintTimeline();paintFeed()}
  if(JSON.stringify(state.validation||null)!==prevValidation){paintGate();validationPanel.reconcile()}
  paintBottom();
  studioResources.updateLog();
  tick();
}
let clockTimer=0;
function syncClock(){
  clearInterval(clockTimer);
  clockTimer=0;
  if(state?.status==="running"&&!document.hidden){
    tick();
    clockTimer=setInterval(tick,1000);
  }
}
function tick(){
  ui.querySelectorAll("[data-start]").forEach(t=>t.textContent=markTime(Date.now()-Number(t.dataset.start)));
  if(state){
    const total=activeTime(state.turns,Date.now());
    $("#elapse").textContent=total&&!member?"用时 "+markTime(total):"";
  }
}
function chatMode(mode){
  $("main").classList.toggle("show-chat",mode==="chat");activateTabs();
  if(mode==="chat")requestAnimationFrame(()=>{resizePrompt();if(follow)scrollLatest(true)});
  if(mode==="map")requestAnimationFrame(()=>{paintGraph();reflowProgress()});
}
function updateFocus(who,tab){
  if(pathMode&&who)$("#mapPane").classList.add("has-details");
  member=who;filter=tab;follow=true;paintGraph();paintBottom();paintFeed();
  $("#steps").scrollTop=0;
}
function evidence(msg){return `<p class="sub">${esc(msg)}</p>`}
function help(){
  modal("Ensemble 使用帮助","ensemble",`<div class="help">
    <h3>在本地项目里开发</h3><p>选择可信项目，在团队中设置负责人、成员职责和模型。输入目标、约束和验收方式，也可以指定文件路径。</p>
    <h3>选择模型</h3><p>在「团队」中打开模型列表。首次展开时只查模型目录，不发送项目内容。按服务商筛选，搜索模型名，按 Enter 选择。更换账号或修改配置后点「刷新列表」。未核实的服务商会单独列出原因。</p>
    <h3>添加附件</h3><p>用输入框的加号选择图片、UTF-8 文本、代码或日志，也可粘贴截图或拖入文件。每条消息最多 4 项，含最多 2 张图片。图片原文件不超过 12 MB，处理后最长边 2048 像素，每张最多 1 MB。文本合计不超过 8,000 字。可预览处理后的内容，确认后再发送。</p>
    <p>所选识图成员和对应服务接收图片，团队使用文字说明及文本附件。图片识别占用一次调用。附件随会话保存在本机工作目录，不写入项目。若只发送附件，将仅请求分析。待确认时发送的附件只作补充，确认或对比方案时再处理。</p>
    <h3>团队与追问</h3><p>团队设置可保存为模板，便于在其他项目中载入。当前任务保留原有成员。运行时可在「团队」中配置下一轮。</p>
    <h3>协作关系</h3><p>图中箭头表示消息方向。点成员查看相关记录，点连线查看原文和文件。「全部互动」也收录旧分工关联的草稿，虚线表示关联，双方未必直接交流过。</p><p>「分工」列出每项要求和对应回复。「交付」按发送人和接收人汇总本轮文件，同一文件多次提交只计一次。点文件名可查看当前差异。</p>
    <p>@ 用于在消息里标记成员。需要直接询问已参与的成员时，点击任务流中的姓名，选择「追问」，也可双击关系图中的成员。追问会使用原会话，不会确认方案或提交修改。</p>
    <h3>按需参与</h3><p>成员协商或等你确认时，独立任务会继续。任务流会同时显示待确认事项和正在执行的任务。选择成员可看会话，切换关系图可看协作路径。需要比较方案时，点「对比方案」查看取舍，再选方案或自定义答复。补充说明不会确认方案。暂停默认等当前调用结束。</p>
    <h3>预览文件</h3><p>点「预览文件」查看拟写入的完整内容和路径。选中 HTML 后，点「打开网页预览」在独立窗口加载本次交付的网页、样式和脚本。预览不修改项目，弹窗和外部链接不可用。</p>
    <h3>查看与交付</h3><p>点变更查看草稿，选中一行或按 Shift 连选，点「添加意见」交回原成员修订。只有“验收并写入”会更改项目，并备份被改文件。外部修改会阻止覆盖。工作台不会自动执行生成的代码或测试，也不会提交 Git。</p>
    <h3>边界与费用</h3><p>发送后，所选工具及其模型提供方会收到需求、项目文件清单和所需代码片段，可能使用账户额度。请勿发送敏感内容。文本过滤不能代替人工确认。仅接入你信任的本机程序。</p>
    <h3>调整布局</h3><p>上下拖动分隔线可调整详情、互动记录和输入框的高度，左右拖动可调整侧栏和对话的宽度。尺寸保存在本机。双击分隔线恢复默认，输入框会重新随内容增高。</p>
    <h3>键盘操作</h3><p>Enter 发送，Shift + Enter 换行。按 Tab 选中分隔线，用方向键调整尺寸，Enter 恢复默认。拖动时按 Esc 取消。</p></div>`,
    '<button class="primary" data-act="dismiss">关闭</button>',"help");
}
async function click(b){
  const {act}=b.dataset;
  if(preferenceActions.has(act))return preferenceAction(b);
  if(studioResources.handles(act))return studioResources.act(b);
  if(ensembleSetup.handles(act))return ensembleSetup.act(b);
  if(validationPanel.handles(act))return validationPanel.act(b);
  if(deliveryPreview.handles(act))return deliveryPreview.act(b);
  if(act==="showFailure"||act==="copyFailure")return callErrors.act(b);
  if(act==="help"){help();return}
  if(act==="dismiss"){dismiss();return}
  if(!state)throw Error("服务正在启动，请稍候");
  if(act==="viewPath"||act==="viewGraph"){showTaskView(act==="viewPath");paintBottom();activateTabs();return}
  if(act==="pathLog")return showRecord();
  if(act==="recordPage")return showRecord(b.dataset.page,b.dataset.back);
  if(act==="frame")return displayFrame(Number(b.dataset.index));
  if(act==="enlarge"){b.setAttribute("aria-pressed",String(b.getAttribute("aria-pressed")!=="true"));return}
  if(act==="activityReport")return command("activityReport");
  if(act==="callReceipt"){callReceipt(b.dataset.request,b.dataset.record==="true");return}
  if(act==="participant"){memberPanel(b.dataset.role);return}
  if(act==="showMember"){dismiss();updateFocus(b.dataset.role,"all");chatMode("chat");return}
  if(act==="dialogueLog"||act==="exchangeLog"){transcript(Number(b.dataset.index),act==="exchangeLog");return}
  if(act==="waitPause"){await command("pauseAfter",{enabled:!state.pauseRequested});return}
  if(act==="pathReview"){await showChanges(0);return}
  if(act==="attachment"){
    const result=await command("attachment",{key:b.dataset.key});
    materials.preview(result);return;
  }
  if(act==="serviceOptions"){serviceOptions();return}
  if(act==="retryService"||act==="transferLead"){
    const {id,job,failed}=b.dataset, info=state.providerIssue;
    if(!info||info.job!==job||info.failed!==failed)throw Error("待处理任务或负责人已变化，请重新查看");
    await command("retry",{job,failed,...(act==="transferLead"?{takeover:id}:{})});
    dismiss();return;
  }
  if(act==="pathResume"||act==="retry"){await command("retry",retryArgs());return}
  if(act==="gateFocus"){focusGate();return}
  if(act==="changes"){
    if(state?.checks?.length||state?.status==="review")await showChanges(0);
    else modal("项目变更","code","<p>暂无文件变更。成员提交草稿后可在这里审阅差异。</p>",'<button data-act="dismiss">关闭</button>',"empty");
    return;
  }
  if(act==="link"){selectLink(b.dataset.pair);return}
  if(act==="allLinks"){selectLink("all");return}
  if(act==="closeLink"){selectLink("");return}

  if(act==="inquire"){inquiryForm(b.dataset.role);return}
  if(act==="askNow"){await askNow();return}
  if(act==="endInquiry"){await command("endInquiry",{job:b.dataset.job});return}
  if(act==="blankTeam"){blankTeam();return}
  if(act==="templateForm"){saveAsTemplate();return}
  if(act==="saveTemplate"){
    const name=$("#templateName").value.trim();
    await command("template",{name,team:editTeam});editMembers(editIndex);
    toast("模板已保存，可在其他项目中载入。");return;
  }
  if(act==="nextTeam"){editMembers(0,true);return}
  if(act==="roster"){showRoster();return}
  if(act==="who"){memberPanel(state.lead);return}
  if(act==="mention"){mentionRole(b.dataset.role);return}
  if(act==="mentions"){showRoster(true);return}
  if(act==="olderMessages"){paintFeed(true);return}
  if(act==="latest"){scrollLatest();return}
  if(act==="pageLines"){renderLines(Number(b.dataset.index));return}
  if(act==="line"){selectLines(Number(b.dataset.line),extendSelection);return}
  if(act==="revision"){revisionForm();return}
  if(act==="submitRevision"){await submitRevision();return}
  if(act==="compare"||act==="cancelCompare"){
    follow=true;
    if(act==="compare"&&(!openQuestion(state)||b.dataset.gate!==state.gate.id))throw Error("待确认事项已变化");
    await command(act,{gate:state.gate?.id});
    return;
  }
  if(act==="choice"||act==="custom"||act==="choosePath"){
    if(!openQuestion(state)||b.dataset.gate!==state.gate.id)throw Error("待确认事项已变化");
    chooseVerdict(act==="custom"?-1:Number(b.dataset.option));
    if(act==="choosePath")focusGate();
    return;
  }
  if(act==="confirmDecision"){
    if(!openQuestion(state)||b.dataset.gate!==state.gate.id)throw Error("待确认事项已变化");
    const message=ruling.index<0?($("#verdict")?.value||"").trim():state.gate.options[ruling.index];
    if(!message)throw Error("请输入确认内容");
    follow=true;filter="all";member="";
    await command("decide",{gate:b.dataset.gate,message});
    if(matchMedia("(max-width:900px)").matches){showTaskView(true);chatMode("map")}
    return;
  }
  if(act==="projects"){
    locked();openProjects();return;
  }
  if(act==="pick"){
    const path=await chooseFolder();
    if(path)await chooseProject(path);
    return;
  }
  if(act==="choose"){
    const last=state.history.find(r=>r.path===b.dataset.path);
    if(!last)return chooseProject(b.dataset.path);
    return openSession(last.id);
  }
  if(act==="usePath")return chooseProject($("#folderInput").value);
  if(act==="home"){$("#mapPane").classList.remove("has-details");if($("main").classList.contains("expanded"))await click($("#expand"));chatMode("map");showTaskView(!!state.id);updateFocus("","all");paintGraph(true);return}
  if(act==="new"){locked();await command("new");chatMode("chat");$("#prompt").focus();return}
  if(act==="history"){openHistory();return}
  if(act==="openRun")return openSession(b.dataset.id);
  if(act==="team"){if(["running","applying"].includes(state.status)){showRoster();return}editMembers(Math.max(0,state.team.members.findIndex(p=>p.id===(member||state.lead))),true);return}
  if(["member","lead","addMember","removeMember"].includes(act)){changeTeam(act,b);return}
  if(act==="readModels"){await refreshModels();return}
  if(act==="saveTeam"){
    captureMember();const saved=await command("team",{team:editTeam,path:state.folder});dismiss();toast(saved.pending?"已保存到下一轮，当前团队不变":"团队已保存");return;
  }
  if(act==="manage"){captureMember();manageEngines();return}
  if(act==="backTeam"){editMembers(editIndex);return}
  if(act==="register"){locked();extensionForm();return}
  if(act==="preview"){await previewExtension();return}
  if(act==="trust"){
    const r=await command("engineTrust",{confirm:trustKey});trustKey=null;engineDraft=null;
    manageEngines();toast("已接入 "+state.engines[r.engine].label+"，可以在团队设置里使用。");return;
  }
  if(act==="forget"){
    modal("移除引擎配置","engines",evidence("将移除 "+state.engines[b.dataset.key].label+" 的接入配置。不会删除程序与历史记录。"),
      `<button data-act="manage">取消</button><button data-act="reallyForget" data-key="${b.dataset.key}">确认移除</button>`,"forget");return;
  }
  if(act==="reallyForget"){locked();await command("engineForget",{engine:b.dataset.key});manageEngines();return}
  if(act==="focus"){
    if(linkSelection)selectLink("",false);
    if(pairPress(b)&&supportsInquiry(b.dataset.role)){inquiryForm(b.dataset.role);return}
    const key=member===b.dataset.role?"":b.dataset.role;
    updateFocus(key,"all");return;
  }
  if(act==="bottom"){
    if(pathMode){
      const pane=$("#mapPane"),expanded=pane.classList.contains("has-details");
      pane.classList.toggle("has-details",!expanded||!!member||bottom!==b.dataset.tab);
    }
    bottom=b.dataset.tab;updateFocus("",member?"all":filter);$("#steps").scrollTop=0;return;
  }
  if(act==="clearMember"||act==="filter"||act==="peers"){
    updateFocus("",act==="peers"?"peers":b.dataset.filter||"all");
    if(act==="peers"){if($("main").classList.contains("expanded"))expandMap(false);chatMode("chat")}return;
  }
  if(["mobileMap","mobileGraph","mobileChat"].includes(act)){
    if(act!=="mobileChat")showTaskView(act==="mobileMap");
    chatMode(act==="mobileChat"?"chat":"map");paintBottom();return;
  }
  if(act==="expand"){expandMap(!$("main").classList.contains("expanded"));return}
  if(act==="fit"){paintGraph(true);return}
  if(act==="plus"||act==="minus"){scaleGraph(act==="plus"?1.18:1/1.18);return}

  if(act==="createPlayground"){
    locked();await command("createPlayground");dismiss();chatMode("chat");$("#prompt").focus();
    toast("示例练习项目已就绪，点选示例需求即可开始");return;
  }
  if(act==="starter"){
    const input=$("#prompt");
    if(input.value.trim())input.value+="\n";
    input.value+=displayLanguage.text(b.dataset.text);
    resizePrompt();input.focus();input.setSelectionRange(input.value.length,input.value.length);return;
  }
  if(act==="send"){
    const input=$("#prompt"),value=input.value.trim(),old=inputKey;
    if(input.disabled||!materials.ready()||(!value&&!materials.has()))return;
    const message=value||"请概述本条消息的附件内容，暂不修改项目。";
    const waiting=openQuestion(state), start=!state.id||(state.status==="done"&&!!state.nextTeam);
    if(start){
      const missing=(state.nextTeam||state.team).members.findIndex(p=>p.engine==="hermes"&&!p.model);
      if(missing>=0){
        editMembers(missing,true);
        $("#memberModel").focus();
        $("#dialogError").textContent="请先为 Hermes 选择服务商和模型";
        return;
      }
    }
    const args=start?{path:state.folder,message,fresh:!!state.id}:waiting?{gate:state.gate.id,message}:
      state.status==="review"?{message,key:state.reviewKey}:{message};
    follow=true;member="";filter="all";
    const action=start?"start":waiting?"supplement":"send";
    input.readOnly=true;
    try{
      await command(action,{...args,...materials.get()});
      drafts.delete(old);materials.clear(old);
      if(inputKey===old&&input.value.trim()===value)input.value="";
      if(waiting)toast("已记录补充说明，方案仍待确认");
      if(start&&matchMedia("(max-width:900px)").matches)chatMode("map");
      if(input.offsetWidth>0)input.focus({preventScroll:true});
    }finally{input.readOnly=false}
    return;
  }
  if(act==="pause"){await command(act);return}
  if(act==="archive"){
    modal("结束本次开发","archive",evidence("草稿将保留在记录中，原项目不会改变。归档后会话只读。"),
      '<button data-act="dismiss">取消</button><button data-act="archiveOK">确认归档</button>',"archive");return;
  }
  if(act==="archiveOK"){await command("archive");dismiss();return}
  if(act==="review"||act==="showDiff"){
    const idx=b.dataset.path==null?Number(b.dataset.index||0):workIndex.files.get(b.dataset.path);
    if(idx==null)throw Error("文件已变化，请重新选择");
    await showChanges(idx);return;
  }
  if(act==="prepareTests"){await openTests();return}
  if(act==="revealTests"){if(testPlan)await command("showTests",{nonce:testPlan.nonce});return}
  if(act==="runTests"){await executeTests();return}
  if(act==="backDiff"){await showChanges(diffIndex);return}
  if(act==="rework"){
    modal("按本地新版本返工","refresh",`<p>这几份文件的原草稿会单独保留。负责人将按本地最新版本重新分配任务，其他草稿不变。返工会产生新的模型调用。</p><pre>${esc(state.conflicts.join("\n"))}</pre>`,
     '<button data-act="backDiff">返回</button><button data-act="reworkOK" class="primary">保留原草稿并返工</button>',"rework");return;
  }
  if(act==="reworkOK"){
    await command("rework",{key:state.reviewKey,paths:state.conflicts});dismiss();return;
  }
  if(act==="diffMode"){await showChanges(diffIndex,!diffText);return}
  if(act==="revise"){
    if($("#drawer").open&&inspection&&inspection.a>=0&&!state.conflicts?.length){revisionForm();return}
    dismiss();if($("main").classList.contains("expanded"))expandMap(false);
    chatMode("chat");$("#prompt").focus();return;
  }
  if(act==="accept"){
    const proof=state.validation, issue=proof&&proof.status!=="passed";
    if((issue||state.verification&&!state.verification.passed)&&!b.dataset.override){
      if(issue){
        b.dataset.override="1";b.textContent="仍确认写入";
        $("#dialogError").textContent="本次验证未全部通过或已过期。请核对后再次确认。";return;
      }
      b.dataset.override="1";b.textContent="测试未通过，仍确认写入";
      $("#dialogError").textContent="测试未通过。可先退回修改，或再次点击明确接受当前结果。";return;
    }
    await command("accept",{key:b.dataset.key,path:state.folder,evidence:b.dataset.evidence||""});dismiss();toast("验收已记录");return;
  }
}
async function perform(button){
  if(busy||!button||button.disabled)return;
  if(button.getAttribute("aria-disabled")==="true"){toast("当前任务结束或暂停后可切换",true);return}
  busy=true;
  const badge=button.innerHTML;
  $("#dialogError").textContent="";$("#dialogStatus").textContent="";
  if(["readModels","usePath","choose","preview","previewWeb","trust","accept","retry","transferLead","retryService","saveTeam","saveTemplate","askNow","send","prepareTests","runTests","confirmDecision","compare","submitRevision","obSaveApi","obFinish","testApiProvider","saveApiProvider","saveProxy"].includes(button.dataset.act)){
    button.setAttribute("aria-busy","true");
    button.innerHTML=icon("refresh",16)+(button.dataset.act==="send"?"":"处理中…");
  }
  try{await click(button)}
  catch(e){
    if(["prepareTests","accept"].includes(button.dataset.act)){
      await refresh().catch(()=>{});
      if(state?.conflicts?.length)await showChanges(diffIndex).catch(()=>{});
    }
    toast(e.message||String(e),true)
  }
  finally{
    if(button.isConnected&&button.hasAttribute("aria-busy")){
      button.removeAttribute("aria-busy");if(!button.dataset.override)button.innerHTML=badge;
    }
    busy=false;resizePrompt();
  }
}
let extendSelection=false;
ui.addEventListener("click",e=>{
  extendSelection=e.shiftKey;
  const b=e.target.closest("button[data-act]");
  if(!b)return;
  if(railMedia.matches&&!$("#sidebar").hidden&&b.dataset.act!=="sidebar")sidebar(false,false);
  perform(b);
});
$("#drawer").addEventListener("cancel",e=>{e.preventDefault();if(!busy)dismiss()});
$("#prompt").addEventListener("input",resizePrompt);
$("#timeline").addEventListener("scroll",e=>{
  const box=e.target;flowFollow=box.scrollHeight-box.clientHeight-box.scrollTop<100;
});
$("#stream").addEventListener("scroll",noticeLatest);
ui.addEventListener("input",e=>{
  if(e.target.id==="verdict"){
    ruling.text=e.target.value;
    $('[data-act="confirmDecision"]').disabled=!ruling.text.trim();
  }
  if(e.target.id==="followup")$('[data-act="askNow"]').disabled=!e.target.value.trim();
  if(e.target.id==="revision")$('[data-act="submitRevision"]').disabled=!e.target.value.trim();
});
ui.addEventListener("keydown",e=>{
  e.stopPropagation();
  if($("#drawer").open&&$("#capture")&&["ArrowLeft","ArrowRight"].includes(e.key)&&!e.altKey&&!e.ctrlKey&&!e.metaKey){
    e.preventDefault();perform($(e.key==="ArrowLeft"?"#prevFrame":"#nextFrame"));return;
  }
  if(e.key==="Escape"&&linkSelection&&!$("dialog[open]")&&!pathMode&&e.target.closest("#mapPane")){
    e.preventDefault();selectLink("");return;
  }
  if(e.key==="Escape"&&!$("#sidebar").hidden&&!$("dialog[open]")){e.preventDefault();sidebar(false);return}
  if(e.key==="Enter"&&!e.isComposing&&e.keyCode!==229){
    if(e.target===$("#prompt")&&!e.shiftKey&&!e.altKey){e.preventDefault();perform($("#sendButton"))}
    if(e.target.id==="followup"&&(e.ctrlKey||e.metaKey)){e.preventDefault();perform($('[data-act="askNow"]'))}
    if(e.target.id==="folderInput"){e.preventDefault();perform($('[data-act="usePath"]'))}
  }
  if(e.key==="Escape"&&!$("#drawer").open&&$("main").classList.contains("expanded"))perform($("#expand"));
});
const materials=mountMaterials({root:ui,box:$("#inputBox"),bar:$("#inputBox>.row"),input:$("#prompt"),
  readers:readerOptions,notify:msg=>toast(msg,true),changed:resizePrompt,locked:()=>busy||!online});

theme=["auto","light","dark"].includes(pref("theme"))?pref("theme"):"dark";
pageScale=Number(pref("scale"))||100;
const displayLanguage=installLanguage();
displayLanguage.subscribe(updateAppearance);
displayLanguage.subscribe(()=>{
  if(state){paintBottom();paintTimeline();paintFeed()}
});
matchMedia("(prefers-color-scheme:dark)").addEventListener("change",updateAppearance);
railMedia.addEventListener("change",restoreSidebar);
$("#veil").onclick=()=>sidebar(false,false);
restoreSidebar();
const paneSizes=installPaneSizes();
setupShortcuts();
installClose();
wireGraph();
alignProgress();
document.addEventListener("visibilitychange",syncClock);
startDesktop();
