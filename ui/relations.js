// Pair only actual participants in this generation. Older workspaces did not
// emit deliveries. Show their declared draft references separately from messages.
const linkLabels={
  assign:"分派",complete:"完成",consult:"协商",reply:"答复",handoff:"交接",review:"审查",
  feedback:"反馈",revision:"回复反馈",reviewed:"审查结论",resolve:"同步结论",
  conflict:"分歧",ack:"确认",describe:"图片识别",reference:"引用草稿",auditRef:"审查分工"
};
const linkKey=(a,b)=>[a,b].sort().join(":");
let links=new Map(), linkSelection="", linkSession="", linkRendered="", linkSource="";

function relationIndex(s){
  const pairs=new Map(), authors=new Map();
  const receipts=new Map(generationRows(s.turns).filter(t=>t.job&&t.status==="completed").map(t=>[t.job,t]));
  const events=generationRows(s.feed);
  function add(e){
    const a=e.from,b=e.to;
    if(a===b||!Object.hasOwn(s.roles,a)||!Object.hasOwn(s.roles,b))return;
    const key=linkKey(a,b);
    if(!pairs.has(key))pairs.set(key,{key,a,b,items:[],lead:a===s.lead||b===s.lead});
    const pair=pairs.get(key);
    pair.items.push(e);
    pair.last=e;
  }
  for(const e of events){
    if(e.kind==="assign"&&!e.linksVersion&&e.schedule?.reads?.length&&receipts.has(e.job)){
      // This is evidence of a *requested input*, never a retroactive handoff.
      const refs=new Map(), t=receipts.get(e.job);
      for(const path of e.schedule.reads){
        const owner=authors.get(path);
        if(!owner||owner===e.to)continue;
        if(!refs.has(owner))refs.set(owner,[]);
        refs.get(owner).push(path);
      }
      for(const [from,paths] of refs){
        const audit=e.schedule.writes?.length===0&&/审查|复核|审阅|\breview\b/i.test(e.message);
        add({from,to:e.to,at:t.start||e.at,kind:audit?"auditRef":"reference",
          assignedBy:e.from,message:e.message,paths,origin:"record",job:e.job});
      }
    }
    if(["complete","progress","revision"].includes(e.kind)){
      for(const file of e.paths||[])authors.set(file,e.from);
    }
    if(!Object.hasOwn(linkLabels,e.kind))continue;
    add(e);
    if(e.kind==="resolve"&&e.cc&&e.cc!==e.to)add({...e,to:e.cc,origin:"copy"});
  }
  const live=generationRows(s.turns).filter(t=>!t.end&&s.status==="running");
  const contexts=new Set(events.filter(e=>e.threadId&&["ask","decision","resolve","conflict"].includes(e.kind)).map(e=>e.threadId));
  for(const p of pairs.values()){
    p.items.sort((a,b)=>a.at-b.at);
    const latest=p.last=p.items.at(-1);
    const related=p.items.findLast(e=>contexts.has(e.threadId));
    if(related)p.contextIndex=events.findIndex(e=>e.threadId===related.threadId);
    p.active=live.some(t=>linkKey(t.role,t.source)===p.key||
      (latest.origin==="assignment"&&latest.from===t.role&&t.schedule?.purpose==="review"));
    p.waiting=(s.pendingGates||[]).some(g=>g.participants?.includes(p.a)&&g.participants.includes(p.b));
    p.count=p.items.length;
    // Keep the last actual direction on screen. In legacy logs prefer an
    // explicit review assignment over an incidental reference to a draft.
    p.indirect=p.items.every(e=>e.origin==="record");
    p.highlight=p.items.findLast(e=>e.origin!=="record")||p.items.findLast(e=>e.kind==="auditRef")||latest;
    const shown=p.highlight;
    const delivery=shown.kind==="complete"&&workIndex.deliveries.find(g=>g.from===shown.from&&g.to===shown.to);
    p.delivered=delivery?[...delivery.files]:[];
    const kind=p.highlight.kind;
    p.heading=linkLabels[kind];
    const countKind=kind==="reply"?"consult":kind;
    p.occurrences=p.items.filter(e=>e.kind===countKind).length;
    if(kind==="reply"||kind==="consult")p.heading="协商";
    if(kind==="complete"&&p.delivered.length)p.heading="交付";
    if(latest.kind==="revision")p.heading=latest.paths?.length?"已修正":"已答复";
    if(latest.kind==="reviewed")p.heading=p.items.some(e=>e.kind==="revision")?"已复核":"已审查";
    if(p.active&&latest.kind==="review")p.heading="审查中";
    if(p.active&&latest.kind==="feedback")p.heading="处理反馈";
    if(p.active&&latest.kind==="consult")p.heading="协商中";
    if(p.active&&latest.kind==="revision")p.heading="复核中";
    if(p.waiting)p.heading="待确认";
    const direct=p.items.some(e=>["consult","reply","feedback","review","handoff"].includes(e.kind));
    p.tone=p.waiting||kind==="conflict"?"issue":
      p.highlight.origin==="record"?"reference":
      p.delivered.length||["handoff","revision","reviewed"].includes(kind)?"delivery":
      direct&&kind!=="complete"?"peer":"dispatch";
  }
  return pairs;
}

