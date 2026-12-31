// Only the active generation is shown here. The full transcript remains available in the chat.
let pathMode=false, flowID="", flowFollow=true, flowStamp="", flowHtml="";
function generationRows(items){
  return (items||[]).filter(r=>(r.generation||1)===(state.generation||1));
}
function shortText(raw,limit=90){
  const text=String(raw||"").replace(/\s+/g," ").trim();
  return esc(text.length>limit?text.slice(0,limit)+"…":text);
}
function participant(id) {
  const p=state.roles[id];
  if(!p)return `<span class="person-label">${esc(label(id))}</span>`;
  return `<button class="person-label" data-act="participant" data-role="${p.id}" title="${esc([p.name,engineName(p),modelName(p,roleInfo(p).last)].join(" · "))}">${avatar(p,21)}<b>${esc(p.name)}</b></button>`;
}
function route(a,b,peer=false){
  return `<span class="handover">${participant(a)}${a!==b&&b?icon(peer?"mutual":"arrow",15)+participant(b):""}</span>`;
}
function showTaskView(next){
  pathMode=!!next;
  if(pathMode&&linkSelection){linkSelection="";refreshLinkPanel()}
  const pane=$("#mapPane");
  pane.classList.toggle("is-path",pathMode);
  $("#timeline").hidden=!pathMode;
  $("#canvas").inert=pathMode;
  $("#canvas").setAttribute("aria-hidden",String(pathMode));
  ui.querySelectorAll("[data-act=viewPath],[data-act=viewGraph]").forEach(b=>{
    b.setAttribute("aria-pressed",String(pathMode===(b.dataset.act==="viewPath")));
  });
  activateTabs();
  if(!pathMode)requestAnimationFrame(()=>paintGraph());
  else paintTimeline(true);
}
function trailCard(tone,title,who,message,time,action="",key="",followup=""){
  const glyph=tone==="past"?icon("check",15):tone==="waiting"?"!":tone==="error"?icon("warn",14):tone==="paused"?icon("paused",12):
    tone==="next"?"":'<i></i>';
  const heading=`${tone==="waiting"?'<span class="tag">待确认</span>':""}<strong>${esc(title)}</strong>${time?`<time>${timeLabel(time)}</time>`:""}`;
  const plain=String(message||"");
  const compact=plain.length>85||plain.split("\n").length>2;
  const detail=compact?`<details data-keep="${key}"><summary>${tone==="past"?esc(workExcerpt(plain,85)):shortText(plain,85)}</summary><div class="full-message">${workBody(plain)}</div></details>`:
    `<span class="route-desc">${formatted(plain)}</span>`;
  return `<section class="moment ${tone}" data-step="${key}"><span class="step-mark">${glyph}</span><div class="step-detail">
    <div class="route-head">${heading}<span class="spacer"></span>${action}</div>
    <div class="route-body">${who}${message?detail:""}</div>${followup}</div></section>`;
}
function trailButton(act,caption,attrs="",chevron=true){
  return `<button class="route-link" data-act="${act}" ${attrs}>${esc(caption)}${chevron?icon("right",14):""}</button>`;
}
function groupHistory(events){
  const groups=[];
  const merge=new Set(["assign","read","list","search","consult","reply","conflict","progress"]);
  const folded={assign:"plan",consult:"discuss",reply:"discuss",conflict:"discuss",list:"read",search:"read"};
  for(const [index,e] of events.entries()){
    // Delivery and review result receipts are available on the graph. Avoid
    // repeating a single task or completion once for every recipient here.
    if(e.kind==="reviewed"||e.kind==="review"&&e.origin==="assignment")continue;
    if(e.kind==="request"||e.kind==="ask"||e.kind==="clarify"||e.kind==="finish"||e.kind==="accepted")continue;
    const k=folded[e.kind]||e.kind, last=groups.at(-1);
    if(last&&((e.kind==="response"&&last.kind==="inquire")||(e.kind==="comparison"&&last.kind==="compare"))&&last.first.to===e.from&&last.first.from===e.to){
      last.rows.push(e);
      continue;
    }
    const samePeer=k==="discuss"&&last&&(e.threadId?last.first.threadId===e.threadId:
        [last.first.from,last.first.to].sort().join("/") === [e.from,e.to].sort().join("/"));
    if(last&&last.kind===k&&merge.has(e.kind)&&(k==="discuss"?samePeer:last.first.from===e.from)){
      last.rows.push(e);
    }else groups.push({kind:k,first:e,rows:[e],index});
  }
  return groups;
}
function planPreview(jobs,inChat=false){
  const list=jobs.slice(0,4).map(j=>`<div class="plan-item">
    ${inChat?workRoute(j.from,j.to):route(j.from,j.to)}
    <span translate="no">${esc(workExcerpt(j.message,inChat?62:88))}</span>
  </div>`).join("");
  return `<div class="plan-preview">${list}</div>`;
}
function pastStep(g){
  const e=g.first,k=g.kind,n=g.rows.length,t=e.at, key="e"+g.index;
  const latest=g.rows.at(-1), receipt=state.turns.find(r=>r.request===latest.turn);
  let title=kindNames[k]||k,who=route(e.from,["team","project"].includes(e.to)?null:e.to),msg=latest.message,actions="",more="";
  if(k==="plan"){
    const jobs=g.rows.filter(x=>x.kind==="assign");
    title="分配任务";msg=e.message;who=participant(e.from);
    if(jobs.length){
      who=planPreview(jobs);
      msg="";
      const summary=e.kind==="plan"?`<p translate="no">${workBody(e.message)}</p>`:"";
      more=`<details class="route-jobs" data-keep="${key}"><summary>${jobs.length<=4?"分工原文":"查看 "+jobs.length+" 项分工"}</summary>${summary}${jobs.map(j=>`<div>${participant(j.to)}<span translate="no">${workBody(j.message)}</span></div>`).join("")}</details>`;
    }
  }
  if(k==="discuss"){
    const rounds=g.rows.filter(r=>r.kind==="reply").length;
    title=rounds?"方案协商":e.kind==="conflict"?"方案分歧":"发起协商";
    if(e.kind==="reply"&&g.rows.every(item=>item.kind==="reply"))title="回复协商";
    who=route(e.from,e.to,g.rows.length>1);
    msg=latest.message;
    actions=trailButton("dialogueLog",rounds?`协商 ${rounds} 轮`:"协商记录",`data-index="${g.index}"`);
  }
  if(k==="handoff")more=workFiles(e.paths);
  if(k==="read"){
    title=n>1?"查看项目 · "+n+" 次":kindNames[e.kind];
    who=participant(e.from);
    const paths=[...new Set(g.rows.flatMap(r=>r.paths||[]))];
    msg=paths.length?paths.join("、"):latest.message;
  }
  if(k==="note"&&e.from==="you"){title="补充需求";who=route("you",state.lead)}
  if(k==="inquire"||k==="compare"){
    const answered=n>1;
    title=k==="inquire"?"成员追问":"方案对比";
    if(answered){
      who=route(e.from,e.to,true);
      msg=k==="compare"?latest.message.split("\n")[0]:latest.message;
      actions=trailButton("exchangeLog",k==="compare"?"查看对比":"查看问答",`data-index="${g.index}"`);
    }
  }
  if(k==="interim")title="阶段结果";
  if(k==="conflict")title="方案分歧";
  if(k==="resolve"){title="同步方案";who=route(e.from,e.to)+(e.cc&&e.cc!==e.from?participant(e.cc):"")}
  if(k==="decision")title="已确认";
  if(k==="complete"||k==="progress"){
    const changed=[...new Set(g.rows.flatMap(r=>r.paths||[]))];
    if(k==="complete")title=receiptLabel(e);
    more=workFiles(changed);
    if(receipt?.verified)more+='<small class="confirmed">'+icon("check",12)+'原会话</small>';
  }
  return trailCard("past",title,who,msg,t,actions,key,more);
}
function runningTurns(s){
  return s.status==="running"?(s.turns||[]).filter(t=>!t.end):[];
}
// Rows are appended in dispatch order. Count overlapping wall time once,
// while excluding the time a person takes to answer or to inspect a diff.
function activeTime(rows,now){
  let end=0,ms=0;
  for(const t of rows){
    const to=t.end||now;
    ms+=Math.max(0,to-Math.max(end,t.start));end=Math.max(end,to);
  }
  return ms;
}
function dependencies(j){
  if(blockedByGate(j))return '<small class="needs">等待确认结果</small>';
  if(!j?.blockedBy?.length)return "";
  const names=[...new Set(j.blockedBy.map(id=>{
    const dep=state.queue.find(x=>x.schedule?.group===j.schedule?.group&&x.schedule?.key===id);
    return dep?label(dep.role):id;
  }))];
  return `<small class="needs"><span>等待</span><b translate="no">${esc(names.join("、"))}</b></small>`;
}
function activeGroup(rows){
  const count=rows.filter(t=>t.status==="running").length;
  const title=count>1?`${count} 人并行`:"正在分派";
  const list=rows.map(t=>
    `<div class="concurrent-call">${participant(t.role)}<span>${esc(turnNames[t.status]||"执行中")}</span><time data-start="${t.start}">${markTime(Date.now()-t.start)}</time><p translate="no">${shortText(t.incoming,135)}</p></div>`
  ).join("");
  const pause=state.pauseRequested?'<small class="confirmed">当前回复完成后暂停</small>':"";
  return trailCard("active",title,"","",null,"","active",`<div class="parallel-calls">${list}</div>`+pause);
}
// Derive overlap exclusively from closed Bridge execution intervals. A queued
// call, a handoff gap or a pending decision must never count as parallel work.
function concurrencyLog(){
  const spans=generationRows(state.turns).map(t=>({t,a:Date.parse(t.commandStarted||t.bridgeStarted),b:Date.parse(t.bridgeFinished)}))
    .filter(row=>Number.isFinite(row.a)&&row.b>row.a).sort((x,y)=>x.a-y.a);
  if(spans.length<2)return "";
  const points=spans.flatMap(({a,b})=>[[a,1],[b,-1]]).sort((l,r)=>l[0]-r[0]||l[1]-r[1]);
  const overlaps=[];
  let concurrent=0,elapsed=0,prev=0,max=0;
  for(const [when,d] of points){
    if(concurrent>=2&&when>prev){
      elapsed+=when-prev;
      if(overlaps.length&&overlaps.at(-1).b===prev)overlaps.at(-1).b=when;
      else overlaps.push({a:prev,b:when});
    }
    concurrent+=d;prev=when;max=Math.max(max,concurrent);
  }
  if(!elapsed)return "";
  const start=points[0][0], duration=points.at(-1)[0]-start;
  const ts=v=>new Date(v).toTimeString().slice(0,8);
  const pos=({a,b})=>`left:${100*(a-start)/duration}%;width:${100*(b-a)/duration}%`;
  const title=({a,b,t})=>esc(label(t.role)+" · "+t.title+" · "+ts(a)+" – "+ts(b));
  const seconds=({a,b})=>((b-a)/1000).toFixed(1)+"s";
  const bands=overlaps.map(s=>`<i aria-hidden="true" class="overlap-band" style="${pos(s)}"></i>`).join("");
  const byRole=new Map();
  for(const span of spans){
    const key=span.t.role;
    if(!byRole.has(key))byRole.set(key,[]);
    byRole.get(key).push(span);
  }
  const lanes=[...byRole].map(([key,items])=>{
    const bars=items.map(row=>`<button type="button" data-act="callReceipt" data-request="${esc(row.t.request)}" class="call-bar ${row.t.status==="completed"?"":"call-issue"}" title="${title(row)}" aria-label="${title(row)}" style="${pos(row)}"></button>`).join("");
    return `<div class="lane">${participant(key)}<div class="lane-track">${bands}${bars}</div><span>${items.length} 次</span></div>`;
  }).join("");
  const nodes=spans.map(row=>{
    const {a,t}=row;
    return `<div class="timing-row">${participant(t.role)}<span class="start-at">${ts(a)}</span>
      <button type="button" class="call-detail ${t.status==="completed"?"":"bad"}" data-act="callReceipt" data-request="${esc(t.request)}" title="${title(row)}"><span>${esc(t.title)}</span>${icon("right",12)}</button><time>${seconds(row)}</time></div>`;
  }).join("");
  return `<details data-keep="timing" class="timing"><summary>${icon("pulse",15)}<span>并行记录</span><span>最多 ${max} 人同时执行</span><span>重叠 ${(elapsed/1000).toFixed(1)} 秒</span>${icon("down",13)}</summary>
      <div><div class="lane clock-axis"><span>成员</span><span><time>${ts(start)}</time><time>${ts(start+duration)}</time></span><span>调用</span></div>
      ${lanes}<p class="lane-hint"><i></i>并行时段<span>选择色条查看回执</span></p>
      <details class="all-calls" data-keep="all-calls"><summary><span>调用明细</span><span>${spans.length} 次</span>${icon("down",13)}</summary>
      <p>按实际开始时间排列，仅统计已结束的调用。</p>${nodes}</details></div></details>`;
}
function callReceipt(key,fromRecord=false){
  const t=state.turns.find(item=>item.request===key);
  if(!t)return;
  const p=state.roles[t.role], a=Date.parse(t.bridgeStarted),b=Date.parse(t.bridgeFinished);
  const stamp=value=>new Date(value).toTimeString().slice(0,8);
  const times=Number.isFinite(a)&&b>a?`${stamp(a)} – ${stamp(b)} · ${((b-a)/1000).toFixed(2)}s`:"";
  const note=t.correcting?"自动重试":t.verified?"原会话已继续":"";
  modal("调用回执","pulse",`<div class="call-info">
    <div class="detail-head">${avatar(p,28)}<b translate="no">${esc(p.name)}</b>${badge(t.status==="completed"?"done":"error",turnNames[t.status]||t.status)}</div>
    <small translate="no">${esc(modelName(p,t))} · ${times}</small>${note?`<small>${esc(note)}</small>`:""}
    <h3>${esc(t.title)}</h3><p translate="no">${esc(t.incoming||"")}</p>
    <h3>${t.error?"未采用的原因":"回复"}</h3><p translate="no">${esc(t.error||t.answer||"")}</p>
    ${t.status==="failed"?callErrors.openButton(t,fromRecord?"calls":"call"):""}
    ${t.paths?.length?`<code>${esc(t.paths.join(" · "))}</code>`:""}</div>`,
    (fromRecord?`<button data-act="recordPage" data-page="calls" data-back="${esc(key)}">返回记录</button>`:'<button data-act="dismiss">关闭</button>')+`<button data-act="showMember" data-role="${p.id}">查看相关对话</button>`,"receipt");
}
function currentStep(){
  const s=state,activeRows=runningTurns(s),row=activeRows[0],lead=s.lead,status=s.status;
  let decision="";
  const failed=status==="error"?(s.launchFailures?.[0]||s.turns.findLast(t=>t.status==="failed"&&
    (t.generation||1)===(s.generation||1)&&s.queue.some(j=>j.id===t.job))):null;
  const j=s.queue.find(item=>item.id===(row||failed)?.job)||s.queue[0];
  const people=route(lead,"you"),count=s.checks?.length||0;

  if(openQuestion(s)){
    const g=s.gate, [title]=questionParts(g);
    const names=(g.participants||[]).map(label);
    const pending=names.length?`确认后，${names.join("、")}将继续当前任务。`:"确认后继续安排任务。";
    const question=s.feed.findLast(e=>e.kind===g.kind&&(!e.gateId||e.gateId===g.id));
    const options=g.options.length?`<div class="step-options">${g.options.map((opt,i)=>`<button data-act="choosePath" data-option="${i}" data-gate="${g.id}" title="${esc(opt)}"><b>${optionLetter(i)}</b><span>${esc(opt)}</span>${icon("right",14)}</button>`).join("")}</div>`:"";
    const link=`<div class="step-command">${trailButton("gateFocus",g.options.length>1?"查看方案":"回复")}</div>`;
    const note=activeRows.length?`另有 ${activeRows.length} 项任务正在执行`:pending;
    decision=trailCard("waiting",title,people,note,g.comparedAt||question?.at,"","gate",options+link);
    if(!activeRows.length)return decision;
  }
  if(activeRows.length>1)return decision+activeGroup(activeRows);
  if(status==="review")return trailCard("review",s.conflicts?.length?"本地文件已更改":"待验收",people,
    s.conflicts?.length?s.error:!count?"本轮没有文件改动。":
          displayLanguage.read()==="en"?`${count} ${count===1?"file":"files"} · ${displayLanguage.text(validationPanel.status(s))}`:
          `${count} 个文件，${validationPanel.status(s)}。`,
    null,trailButton("pathReview",count?"查看差异":"查看答复"),"review");
  if(status==="applying")return trailCard("active","写入文件",people,"已确认验收，正在更新本地文件。",null,"","apply");
  if(status==="done"&&s.activity&&s.activity.generation===s.generation){
    const operator=`<span class="person-label">${esc(s.activity.operator)} 代为确认</span>`;
    return trailCard("past",count?"已写入":"已验收",operator,count?`${count} 个文件已写入本地。`:"本轮答复已确认。",s.activity.acceptedAt,count?trailButton("showDiff","查看变更"):"","accepted");
  }
  if(status==="done")return trailCard("past","已验收",people,count?`${count} 个文件已写入本地。`:"本轮答复已确认。",s.feed.at(-1)?.at,count?trailButton("showDiff","查看变更"):"","accepted");
  if(status==="archived")return trailCard("past","已归档",participant("you"),"会话只读。",null,"","archived");
  if(["paused","error","interrupted"].includes(status)){
    return trailCard(status==="paused"?"paused":"error",statusNames[status],j?route(j.source,j.role):participant(lead),s.error,null,
       status==="interrupted"?"":callErrors.button("flow")+(s.providerIssue?trailButton("serviceOptions","查看处理方式"):trailButton("pathResume","继续")),"paused");
  }
  if(!j)return "";
  const live=row&&!row.end&&row.role===j.role, title=live?row.title:j.title;
  const stamp=live?`<time data-start="${row.start}">${markTime(Date.now()-row.start)}</time>`:"";
  const who=route(j.source,j.role);
  const note=live&&row.resume?"原会话 · ":"";
  const info=s.pauseRequested?"当前回复完成后暂停":`${note}${live?turnNames[row.status]||"执行中":"等待执行"}`;
  return decision+trailCard("active",title,who,j.task,null,stamp,"active",`<small class="confirmed">${esc(info)}</small>`);
}

