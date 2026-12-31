// All labels are derived from the selected session, including in compact mode.
function paintHeader(s){
  const project=s.project, lead=s.roles[s.lead], active=s.status==="running";
  const header=$("main");
  header.dataset.status=s.status;
  header.classList.toggle("has-run",!!s.id);
  $("#project b").textContent=project?.name||"打开项目";
  $("#project span").textContent=s.folder||"";
  $("#project").title=s.folder||"选择本地项目";
  $("#branch").innerHTML=project?.branch?icon("git",15)+`<span>${esc(project.branch)}</span>`:"";
  $("#branch").title=project?.branch?"打开时的分支 · "+project.branch:"";
  if(online){
    const gitNote=project?.gitFallback?"未检测到 Git，已按基础规则过滤文件（不含 ! 取反与子目录 .gitignore）":"";
    if($("#alert").dataset.source==="git"||!$("#alert").textContent){
      $("#alert").textContent=gitNote;
      $("#alert").dataset.source=gitNote?"git":"";
    }
  }
  $("#totalPeople").textContent=s.team.members.length+" 名成员";
  $("#configTeam span").textContent=s.nextTeam?"团队 · 下轮":"团队";
  $("#configTeam").title=s.nextTeam?"已为下一轮保存团队":"团队与模型";
  const concurrency=runningTurns(s).filter(t=>t.status==="running").length;
  const pending=gateCount(s),dual=active&&pending>0;
  $("#state").classList.toggle("needs-decision",pending>0);
  $("#state").innerHTML=pending?`<button data-act="gateFocus" class="inline status-link">${badge("waiting",`${pending} 项待确认`)}${icon("right",12)}</button>`+
    (dual?badge("running",concurrency?`${concurrency} 人执行中`:"开发中"):""):
    badge(s.status,concurrency>1?`${concurrency} 人并行`:statusNames[s.status]);
  $("#changes b").textContent=s.checks?.length||"0";
  $("#changes").title=s.checks?.length?`查看 ${s.checks.length} 个文件`:"暂无文件变更";
  const events=generationRows(s.feed);
  const assigned=events.some(e=>e.kind==="assign");
  const milestones=["需求","分派","协作","验收"];
  const i=!s.id?0:["done","review","applying"].includes(s.status)?3:
    s.gate?.kind==="clarify"?0:assigned||s.status==="waiting"?2:1;
  const alert=dual||["waiting","error","paused","interrupted","archived"].includes(s.status);
  const status=dual?"待确认":alert||i===3?statusNames[s.status]:milestones[i];
  if(i===3&&!assigned)milestones[1]=milestones[2]="";
  $("#phases").innerHTML=milestones.map((text,n)=>{
    if(!text)return "";
    const past=n<i||s.status==="done",now=n===i;
    const title=now?status:text;
    return `<span role="listitem" ${now?'aria-current="step"':""} class="${past?"past":now?alert?"pending":"current":""}">${past?icon("check",13):"<i></i>"}${esc(title)}</span>`;
  }).join("");
  $("#mobileState").textContent=alert||i===3?" · "+status:"";
  $("#taskControl").innerHTML=active?
    (s.pauseRequested?'<button data-act="waitPause" class="inline">撤销暂停</button><button data-act="pause" class="inline">立即暂停</button>':
       '<button data-act="waitPause" class="inline" title="当前回复完成后暂停，保留任务队列">'+icon("paused",14)+'暂停</button>'):"";
  $("#actions").innerHTML=["review","paused","error","waiting"].includes(s.status)?iconButton("archive","archive","归档并保留记录"):"";
  $("#address").textContent=lead?.name||"对话";
  $(".chat-title small").textContent=lead?[engineName(lead)===lead.name?"":engineName(lead),modelName(lead,roleInfo(lead).last).split("/").at(-1)].filter(Boolean).join(" · "):"";
  $(".chat-title").title=lead?[lead.name,"负责人",engineName(lead)===lead.name?"":engineName(lead),modelName(lead,roleInfo(lead).last)].filter(Boolean).join(" · "):"";
  $("[data-act=pathLog]").hidden=!s.id;
  const tok=s.usage?.total_tokens||0;
  const tokLabel=tok>=1000?(tok/1000).toFixed(1)+"k":String(tok);
  $("#limit").textContent=s.id?`${s.turns.length} / ${s.allowance} 次调用`+(tok?` · ${tokLabel} tok`:""):`上限 ${s.team.budget} 次调用`;
  $("#limit").title=tok?`累计调用 ${s.turns.length}/${s.allowance} · Token 输入 ${s.usage.input_tokens} / 输出 ${s.usage.output_tokens} / 总计 ${tok}`:"当前会话累计调用次数和暂停上限";
  $("[data-filter=peers]").hidden=!(s.feed||[]).some(e=>["consult","reply","handoff","review","feedback","revision","reviewed"].includes(e.kind));
  const ranked=[...(s.gate?.participants||[]),...events.slice(-6).reverse().flatMap(e=>[e.from,e.to]),...s.team.members.map(p=>p.id)];
  const tags=s.status==="done"&&s.nextTeam?[]:[...new Set(ranked)].filter(id=>id!==s.lead&&s.roles[id]);
  $("#mentions").innerHTML=tags.slice(0,2).map(id=>`<button data-act="mention" data-role="${id}" title="在消息中提及 ${esc(label(id))}">@${esc(label(id))}</button>`).join("")+
    (tags.length>2?'<button data-act="mentions" aria-label="提及其他成员" title="提及其他成员">…</button>':"");
  $("#mentions").hidden=!tags.length;
  for(const b of ui.querySelectorAll("#mentions button"))b.disabled=!s.project||!!s.inquiry||["applying","archived","interrupted"].includes(s.status);
  activateTabs();
}
function activateTabs(){
  const chat=$("main").classList.contains("show-chat");
  for(const el of ui.querySelectorAll(".mobile-tabs button")){
    el.setAttribute("aria-pressed",String(el.dataset.act===(chat?"mobileChat":pathMode?"mobileMap":"mobileGraph")));
  }
}
function showRoster(mention=false){
  const s=state;
  modal(mention?"提及成员":"团队进度","team",
    `<p class="sub">${mention?"在消息中标记成员。负责人会收到完整消息。":"选择成员查看任务和会话。调整下一轮团队不影响当前分工。"}</p>`+
    s.team.members.map(p=>{
      const info=roleInfo(p);
      const engine=engineName(p),model=displayLanguage.text(modelName(p,info.last));
      const title=p.name+(p.id===s.lead?" · "+displayLanguage.text("负责人"):"");
      return `<button class="list-entry" data-act="${mention?"mention":"participant"}" data-role="${p.id}">${avatar(p,28)}
        <span class="member-copy"><b>${esc(title)}</b><small>${esc(engine===p.name?model:engine+" · "+model)}</small></span>
        ${badge(info.tone,info.note)}</button>`;
    }).join(""),'<button data-act="dismiss">关闭</button>'+(mention?"":'<button class="primary" data-act="nextTeam">配置下轮团队</button>'),"roster");
}
function mentionRole(id){
  if(!state.roles[id])return;
  if($("#drawer").open)dismiss();
  if($("main").classList.contains("expanded"))expandMap(false);
  chatMode("chat");
  const input=$("#prompt");
  const tag="@"+label(id)+" ";
  if(!input.value.includes(tag))input.setRangeText(tag,input.selectionStart,input.selectionEnd,"end");
  input.focus();resizePrompt();
}
function expandMap(wide){
  $("main").classList.toggle("expanded",wide);
  const b=$("#expand");
  b.innerHTML=icon(wide?"collapse":"expand");
  b.title=wide?"恢复分栏":"放大工作区";
  b.setAttribute("aria-label",b.title);
}
function scrollLatest(preferGate=false){
  const el=$("#stream");
  const question=preferGate&&$("#gate .decision");
  const offset=question?question.getBoundingClientRect().top-el.getBoundingClientRect().top+el.scrollTop-10:0;
  el.scrollTop=question?Math.min(el.scrollHeight-el.clientHeight,Math.max(0,offset)):el.scrollHeight;
  follow=true;
  $("#latest").hidden=true;
}
function noticeLatest(){
  const el=$("#stream");
  follow=el.scrollHeight-el.scrollTop-el.clientHeight<50;
  const card=$("#gate .decision");
  $("#latest").hidden=follow||!!card&&card.getBoundingClientRect().top<el.getBoundingClientRect().bottom-24;
}
function focusGate(){
  if($("main").classList.contains("expanded"))expandMap(false);
  if(member||filter==="peers")updateFocus("","all");
  chatMode("chat");
  const target=$("#gate [aria-pressed=true]")||$("#verdict")||$("#gate [data-act=review]")||$("#prompt");
  requestAnimationFrame(()=>{
    target.focus({preventScroll:true});
    const card=$("#gate .decision")||$("#gate .review");
    if(card)card.scrollIntoView({block:card.clientHeight>$("#stream").clientHeight?"start":"center"});
  });
}

