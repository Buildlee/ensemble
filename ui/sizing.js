// One preference per divider. A small window can limit the displayed size
// without overwriting the user's choice for a larger window.
function installPaneSizes(){
  const main=$("main"), layout=$(".layout"), map=$("#mapPane"), dock=$("#compose");
  const input=$("#prompt"), chat=$("#conversation"), stream=$("#stream");
  const mobile=matchMedia("(max-width:900px)");
  let drag=null, frame=0, natural=43, measuredWidth=-1, measuredText;

  function divider(selector,key,blank){
    const handle=$(selector), horizontal=handle.getAttribute("aria-orientation")==="horizontal";
    const p={handle,key,preferred:Number(pref(key))||0,now:0,min:0,max:0,
      axis:horizontal?"clientY":"clientX",sign:key==="railWidth"?1:-1};
    const hint=!horizontal?"左右拖动调整宽度，双击恢复默认":
      key==="promptHeight"?"上下拖动调整高度，双击恢复自动高度":"上下拖动调整高度，双击恢复默认";
    const targets=blank?[handle,$(blank)]:[handle];
    for(const area of targets){
      area.title=hint;
      area.addEventListener("pointerdown",e=>{
        if(drag||e.button!==0||!e.isPrimary||p.max<=p.min)return;
        e.preventDefault(); // Keep the current editor, selection and IME intact.
        area.setPointerCapture(e.pointerId);
        drag={p,area,id:e.pointerId,origin:e[p.axis],start:p.now,previous:p.preferred,
          expanded:map.classList.contains("has-details"),moved:false};
        handle.classList.add("moving");
        document.body.dataset.resizing=horizontal?"row":"column";
      });
      area.addEventListener("pointermove",e=>{
        if(drag?.p!==p||drag.id!==e.pointerId)return;
        const delta=e[p.axis]-drag.origin;
        if(!drag.moved&&Math.abs(delta)<2)return;
        drag.moved=true;
        drag.value=drag.start+delta*p.sign*(p===split?100/layout.clientWidth:1);
        schedule();
      });
      area.addEventListener("pointerup",e=>{if(drag?.id===e.pointerId)finish(true)});
      for(const name of ["pointercancel","lostpointercapture"])
        area.addEventListener(name,e=>{if(drag?.id===e.pointerId)finish(false)});
      area.addEventListener("dblclick",e=>{e.preventDefault();reset(p)});
    }
    handle.addEventListener("keydown",e=>{
      if(drag||e.altKey||e.ctrlKey||e.metaKey)return;
      const arrows=horizontal?["ArrowUp","ArrowDown"]:["ArrowLeft","ArrowRight"];
      if(e.key==="Enter"){e.preventDefault();reset(p);return}
      if(!arrows.includes(e.key)&&e.key!=="Home"&&e.key!=="End")return;
      e.preventDefault();
      const step=(e.shiftKey?4:1)*(p===split?2:12);
      const value=e.key==="Home"?p.min:e.key==="End"?p.max:
        p.now+(e.key===arrows[0]?-1:1)*p.sign*step;
      adjust(p,p===details&&pathMode&&value<p.now&&p.now<=p.minimum?p.min:value);
      render();
      pref(p.key,p.preferred);
    });
    return p;
  }

  const rail=divider("#railSplit","railWidth"), split=divider("#split","split");
  const details=divider("#bottomSplit","detailsHeight",".bottomtabs>.spacer");
  const log=divider("#linkSplit","linksHeight",".links-head>.spacer");
  const promptSize=divider("#promptSplit","promptHeight","#leadLine>.spacer");

  function expandDetails(open){
    if(map.classList.contains("has-details")===open)return;
    map.classList.toggle("has-details",open);
    paintBottom();
  }
  function adjust(p,value){
    const rounded=p===split?Math.round(value*100)/100:Math.round(value);
    const n=Math.max(p.min,Math.min(p.max,rounded));
    if(p===details&&pathMode){
      const open=n>p.min;
      expandDetails(open);
      if(!open)return;
    }
    p.preferred=n;
  }
  function reset(p){
    p.preferred=0;
    pref(p.key,"");
    if(p===promptSize)measuredWidth=-1;
    render();
  }
  function finish(save){
    if(!drag)return;
    const {p,area,id,moved,expanded,previous}=drag;
    if(moved&&save)adjust(p,drag.value);
    drag=null;
    p.handle.classList.remove("moving");
    delete document.body.dataset.resizing;
    if(area.hasPointerCapture(id))area.releasePointerCapture(id);
    if(!moved)return;
    if(save)pref(p.key,p.preferred);
    else{
      p.preferred=previous;
      if(p===details&&pathMode)expandDetails(expanded);
      measuredWidth=-1;
    }
    render();
  }

  function size(p,min,max,requested){
    max=Math.max(min,max);
    const n=Math.max(min,Math.min(max,requested));
    if(p.min===min&&p.max===max&&p.now===n)return n;
    p.min=min;p.max=max;p.now=n;
    const h=p.handle;
    h.setAttribute("aria-valuemin",Math.round(min));
    h.setAttribute("aria-valuemax",Math.round(p.max));
    h.setAttribute("aria-valuenow",Math.round(n));
    h.setAttribute("aria-valuetext",Math.round(n)+(p===split?"%":" px"));
    h.hidden=p.max<=min;
    return n;
  }

  function fitPrompt(available,compact){
    const inline=getComputedStyle(input.parentElement).display==="grid";
    const min=inline?34:23;
    // Measure wrapped text only when content or line width changes. Never
    // resize an editor to zero while dragging it or during a live update.
    if(!promptSize.preferred&&(measuredWidth!==input.clientWidth||measuredText!==input.value)){
      measuredWidth=input.clientWidth;
      measuredText=input.value;
      input.rows=inline?1:2;
      input.style.height="auto";
      natural=Math.max(inline?min:43,input.scrollHeight+1);
    }
    const fixed=dock.offsetHeight-input.offsetHeight;
    const keep=compact?360:
      $(".chat-head").offsetHeight+$("#filterNote").offsetHeight+
      Math.min(180,Math.max(40,Math.ceil(available*.23)));
    const limit=available-keep-fixed;
    const auto=Math.min(natural,Math.floor(available*.30),252);
    const height=size(promptSize,min,limit,promptSize.preferred||auto);
    input.style.height=height+"px";
    main.style.setProperty("--dock-height",dock.offsetHeight+"px");
  }

  function fitDetails(p,panel,bar,space){
    if(!panel.offsetWidth)return;
    const closed=bar.offsetHeight+1, minimum=closed+44;
    const path=p===details&&pathMode;
    const collapsed=path&&!map.classList.contains("has-details");
    const reserve=path?Math.min(180,Math.max(96,Math.ceil(space*.40))):Math.min(264,Math.max(210,Math.ceil(space*.55)));
    const limit=Math.max(minimum,space-reserve);
    const auto=innerHeight<=690?136:Math.max(160,Math.min(290,Math.round(map.clientHeight*.28)));
    p.minimum=minimum;
    const requested=collapsed?closed:Math.max(minimum,p.preferred||auto);
    const height=size(p,path?closed:minimum,limit,requested);
    panel.style.flexBasis=collapsed?"":height+"px";
  }

  function render(){
    const stay=follow&&stream.clientHeight>0;
    const oldHeight=stream.clientHeight;
    if(!railMedia.matches)host.style.setProperty("--rail",size(rail,180,Math.min(480,innerWidth-910),rail.preferred||223)+"px");
    if(!mobile.matches){
      const min=Math.max(30,Math.ceil(35600/layout.clientWidth));
      const max=Math.min(65,Math.floor(100-37800/layout.clientWidth));
      main.style.setProperty("--chat",size(split,min,max,split.preferred||42)+"%");
    }
    const compact=mobile.matches&&!main.classList.contains("show-chat");
    const available=layout.clientHeight-$(".mobile-tabs").offsetHeight;
    if(chat.offsetWidth)fitPrompt(available,compact);
    const space=available-$(".map-head").offsetHeight-(compact?dock.offsetHeight:0);
    fitDetails(details,$("#bottom"),$(".bottomtabs"),space);
    fitDetails(log,$("#linkDetails"),$(".links-head"),space);
    const short=map.scrollHeight>map.clientHeight+1;
    map.classList.toggle("short",short);
    if(short&&ui.activeElement===$("#linkLog"))map.scrollTop=map.scrollHeight;
    if(stay&&oldHeight!==stream.clientHeight&&stream.clientHeight)scrollLatest(true);
  }
  function schedule(){
    if(frame)return;
    frame=requestAnimationFrame(()=>{
      frame=0;
      if(drag?.moved)adjust(drag.p,drag.value);
      render();
    });
  }

  ui.addEventListener("keydown",e=>{
    if(e.key==="Escape"&&drag){e.preventDefault();e.stopPropagation();finish(false)}
  },true);
  window.addEventListener("blur",()=>finish(false));
  window.addEventListener("resize",()=>{measuredWidth=-1;schedule()});
  const observer=new ResizeObserver(schedule);
  for(const area of [layout,map,chat,dock,$("#filterNote"),$("#bottom"),$("#linkDetails")])observer.observe(area);
  render();
  return {refreshPrompt:schedule};
}
