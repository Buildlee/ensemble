// The event log stays immutable. Supplementary evidence is scoped to this run.
function eventAuthor(e){
  const a=state.activity;
  if(a&&e.from==="you"&&(e.generation||1)===a.generation){
    if(e.kind==="request"&&e.at===a.requestAt||e.kind==="accepted"&&e.at===a.acceptedAt)
      return a.operator+"（代操作）";
  }
  return label(e.from);
}
function evidenceStep(){
  const a=state.activity;
  if(!a||a.generation!==state.generation||state.status!=="done")return "";
  return trailCard("past","后续验证","",a.steps.map(r=>r.title).join(" · "),a.steps.at(-1).at,
    trailButton("recordPage","查看详情",'id="evidenceButton" data-page="checks"'),"evidence");
}
function recordMessage(e){
  return `<article><div class="row"><b>${esc(eventAuthor(e))}</b>${icon("arrow",14)}${esc(label(e.to))}<small>${esc(kindNames[e.kind]||e.kind)}</small><div class="spacer"></div><time title="${recordTime(e.at)}">${timeLabel(e.at)}</time></div><p>${formatted(e.message)}</p>${attachmentReceipt(e)}</article>`;
}
function recordTime(at){
  return new Date(at).toLocaleString(displayLanguage.read(),{hour12:false});
}
function recordCall(t){
  const note=t.correcting?"自动重试":turnNames[t.status]||t.status;
  return `<button class="list-entry" data-act="callReceipt" data-record="true" data-request="${esc(t.request)}">
    <span><b translate="no">${esc(label(t.role))} · ${esc(t.title)}</b><small translate="no">${esc(recordTime(t.start))} · ${esc(modelName(state.roles[t.role],t))}</small></span>
    <span class="receipt-state">${esc(note)}</span>${icon("right",14)}</button>`;
}
function checkSummary(a){
  return `<p class="sub">项目写入后的操作单独列出，不计入团队调用。</p><div class="transcript">${a.steps.map(r=>`<article>
    <div class="row"><b translate="no">${esc(r.title)}</b><span class="spacer"></span><time>${recordTime(r.at)}</time></div><p translate="no">${esc(r.summary)}</p>
    </article>`).join("")}</div>${a.report?`<div class="report-location"><code>${esc(a.report)}</code><button data-act="activityReport">${icon("project",15)}打开报告目录</button></div>`:""}`;
}
function showRecord(page="messages",backTo=""){
  const a=state.activity,events=state.feed||[],turns=state.turns||[];
  const groups=[["messages","消息",events.length],["calls","调用",turns.length]];
  const errors=callErrors.groups();
  if(errors.length)groups.push(["errors","调用错误",errors.length]);
  if(a){
    groups.push(["checks","后续验证",a.steps.length]);
    if(a.images)groups.push(["frames","过程截图",a.images]);
  }
  if(!groups.some(([k])=>page===k))page="messages";
  const nav=`<div class="record-nav" role="group" aria-label="协作记录">${groups.map(([k,name,n])=>
    `<button id="record-${k}" aria-pressed="${k===page}" data-act="recordPage" data-page="${k}"><span>${name}</span><small>${n}</small></button>`).join("")}</div>`;
  let body="";
  if(page==="messages")body=`<div class="transcript">${events.length?events.map(recordMessage).join(""):'<p class="sub">暂无协作记录。</p>'}</div>`;
  if(page==="calls")body=`<div class="record-calls">${turns.length?turns.map(recordCall).join(""):'<p class="sub">暂无调用。</p>'}</div>`;
  if(page==="errors")body='<div class="record-calls">'+errors.map(callErrors.record).join("")+'</div>';
  if(page==="checks")body=checkSummary(a);
  if(page==="frames")body=`<div class="capture-view">
    <div class="capture-actions"><button data-act="frame" id="prevFrame" disabled>上一张</button>
    <div aria-live="polite"><strong id="capturePosition"></strong><time id="captureTime"></time></div>
    <button data-act="frame" id="nextFrame" disabled>下一张</button></div>
    <div class="capture-window"><button id="enlarge" data-act="enlarge" aria-pressed="false" title="切换原始尺寸"><img id="capture" alt="过程截图"></button></div></div>`;
  const switchTab=dialogMode==="transcript"&&$("#drawer").open;
  modal("协作记录","history",nav+body,'<button data-act="dismiss">返回</button>',"transcript",true);
  if(switchTab)$("#record-"+page).focus({preventScroll:true});
  if(backTo){
    const row=[...ui.querySelectorAll(".record-calls button")].find(b=>b.dataset.request===backTo);
    if(row){row.focus({preventScroll:true});row.scrollIntoView({block:"center"})}
  }
  if(page==="frames")return displayFrame(0);
}
async function displayFrame(index){
  const img=$("#capture"),n=state.activity?.images||0;
  if(!img||index<0||index>=n)return;
  const data=await command("activityImage",{index});
  if(!img.isConnected)return;
  img.src="data:image/png;base64,"+data.png;
  $("#capturePosition").textContent=`${index+1} / ${n}`;
  $("#captureTime").textContent=recordTime(data.at);
  for(const [id,value] of [["prevFrame",index-1],["nextFrame",index+1]]){
    const b=$("#"+id);
    b.disabled=value<0||value>=n;b.dataset.index=value;
  }
  $("#enlarge").setAttribute("aria-pressed","false");
  $(".capture-window").scrollTo(0,0);
}
