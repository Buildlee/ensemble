let releaseModelPicker;
const pendingModels=new Map();
function initialModel(e){
  if(!e||e.id==="codex"||(!e.builtin&&e.kind==="cli"&&!e.modelFlag))return "";
  return e.currentModel||(!e.builtin?e.models[0]:"")||"";
}
function providerName(id){
  return new Map([["opencode-go","OpenCode Go"],["opencode","OpenCode"],["deepseek","DeepSeek"],
    ["openai","OpenAI"],["openai-codex","OpenAI Codex"],["google","Google"],
    ["antigravity","Antigravity"],["api","OpenAI 兼容 API"],["copilot","GitHub Copilot"]]).get(id)||id;
}
function modelSummary(e){
  if(!e?.builtin&&e?.kind==="cli"&&!e.modelFlag)return "引擎默认";
  if(!e?.ready)return "";
  const n=e.models.length,providers=new Set(e.modelProviders).size;
  if(!n)return e.modelCheckedAt?"未找到可用模型":"尚未读取";
  return providers>1?`${providers} 个服务商 · ${n} 个模型`:`${n} 个模型`;
}
function modelIssues(e){
  const items=Object.entries(e?.modelIssues||{});
  const labels={offline:"服务未连接",auth:"访问受限",empty:"未返回对话模型",inactive:"账号暂不可用",
    manual:"已关闭模型发现",unverified:"无法核实模型列表"};
  if(!items.length)return "";
  return `<details id="unlisted"><summary>查看未列出的服务商 (${items.length})</summary><dl>${items.map(([id,status])=>
    `<div><dt translate="no">${esc(providerName(id))}</dt><dd>${labels[status]||labels.unverified}</dd></div>`).join("")}</dl></details>`;
}
function modelFields(person,e,running){
  const acp=e?.kind==="acp",fixed=e?.kind==="cli"&&!e.builtin&&e.source!=="api"&&!e.modelFlag;
  const refresh=e?.builtin||acp||e?.source==="api",canRead=!running&&e?.ready;
  const list=[...new Set(e?.modelProviders||[])];
  const status=fixed?"此引擎未设置模型参数，将使用默认模型。":
    !refresh?"按名称搜索或输入模型 ID，留空使用引擎默认值。":
    e.source==="api"?"输入或从列表中选择模型 ID；点击「刷新列表」可拉取服务商模型。":
    !e?.modelCheckedAt?"展开时查询已配置的服务商，不发送项目内容。":
    e.id==="antigravity"&&e.regionNotice?esc(e.regionNotice):
    e.id==="antigravity"&&(e.modelIssues?.proxy==="offline"||e.modelIssues?.v2rayn==="offline")?"连接失败，请检查「设置 → 网络代理」后刷新。":
    e.id==="codex"?"仅显示当前账号和配置对应的模型。":
    e.id==="hermes"?"按服务商或模型名搜索。保留完整路径，避免切换通道。":
    "按名称搜索或输入模型 ID，留空使用引擎默认值。";
  const last=e?.modelCheckedAt?new Date(e.modelCheckedAt):null;
  const stamp=last?`<small class="model-stamp"><span>上次读取</span> <time datetime="${last.toISOString()}">${last.toTimeString().slice(0,5)}</time></small>`:"";
  const selector=list.length>1?`<select id="modelProvider" aria-label="服务商"><option value="">全部服务商</option>${list.map(k=>option(k,providerName(k)+" ("+e.modelProviders.filter(x=>x===k).length+")","")).join("")}</select>`:"";
  return `<div class="model-label"><label for="memberModel">模型</label>
    <small id="modelCount">${modelSummary(e)}</small>${stamp}<div class="spacer"></div>
    ${refresh?`<button class="inline" data-act="readModels" title="${canRead?"从引擎读取模型列表":"暂停后可读取引擎列表"}" ${canRead?"":"disabled"}>${icon("refresh",15)}${last?"刷新列表":"读取模型"}</button>`:""}</div>
    <div class="provider-model">${selector}<div class="model-box">
      <input id="memberModel" role="combobox" aria-autocomplete="list" aria-controls="modelList"
        aria-expanded="false" aria-describedby="modelHint modelWarning" maxlength="100" autocomplete="off"
        autocapitalize="off" spellcheck="false" ${fixed?"disabled":""}
        placeholder="${person.engine==="hermes"?"选择模型":"引擎默认"}" value="${fixed?"":esc(person.model)}">
      <button id="modelToggle" type="button" tabindex="-1" aria-label="展开模型列表" aria-controls="modelList"
        ${fixed?"disabled":""}>${icon("down",16)}</button>
    </div></div>
    <small id="modelHint" role="status">${status}</small>
    <small id="modelWarning" role="status"></small>
    <small id="modelNotice" role="status"></small>${modelIssues(e)}
    <div id="modelPopup" popover="manual">
      <div id="modelList" role="listbox" aria-label="模型"></div>
      <div class="model-note"><span id="modelMatches" role="status"></span><span>实际可用模型取决于账号</span></div>
    </div>
    ${e?.kind!=="cli"?'<label id="effortField">推理强度<select id="memberEffort"></select><small id="effortWarning"></small></label>':""}`;
}

