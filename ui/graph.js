let zoom=1, dragX=0, dragY=0, fit=1, drag=null, shape="", graphLayout;
const statusNames={idle:"准备就绪",running:"开发中",waiting:"待确认",review:"待验收",applying:"写入中",done:"已验收",error:"需处理",paused:"已暂停",archived:"已归档",interrupted:"写入中断"};
const turnNames={queued:"已排队",dispatching:"正在派发",starting:"启动中",running:"执行中",completed:"已回复",failed:"失败",cancelled:"已暂停"};
const kindNames={resource:"使用资源",resourceReceipt:"使用记录",lookupStop:"归纳结果",research:"补充依据",inquire:"追问",response:"回复",compare:"请求对比",comparison:"方案对比",revise:"修改意见",describe:"图片识别",attachment:"查看附件",interim:"阶段结果",tested:"本机测试",request:"需求",plan:"计划",assign:"分派",consult:"提议",reply:"答复",conflict:"方案分歧",ask:"方案待确认",clarify:"确认需求",
  decision:"确认方案",resolve:"同步结论",ack:"确认",complete:"完成分工",progress:"保存草稿",finish:"交付",accepted:"验收",note:"补充",read:"读取文件",list:"查看目录",search:"搜索代码",
  handoff:"交接",review:"审查",feedback:"反馈",revision:"回复反馈",reviewed:"审查结论"};
