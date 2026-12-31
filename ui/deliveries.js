// One projection of the current round. Never pair by time or member alone:
// a member can take multiple assignments and a follow-up can change its job id.
let workIndex;
function collectWork(s){
  const events=generationRows(s.feed), turns=generationRows(s.turns);
  const jobs=[],byEvent=new Map(),byJob=new Map(),byTask=new Map(),byPerson=new Map();
  const receipts=new Map(turns.filter(t=>t.request).map(t=>[t.request,t]));
  const files=new Map((s.checks||[]).map((f,i)=>[f.path,i]));
  const taskKey=(role,plan)=>plan?.group!=null&&plan.key?JSON.stringify([role,plan.group,plan.key]):"";
  function remember(map,key,row){
    if(key)map.set(key,map.has(key)?null:row);
  }
  function match(role,plan,job){
    const key=taskKey(role,plan), row=key?byTask.get(key):byJob.get(job);
    return row?.task.to===role?row:null;
  }
  for(const e of events){
    if(e.kind!=="assign")continue;
    const row={task:e,order:jobs.length,updates:[],files:new Set()};
    jobs.push(row);
    if(!byPerson.has(e.to))byPerson.set(e.to,[]);
    byPerson.get(e.to).push(row);
    byEvent.set(e,row);
    remember(byJob,e.job,row);
    remember(byTask,taskKey(e.to,e.schedule),row);
  }
  for(const t of turns){
    const row=match(t.role,t.schedule,t.job);
    if(row)row.turn=t;
  }
  for(const q of s.queue||[]){
    const row=match(q.role,q.schedule,q.id);
    if(row)row.next=q;
  }
  for(const e of events){
    if(!["progress","complete"].includes(e.kind))continue;
    const t=receipts.get(e.turn);
    const row=match(e.from,e.schedule||t?.schedule,e.job||t?.job);
    if(!row||row.task.from!==e.to)continue;
    byEvent.set(e,row);
    row.updates.push(e);
    if(e.kind==="complete")row.result=e;
    for(const path of e.paths||[])row.files.add(path);
  }
  const deliveries=transferIndex(events,byEvent,s.roles);
  return {events,jobs,byEvent,byPerson,deliveries,files};
}

// A direction is significant. A review of a file is not a delivery of it.
function transferIndex(events,byEvent,roles){
  const groups=new Map();
  for(const e of events){
    if(!["complete","handoff","reviewed","revision"].includes(e.kind))continue;
    if(e.from===e.to||!roles[e.from]||!roles[e.to])continue;
    const key=e.from+":"+e.to;
    if(!groups.has(key))groups.set(key,{key,from:e.from,to:e.to,items:[],files:new Set()});
    const group=groups.get(key);
    group.items.push(e);
    group.latest=e;
    if(e.kind==="reviewed")continue;
    const files=e.kind==="complete"?byEvent.get(e)?.files:null;
    for(const path of files||e.paths||[])group.files.add(path);
  }
  return [...groups.values()].sort((a,b)=>b.latest.at-a.latest.at);
}
function deliveryTable(groups){
  if(!groups.length)return "";
  const rows=groups.map(g=>{
    const files=[...g.files], e=g.latest;
    const preview=workExcerpt(e.message,94)||displayLanguage.text(receiptLabel(e));
    const fileLabel=files.length===1?fileName(files[0]):files.length?fileAmount(files.length):displayLanguage.text(receiptLabel(e));
    const key=[state.id,state.generation||1,g.key].join(":");
    return `<details class="delivery-row" data-work="${esc(key)}">
      <summary class="delivery-grid">
        ${workRoute(g.from,g.to,true)}
        <span class="delivery-preview" translate="no" title="${esc(preview)}">${esc(preview)}</span>
        <span class="delivery-count" title="${esc(files.join("\n"))}">${esc(fileLabel)}</span>${icon("right",14)}
      </summary>
      <div class="delivery-body">
        ${files.length>1?workFiles(files,workCopy("本轮文件","Files this round")):""}
        ${g.items.toReversed().map(item=>linkMessage(item,true)).join("")}
      </div>
    </details>`;
  }).join("");
  return `<div class="delivery-list">
    <div class="delivery-grid delivery-labels"><span>交付方向</span><span>最新回复</span><span>本轮交付</span></div>
    ${rows}</div>`;
}