function setupModelPicker(person,e){
  releaseModelPicker?.();
  const input=$("#memberModel"),toggle=$("#modelToggle"),list=$("#modelList"),popup=$("#modelPopup");
  const effort=$("#memberEffort"),drawer=$("#drawerBody"),counter=$("#modelMatches");
  const scope=new AbortController(),opts={signal:scope.signal};
  const data=(e?.models||[]).map((id,i)=>({id,provider:e.modelProviders[i]}));
  const provider=$("#modelProvider");
  let rows=[];
  function warn(){
    const value=input.value.trim();
    $("#modelWarning").textContent=!e?.builtin||!e?.modelCheckedAt||!value||e.models.includes(value)?"":"当前填写的模型不在本次列表中，请核对后保存。";
  }
  warn();
  let saved=input.value.trim(), selection=-1, choices=[], composing=false;
  const open=()=>input.getAttribute("aria-expanded")==="true";

  function updateEffort(value){
    if(!effort)return;
    const levels=e?.modelEfforts?.[input.value.trim()]||e?.efforts||[];
    const missing=value&&!levels.includes(value);
    const items=missing?[...levels,value]:levels;
    effort.innerHTML=option("","跟随引擎",value)+items.map(key=>option(key,key,value)).join("");
    $("#effortField").hidden=items.length===0;
    $("#effortWarning").textContent=missing?"当前列表未包含已保存的强度，请核对后保存。":"";
  }
  updateEffort(person.effort||"");
  function close(rollback=false){
    if(!open())return;
    if(rollback)input.value=saved;
    else saved=input.value.trim();
    if(popup.matches(":popover-open"))popup.hidePopover();
    input.setAttribute("aria-expanded","false");
    input.removeAttribute("aria-activedescendant");
    toggle.setAttribute("aria-label","展开模型列表");
    updateEffort(effort?.value||"");
    const caption=$(".member-entry.on small");
    if(caption)caption.outerHTML=memberCaption({...person,model:input.value.trim()});
    warn();
    list.replaceChildren();
    rows=[];
    choices=[];selection=-1;
  }
  releaseModelPicker=()=>{scope.abort();close();releaseModelPicker=null};
  if(input.disabled)return;

  function place(){
    const box=input.getBoundingClientRect(),area=drawer.getBoundingClientRect();
    const gap=5,pad=8;
    if(box.bottom<=area.top||box.top>=area.bottom){close();return}
    // Keep the fixed footer clickable even at Windows 150% DPI. In a
    // very short drawer, use the header area before covering any actions.
    const below=Math.min(area.bottom,innerHeight)-box.bottom-gap-pad;
    const inside=box.top-Math.max(0,area.top)-gap-pad;
    const above=Math.max(below,inside)<100?box.top-gap-pad:inside;
    const up=below<226&&above>below;
    const width=Math.min(Math.max(box.width,278),innerWidth-2*pad);
    Object.assign(popup.style,{
      width:width+"px",left:Math.min(Math.max(pad,box.left),innerWidth-width-pad)+"px",
      top:up?"auto":(box.bottom+gap)+"px",bottom:up?(innerHeight-box.top+gap)+"px":"auto",
      maxHeight:Math.max(42,Math.min(358,up?above:below))+"px"
    });
    popup.classList.toggle("short",Math.max(above,below)<145);
  }
  function highlight(index){
    rows[selection]?.classList.remove("active");
    selection=index;
    const row=rows[selection];
    if(!row){input.removeAttribute("aria-activedescendant");return}
    row.classList.add("active");
    input.setAttribute("aria-activedescendant",row.id);
    const top=row.offsetTop;
    if(top<list.scrollTop+32)list.scrollTop=Math.max(0,top-36);
    if(top+row.offsetHeight>list.scrollTop+list.clientHeight)
      list.scrollTop=top+row.offsetHeight-list.clientHeight+4;
  }
  function choose(index){
    const item=choices[index];
    if(!item)return;
    input.value=item.id;
    close();
    input.focus({preventScroll:true});
    input.setSelectionRange(input.value.length,input.value.length);
    input.scrollLeft=0;
    input.dispatchEvent(new Event("change",{bubbles:true}));
  }
  function show(filter=false){
    if(!open()){
      saved=filter?saved:input.value.trim();
      input.dataset.previous=saved;
      popup.showPopover();
      input.setAttribute("aria-expanded","true");
      toggle.setAttribute("aria-label","收起模型列表");
    }
    const query=filter?input.value.trim().toLowerCase():"";
    const parts=query.split(/\s+/).filter(Boolean);
    const selected=input.value.trim();
    const groups=new Map();
    for(const m of data){
      if(provider?.value&&provider.value!==m.provider)continue;
      const search=(providerName(m.provider)+" "+m.id).toLowerCase();
      if(parts.some(token=>!search.includes(token)))continue;
      if(!groups.has(m.provider))groups.set(m.provider,[]);
      groups.get(m.provider).push(m);
    }
    // Keep the current group together. A saved or typed value never
    // becomes an extra option, even when the engine returned nothing.
    const preferred=data.find(m=>m.id===saved)?.provider;
    const sections=[...groups].sort(([a],[b])=>Number(b===preferred)-Number(a===preferred));
    choices=[];selection=-1;
    const html=sections.map(([source,items],g)=>{
      const heading="model-provider-"+g;
      const rank=({id})=>id===selected?0:id===e.currentModel?1:query&&id.toLowerCase().startsWith(query)?2:3;
      items.sort((a,b)=>rank(a)-rank(b));
      return `<div role="group" aria-labelledby="${heading}"><div class="picker-provider" id="${heading}"><b translate="no">${esc(providerName(source))}</b><span>${items.length}</span></div>${items.map(item=>{
        const i=choices.push(item)-1;
        return `<div id="model-item-${i}" role="option" class="picker-row" data-idx="${i}" aria-selected="${item.id===selected}">
          ${icon("check",15)}<span translate="no">${esc(item.id)}</span>${item.id===e.currentModel?"<small>引擎配置</small>":""}</div>`;
      }).join("")}</div>`;
    }).join("");
    const busy=pendingModels.has(person.engine);
    const missing=busy?"正在读取模型…":query?"没有匹配的模型":e?.modelCheckedAt?"未找到可用模型":"尚未读取";
    list.innerHTML=html||`<div class="model-empty" role="presentation">${missing}</div>`;
    rows=[...list.querySelectorAll(".picker-row")];
    counter.textContent=query?`${choices.length} 个匹配项`:"↑ ↓ 选择，Enter 确认";
    list.scrollTop=0;
    place();
    const current=choices.findIndex(m=>m.id===selected);
    highlight(current<0&&choices.length?0:current);
    if(!busy&&e?.builtin&&!e.modelCheckedAt&&e.ready&&canProbe())refreshModels(true).catch(err=>toast(err.message,true));
  }
  function activate(){
    input.focus({preventScroll:true});
    input.select();
    show();
  }
  provider?.addEventListener("change",activate,opts);
  toggle.addEventListener("pointerdown",ev=>ev.preventDefault(),opts);
  toggle.addEventListener("click",()=>open()?close():activate(),opts);
  input.addEventListener("click",()=>{if(!open())activate()},opts);
  input.addEventListener("focus",()=>{saved=input.value.trim()},opts);
  input.addEventListener("compositionstart",()=>{composing=true},opts);
  input.addEventListener("compositionend",()=>{composing=false;if(ui.activeElement===input)show(true)},opts);
  input.addEventListener("input",ev=>{if(!composing&&!ev.isComposing)show(true)},opts);
  input.addEventListener("keydown",ev=>{
    if(composing||ev.isComposing||ev.keyCode===229)return;
    const key=ev.key;
    if(key==="ArrowDown"||key==="ArrowUp"){
      ev.preventDefault();
      if(!open()){show();if(selection<0&&choices.length)highlight(key==="ArrowDown"?0:choices.length-1);return}
      if(choices.length)highlight(selection<0?(key==="ArrowDown"?0:choices.length-1):
        (selection+(key==="ArrowDown"?1:-1)+choices.length)%choices.length);
    }else if(open()&&key==="Escape"){
      ev.preventDefault();ev.stopPropagation();close(true);
    }else if(open()&&key==="Enter"){
      ev.preventDefault();ev.stopPropagation();
      if(selection<0)close();else choose(selection);
    }else if(open()&&key==="Tab")close();
  },opts);
  list.addEventListener("pointerdown",ev=>{if(ev.target.closest(".picker-row"))ev.preventDefault()},opts);
  list.addEventListener("click",ev=>{
    const item=ev.target.closest(".picker-row");
    if(item)choose(Number(item.dataset.idx));
  },opts);
  function outside(ev){
    if(open()&&!popup.contains(ev.target)&&!input.parentElement.contains(ev.target))close();
  }
  ui.addEventListener("pointerdown",outside,{capture:true,...opts});
  ui.addEventListener("focusin",outside,opts);
  const observer=new ResizeObserver(()=>{if(open())place()});
  observer.observe(drawer);observer.observe(input);
  scope.signal.addEventListener("abort",()=>observer.disconnect(),{once:true});
  window.addEventListener("resize",()=>{if(open())place()},opts);
  drawer.addEventListener("scroll",()=>{if(open())place()},{passive:true,...opts});
  if(pendingModels.has(person.engine))refreshModels(true).catch(err=>toast(err.message,true));
  return (previous,typing)=>{saved=previous;show(typing)};
}

