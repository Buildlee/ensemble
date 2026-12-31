// Ekko owns the catalogs. The team stores references scoped to the selected project.
const studioResources=(()=>{
  const sourceNames={ekko:"Ekko",hermes:"Hermes"};
  const usage={read:"读取说明",health:"连接检查",list:"查看工具目录",native:"仅原生会话"};
  const resultName={read:"已读取",health:"连接正常",list:"已列出工具"};
  let kind="skill", source="hermes", catalog=null, epoch=0;
  function chips(person){
    return (person.resources||[]).map(ref=>{
      const [origin,type,name]=ref.split(":");
      const missing=catalog&&!catalog.items.some(i=>i.ref===ref&&i.op!=="native");
      return `<button data-act="unbindResource" data-ref="${esc(ref)}" class="binding-chip${missing?" missing":""}" title="${esc(sourceNames[origin]+" · "+name)}">
        <span translate="no">${type==="mcp"?"MCP":"Skill"} · ${esc(name)}</span>${missing?'<span>不可用</span>':""}${icon("close",13)}</button>`
    }).join("");
  }
  function summary(person){
    const current=state.folder;
    return `<div class="binding-section">
      <button id="resourcePicker" data-act="bindResources" aria-expanded="false" ${current?"":"disabled"}>${icon("engines",16)} Skill 与 MCP
      <span id="boundCount">${person.resources?.length||0}</span><span class="spacer"></span>${icon("down",14)}</button>
      <div id="bindingChips"></div>
      <div id="resourceBox" hidden></div>
      ${current?"":'<small>打开项目后可为成员分配资源。</small>'}
    </div>`
  }
  function paintChips(){
    const holder=$("#bindingChips"), p=editTeam?.members[editIndex];
    if(!holder||!p)return;
    $("#boundCount").textContent=p.resources?.length||0;
    holder.innerHTML=chips(p);
  }
  function tabs(key,items,current){
    return `<div class="filters">${items.map(([id,label])=>`<button id="resource-${key}-${id}" data-act="resourceFilter" data-${key}="${id}" aria-pressed="${id===current}">${label}</button>`).join("")}</div>`
  }
  function rows(){
    const pane=$("#resourceResults");
    if(!pane||!catalog)return;
    const query=$("#resourceSearch").value.trim().toLowerCase();
    const selected=editTeam.members[editIndex]?.resources||[];
    const all=catalog.items.filter(i=>i.origin===source&&i.kind===kind);
    const matches=all.filter(i=>i.name.toLowerCase().includes(query));
    const unavailable=catalog.unavailable.includes(source);
    const empty=unavailable?"暂时无法读取此来源。":query?"没有匹配的资源。":"当前来源没有已启用的资源。";
    pane.innerHTML=matches.map(item=>{
      const id="bind-"+item.ref.replaceAll(":","-");
      return `<label class="binding-choice${item.op==="native"?" native-only":""}">
        <input type="checkbox" id="${esc(id)}" value="${esc(item.ref)}" ${selected.includes(item.ref)?"checked":""} ${item.op==="native"?"disabled":""}>
        <span translate="no">${esc(item.name)}</span><small>${usage[item.op]}</small></label>`
    }).join("")||`<p class="sub">${empty}</p>`;
    $("#availableCount").textContent=matches.length+" / "+all.length;
    for(const b of ui.querySelectorAll('#resourceBox [data-act="resourceFilter"]'))
      b.setAttribute("aria-pressed",String((b.dataset.kind||b.dataset.source)===(b.dataset.kind?kind:source)));
    const hint=kind==="skill"?"成员可按需读取技能说明。":"仅开放标明的只读操作。其他工具在原生会话中使用。";
    $("#resourceHint").textContent=hint;
    $("#externalInfo").hidden=!catalog.external.includes(source);
    pane.scrollTop=0;
  }
  function toggle(ref,on){
    const p=editTeam.members[editIndex],set=new Set(p.resources||[]);
    if(on&&set.size>=6&&!set.has(ref)){toast("每位成员最多分配 6 项资源",true);return false}
    if(on)set.add(ref);else set.delete(ref);
    if(set.size)p.resources=[...set];else delete p.resources;
    const control=[...ui.querySelectorAll("#resourceResults input")].find(input=>input.value===ref);
    if(control)control.checked=on;
    paintChips();
    return true
  }
  async function picker(reload=false){
    const box=$("#resourceBox"), trigger=$("#resourcePicker");
    const seq=++epoch;
    if(!reload&&!box.hidden){box.hidden=true;trigger.setAttribute("aria-expanded","false");return}
    if(!reload){
      const first=(editTeam.members[editIndex].resources||[])[0];
      if(first)[source,kind]=first.split(":");
    }
    trigger.setAttribute("aria-expanded","true");
    box.hidden=false;
    const query=$("#resourceSearch")?.value||"";
    box.innerHTML=`<div class="resource-tabs">${tabs("source",Object.entries(sourceNames),source)}
      ${tabs("kind",[["skill","Skill"],["mcp","MCP"]],kind)}
      <span class="spacer"></span><small id="availableCount"></small>${iconButton("reloadResources","refresh","刷新目录")}</div>
      <input id="resourceSearch" type="search" placeholder="搜索资源" aria-label="搜索资源" maxlength="100" value="${esc(query)}">
      <div id="resourceResults" aria-live="polite"><p class="sub">正在读取原生目录…</p></div>
      <small id="resourceHint"></small><small id="externalInfo" hidden>外部目录仅在原生会话中使用。</small>
      <small>安装、停用和配置请前往设置中的「Skill 与 MCP」。</small>`;
    $("#resourceSearch").focus({preventScroll:true});
    box.scrollIntoView({block:"nearest"});
    const response=await command("resourceCatalog");
    if(seq!==epoch||!box.isConnected)return;
    catalog=response;
    paintChips();rows();
    $("#resourceSearch").oninput=rows;
    $("#resourceResults").onchange=e=>{
      const input=e.target;
      if(input.matches('input[type="checkbox"]')&&!toggle(input.value,input.checked))input.checked=false;
    };
    box.scrollIntoView({block:"nearest"});
  }
  function receipt(r){
    const [origin,category,name]=r.ref.split(":");
    const result=r.ok?resultName[r.op]:"不可用";
    const detail=!r.ok?"":r.op==="health"?"HTTP "+r.http:r.op==="list"?String(r.count):r.truncated?"节选":"";
    return `<span class="resource-receipt">
      <span translate="no">${esc(sourceNames[origin])} · ${category==="skill"?"Skill":"MCP"} · ${esc(name)}</span>
      <span class="${r.ok?"positive":"bad"}"><span>${esc(result)}</span>${detail?" · <span>"+esc(detail)+"</span>":""}</span></span>`
  }
  function list(who=""){
    const calls=generationRows(state.turns||[]).filter(t=>t.resource&&(!who||t.role===who));
    const chosen=(state.team.members||[]).filter(p=>!who||p.id===who)
       .flatMap(p=>(p.resources||[]).map(ref=>({p,ref})));
    const planned=chosen.filter(({p,ref})=>!calls.some(t=>t.role===p.id&&t.resource.ref===ref));
    const content=calls.toReversed().map(t=>`<div class="binding-record"><time>${timeLabel(t.resource.at)}</time>
      ${who?"":`<b translate="no">${esc(label(t.role))}</b>`}${receipt(t.resource)}</div>`).join("")+
      planned.map(({p,ref})=>`<div class="binding-record">${who?"":`<b translate="no">${esc(p.name)}</b>`}
        <span translate="no">${esc(ref.split(":").join(" · "))}</span><small>尚未使用</small></div>`).join("");
    return content||'<p class="sub">本轮尚未使用 Skill 或 MCP。</p>';
  }
  function member(p,last){
    const runtime=state.runtime?.[p.id],lookup=last?.lookup;
    let detail="";
    if(runtime){
      const names={active:"进程运行中",idle:"空闲",releasing:"正在释放",released:"进程已释放",unknown:"进程状态未确认"};
      detail=`<span><span>${names[runtime.state]}</span>${runtime.state==="idle"?` · ${runtime.delay} s`:""}</span>`;
    }
    if(lookup)detail+=`<span><span>连续查阅</span> ${lookup.used} / ${lookup.limit}</span>`;
    return (detail?`<div class="member-stats">${detail}</div>`:"")+
      (p.resources?.length?`<details class="member-group" data-work="native:${esc(p.id)}"><summary>Skill 与 MCP</summary>${list(p.id)}</details>`:"");
  }
  function preferences(){
    const native=typeof desktopPort?.navigate==="function";
    if(!state?.hasResources){
      return `<div class="resource-prefs">
        <h3>Skill 与 MCP</h3>
        <p class="sub">当前电脑未检测到 Hermes 或 Ekko Studio，核心多 Agent 协同不受影响。</p>
      </div>`;
    }
    return `<div class="resource-prefs">
      <h3>Skill 与 MCP</h3>
      <p class="sub">在原生工具中管理安装和配置。团队只保存当前项目的资源分配。</p>
      ${Object.entries(sourceNames).map(([key,name])=>`<div class="resource-source">
        <b translate="no">${name}</b>
        ${native?["skills","mcp"].map(section=>`<button id="manage-${key}-${section}" data-act="nativeResource" data-route="${key}/${section}">${section==="skills"?"Skill":"MCP"}${icon("arrow",14)}</button>`).join(""):
        '<small>请在对应的原生工具中打开管理页。</small>'}</div>`).join("")}
      <div class="resource-loghead"><h3>本轮使用</h3><button data-act="bindMember" class="inline">分配给成员 ${icon("right",14)}</button></div>
      <div id="resourceLog">${state?list():""}</div>
    </div>`;
  }
  function updateLog(){
    const log=$("#resourceLog");
    if(log)log.innerHTML=list();
  }
  function navigate(route){
    if(!/^(?:ekko|hermes)\/(?:skills|mcp)$/.test(route))throw Error("管理入口不可用");
    if($("#prompt").value||editTeam||$("#verdict")?.value||materials.unsent()||[...drafts.keys()].some(k=>k!==inputKey))throw Error("请先保存团队设置或处理未发送的内容。");
    desktopPort.navigate("/"+route);
  }
  async function act(b){
    switch(b.dataset.act){
      case "bindResources":return picker();
      case "reloadResources":return picker(true);
      case "unbindResource":toggle(b.dataset.ref,false);$("#resourcePicker").focus({preventScroll:true});return;
      case "resourceFilter":
        if((b.dataset.kind&&kind!==b.dataset.kind)||(b.dataset.source&&source!==b.dataset.source))$("#resourceSearch").value="";
        if(b.dataset.kind)kind=b.dataset.kind;
        if(b.dataset.source)source=b.dataset.source;
        rows();return;
      case "nativeResource":return navigate(b.dataset.route);
      case "bindMember":editMembers(0,!editTeam);if(state.folder)await picker();return;
    }
  }
  return {summary,paintChips,member,preferences,receipt,updateLog,act,
    handles:id=>["bindResources","reloadResources","unbindResource","resourceFilter","nativeResource","bindMember"].includes(id)};
})();