// Preserve the original characters. Make numbered paragraphs in long single-line
// responses readable without introducing breaks in version numbers or code.
function workSections(text){
  if(text.includes("~~~")||text.includes("\x60\x60\x60"))return [text];
  return text.split(/(?<=[。；：;:])(?=[ \t]*[1-9]\d?(?:[)）、]|\.[ \t]))/u);
}
function workBody(raw){
  const text=String(raw||"");
  if(text.length<70)return formatted(text);
  const parts=workSections(text);
  if(parts.length<2)return formatted(text);
  return parts.map(p=>`<span class="work-paragraph">${formatted(p)}</span>`).join("");
}
function linkExcerpt(e,limit=100){
  if(["record","assignment"].includes(e.origin)&&e.paths?.length){
    // Older review requests often cover several authors. Quote only a numbered
    // paragraph that names one of this author's exact paths, if one exists.
    const parts=workSections(e.message).flatMap(p=>p.split(/\r?\n/));
    const matched=parts.filter(p=>/^\s*\d+[)）、.]/.test(p)&&e.paths.some(path=>p.includes(path)));
    if(matched.length){
      const point=matched[0].replace(/^\s*\d+[)）、.]\s*/,"");
      const colon=point.search(/[：:]/);
      const subject=colon>0?point.slice(0,colon):"";
      const pathsOnly=subject&&e.paths.some(path=>subject.endsWith(path))&&
        !e.paths.reduce((s,path)=>s.replaceAll(path,""),subject).replace(/[\s，、,与和\x60]/g,"");
      return workExcerpt(pathsOnly?point.slice(colon+1):point,limit);
    }
  }
  return workExcerpt(e.message,limit);
}
function linkBody(e){
  const full=`<p translate="no">${workBody(e.message)}</p>`;
  if(e.message.length<=140&&e.message.split("\n").length<=3)return full;
  return `<details class="link-copy">
    <summary><span translate="no">${esc(linkExcerpt(e))}</span><b>展开原文</b><b>收起</b></summary>
    ${full}
  </details>`;
}

const workCopy=(zh,en)=>displayLanguage.read()==="en"?en:zh;
function fileAmount(n){
  return workCopy(n+" 个文件",n+(n===1?" file":" files"));
}
function fileName(path){return path.split(/[\\/]/).at(-1)}
function workExcerpt(raw,limit=84){
  const [headline="",detail=""]=String(raw||"").trim().split(/\r?\n\s*/,2);
  const line=/[：:]$/.test(headline)&&detail?
    (/\.[\w-]+[：:]$/.test(headline)?detail.replace(/^\s*\d+[.)、）]\s*/u,""):headline+" "+detail):headline;
  // Only shorten paths in the preview. The full text below is always verbatim.
  const text=line.replace(/(^|[\s(\x60“：，、])(?:[\w.@-]+[\\/])+([\w@-]+(?:\.[\w-]+)+)/gu,"$1$2")
    .replace(/[\x60*]+/g,"").replace(/\s+/g," ").trim();
  const first=text.match(/^(?:.*?[。！？]|.{6,}?[.!?](?=\s|$))/u)?.[0]||text;
  const title=(first.length<9&&text.length>first.length?text:first).replace(/。$/u,"");
  return title.length>limit?title.slice(0,limit).trimEnd()+"…":title;
}
function currentWork(id){
  const jobs=workIndex.byPerson.get(id)||[];
  const pending=jobs.findLast(j=>!j.result&&j.turn&&!j.turn.end)||jobs.find(j=>!j.result&&j.next);
  const updated=row=>row.updates.at(-1)?.at??row.task.at;
  return pending||jobs.reduce((latest,j)=>!latest||updated(j)>=updated(latest)?j:latest,null);
}
function graphWorkCaption(p,last,next,live,defaultText){
  if(p.id===state.lead){
    const delivered=workIndex.events.findLast(e=>e.kind==="finish"&&e.from===p.id&&e.to==="you");
    if(delivered&&["done","review","applying","archived"].includes(state.status)){
      const n=workIndex.files.size;
      return n?workCopy("交付给你 · ","Sent to you · ")+fileAmount(n):workExcerpt(delivered.message);
    }
    const plan=workIndex.events.findLast(e=>e.kind==="plan"&&e.from===p.id);
    return plan&&last?.action==="dispatch"?workExcerpt(plan.message):defaultText;
  }
  const task=currentWork(p.id);
  const recent=workIndex.events.findLast(e=>e.from===p.id&&e.turn&&e.turn===last?.request);
  if(live&&last?.kind!=="work"||next&&next.kind!=="work"&&!live)return defaultText;
  if(recent&&["consult","reply","feedback","revision","review"].includes(recent.kind)&&!live&&!next){
    return label(recent.to)+" · "+workExcerpt(recent.message);
  }
  if(!task)return defaultText;
  const answer=workExcerpt(task.result?.message), original=workExcerpt(task.task.message);
  const goal=original.startsWith("只读")?original.split(/[，,](?=不改|不写|禁止|只需)/u)[0]:original;
  // Use the brief when a receipt starts with a list of paths instead of a conclusion.
  if(answer&&answer.length>=6&&answer.length<=34&&!/第[\d、]+项/.test(answer)&&!/\.\w{1,8}(?:\s|[，。、：:]|$)/u.test(answer))return answer;
  return goal||answer||defaultText;
}
function reviewResult(e){
  const task=workIndex.byEvent.get(e)?.task;
  return (e.schedule||task?.schedule)?.purpose==="review"||
    /^只读(?:复核|审查|审阅)/.test(task?.message||"")||/^(?:复核|审查)结论[：:]/.test(e.message);
}
function receiptLabel(e){
  if(e.kind==="complete"){
    if(e.paths?.length)return "交付";
    return reviewResult(e)?"审查结论":"回复";
  }
  return kindNames[e.kind]||e.kind;
}
function workFiles(paths,caption=""){
  const list=[...new Set(paths||[])];
  if(!list.length)return "";
  return `<div class="work-files">${caption?`<small>${esc(caption)}</small>`:""}${list.map(path=>{
    const index=workIndex.files.get(path);
    const body=icon("file",13)+`<span translate="no">${esc(path)}</span>`;
    if(index==null)return `<span class="file-ref">${body}</span>`;
    return `<button class="file-ref" data-act="showDiff" data-path="${esc(path)}" data-index="${index}" title="${esc(workCopy("查看当前差异","View current diff"))}">${body}${icon("right",12)}</button>`;
  }).join("")}</div>`;
}