function nextSteps(){
  const s=state,waiting=s.status==="waiting",suspended=["paused","error"].includes(s.status);
  if(!waiting&&!suspended&&s.status!=="running")return "";
  const inFlight=new Set(runningTurns(s).map(t=>t.job));
  const queue=s.queue.filter((j,i)=>waiting||suspended||(inFlight.size?!inFlight.has(j.id):i>0));
  if(waiting)queue.unshift({role:s.lead,title:s.gate.kind==="ask"?"同步确认结果":"安排任务",task:""});
  const rows=queue.map(j=>`<div class="ahead">${participant(j.role)}<span>${esc(j.title)}</span><span>${shortText(j.task,90)}${dependencies(j)}</span></div>`);
  const rest=queue.length>1?`<details class="route-jobs" data-keep="queue"><summary>后续 ${queue.length-1} 项</summary>${rows.slice(1).join("")}</details>`:"";
  let next="";
  if(queue.length){
    const j=queue[0], names=waiting?s.gate.participants||[]:[];
    const who=names.length?route(s.lead,names[0])+names.slice(1).map(participant).join(""):participant(j.role);
    next=trailCard("next",j.title,who,!waiting&&j.kind==="work"?j.task:"",null,"","upcoming",dependencies(j)+rest);
  }else if(s.queue[0]?.kind==="plan"){
    next=trailCard("next","分配任务",participant(s.lead),"根据需求安排分工。",null,"","upcoming");
  }
  return next+trailCard("next","验收",route(s.lead,"you"),"检查结果，确认或退回修改。",null,"","verify");
}
function timelineRows(box){return box.clientHeight>800?5:box.clientHeight>620?4:3}
function alignCurrentStep(box){
  const active=box.querySelector(".moment:is(.active,.waiting,.paused,.error,.review)")||box.querySelector(".route-wrap>.moment:last-child");
  if(!active)return;
  const target=active.getBoundingClientRect(),bounds=box.getBoundingClientRect();
  const anchor=box.scrollTop+target.top-bounds.top;
  const limit=anchor+target.height-box.clientHeight;
  box.scrollTop=limit>0?Math.min(anchor,limit+Math.min(72,box.clientHeight*.14)):0;
}
function paintTimeline(force=false){
  const box=$("#timeline"),s=state;
  if(!s||!pathMode||!box)return;
  if(!s.id){
    const idleHtml=`<div class="route-wrap"><div class="project-route route-head"><h2>${esc(s.project?.name||"开始协作")}</h2></div>${trailCard("active",s.project?"新需求":"打开项目",participant(s.lead),s.project?"输入需求和验收条件。":"选择本地项目。",null,trailButton(s.project?"gateFocus":"projects",s.project?"输入需求":"选择项目"))}${trailCard("next","任务分配","","按成员专长分配任务。")}${trailCard("next","协作与确认","","成员直接协商，分歧未解决时提交确认。")}${trailCard("next","验收","","查看差异，确认后写入本地。")}</div>`;
    if(idleHtml!==flowHtml){box.innerHTML=idleHtml;flowHtml=idleHtml;flowID=""}
    return;
  }
  const events=generationRows(s.feed);
  const groups=groupHistory(events),header=s.project?.name||"本地项目";
  const id=s.id+"|"+s.generation;
  const old=box.scrollTop, reset=id!==flowID;
  const open=new Set([...box.querySelectorAll("details[open]")].map(d=>d.dataset.keep));
  const focused=ui.activeElement;
  const k=focused?.closest(".moment")?.dataset.step;
  const key=focused?.dataset?.act;
  const lastN=timelineRows(box), earlier=Math.max(0,groups.length-lastN);
  box.dataset.rows=lastN;
  const history=earlier?`<details class="earlier" data-keep="earlier"><summary>${icon("history",15)}之前 ${earlier} 个步骤${icon("down",14)}</summary></details>`:"";
  const previous=groups.slice(earlier).map(pastStep).join("");

  const request=s.requirement.trim(),first=request.split(/[\r\n。！？]/)[0].trim();
  const title=first.length>0&&first.length<=32?first:header;
  const req=title===header||request.length-first.length>1?`<details class="purpose" data-keep="purpose"><summary>${icon("chat",15)}<span>${title===header?shortText(request,90):"查看完整需求"}</span>${icon("down",14)}</summary><p>${formatted(request)}</p></details>`:"";
  const nextHtml=`<div class="route-wrap"><div class="route-head project-route"><h2 title="${esc(request.slice(0,480))}">${esc(title)}</h2><span class="spacer"></span><button data-act="roster" class="inline">${s.team.members.length} 名成员</button></div>${req}${concurrencyLog()}${history}${previous}${currentStep()}${evidenceStep()}${nextSteps()}</div>`;
  const stamp=id+"|"+s.status+"|"+(s.gate?.id||"")+"|"+s.queue?.[0]?.id+"|"+runningTurns(s).map(t=>t.job).join();
  if(!force&&!reset&&nextHtml===flowHtml){
    if(flowFollow&&flowStamp!==stamp)alignCurrentStep(box);
    flowStamp=stamp;
    return;
  }
  box.innerHTML=nextHtml;
  flowHtml=nextHtml;
  const folded=box.querySelector(".earlier");
  if(folded){
    // Avoid building hundreds of interactive rows behind a closed disclosure.
    const fill=()=>{
      if(folded.childElementCount===1)
        folded.insertAdjacentHTML("beforeend",groups.slice(0,earlier).map(pastStep).join(""));
    };
    if(!reset&&open.has("earlier"))fill();
    folded.ontoggle=()=>{if(folded.open)fill()};
  }
  if(!reset)box.querySelectorAll("details").forEach(d=>d.open=open.has(d.dataset.keep));
  if(k&&key)box.querySelector(`[data-step="${k}"] [data-act="${key}"]`)?.focus({preventScroll:true});
  if(reset||force||flowFollow&&flowStamp!==stamp)alignCurrentStep(box);
  else box.scrollTop=old;
  flowID=id;flowStamp=stamp;
}
function transcript(index,exchange=false){
  const rows=generationRows(state.feed);
  const thread=exchange?null:rows[index]?.threadId;
  const visible=thread?rows.filter(e=>e.threadId===thread&&["consult","reply","review","feedback","revision","conflict","resolve","decision","ack","ask","comparison","compare"].includes(e.kind)):
    groupHistory(rows).find(g=>g.index===index)?.rows||[];
  const title=exchange?(rows[index]?.kind==="compare"?"方案对比":"成员追问"):"协商记录";
  modal(title,"mutual",
    `<div class="transcript">${visible.map(recordMessage).join("")}</div>`,
    '<button data-act="dismiss">返回</button>',"transcript");
}
function memberPanel(id){
  const p=state.roles[id];if(!p)return;
  const log=generationRows(state.feed).filter(e=>e.from===id||e.to===id||e.cc===id);
  modal(p.name,"team",`<div class="inspect-person">${details(p)}<h3>相关消息</h3><div class="transcript">${log.map(e=>`<article><div class="row"><b>${esc(eventAuthor(e))} → ${esc(label(e.to))}</b><time>${timeLabel(e.at)}</time></div><p>${formatted(e.message)}</p>${attachmentReceipt(e)}</article>`).join("")}</div></div>`,
    `<button data-act="dismiss">关闭</button><button data-act="showMember" data-role="${id}">查看相关对话</button>`,"participant");
  const clear=$("#drawerBody [data-act=clearMember]");if(clear)clear.hidden=true;
}
function reflowProgress(){
  const box=$("#timeline");
  if(!state?.id||!pathMode||!box.clientWidth||!flowFollow)return;
  // Let the browser reflow existing rows during a drag. Only rebuild if
  // a different number of recent steps should be shown.
  if(timelineRows(box)!==Number(box.dataset.rows))paintTimeline(true);
  else alignCurrentStep(box);
}
function alignProgress(){
  let width=0,height=0,frame;
  new ResizeObserver(entries=>{
    const {width:w,height:h}=entries[0].contentRect;
    if(!w||!h){width=0;height=0;return}
    if(Math.abs(w-width)<1&&Math.abs(h-height)<1)return;
    width=w;height=h;cancelAnimationFrame(frame);
    frame=requestAnimationFrame(reflowProgress);
  }).observe($("#timeline"));
}