function currentLinks(prioritizeMember=false){
  const focused=p=>prioritizeMember&&member&&(p.a===member||p.b===member)?1:0;
  return [...links.values()].sort((a,b)=>
    Number(b.key===linkSelection)-Number(a.key===linkSelection)||
    focused(b)-focused(a)||
    Number(b.waiting)-Number(a.waiting)||Number(b.active)-Number(a.active)||
    Number(a.indirect)-Number(b.indirect)||b.last.at-a.last.at);
}

function linkSubject(p){
  const e=p.highlight, files=p.delivered.length?p.delivered:e.paths||[];
  const name=files.length===1?fileName(files[0]):fileAmount(files.length);
  const heading=displayLanguage.text(p.heading);
  if(e.origin==="record"||e.origin==="assignment"){
    const old=e.origin==="record", owner=label(old?e.from:e.to), reviewer=label(old?e.to:e.from);
    const action=e.kind==="reference"?workCopy("引用范围","Inputs"):workCopy("审查范围","Review scope");
    return {route:reviewer+" · "+action,description:owner+" · "+name};
  }
  let description=heading;
  if(!p.waiting&&e.kind==="complete"){
    const review=reviewResult(e);
    if(files.length){
      const amount=fileAmount(files.length);
      description=workCopy("交付 ","Sent ")+name;
      if(!e.paths?.length)description=workCopy("交付 ","Sent ")+amount+" · "+(review?workCopy("审查结论","Review"):workCopy("回复","Reply"));
    }else description=review?workCopy("审查结论","Review result"):workCopy("任务回复","Result");
  }else if(!p.waiting&&files.length){
    description=heading+" · "+name;
  }else if(!p.waiting&&["reply","consult"].includes(e.kind)&&p.occurrences){
    description=heading+" · "+workCopy(p.occurrences+" 轮",p.occurrences+(p.occurrences===1?" round":" rounds"));
  }else if(!p.waiting&&e.kind==="assign"){
    description=heading+" · "+workExcerpt(e.message,36);
  }
  return {route:label(e.from)+" → "+label(e.to),description};
}
function linkTitle(p){
  const {route,description}=linkSubject(p);
  const counts=new Map();
  for(const e of p.items)counts.set(e.kind,(counts.get(e.kind)||0)+1);
  return [route+" · "+description,linkExcerpt(p.highlight,136),
    [...counts].map(([k,n])=>displayLanguage.text(linkLabels[k])+" "+n).join(" / ")].filter(Boolean).join("\n");
}
function tagContent(p,direction,short,quiet){
  const e=p.highlight, indirect=e.origin==="record"||e.origin==="assignment";
  const arrow=indirect?icon("file",13):`<i style="transform:rotate(${direction}deg)">${icon("arrow",14)}</i>`;
  if(quiet)return arrow;
  let title=indirect?(e.kind==="reference"?"引用草稿":"审查范围"):p.heading;
  if(short&&displayLanguage.read()==="en"){
    const compact={"协商":"Discuss","审查中":"Review","审查范围":"Scope","已审查":"Reviewed","已复核":"Checked","复核中":"Recheck",
      "回复反馈":"Reply","待确认":"Decision","处理反馈":"Revising","协商中":"Discuss","引用草稿":"Draft","同步结论":"Decision"};
    title=compact[title]||title;
  }
  return arrow+`<span>${esc(displayLanguage.text(title))}</span>`;
}