let inquiryContext=null;
function supportsInquiry(id){
  return state.id&&["running","waiting","review"].includes(state.status)&&!state.inquiry&&
    !state.queue.some(j=>j.kind==="compare")&&state.turns.some(t=>t.role===id&&t.native);
}
function inquiryButton(id){
  if(!supportsInquiry(id))return "";
  return `<button data-act="inquire" data-role="${id}" title="在 ${esc(label(id))} 的原会话中追问">${icon("chat",14)}追问</button>`;
}
function inquiryForm(id){
  const p=state.roles[id];
  if(!p||!supportsInquiry(id))throw Error("当前没有可追问的会话");
  const events=generationRows(state.feed).filter(e=>e.from===id||e.to===id||e.cc===id);
  inquiryContext={role:id,generation:state.generation,stage:state.status,gate:state.gate?.id||null,key:state.reviewKey||null};
  modal("追问 · "+p.name,"chat",`<div class="teamFields"><p class="sub">${esc(engineName(p))} · ${esc(modelName(p,roleInfo(p).last))}</p>
    <div class="inquiry-events">${events.slice(-3).map(eventRow).join("")}</div>
    <label>追问内容<textarea rows="4" id="followup" maxlength="1500" placeholder="输入问题"></textarea></label>
    <p class="sub">此问题将在原会话中回答，计入调用次数。${state.status==="running"?"当前步骤结束后处理。":""}追问不会修改文件或确认方案。</p></div>`,
    `<button data-act="dismiss">取消</button><button data-act="askNow" class="primary" disabled>发送 ${icon("send",15)}</button>`,"inquiry");
  $("#followup").focus();
}
async function askNow(){
  const message=$("#followup").value.trim();
  if(!message||!inquiryContext)return;
  follow=true;
  await command("inquire",{...inquiryContext,message});
  dismiss();
  if($("main").classList.contains("expanded"))expandMap(false);
  updateFocus("","all");chatMode("chat");
}
let lastPress={};
function pairPress(b){
  if(!b.classList.contains("node"))return false;
  const now=performance.now(),id=b.dataset.role;
  const twice=id===lastPress.id&&now-lastPress.at<420;
  lastPress=twice?{}:{id,at:now};
  return twice;
}
function nextConfiguration(){
  const team=state.nextTeam||state.team;
  return structuredClone(team);
}
function templatesUI(){
  return `<div class="team-tools">
    <select id="template" aria-label="载入团队模板" ${state.templates?.length?"":'disabled title="保存团队模板后可从这里载入"'}><option value="">${state.templates?.length?"载入团队模板":"暂无团队模板"}</option>${(state.templates||[]).map(t=>option(t.id,t.name,"")).join("")}</select>
    <button data-act="blankTeam">从空白开始</button>
    <span class="spacer"></span>
    <button data-act="templateForm">${icon("plus",14)}保存为模板</button></div>`;
}
function saveAsTemplate(){
  captureMember();
  modal("保存团队模板","team",`<div class="teamFields">
     <label>模板名称<input id="templateName" maxlength="36" autocomplete="off" placeholder="例如　前后端联调"></label>
     <p class="sub">模板包括成员、职责、模型和协作限额，可用于其他项目。不会复制对话或附件。</p></div>`,
     '<button data-act="backTeam">取消</button><button class="primary" data-act="saveTemplate">保存模板</button>',"template");
  $("#templateName").focus();
}
function blankTeam(){
  const entry=Object.values(state.engines).find(e=>e.ready);
  if(!entry)throw Error("请先接入可用引擎");
  editTeam={members:[{id:"m1",engine:entry.id,model:initialModel(entry),name:"",
      effort:"",skill:"",readonly:false}],lead:"m1",budget:state.team.budget,rounds:state.team.rounds,parallel:state.team.parallel??3};
  editMembers(0);
  $("#memberName").focus();
}

