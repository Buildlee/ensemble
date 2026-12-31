function formatted(s){
  return esc(s).replace(/`([^`\n]{1,200})`/g,"<code>$1</code>").replace(/\*\*([^*\n]{1,180})\*\*/g,"<b>$1</b>");
}
function fileRow(file,index,showWriter=false){
  return `<button class="file-row" data-act="showDiff" data-index="${index}" title="${esc(file.path)}">
    ${icon("file",16)}<span class="path">${esc(file.path)}</span>
    ${showWriter&&state.roles[file.actor]?`<span class="file-writer" translate="no">${esc(label(file.actor))}</span>`:""}
    <span class="delta"><span>+${file.added}</span> <em>−${file.removed}</em></span>
    ${file.ok?icon("check",15):icon("warn",15)}</button>`;
}
function paintFiles(){
  const files=state.checks||[];
  return files.length?files.map((f,i)=>fileRow(f,i,true)).join(""):'<p class="hint">成员提交代码后，可以在这里逐文件查看差异。验收前原文件保持不变。</p>';
}
function details(p){
  if(!p)return "";
  const {rows,last,tone,note}=roleInfo(p);
  const meta=last?.native?`<details><summary>会话与模型回执</summary>
    <p>请求模型　${esc(p.model||"默认")}<br>工具回执　${esc(last.observed||"工具未独立报告")} ${esc(last.effort||"")}<br>
    Bridge　${esc(last.session)}<br>原生会话　${esc(last.native)}<br>任务　${esc(last.task)}
    ${last.verified?"<br>两组会话编号与首轮一致":""}</p></details>`:"";
  const transfers=workIndex.deliveries.filter(g=>g.from===p.id||g.to===p.id);
  const jobs=p.id===state.lead?workIndex.jobs:workIndex.byPerson.get(p.id)||[];
  const messages=workIndex.events.filter(e=>e.from===p.id||e.to===p.id||e.cc===p.id).length;
  const elapsed=last?`<time ${last.end?"":'data-start="'+last.start+'"'}>${markTime((last.end||Date.now())-last.start)}</time>`:"";
  return `<div class="detail-head">${avatar(p,27)}<b>${esc(p.name)}</b>${badge(tone,note)}<div class="spacer"></div>${inquiryButton(p.id)}${iconButton("clearMember","close","清除成员筛选")}</div>
    <div class="member-stats"><span translate="no">${esc(engineName(p))} · ${esc(modelName(p,last))}</span><span>${messages} 条消息</span>${elapsed}</div>
    ${studioResources.member(p,last)}
    ${last?.error?`<p class="bad">${esc(last.error)}</p>${last.status==="failed"?callErrors.openButton(last):""}`:""}
    ${deliveryTable(transfers)}
    ${jobs.length?`<details class="member-group" data-work="jobs:${esc(p.id)}"><summary>分工记录</summary>${workList(jobs)}</details>`:""}
    <p>${esc(p.skill||"按任务分工执行")}${p.readonly?" · 只读":""}</p>${meta}
    ${rows.length?`<details class="member-group" data-work="calls:${esc(p.id)}"><summary>调用记录 <small>${rows.length}</small></summary>
      ${rows.toReversed().map(t=>`<details><summary>${timeLabel(t.start)}　${esc(t.title)} · ${turnNames[t.status]}</summary>
        <p translate="no">${esc(t.incoming)}\n${esc(t.answer||t.error||"")}</p><small>${esc(t.task||"")}</small></details>`).join("")}</details>`:""}`;
}
function paintBottom(){
  const files=state.checks||[], count=files.length;
  $("#fileCount").textContent=count;
  const hasDelivery=workIndex.deliveries.length>0;
  $("#deliveryTab").hidden=!hasDelivery;
  const tab=member?"member":bottom==="deliveries"&&!hasDelivery?"jobs":bottom;
  ui.querySelectorAll(".bottomtabs button").forEach(b=>b.setAttribute("aria-pressed",b.dataset.tab===tab&&(!pathMode||$("#mapPane").classList.contains("has-details"))));
  $("#memberTab").hidden=!member;
  const box=$("#steps");
  if(pathMode&&!$("#mapPane").classList.contains("has-details")){
    if(box.childElementCount)box.replaceChildren();
    return;
  }
  const disclosureKey=d=>d.dataset.work||d.querySelector("summary").textContent;
  const opened=new Set([...box.querySelectorAll("details[open]")].map(disclosureKey));
  const focused=ui.activeElement?.closest("#steps [data-work]>summary")?.parentElement.dataset.work;
  const scroll=box.scrollTop;
  const top=box.getBoundingClientRect().top;
  const anchor=scroll>0?[...box.querySelectorAll("[data-work]")].find(j=>j.getBoundingClientRect().bottom>=top):null;
  const before=anchor?.getBoundingClientRect().top;
  if(tab==="member")box.innerHTML=details(state.roles[member]);
  else if(tab==="deliveries")box.innerHTML=deliveryTable(workIndex.deliveries);
  else if(tab==="files")box.innerHTML=paintFiles();
  else if(tab==="jobs"){
    box.innerHTML=workIndex.jobs.length?workList(workIndex.jobs):'<p class="hint">暂无任务分工。</p>';
  }else if(!state.turns.length){
    box.innerHTML=`<div class="project-summary">${icon("project",20)}<div><b>${esc(state.project?.name||"尚未打开项目")}</b>
      <p>${state.project?esc(state.project.path):"团队和会话按项目保留。"}</p></div>
      <button data-act="projects" class="soft">${state.project?"切换项目":"打开项目"}</button></div>`+
      (state.project?`<p class="hint">${state.project.git?"Git 项目":"本地目录"} · 已索引 ${state.project.count} 个候选文件 · 过滤 ${state.project.skipped} 项</p>`:"");
  }else{
    box.innerHTML=state.turns.toReversed().map(t=>{
      const title=kindNames[t.action]||t.title;
      const body=t.error||t.paths?.join("、")||t.answer||t.incoming;
      return `<button class="step ${t.status}" data-act="focus" data-role="${t.role}" title="${esc(body)}">
        ${icon(t.status==="completed"?"check":t.status==="failed"?"warn":t.end?"paused":"pulse",15)}
        <time>${timeLabel(t.start)}</time><b>${esc(label(t.role))}</b><span>${esc(title)} · ${esc(body)}</span>
        <time ${t.end?"":'data-start="'+t.start+'"'}>${markTime((t.end||Date.now())-t.start)}</time></button>`;
    }).join("");
  }
  let restored;
  for(const d of box.querySelectorAll("details")){
    d.open=opened.has(disclosureKey(d));
    if(focused&&d.dataset.work===focused)d.querySelector("summary").focus({preventScroll:true});
    if(anchor&&d.dataset.work===anchor.dataset.work)restored=d;
  }
  box.scrollTop=scroll;
  if(restored)box.scrollTop+=restored.getBoundingClientRect().top-before;
}
function intro(){
  const p=state.roles[state.lead], project=state.project;
  return `<div class="intro">${project?avatar(p,42):'<div class="choose-symbol">'+icon("project",24)+'</div>'}
    <h1>${project?"项目需求":"打开本地项目"}</h1>
    <p>${project?p?`<span translate="no">${esc(p.name)}</span> 负责分配任务。输入目标和验收条件，或选择以下示例。`:"请先在设置中接入引擎并指定负责人。":"选择项目文件夹，输入需求。团队会先提交变更，确认后再写入项目。"}</p>
    ${!project?'<div class="open-actions"><button class="primary" data-act="createPlayground">'+icon("code")+'一键创建练习项目</button><button data-act="pick">'+icon("project")+'选择文件夹</button><button class="inline" data-act="projects">输入路径</button></div>':
    `<div class="starters">${[["code","创建离线待办清单网页","创建一个可离线打开的单文件待办清单网页（todo.html），支持新增、勾选完成、筛选和 localStorage 持久化，并由审查成员检查边界情况。"],["network","梳理项目结构","分析当前项目的结构和运行入口，告诉我最适合从哪里开始。先不改代码。"],["pulse","排查一个问题","请排查以下问题，修复根因并补充回归测试。\n复现步骤：\n实际结果：\n期望结果："]].map(a=>
       `<button data-act="starter" data-text="${esc(a[2])}">${icon(a[0],16)}${a[1]}${icon("arrow",15)}</button>`).join("")}</div>`}</div>`;
}

function readerOptions(){
  const upcoming=state?.status==="done"&&state?.nextTeam;
  const roster=((upcoming||state?.team)?.members||[]).filter(m=>{
    const e=state.engines[m.engine];
    return e?.ready&&["codex","acp"].includes(e.kind)&&e.image!==false;
  });
  return roster.map(m=>({id:m.id,title:m.name+" · "+modelName(m,upcoming?null:roleInfo(m).last)}));
}
function attachmentReceipt(e){
  if(!e.attachments?.length)return "";
  const buttons=e.attachments.map(item=>`<button type="button" data-act="attachment" data-key="${esc(item.id)}" title="预览 ${esc(item.name)}">${icon(item.kind==="code"?"code":"file",15)}<span>${esc(item.name)}</span></button>`).join("");
  const reader=e.reader?`<small>图片识别 · ${esc(label(e.reader))}</small>`:"";
  return `<div class="mat-receipt">${buttons}${reader}</div>`;
}
function serviceOptions(){
  const issue=state.providerIssue;
  if(!issue)throw Error("待处理任务或负责人已变化，请重新查看");
  const choices=issue.choices.map(id=>{
    const p=state.roles[id];
    return '<button class="list-entry transfer-lead" data-act="transferLead" data-id="'+esc(id)+'" data-job="'+esc(issue.job)+'" data-failed="'+esc(issue.failed)+'">'+
      avatar(p,30)+'<div translate="no"><b>'+esc(p.name)+'</b><small>'+esc(p.model||state.engines[p.engine]?.label||p.engine)+'</small></div>'+
      '<span>接替并继续</span>'+icon("right",14)+'</button>';
  }).join("");
  modal("服务不可用","warn",
    '<p>'+esc(state.error)+'</p><p class="sub" translate="no">'+
    (issue.code==="REGION_CHECK"?"REGION_CHECK":"HTTP 400 · FAILED_PRECONDITION")+'</p>'+
    (choices?'<h3>更换本轮负责人</h3><p>选择后立即继续。新负责人会收到当前需求和相关材料，使用自己的会话。Antigravity 本轮不再参与，默认团队保持不变。</p>'+choices:"")+
    '<p class="sub">如果服务已恢复，可在原会话重试。</p>',
    '<button data-act="dismiss">关闭</button><span class="spacer"></span><button data-act="retryService" data-job="'+esc(issue.job)+'" data-failed="'+esc(issue.failed)+'">重试 Antigravity</button>',
    "service");
}
function readerRetry(s){
  const j=s.queue?.[0];
  if(s.status!=="error"||j?.kind!=="visual")return "";
  const opts=readerOptions().map(p=>option(p.id,p.title,j.role));
  return `<label class="retry-reader">图片识别<select id="retryReader" data-job="${j.id}">${opts.join("")}</select></label>`;
}
function retryArgs(){
  const el=$("#retryReader");
  return el?.value?{reader:el.value,job:el.dataset.job}:{};
}

function eventRow(e){
  const person=state.roles[e.from], user=e.from==="you";
  const dest=(!["you","team","project"].includes(e.to)&&(!user||["revise","inquire"].includes(e.kind)))?`${icon("arrow",13)}${esc(label(e.to))}`:"";
  const caption=e.origin==="assignment"?"审查分工":["ask","clarify"].includes(e.kind)?"提问":receiptLabel(e);
  const detail=e.turn&&state.turns.find(t=>t.request===e.turn);
  const paths=e.paths?.length&&e.kind!=="revise"?`<small class="touched">${icon("file",13)}${esc(e.paths.join("、"))}</small>`:"";

  const long=e.message.length>260||e.message.split("\n").length>9;
  const body=long?`<details data-receipt="${e.at}-${esc(e.kind)}-${esc(e.from)}" class="full-receipt"><summary><span>${shortText(e.message,80)}</span> <small>展开</small><small>收起</small></summary><div>${workBody(e.message)}</div></details>`:workBody(e.message);
  return `<article class="chat ${user?"user":""}" data-kind="${esc(e.kind)}">
    <div class="meta">${person?avatar(person,19):""}<b${person?' translate="no"':""}>${esc(eventAuthor(e))}</b>${dest}<span>· ${esc(caption)}</span><time>${timeLabel(e.at)}</time></div>
    <div class="bubble">${e.kind==="resourceReceipt"?studioResources.receipt(e.receipt):body}${attachmentReceipt(e)}</div>${paths}
    ${detail?.verified&&["complete","ack","resolve","finish","response"].includes(e.kind)?`<small class="resume">${icon("check",13)}原会话已继续</small>`:""}</article>`;
}
function presentActivity(batch){
  if(!batch.length)return "";
  const lead=state.roles[state.lead];
  const shared=batch.some(e=>e.from!==state.lead&&e.to!==state.lead&&e.from!==e.to&&state.roles[e.from]&&state.roles[e.to]);
  const header=shared?`${icon("team",18)}<strong>团队动态</strong>`:
    `${avatar(lead,19)}<b>${esc(label(state.lead))}</b><span>· 分派与进展</span>`;
  const groups=groupHistory(batch);
  const lines=groups.flatMap(g=>{
    const e=g.first,n=g.rows.length,latest=g.rows.at(-1);
    const tasks=g.kind==="plan"?g.rows.filter(r=>r.kind==="assign"):[];
    const directional=["handoff","review","feedback","revision","complete","progress","resolve"].includes(e.kind)||g.kind==="discuss";
    const who=e.from===state.lead&&!shared?"":label(e.from)+" · ";
    const expanded=tasks.length>0||n>1||e.message.length>70||e.paths?.length;
    let body=who+e.message;
    if(g.kind==="read"&&n>1)body=who+workCopy("查看项目资料 "+n+" 次",n+" project lookups");
    if(directional){
      const names=label(latest.from)+" → "+label(latest.to);
      const files=latest.paths||[];
      const suffix=files.length?" · "+(files.length===1?fileName(files[0]):fileAmount(files.length)):"";
      const text=expanded?workExcerpt(latest.message,64):latest.message;
      const repeat=receiptLabel(latest)==="审查结论"&&/^(?:审查|复核)结论[：:]/.test(text);
      body=names+(repeat?"":" · "+displayLanguage.text(receiptLabel(latest)))+suffix+" · "+text;
    }
    const more=g.kind==="discuss"?'<button class="inline" data-act="peers">查看协商 '+icon("arrow",13)+'</button>':"";
    const heading=tasks.length?tasks.length<=4?displayLanguage.text("分工原文"):workCopy("查看 "+tasks.length+" 项分工","View assignments ("+tasks.length+")"):
      directional?esc(body):shortText(body,70);
    const line=expanded?`<details data-receipt="${e.at}-${esc(e.kind)}-${esc(e.from)}"><summary>${heading}</summary>${g.rows.map(item=>
      `<p translate="no"><b>${esc(label(item.from))}${!["you","project","team"].includes(item.to)?" → "+esc(label(item.to)):""}</b>　${workBody(item.message)}</p>${directional?workFiles(item.paths):""}`).join("")}</details>`:
      `<span translate="no">${formatted(body)}</span>`;
    return `<div class="digest-line"><time>${timeLabel(e.at)}</time><div>${tasks.length?planPreview(tasks,true):""}${line}${more}</div></div>`;
  });
  if(!lines.length)return "";
  const hidden=lines.length-4;
  const history=hidden>0?`<details class="older" data-receipt="d${batch[0].at}"><summary>之前 ${hidden} 条动态</summary>${lines.slice(0,hidden).join("")}</details>`:"";
  return `<article class="digest"><div class="meta">${header}</div>
    ${history}${lines.slice(-4).join("")}</article>`;
}
// One top-level element per chat entry. Keep unchanged rows in place so a new
// receipt does not discard a selection, expanded disclosure or keyboard focus.
const chatPageSize=64;
let historyKey="", historyStart=0, visibleRows=[];
function patchMessages(box,rows){
  let first=0,tail=0;
  const count=Math.min(visibleRows.length,rows.length);
  while(first<count&&rows[first]===visibleRows[first])first++;
  while(tail<count-first&&rows.at(-1-tail)===visibleRows.at(-1-tail))tail++;
  if(first===count&&rows.length===visibleRows.length)return;
  for(let i=visibleRows.length-tail-1;i>=first;i--)box.children[i].remove();
  const html=rows.slice(first,rows.length-tail).join("");
  if(html){
    if(tail)box.children[first].insertAdjacentHTML("beforebegin",html);
    else box.insertAdjacentHTML("beforeend",html);
  }
  visibleRows=rows;
}
function paintFeed(older=false){
  const box=$("#messages"),stream=$("#stream"),before=stream.scrollTop;
  const opened=new Set([...box.querySelectorAll("details[open]")].map(d=>d.dataset.receipt));
  ui.querySelectorAll("[data-filter]").forEach(b=>b.setAttribute("aria-pressed",b.dataset.filter===filter&&!member));
  const events=state.feed||[], gate=state.gate;
  const activeAsk=gate?events.findLast(e=>["ask","clarify","research"].includes(e.kind)&&(!e.gateId||e.gateId===gate.id)):null;
  const activeComparison=gate?events.findLast(e=>e.kind==="comparison"&&e.gateId===gate.id):null;
  const peers=["consult","reply","handoff","review","feedback","revision","reviewed","conflict","resolve","ack","ask","comparison","decision"];
  const important=["research","resourceReceipt","lookupStop","request","note","inquire","response","ask","clarify","comparison","decision","revise","finish","tested","accepted"];
  const items=events.filter(e=>member?e.from===member||e.to===member||e.cc===member:
    filter==="all"?true:filter==="peers"?peers.includes(e.kind):important.includes(e.kind));
  $("#filterNote").innerHTML=member?`<button class="chip" data-act="clearMember">${esc(label(member))} · 相关消息 ${icon("close",14)}</button>`:"";
  const active=state.status==="running";
  const live=runningTurns(state).filter(t=>!member||t.role===member).map(t=>
    `<div class="typing">${avatar(state.roles[t.role],20)}<b translate="no">${esc(label(t.role))}</b><span>${esc(t.title)}</span><time data-start="${t.start}"></time>${icon("pulse",15)}</div>`);
  const compactKinds=["plan","assign","read","search","list","attachment","progress","complete","consult","reply","conflict","resolve","ack","handoff","review","feedback","revision","reviewed"];
  const key=JSON.stringify([state.id,state.folder,member,filter]);
  const oldHeight=older?stream.scrollHeight:0;
  const selection=document.getSelection();
  const reading=selection&&!selection.isCollapsed&&box.contains(selection.anchorNode);
  if(historyKey!==key||historyStart>items.length||(!older&&follow&&!reading&&items.length-historyStart>chatPageSize*2)){
    historyKey=key;
    historyStart=Math.max(0,items.length-chatPageSize);
  }
  if(older){historyStart=Math.max(0,historyStart-chatPageSize);follow=false}
  const rows=[],batch=[];
  if(historyStart)rows.push(`<button class="show-history" data-act="olderMessages">${icon("history",14)}<span>查看更早的消息</span><small>${historyStart}</small></button>`);
  function flush(){
    if(!batch.length)return;
    const block=presentActivity(batch);
    if(block)rows.push(block);
    batch.length=0;
  }
  for(const e of items.slice(historyStart)){
    if(openQuestion(state)&&(e===activeAsk||e.kind==="comparison"&&
       (e===activeComparison||e.message===gate?.comparison))&&!member)continue;
    if(filter==="all"&&!member&&compactKinds.includes(e.kind)){batch.push(e);continue}
    flush();rows.push(eventRow(e));
  }
  flush();
  if(!state.id&&!member&&filter==="all")rows.push(intro());
  else if(!rows.length&&!active&&!$("#gate").childElementCount)
    rows.push(`<p class="hint">${member?"暂无相关消息。":filter==="peers"?"暂无互动记录。":"暂无消息。"}</p>`);
  rows.push(...live);
  patchMessages(box,rows);
  for(const el of box.querySelectorAll("details"))if(opened.has(el.dataset.receipt))el.open=true;
  if(older){
    stream.scrollTop=before+stream.scrollHeight-oldHeight-Math.round(stream.clientHeight*.65);
    stream.focus({preventScroll:true});noticeLatest();
  }else if(follow)scrollLatest(true);
  else{stream.scrollTop=before;noticeLatest()}
}
let ruling={id:"",index:0,text:""};
const optionLetter=i=>String.fromCharCode(65+i);
function questionParts(g){
  const message=g.message.trim();
  if(g.subject)return [g.subject,message===g.subject?"":message];
  const cut=message.search(/[？?\n。]/);
  if(cut>0&&cut<55)return [message.slice(0,cut+1).trim(),message.slice(cut+1).trim()];
  if(message.length>=48&&g.options?.length===2){
    const labels=g.options.map(s=>s.replace(/^(采用|使用|选择|保留)\s*/,""));
    if(labels.every(l=>l.length>0&&l.length<=20)&&labels[0]!==labels[1])return [labels.join(" 还是 ")+"？",message];
  }
  return message.length<48?[message,""]:[g.kind==="ask"?"选择处理方案":"确认需求",message];
}
function chooseVerdict(index){
  const gate=state.gate;
  ruling.index=index;
  ui.querySelectorAll("#gate [data-option]").forEach(el=>el.setAttribute("aria-pressed",String(Number(el.dataset.option)===index)));
  const custom=$("#verdict");
  custom.hidden=index>=0;
  const b=$('[data-act="confirmDecision"]');
  b.disabled=index<0&&!custom.value.trim();
  b.innerHTML=(index<0?(gate.kind==="ask"?"确认方案":"确认回复"):"采用方案 "+optionLetter(index))+icon("arrow",15);
  if(index<0)custom.focus();
}
function decisionMarkup(gate){
  const [title,reason]=questionParts(gate);
  const custom=ruling.index<0;
  const people=gate.participants||[],count=people.length;
  const selected=i=>String(ruling.index===i);
  const choice=(opt,i)=>`<button data-act="choice" data-gate="${gate.id}" data-option="${i}" aria-pressed="${selected(i)}">
    <span><i></i><b>${optionLetter(i)} · ${esc(opt)}</b></span>${gate.impacts?.[i]?`<small>${esc(gate.impacts[i])}</small>`:""}</button>`;
  const pairs=gate.options.map(choice).join("");
  const canCompare=gate.options.length>1;
  const verdictText=custom?(gate.kind==="ask"?"确认方案":"确认回复"):"采用方案 "+optionLetter(ruling.index);
  return `<section class="decision" data-issue="${esc(gate.id)}-${gate.comparedAt||0}">
    <div class="decision-title"><span class="tag">待确认</span><strong>${esc(title)}</strong>${count?`<small title="${esc(people.map(label).join("、"))}">${count} 人等待</small>`:""}</div>
    ${reason?`<p>${formatted(reason)}</p>`:""}
    ${pairs?`<div class="options" role="group" aria-label="备选方案">${pairs}</div>`:""}
    ${gate.comparison?`<details open class="comparison" data-for="${esc(gate.id)}-${gate.comparedAt||0}"><summary>方案对比 · ${esc(label(state.lead))}</summary><p>${formatted(gate.comparison)}</p>
     <div class="impacts">${(gate.breakdown||[]).map((d,i)=>`<div class="impact"><b>${optionLetter(i)} · ${esc(gate.options[i])}</b>
       <div><span>收益</span><span>${esc(d.benefit)}</span></div><div><span>代价</span><span>${esc(d.cost)}</span></div>
       <div><span>验证</span><span>${esc(d.verify)}</span></div></div>`).join("")}</div></details>`:""}
    <textarea id="verdict" aria-label="自定义答复" maxlength="1800" rows="3" ${custom?"":"hidden"} placeholder="${gate.kind==="ask"?"输入自定义方案":"输入答复"}">${esc(ruling.text)}</textarea>
    <div class="decision-actions">
      ${canCompare?`<button data-act="compare" data-gate="${esc(gate.id)}" class="inline" title="由负责人分析差异，使用模型调用，不运行代码">${icon("sliders",15)}${gate.comparison?"重新对比":"对比方案"}</button>`:""}
      ${pairs?`<button data-act="custom" data-gate="${gate.id}" data-option="-1" aria-pressed="${selected(-1)}" class="inline">${icon("edit",15)}自定义</button>`:""}
      <button data-act="confirmDecision" data-gate="${gate.id}" class="primary" ${custom&&!ruling.text.trim()?"disabled":""}>${verdictText}${icon("arrow",15)}</button>
    </div></section>`;
}
function draftPreview(s,files){
  const final=s.status==="done",review=s.status==="review";
  const problems=files.some(f=>!f.ok)||s.conflicts?.length;
  const file=files.at(-1),n=files.length;
  const excerpt=file?.excerpt||[];
  const count=(k)=>files.reduce((total,v)=>total+v[k],0);
  const name=file?.path?.split("/").at(-1)||"";
  const status=problems?"需检查":final?"已验收":review?"待验收":"草稿";
  const title=final?`已验收并写入 ${n} 个文件`:review?`${n} 个文件`:`${label(file.actor)} · ${name}`;
  const note=problems?s.error||"存在未通过的检查":final?"":s.verification?.summary||(!review||s.validation?"":"尚未运行项目测试");
  const rows=excerpt.map(line=>`<div class="${line[0]==="+"?"plus":"minus"}">${esc(line[0]+"  "+line.slice(1))}</div>`).join("");
  return `<section class="review ${problems?"problem":""}">
    <div class="preview-head">${final?icon("check",17):`<span class="tag">${status}</span>`}<strong>${esc(title)}</strong>
      <span class="delta"><span>+${count("added")}</span> <em>−${count("removed")}</em></span></div>
    ${rows&&!review&&!final?`<div class="preview-code">${rows}</div>`:""}
    ${review||final?deliveryPreview.location(s,files):""}
    ${validationPanel.compact(s)}
    <div class="preview-foot">${review||final?deliveryPreview.button(files):`<span title="${esc(file.path)}">${esc(file.path)}${n>1?" 等 "+n+" 个文件":""}</span>`}
      ${review?'<button data-act="revise" class="soft">退回修改</button>':""}
      <button data-act="${review?"review":"showDiff"}" data-index="${n-1}" class="${review?"primary":""}">${final?"查看变更":review?"审阅并验收":`审阅 ${n} 个文件`}${icon("right",13)}</button></div>
    ${note?`<small class="${problems||s.verification&&!s.verification.passed?"bad":""}">${esc(note)}</small>`:""}
    </section>`;
}
function paintGate(){
  const s=state, gate=s.gate, files=s.checks||[];
  const msg=$("#prompt");
  let html="",decision="";
  if(openQuestion(s)){
    if(ruling.id!==gate.id)ruling={id:gate.id,index:gate.options.length?0:-1,text:""};
    decision=decisionMarkup(gate);
    const others=s.pendingGates?.slice(1)||[];
    if(others.length)html+=`<details class="more-decisions"><summary>另有 ${others.length} 项待确认</summary>${others.map(g=>`<p translate="no">${esc(g.subject)}</p>`).join("")}</details>`;
  }
  if(["error","paused","interrupted"].includes(s.status)){
    html=`<section class="failure"><strong>${statusNames[s.status]}</strong><p>${esc(s.error)}</p>${readerRetry(s)}
      ${s.queue[0]?.kind==="inquiry"?`<button data-act="endInquiry" data-job="${esc(s.queue[0].id)}">取消追问</button>`:gate&&s.queue.some(j=>j.kind==="compare")?'<button data-act="cancelCompare">返回待确认事项</button>':""}
      ${callErrors.button()}${s.providerIssue?'<button data-act="serviceOptions">查看处理方式</button>':s.status!=="interrupted"?'<button data-act="retry">'+icon("play",15)+'继续当前任务</button>':""}</section>`;
  }
  if(files.length)html+=draftPreview(s,files);
  else if(s.status==="review")html+=`<section class="review"><div class="preview-foot">${icon("check",17)}<strong>答复待验收</strong><div class="spacer"></div>
    <button class="soft" data-act="revise">退回修改</button><button data-act="review" class="primary">验收答复${icon("right",15)}</button></div></section>`;
  else if(s.status==="done")html+=`<section class="review"><div class="preview-head">${icon("check",17)}<b>已验收</b></div></section>`;
  const active=ui.activeElement;
  const cursor=active?.id==="verdict"?[active.selectionStart,active.selectionEnd]:null;
  const previous=$("#gate .comparison");
  const box=$("#gate"),card=box.querySelector(".decision"),tail=box.querySelector(".more-decisions");
  if(decision&&card?.dataset.issue===gate.id+"-"+(gate.comparedAt||0)){
    // Background deliveries must not replace a live text field (including IME composition).
    while(card.nextElementSibling)card.nextElementSibling.remove();
    if(html)card.insertAdjacentHTML("afterend",html);
  }else box.innerHTML=decision+html;
  if(tail?.open&&box.querySelector(".more-decisions"))box.querySelector(".more-decisions").open=true;
  const comparison=$("#gate .comparison");
  if(previous&&comparison&&previous.dataset.for===comparison.dataset.for){
    comparison.open=previous.open;
    comparison.scrollTop=previous.scrollTop;
  }
  if(cursor&&active!==$("#verdict")&&$("#verdict")&&!$("#verdict").hidden){$("#verdict").focus({preventScroll:true});$("#verdict").setSelectionRange(...cursor)}
  msg.disabled=!s.project||!!s.inquiry||["archived","interrupted","applying"].includes(s.status)||!s.lead;
  msg.maxLength=!s.id?6000:s.status==="running"&&!openQuestion(s)?2000:3000;
  resizePrompt();
}
function resizePrompt(){
  const input=$("#prompt");
  materials.bind(inputKey);
  paneSizes.refreshPrompt();
  const attached=materials.has(), waiting=openQuestion(state);
  $("#sendButton").disabled=(!input.value.trim()&&!attached)||!materials.ready()||input.disabled||busy||!online;
  if(state)input.placeholder=!state.project?"先打开本地项目":state.inquiry?"等待"+label(state.inquiry)+"回复":input.disabled?"当前会话只读":
    attached?"说明附件用途，留空则仅分析附件":waiting?"输入补充说明":state.status==="review"?"输入修改意见":
    state.status==="done"?(state.nextTeam?"输入新需求，使用下轮团队":"输入新需求"):state.id?"输入消息":"输入需求和验收条件";
  $("#sendButton").title=waiting?"发送补充说明，保留待确认事项":"发送";
}
let inspection;
function renderLines(start=0){
  const source=inspection;
  source.page=Math.max(0,Math.min(start,Math.max(0,source.lines.length-1)));
  const last=Math.min(source.page+400,source.lines.length);
  const paged=source.lines.length>400;
  const body=source.lines.slice(source.page,last).map((line,offset)=>{
    const i=source.page+offset;
    const code=source.whole||i<2?"":line[0]==="+"?"plus":line[0]==="-"?"minus":line[0]==="@"?"hunk":"";
    const isSelected=i>=Math.min(source.a,source.b)&&i<=Math.max(source.a,source.b);
    return `<button class="code-line ${code}" data-act="line" data-line="${i}" aria-pressed="${isSelected}" title="选择行，按 Shift 连选">
      <span>${i+1}</span><code>${esc(line)||" "}</code></button>`;
  }).join("");
  $("#codeBlock").innerHTML=body||'<p class="hint">仅换行或文件结尾发生变化。</p>';
  $("#codeBlock").scrollTop=0;
  $("#linePages").innerHTML=paged?`<button data-act="pageLines" data-index="${start-400}" ${start<=0?"disabled":""}>上一页</button>
    <small>${start+1}–${last} / ${source.lines.length}</small><button data-act="pageLines" data-index="${last}" ${last===source.lines.length?"disabled":""}>下一页</button>`:"";
}
function selectionTitle(){
  const {a,b,whole}=inspection, start=Math.min(a,b)+1,end=Math.max(a,b)+1;
  return (whole?"文件":"差异视图")+"第 "+start+(end===start?"":"–"+end)+" 行";
}
function selectLines(pos,extend){
  const s=inspection;
  if(!extend||s.a<0)s.a=pos;
  s.b=pos;
  for(const n of ui.querySelectorAll(".code-line")){
    const i=Number(n.dataset.line);
    n.setAttribute("aria-pressed",String(i>=Math.min(s.a,s.b)&&i<=Math.max(s.a,s.b)));
  }
  $("#lineTip").textContent=selectionTitle();
  const button=$('[data-act="revision"]');
  if(button)button.disabled=false;
}
function revisionForm(){
  const file=inspection;
  if(!file||file.a<0||!file.key||file.key!==state.reviewKey||state.status!=="review")throw Error("草稿已变化，请重新选择");
  const first=Math.min(file.a,file.b),last=Math.max(file.a,file.b);
  const excerpt=file.lines.slice(first,last+1).join("\n");
  modal("退回修改","edit",`<div class="teamFields">
      <p><b>${esc(file.path)}</b> · ${selectionTitle()}</p>
      <pre class="annotated">${esc(excerpt.slice(0,1200))}${excerpt.length>1200?"…":""}</pre>
      <label>修改意见<textarea id="revision" rows="4" maxlength="1200" placeholder="输入修改意见和验收条件"></textarea></label>
      <p class="sub">${esc(label(file.actor))} 将在原会话中修改。负责人会再次核对，其他草稿保留。</p></div>`,
    '<button data-act="backDiff">返回差异</button><button class="primary" data-act="submitRevision" disabled>提交修改意见</button>',"revision");
  $("#revision").focus();
}
async function submitRevision(){
  const {a,b,path,key,whole}=inspection, message=$("#revision").value.trim();
  if(!message)throw Error("请输入修改意见");
  follow=true;filter="all";member="";
  await command("revise",{key,path,whole,message,start:Math.min(a,b),end:Math.max(a,b)});
  dismiss();toast("已提交修改意见");
}
async function showChanges(i=0,whole=false){
  const files=state.checks||[], file=files[i];
  const run=state.id;
  if(files.length&&!file)throw Error("文件已变化，请重新选择");
  if(state.reviewKey&&state.validation&&dialogMode!=="diff")await validationPanel.refresh();
  // Both render modes arrive together. Switching the current preview must not
  // create a second round trip or a window in which approval clicks disappear.
  const reuse=file&&state.reviewKey&&dialogMode==="diff"&&inspection?.run===run&&
    inspection.key===state.reviewKey&&inspection.path===file.path;
  let data=reuse?inspection.data:null;
  if(file&&!data){
    const controls=[...ui.querySelectorAll('#drawer[open][data-mode="diff"] button:enabled')];
    for(const b of controls)b.disabled=true;
    try{data=await command("diff",{path:file.path})}
    finally{for(const b of controls)if(b.isConnected)b.disabled=false}
  }
  if(file&&(run!==state.id||data.reviewKey!==state.reviewKey))throw Error("草稿已更新，请重新核对");
  diffIndex=i;diffText=whole;
  inspection=data?{run,data,path:file.path,key:data.reviewKey,actor:file.actor,a:-1,b:-1,whole,
    lines:whole?data.contents.replace(/\r\n?/g,"\n").split("\n"):data.lines}:null;
  if(whole&&inspection&&inspection.lines.at(-1)==="")inspection.lines.pop();
  const review=state.status==="review",final=state.status==="done";
  const canRevise=review&&!state.conflicts?.length;
  const display=data?`<div class="patch-layout"><div class="file-list">${files.map((f,j)=>`<div class="${j===i?"selected":""}">${fileRow(f,j)}</div>`).join("")}</div>
    <div class="codeView"><div class="patch-head"><b class="path">${esc(file.path)}</b>${badge(file.ok?"done":"error",file.ok?file.check:file.problem)}
      ${deliveryPreview.button(files,i)}<button data-act="diffMode">${whole?"查看差异":"完整文件"}</button></div>
      <div id="codeBlock" tabindex="0" aria-label="${whole?"完整文件":"文件差异"}"></div>
      <div id="linePages"></div>
      <div class="line-tools"><span>${esc(label(file.actor))}</span><span id="lineTip">${canRevise?"选择行添加意见，按 Shift 连选":"只读预览"}</span>
      ${canRevise?'<button data-act="revision" disabled>'+icon("edit",14)+'添加意见</button>':""}</div></div></div>`:"";
  const info=files.length?`${files.length} 个文件 · ${files.reduce((n,f)=>n+f.added,0)} 行新增 · ${files.reduce((n,f)=>n+f.removed,0)} 行移除`:"无文件改动";
  modal(final?"验收记录":review?"审阅与验收":"草稿预览","diff",
    `${state.report?`<details class="review-summary" ${!files.length||state.report.length<=200&&state.report.split("\n").length<6?"open":""}><summary>交付说明</summary><p class="report">${formatted(state.report)}</p></details>`:""}
    ${state.conflicts?.length?`<p class="bad">${esc(state.error)}</p><pre>${esc(state.conflicts.join("\n"))}</pre>`:""}
    <div class="summary-line">${esc(info)}</div>
    ${files.length?deliveryPreview.location(state,files):""}
    ${final&&state.activity&&state.activity.generation===state.generation?
      '<p class="sub checks-note">这里显示 Ensemble 写入项目时的文件差异。后续测试和提交另有记录。 <button class="inline" data-act="recordPage" data-page="checks">查看后续验证</button></p>':
      files.length?validationPanel.changes(state):""}
    ${display}
    ${final&&state.backup?`<p class="sub fine">原文件备份与清单 <code>${esc(state.backup)}</code></p>`:""}
    ${state.error&&!state.conflicts?.length?`<p class="bad">${esc(state.error)}</p>`:""}`,
    review?`${files.length&&canRevise?'<button data-act="prepareTests">'+icon("play",16)+'生成测试副本</button><div class="spacer"></div>':""}
    <button data-act="revise">退回修改</button>
    ${state.conflicts?.length?'<button data-act="rework" class="primary">按本地新版本返工</button>':
       `<button data-act="accept" data-evidence="${esc(validationPanel.stamp(state.validation))}" data-key="${state.reviewKey}" class="primary">${icon("check")}${files.length?"验收并写入 "+files.length+" 个文件":"确认验收"}</button>`}`:'<button data-act="dismiss">关闭</button>',
    "diff",!!file);
  if(file){
    renderLines();
    $(".file-list .selected").scrollIntoView({block:"nearest",inline:"nearest"});
  }
}
let testPlan;
function testResult(result){
  return `<details class="testResult"><summary class="${result.passed?"positive":"bad"}">${esc(result.summary)} · ${esc(result.kind)} · ${result.count??"?"} 项 · ${result.duration}s · 查看本机输出</summary><pre>${esc(result.output)}</pre></details>`;
}
async function openTests(){
  testPlan=await command("prepareTests",{key:state.reviewKey});
  const kinds=Object.entries(testPlan.available);
  modal("在副本里验证","play",`<div class="teamFields">
    <p>草稿和 ${testPlan.count} 个项目文件已合并到单独的目录，省略 ${testPlan.omitted} 个不可读文件。副本只包含允许读取的文本，不含依赖目录、Git 数据和二进制资源。</p>
    <pre>${esc(testPlan.path)}</pre>
    <button data-act="revealTests">${icon("project")}在资源管理器定位副本</button>
    ${kinds.length?`<label>选择本机测试方式<select id="testRunner">${kinds.map(([k,v])=>option(k,v,null)).join("")}</select></label>
    <p class="sub">Python 使用标准库 unittest，Node 使用 node --test。最多等待 50 秒。工作台不安装依赖，测试输出留在本机。</p>
    <p class="bad sub">副本不是安全沙箱。运行会执行项目及生成的代码，它们仍可访问你有权限的文件和网络。请先审阅相关代码。</p>
    <label class="tick"><input type="checkbox" id="trusted">我已核对并信任本轮代码，允许在本机运行测试</label>`:
    '<p class="sub">这类项目请在副本中自行验证。内置运行器支持 Python unittest 和 Node.js 测试。</p>'}
    </div>`,`<button data-act="backDiff">返回差异</button>${kinds.length?'<button class="primary" data-act="runTests" disabled>运行所选测试</button>':""}`,"testPlan");
  if($("#trusted"))$("#trusted").onchange=e=>$('[data-act="runTests"]').disabled=!e.target.checked;
}
async function executeTests(){
  if(!testPlan||!$("#trusted")?.checked)throw Error("请先核对代码");
  const r=await command("runTests",{key:state.reviewKey,confirm:testPlan.nonce,runner:$("#testRunner").value,trusted:true});
  testPlan=null;
  modal(r.summary,r.passed?"check":"warn",`<p>${r.count??"?"} 项 · ${r.duration} 秒 · 退出码 ${r.code}</p>
    <pre>${esc(r.output)}</pre><small>原始测试输出不会自动发给模型。如需返工，可在对话中补充已核对的错误信息。</small>`,
    `<button data-act="revise">退回修改</button><button class="primary" data-act="backDiff">回到验收</button>`,"testResult");
}