function linkMessage(e,inTable=false){
  const files=e.paths?.length?e.paths:e.requested;
  const old=e.origin==="record", indirect=old||e.origin==="assignment";
  const owner=old?e.from:e.to, reviewer=old?e.to:e.from;
  const assignment=workIndex.byEvent.get(e);
  const heading=indirect&&e.kind!=="reference"?"审查分工":e.kind==="revision"&&e.paths?.length?"已修正":
    e.kind==="complete"?receiptLabel(e):linkLabels[e.kind];
  const explanation=old?"按分工和草稿路径关联，未记录直接对话。":
    e.origin==="dependency"?"前置任务结果":e.origin==="draft"?"关联草稿":
    e.origin==="copy"?"同步给相关成员":e.origin==="result"?"审查结果已记录":
    e.requestedTo?"按文件归属直接转交":"";
  const source=indirect?workRoute(e.assignedBy||state.lead,reviewer):workRoute(e.from,e.to);
  return `<article class="link-row" data-kind="${esc(e.kind)}">
    <div class="link-meta"><time>${timeLabel(e.at)}:${String(new Date(e.at).getSeconds()).padStart(2,"0")}</time>
      ${inTable?"":source}<span class="link-action">${esc(heading)}</span></div>
    ${explanation?`<small>${esc(explanation)}</small>`:""}
    ${assignment&&e.kind==="complete"?`<details class="related-goal"><summary><b>相关分工</b><span translate="no">${esc(workExcerpt(assignment.task.message))}</span>${icon("right",13)}</summary><p translate="no">${workBody(assignment.task.message)}</p></details>`:""}
    ${workFiles(files,indirect?label(owner)+workCopy(" 的草稿","’s draft"):"")}
    ${inTable?`<p translate="no">${workBody(e.message)}</p>`:linkBody(e)}
  </article>`;
}
function pairRow(p){
  const {route,description}=linkSubject(p);
  return `<button data-act="link" data-pair="${esc(p.key)}" class="pair-row" title="${esc(linkTitle(p))}">
    <span class="pair-copy" translate="no"><b>${esc(route)}</b><strong>${esc(description)}</strong>
      <span>${esc(linkExcerpt(p.highlight,96))}</span></span>
    <time>${timeLabel(p.highlight.at)}</time>${icon("right",14)}
  </button>`;
}