const hoursMinutes=new Intl.DateTimeFormat("zh-CN",{hour12:false,hour:"2-digit",minute:"2-digit"});
const timeLabel=t=>hoursMinutes.format(t);
function markTime(ms){
  const s=Math.max(0,Math.floor(ms/1000));
  return s<60?s+"s":Math.floor(s/60)+"m "+String(s%60).padStart(2,"0")+"s";
}
function label(key){return state?.roles[key]?.name||({you:"你",team:"团队",project:"项目文件"})[key]||"工作台"}
function engineName(p){return state?.engines[p.engine]?.label||p.engine}
function modelName(p,t){return t?.observed||p.model||(p.engine==="hermes"?"待选模型":"引擎默认")}
function badge(status,copy){return `<span class="badge ${status}"><i></i>${esc(copy)}</span>`}
function openQuestion(s){
  return !!s?.gate&&(s.gateReady??s.status==="waiting");
}
function gateCount(s){return openQuestion(s)?s.pendingGates?.length||1:0}
function blockedByGate(j){
  return !!j&&(j.held||state.pendingGates?.some(g=>g.key&&j.blockedBy?.includes(g.key)));
}
function roleInfo(p){
  const rows=state.turns.filter(t=>t.role===p.id), last=generationRows(rows).at(-1);
  const next=state.queue.find(j=>j.role===p.id);
  const live=last&&!last.end&&state.status==="running";
  let tone="", note="待命";
  if(live){tone="running";note=turnNames[last.status]||"执行中"}
  else if(openQuestion(state)&&(p.id===state.lead||state.gate?.participants?.includes(p.id)||state.pendingGates?.some(g=>g.participants.includes(p.id)))){tone="waiting";note="待确认"}
  else if(state.status==="error"&&last?.status==="failed"){tone="error";note="需处理"}
  else if(["error","paused"].includes(state.status)&&next){tone="waiting";note="已暂停"}
  else if(next){tone="queued";note=blockedByGate(next)?"等待确认结果":next.blockedBy?.length?"等待前置任务":"待执行"}
  else if(state.status==="review"&&p.id===state.lead){tone="review";note="待验收"}
  else if(last&&last.status==="completed"){
    const waiting=state.queue.some(j=>j.source===p.id&&["consult","reviseDraft"].includes(j.kind));
    tone=waiting?"queued":"done";
    note=state.status==="done"?"已验收":waiting?"等待答复":last.action==="complete"?"已完成":
      last.action==="revision"&&last.paths?.length?"已修正":"已回复";
  }
  return {rows,last,live,next,tone,note};
}
function node(p,box){
  const {last,next,live,tone,note}=roleInfo(p), lead=state.lead===p.id;
  const model=modelName(p,last), engine=engineName(p);
  const tagline=engine===p.name?model:engine+" · "+model;
  const status=lead?`<span class="chief-tag">${icon("crown",13)}负责人</span>`:
    tone==="done"?`<span class="node-check" title="${esc(note)}">${icon("check",15)}</span>`:badge(tone,note);
  const fallback=live?last.title:
    tone==="waiting"&&openQuestion(state)?(lead?"汇总方案":"等待结论"):
    next&&state.status==="running"?next.title:
    last?kindNames[last.action]||last.title:p.skill||"按需分派";
  const caption=graphWorkCaption(p,last,next,live,fallback);
  const timer=live?`<time data-start="${Number(last.start)}">${markTime(Date.now()-last.start)}</time>`:"";
  const full=[p.name,tagline,last?.effort||p.effort||"",displayLanguage.text(note),p.skill].filter(Boolean).join(" · ");
  return `<button data-act="focus" data-role="${p.id}" aria-pressed="${p.id===member}" class="node ${tone} ${lead?"chief":""} ${member===p.id?"chosen":""}"
       style="left:${box.x}px;top:${box.y}px;width:${box.w}px;height:${box.h}px" title="${esc(full)}">
      <span class="node-head">${avatar(p,lead?30:26)}<strong>${esc(p.name)}</strong>${status}</span>
      <span class="node-tail"><small ${caption!==fallback?'translate="no"':""} title="${esc(caption)}">${esc(caption)}</small>${timer}</span>
      ${lead?'<span class="port outbound"></span>':'<span class="port inbound"></span>'}</button>`;
}
function paintGraph(reset=false){
  const canvas=$("#canvas");
  if(!state||!canvas||canvas.clientWidth<20||canvas.clientHeight<20)return;
  const W=canvas.clientWidth,H=canvas.clientHeight;
  const lead=state.roles[state.lead], rest=state.team.members.filter(p=>p.id!==state.lead);
  const total=rest.length, dense=total>4;
  const compact=dense||total>0&&(W<(total===4?740:total===3?586:470)||H<320);
  const portrait=compact&&!dense&&W<514&&H>=360;
  // The fit scale follows the viewport. A divider drag should keep the
  // user's additional zoom and pan, just like a new message does.
  const id=[targetKey(state),state.lead,total].join("-");
  if(reset||shape!==id){zoom=1;dragX=dragY=0;shape=id}
  refreshLinks();
  const world=$("#world"), boxes=new Map();
  const focused=ui.activeElement?.closest("#world button");
  let gw,gh,edges="",nodes="",tags="";
  function card(person,x,y,w,h,row=0){
    const box={x,y,w,h,row,cx:x+w/2,cy:y+h/2,right:x+w,bottom:y+h};
    boxes.set(person.id,box);
    nodes+=node(person,box);
    return box;
  }
  // Historical input references are not direct conversations. Reveal them
  // when inspecting the full list, the pair or the member involved.
  function visible(p){
    return !p.indirect||linkSelection==="all"||linkSelection===p.key||p.a===member||p.b===member;
  }
  // Every visible route has a wide pointer target and a keyboard button.
  function connect(a,b,d,x,y,axis,style=""){
    const key=linkKey(a,b), p=links.get(key);
    if(!p){
      if(!state.id)edges+=`<path class="edge idle" d="${d}"/>`;
      return;
    }
    if(!visible(p))return;
    const title=esc(linkTitle(p)), selected=linkSelection===key;
    const quiet=p.lead&&!selected&&!p.active&&!p.waiting&&["complete","assign"].includes(p.highlight.kind);
    const direction=p.highlight.from===a?axis:(axis+180)%360;
    const attrs=`data-pair="${esc(key)}" data-link="${esc(a)}" data-peer="${esc(b)}"`;
    const cls=`tone-${p.tone}${quiet?" quiet":""}${p.active?" active":""}${p.last.from===b?" reverse":""}${selected?" selected":""}`;
    edges+=`<g class="link-line ${cls}" ${attrs}>
      <path class="edge" d="${d}"/><path class="hit" d="${d}"><title>${title}</title></path>
    </g>`;
    tags+=`<button class="${p.lead?"route-tag":"wire-tag"} link-tag ${cls} ${style==="short"||dense?"short":"wide"}" data-act="link" ${attrs}
      aria-controls="linkDetails" aria-pressed="${selected}" aria-label="${title}" title="${title}"
      style="left:${x}px;top:${y}px">${tagContent(p,direction,style==="short"||dense,quiet)}</button>`;
  }
  if(!lead){
    gw=300;gh=150;nodes='<p class="noengine">请先配置可用引擎与团队。</p>';
  }else if(dense){
    // Keep positions stable in larger teams. Each row owns a clear routing
    // lane. An open pair takes priority, then live links and recent activity.
    const team=[lead,...rest];
    const w=190,h=92,dx=w+16,dy=h+55;
    const ratio=n=>Math.min((W-8)/(n*dx+30),(H-54)/(12+Math.ceil(team.length/n)*dy));
    const cols=[2,3,4,5].filter(n=>n<=team.length).sort((a,b)=>ratio(b)-ratio(a))[0];
    gw=cols*dx+30;gh=12+Math.ceil(team.length/cols)*dy;
    team.forEach((p,i)=>card(p,12+(i%cols)*dx,12+Math.floor(i/cols)*dy,w,h,Math.floor(i/cols)));
    const occupied=[],rail=gw-13;
    const busy=([lane,lo,hi])=>occupied.some(([row,a,b])=>lane===row&&lo<=b&&hi>=a);
    for(const p of currentLinks(true)){
      const a=boxes.get(p.a), b=boxes.get(p.b), across=a.row!==b.row;
      const lanes=across?[[a.row,a.cx,rail],[b.row,b.cx,rail],[-1,Math.min(a.row,b.row),Math.max(a.row,b.row)]]:
        [[a.row,Math.min(a.cx,b.cx),Math.max(a.cx,b.cx)]];
      if(lanes.some(busy))continue;
      occupied.push(...lanes);
      const sy=a.bottom+26,ey=b.bottom+26;
      const sx=a.cx,ex=b.cx;
      if(!across){
        connect(p.a,p.b,`M${sx} ${a.bottom} v14 q0 12 ${ex>sx?12:-12} 12 H${ex+(ex>sx?-12:12)} Q${ex} ${sy} ${ex} ${sy-12} V${b.bottom}`,(sx+ex)/2,sy,ex>sx?0:180);
      }else{
        const side=rail, first=sx<=ex;
        const sign=Math.sign(ey-sy);
        const d=`M${sx} ${a.bottom} v16 q0 10 10 10 H${side-10} q10 0 10 ${sign*10} V${ey-sign*10} q0 ${sign*10} -10 ${sign*10} H${ex+10} q-10 0 -10 -10 V${b.bottom}`;
        connect(p.a,p.b,d,(Math.min(sx,ex)+side)/2,first?sy:ey,first?0:180);
      }
    }
  }else{
    // Assignments go above the cards. Lateral routes use independent lanes
    // below them (to the right when narrow), including one long route.
    const w=compact?180:216,h=portrait?86:compact?90:108,step=portrait?h+12:compact?h+20:w+24;
    const hasPeers=[...links.values()].some(p=>!p.lead&&visible(p));
    const extra=hasPeers||state.id&&total>1;
    gw=compact?2*w+132+(extra?110:0):Math.max(310,step*total+12);
    gh=compact?Math.max(180,total*step+6):total?306+(hasPeers?(total>=3?88:55):0):118;
    if(portrait){gw=w+120+(extra?110:0);gh=(total+1)*step+10}
    const top=portrait?card(lead,119,6,w,96):compact?card(lead,10,gh/2-51,w,102):card(lead,gw/2-128,10,256,93);
    rest.forEach((p,i)=>{
      const b=portrait?card(p,top.x,16+(i+1)*step,w,h):
        compact?card(p,gw-(extra?110:0)-w-10,(gh-(total-1)*step-h)/2+i*step,w,h):
        card(p,(gw-(total-1)*step-w)/2+i*step,186,w,h);
      if(portrait){
        const x=9+(total-1-i)*12, y=top.cy+(total-1-2*i)*10;
        const d=`M${top.x} ${y} H${x+10} q-10 0 -10 10 V${b.cy-10} q0 10 10 10 H${b.x}`;
        connect(lead.id,p.id,d,70,b.cy,0,"short");
      }else if(compact){
        const mid=(top.right+b.x)/2;
        const d=`M${top.right} ${top.cy} C${top.right+24} ${top.cy} ${top.right+12} ${b.cy} ${top.right+38} ${b.cy} H${b.x}`;
        connect(lead.id,p.id,d,mid+9,b.cy,0,"short");
      }else{
        const bend=top.bottom+33;
        const d=`M${top.cx} ${top.bottom} C${top.cx} ${bend} ${b.cx} ${top.bottom+6} ${b.cx} ${bend} V${b.y}`;
        connect(lead.id,p.id,d,b.cx,b.y-36,90);
      }
    });
    // Distant pairs would occupy the same outer lane. Pin the selected
    // discussion, otherwise prefer a current request over historical traffic.
    const position=id=>rest.findIndex(m=>m.id===id);
    const outer=currentLinks(true).find(p=>!p.lead&&visible(p)&&Math.abs(position(p.a)-position(p.b))>1);
    for(let i=0;i<total;i++)for(let j=i+1;j<total;j++){
      const a=rest[i].id,b=rest[j].id;
      if(!links.has(linkKey(a,b)))continue;
      const left=boxes.get(a), right=boxes.get(b), far=j-i>1;
      if(far&&outer?.key!==linkKey(a,b))continue;
      if(compact){
        const x=left.right+(far?85:34), start=left.cy+(far?-16:16), end=right.cy+(far?16:-16);
        const d=`M${left.right} ${start} H${x-10} q10 0 10 10 V${end-10} q0 10 -10 10 H${right.right}`;
        const tagY=(start+end)/2+(j-i===3?step/2:0);
        connect(a,b,d,left.right+(far?64:50),tagY,90,"short");
      }else{
        const y=left.bottom+(far?72:32), start=left.cx+(far?-33:33), end=right.cx+(far?33:-33);
        const d=`M${start} ${left.bottom} V${y-12} q0 12 12 12 H${end-12} q12 0 12 -12 V${right.bottom}`;
        connect(a,b,d,(start+end)/2,y,0);
      }
    }
  }
  world.classList.toggle("compact",compact);
  world.classList.toggle("portrait",portrait);
  world.classList.toggle("dense",dense);
  // Reserve the bottom toolbar independently of the transform and device scale.
  const space=Math.max(100,H-50);
  graphLayout={W,H:space,gw,gh};
  fit=Math.max(dense ? .30 : .46,Math.min(1,(W-8)/gw,(space-4)/gh));
  world.innerHTML=`<svg class="edges" viewBox="0 0 ${gw} ${gh}" width="${gw}" height="${gh}" aria-hidden="true">${edges}</svg>`+nodes+tags;
  if(focused){
    const {role,pair}=focused.dataset;
    const target=role?world.querySelector(`[data-role="${role}"]`):world.querySelector(`button[data-pair="${pair}"]`);
    (target||$("#canvasHint")).focus({preventScroll:true});
  }
  moveGraph();
}
function moveGraph(){
  if(!graphLayout)return;
  const {W,H,gw,gh}=graphLayout,k=fit*zoom;
  const mx=Math.max(W/4,gw*k/2-W/5),my=Math.max(H/4,gh*k/2-H/5);
  dragX=Math.max(-mx,Math.min(mx,dragX));dragY=Math.max(-my,Math.min(my,dragY));
  const world=$("#world");
  world.style.width=gw+"px";world.style.height=gh+"px";
  const dpr=window.devicePixelRatio||1, snap=x=>Math.round(x*dpr)/dpr;
  const x=snap((W-gw*k)/2+dragX),y=snap((H-gh*k)/2+dragY);
  world.style.transform=`translate(${x}px,${y}px)`+(k===1?"":` scale(${k})`);
  $("#zoom").textContent=Math.round(k*100)+"%";
}
function scaleGraph(amount){
  zoom=Math.min(3.2,Math.max(.54,zoom*amount));moveGraph();
}
function wireGraph(){
  const canvas=$("#canvas");
  new ResizeObserver(()=>paintGraph()).observe(canvas);
  function showLinks(e){
    const target=e.target.closest("[data-pair],.node"), pair=target?.dataset.pair, key=target?.dataset.role;
    const near=new Set(key?[key]:[]);
    for(const line of canvas.querySelectorAll("[data-pair]")){
      const {link,peer}=line.dataset;
      const on=pair?line.dataset.pair===pair:!key||key===link||key===peer;
      line.classList.toggle("faint",!on&&!line.matches(".active,.selected"));
      line.classList.toggle("emphasis",!!pair&&on);
      if(on){near.add(link);near.add(peer)}
    }
    for(const b of canvas.querySelectorAll(".node"))b.classList.toggle("connected",!!pair&&near.has(b.dataset.role));
  }
  canvas.addEventListener("pointerover",showLinks);
  canvas.addEventListener("focusin",showLinks);
  canvas.addEventListener("click",e=>{
    const line=e.target.closest(".link-line");
    if(line)selectLink(line.dataset.pair);
  });
  for(const type of ["pointerleave","focusout"])canvas.addEventListener(type,()=>{
    canvas.querySelectorAll(".faint,.emphasis,.connected").forEach(el=>el.classList.remove("faint","emphasis","connected"));
  });
  canvas.addEventListener("wheel",e=>{
    // A very short window must still allow scrolling to the details below.
    if(e.ctrlKey||e.metaKey||canvas.parentElement.classList.contains("short"))return;
    e.preventDefault();scaleGraph(e.deltaY<0?1.10:1/1.10);
  },{passive:false});
  canvas.addEventListener("pointerdown",e=>{
    if(e.target.closest("button,.link-line")||e.button!==0)return;
    drag={x:e.clientX-dragX,y:e.clientY-dragY};canvas.setPointerCapture(e.pointerId);canvas.classList.add("drag");
  });
  canvas.addEventListener("pointermove",e=>{
    if(drag){dragX=e.clientX-drag.x;dragY=e.clientY-drag.y;moveGraph()}
  });
  canvas.addEventListener("lostpointercapture",()=>{drag=null;canvas.classList.remove("drag")});
  canvas.addEventListener("keydown",e=>{
    if(e.target!==canvas)return;
    const dx=({ArrowLeft:30,ArrowRight:-30})[e.key],dy=({ArrowUp:30,ArrowDown:-30})[e.key];
    if(dx||dy){dragX+=dx||0;dragY+=dy||0;e.preventDefault();moveGraph()}
  });
}