async function openSession(id){
  locked();
  await command("open",{run:id});
  dismiss();
  showTaskView(true);chatMode("map");
}
function buildSidebar(s){
  const projects=s.recent||[], history=s.history||[];
  const locked=["running","applying"].includes(s.status);
  const frozen=locked?' aria-disabled="true" title="当前任务结束或暂停后可切换"':"";
  $("#recentProjects").innerHTML=projects.length?projects.slice(0,8).map(p=>
    '<button data-act="choose" data-path="'+esc(p.path)+'" '+(p.path===s.folder?'aria-current="page"':"")+frozen+'>'+
      icon("project",15)+'<span translate="no" title="'+esc(p.path)+'">'+esc(p.name)+'</span></button>').join(""):
    '<p>打开过的项目会显示在这里。</p>';
  $("#recentThreads").innerHTML=history.length?history.slice(0,15).map(r=>
    '<button data-act="openRun" data-id="'+esc(r.id)+'" '+(r.id===s.id?'aria-current="page"':"")+frozen+'>'+
      '<i data-stage="'+esc(r.status)+'"></i><span><b translate="no" title="'+esc(r.title)+'">'+esc(r.title)+'</b>'+
      '<small><em translate="no">'+esc(r.name)+'</em> · <span>'+esc(statusNames[r.status])+'</span></small></span></button>').join(""):
    '<p>会话按项目保存在本机。</p>';
}
const railMedia=matchMedia("(max-width:1199px)");
function sidebar(open,save=true){
  const narrow=railMedia.matches;
  const modal=open&&narrow;
  const rail=$("#sidebar");
  rail.hidden=!open;
  $("#toggleSidebar").setAttribute("aria-expanded",String(open));
  $("#veil").hidden=!modal;
  $("main").inert=modal;
  document.body.classList.toggle("rail-open",open);
  if(save&&!narrow)pref("sidebar",open?"open":"closed");
  if(modal)$("#closeSidebar").focus({preventScroll:true});
  if(!open&&rail.contains(document.activeElement))$("#toggleSidebar").focus({preventScroll:true});
}
function restoreSidebar(){
  sidebar(!railMedia.matches&&pref("sidebar")==="open",false);
}
function paintContext(s){
  $("main").classList.toggle("has-project",!!s.project);
  $("#teamCount").textContent=String(s.team.members.length);
  $("#newRun").hidden=!s.id;
  $("#newRun").disabled=["running","applying"].includes(s.status);
  $("#changes").classList.toggle("touched-files",!!s.checks?.length);
  const future=s.status==="done"&&s.nextTeam;
  const p=future?future.members.find(m=>m.id===future.lead):s.roles[s.lead];
  const model=p?modelName(p,future?null:roleInfo(p).last):"";
  const button=$("#leadButton");
  button.innerHTML=p?avatar(p,21)+'<span class="lead-tag">'+(future?"下轮负责人":"负责人")+'</span>'+
    '<b translate="no">'+esc(p.name)+'</b><span class="model-select" '+((model==="引擎默认"||model==="待选模型")?"":'translate="no"')+'>'+esc(model.split("/").at(-1))+'</span>'+icon("down",13):icon("team",16)+"设置负责人";
  button.title=p?engineName(p)+" · "+model:"设置负责人";
  $("#handoff").textContent=s.nextTeam&&!future?"下轮配置已保存":"";
  buildSidebar(s);
  if(dialogMode==="preferences")updateEngineSummary();
}