function refreshLinkPanel(){
  const panel=$("#linkDetails"), log=$("#linkLog");
  const pair=links.get(linkSelection);
  if(!links.size||(!pair&&linkSelection!=="all"))linkSelection="";
  panel.hidden=!linkSelection;
  $("#bottom").hidden=!!linkSelection;
  if(!linkSelection){linkRendered="";return}
  const key=[linkSession,linkSelection,state.feed.length,state.turns.length,state.version,displayLanguage.read()].join("/");
  if(linkRendered===key)return;
  const returning=panel.dataset.focus===linkSelection&&!!linkRendered;
  const same=returning&&panel.dataset.linkLocale===displayLanguage.read();
  const oldScroll=log.scrollTop;
  const expanded=returning&&!same?[...log.querySelectorAll("details")].map(d=>d.open):null;
  panel.dataset.linkLocale=displayLanguage.read();
  const following=!same||oldScroll<16;
  linkRendered=key;
  panel.dataset.focus=linkSelection;
  $("#backLinks").hidden=!pair;
  const context=$("#linkContext");
  context.hidden=pair?.contextIndex==null;
  context.dataset.index=String(pair?.contextIndex??"");
  const title=$("#linksTitle");
  title.textContent=pair?.indirect?linkSubject(pair).route:
    pair?[label(pair.a),label(pair.b)].join(" ↔ "):displayLanguage.text("全部互动");
  title.title=title.textContent;
  $("#linkCount").textContent=pair?pair.count+" 条记录":linkCountLabel();
  if(pair){
    // Keep the newest entry readable from its first line. Preserve the reader's
    // position and selection when messages arrive above older entries.
    if(!same)log.replaceChildren();
    const anchor=log.scrollHeight-log.scrollTop;
    const rows=log.querySelectorAll(":scope > .link-row");
    const fresh=pair.items.slice(rows.length);
    if(fresh.length)log.insertAdjacentHTML("afterbegin",fresh.reverse().map(e=>linkMessage(e)).join(""));
    const old=log.querySelector(".delivery-set");
    if(pair.delivered.length>1){
      const stamp=JSON.stringify(pair.delivered);
      if(old?.dataset.files!==stamp){
        const opened=old?.open;
        old?.remove();
        log.insertAdjacentHTML("afterbegin",`<details class="delivery-set" ${opened?"open":""}>
          <summary>${icon("file",14)}${esc(label(pair.highlight.from))}${workCopy(" 本轮交付 · "," · Sent this round · ")}${fileAmount(pair.delivered.length)}${icon("right",13)}</summary>
          ${workFiles(pair.delivered)}</details>`);
        log.firstElementChild.dataset.files=stamp;
      }else if(fresh.length)log.prepend(old);
    }else old?.remove();
    if(fresh.length)log.scrollTop=following?0:log.scrollHeight-anchor;
    if(!same&&pair.highlight!==pair.last){
      const idx=pair.items.length-1-pair.items.indexOf(pair.highlight);
      log.scrollTop=log.children[idx].offsetTop;
    }
  }else{
    const old=ui.activeElement?.closest("#linkLog button")?.dataset.pair;
    const next=currentLinks().map(pairRow).join("");
    if(log.innerHTML!==next)log.innerHTML=next;
    if(!same)log.scrollTop=0;
    if(old)ui.querySelector(`#linkLog [data-pair="${old}"]`)?.focus({preventScroll:true});
  }
  if(expanded){
    log.querySelectorAll("details").forEach((d,i)=>d.open=!!expanded[i]);
    log.scrollTop=oldScroll;
  }
}

function selectLink(key,focus=true){
  if(key&&key!=="all"&&!links.has(key))return;
  if(key&&!linkSelection)linkSource=key;
  linkSelection=key;
  paintGraph();
  if(!focus)return;
  if(key)$("#linkLog").focus({preventScroll:true});
  else (ui.querySelector(`#world button[data-pair="${linkSource}"]`)||$("#canvasHint")).focus({preventScroll:true});
}

function linkCountLabel(){
  const refs=[...links.values()].filter(p=>p.indirect).length, direct=links.size-refs;
  return refs?workCopy(direct+" 组互动 · "+refs+" 组关联",direct+" direct · "+refs+" linked"):links.size+" 组互动";
}
function refreshLinks(){
  const session=targetKey(state);
  if(session!==linkSession||pathMode){linkSelection="";linkSession=session}
  links=relationIndex(state);
  const hint=$("#canvasHint");
  hint.disabled=!links.size;
  hint.textContent=links.size?displayLanguage.text("全部互动")+" · "+links.size:"选择成员查看详情";
  hint.title=links.size?displayLanguage.text(linkCountLabel()):"";
  hint.setAttribute("aria-expanded",String(!!linkSelection));
  refreshLinkPanel();
}