function canProbe(){return !["running","applying"].includes(state.status)}
async function refreshModels(expand=false){
  const person=editTeam.members[editIndex],key=person.engine,container=$("#modelFields");
  let request=pendingModels.get(key);
  if(!request){
    request=command("probe",{engine:key});
    pendingModels.set(key,request);
  }
  const button=container.querySelector("[data-act=readModels]");
  if(button)button.disabled=true;
  $("#modelNotice").textContent="正在读取模型…";
  const field=$("#memberModel");
  if(field.getAttribute("aria-expanded")==="true"){
    const empty=$("#modelList .model-empty");
    if(empty)empty.textContent="正在读取模型…";
  }
  try{await request}finally{
    if(request===pendingModels.get(key))pendingModels.delete(key);
    if(button?.isConnected){
      button.disabled=!canProbe();
      $("#modelNotice").textContent="";
    }
  }
  if(!container.isConnected||editTeam?.members[editIndex]!==person||key!==person.engine)return;
  // Replace only this member's controls, keeping draft text, focus and search.
  const active=field===ui.activeElement;
  const opened=field.getAttribute("aria-expanded")==="true";
  const typing=field.value.trim()!==person.model;
  const range=[field.selectionStart,field.selectionEnd];
  const last=field.dataset.previous??person.model;
  const selected=$("#modelProvider")?.value;
  captureMember();
  const e=state.engines[key];
  releaseModelPicker?.();
  container.innerHTML=modelFields(person,e,!canProbe());
  if(selected&&e.modelProviders.includes(selected)&&$("#modelProvider"))$("#modelProvider").value=selected;
  const restore=setupModelPicker(person,e);
  if(!expand&&!e.regionNotice)$("#modelNotice").textContent=e.models.length?`已读取 ${e.models.length} 个模型`:"未找到可用模型";
  if(active||!expand){
    const current=$("#memberModel");
    current.focus({preventScroll:true});
    current.setSelectionRange(...range);
    if(opened)restore?.(last,typing);
  }
}