function workRoute(from,to,withIcon=false){
  const p=state.roles[from];
  return `<span class="work-route" translate="no">${withIcon&&p?avatar(p,21):""}<b>${esc(label(from))}</b>
    <i>→</i><b>${esc(label(to))}</b></span>`;
}
function workStatus(row){
  if(row.result)return badge("done",row.files.size?"已交付":"已回复");
  if(row.turn?.status==="failed"&&!row.next)return badge("error","失败");
  if(row.next&&blockedByGate(row.next))return badge("waiting","等待确认结果");
  if(row.next?.blockedBy?.length)return badge("queued","等待前置任务");
  if(row.next&&["paused","error"].includes(state.status))return badge("waiting","已暂停");
  if(row.turn&&!row.turn.end&&state.status==="running")return badge("running","执行中");
  if(row.next)return badge("queued","待执行");
  return badge("",workCopy("未记录结果","No result recorded"));
}
function workDetail(row){
  const j=row.task;
  const key=[state.id,state.generation||1,row.order].join(":");
  const owner=state.roles[j.to],goal=workExcerpt(j.message,122);
  return `<details class="step job" data-work="${esc(key)}">
    <summary class="delivery-grid">
      ${workRoute(j.from,j.to)}
      <span class="job-goal" translate="no" title="${esc(goal)}">${esc(goal)}</span>
      ${workStatus(row)}${icon("right",14)}
    </summary>
    <div class="work-original">
      <div class="job-head"><time>${timeLabel(j.at)}</time><b>分工原文</b><span class="spacer"></span>
        ${owner&&!member?`<button class="inline" data-act="focus" data-role="${esc(j.to)}">成员详情${icon("right",13)}</button>`:""}
      </div>
      <p translate="no">${workBody(j.message)}</p>
      ${row.updates.map(item=>`<div class="job-head"><time>${timeLabel(item.at)}</time>${workRoute(item.from,item.to)}<span>${receiptLabel(item)}</span></div>
        ${workFiles(item.paths)}<p translate="no">${workBody(item.message)}</p>`).join("")}
    </div>
  </details>`;
}
function workList(rows){
  return rows.toReversed().map(workDetail).join("");
}
