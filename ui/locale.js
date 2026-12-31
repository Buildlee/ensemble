// Translate known interface strings, not whole HTML. The source of a live
// text node is kept separately, so switching back is lossless and doesn't
// remount a form or update its value, selection, history or session data.
function installLanguage(){

  let language=pref("language")==="en"?"en":"zh-CN";
  const listeners=new Set(), originals=new WeakMap();
  const attributes=["title","aria-label","placeholder","aria-description","aria-valuetext","alt"];
  const skip='script,style,svg,pre,code,kbd,samp,[translate="no"],[contenteditable],.monaco-editor,.xterm';
  const projectData=[
    '.bubble,.touched,#memberEngine option:not(:disabled),.path,.code-line,.full-message',
    '.full-receipt span,.route-jobs>p,.route-jobs>div>span,.transcript>article>p,.node-head strong',
    '.step.job>span:last-child,.step[data-role]>b,.step[data-role]>span:last-child,.member-entry b',
    '.engineLine b,.list-entry b,.list-entry small,.detail-head>b,.file-label,.attachment-name,.mat-name',
    '.chat-title small,.chat-title b,#branch>span,#project span,#template option:not([value=""])',
    '#address,.digest .meta b,.digest-line p',
    '[data-step^="e"] .route-desc,[data-step^="e"] .route-body details>summary,.options [data-option]',
    '.step-options [data-option],.decision>p,.decision-title strong,.comparison>p,.impact>b',
    '.impact>div>span:last-child,[data-step="gate"] .route-head strong,.preview-code',
    '.node-model .engine-name,.person-label[data-role],#memberName,#recentProjects span'
  ].join(",");
  const defaultSkills=new Set(["需求分析、架构与验收标准","代码实现、调试和测试","界面与交互设计、实现","代码审查、质量与边界问题","代码审查、质量与风险"]);
  const patterns=(catalog)=>Object.entries(catalog)
    .filter(([key])=>key.startsWith("~"))
    .map(([key,value])=>[new RegExp("^(?:"+key.slice(1)+")$","u"),value]);
  const studioPatterns=patterns(studioEN);

  function translate(source){
    if(!source||source.length>1400||!source.trim()||language!=="en")return source;
    const key=source.trim();
    const dict=studioEN;
    let output=Object.hasOwn(dict,key)?dict[key]:undefined;
    if(output===undefined){
      for(const [regex,result] of studioPatterns){
        if(regex.test(key)){output=key.replace(regex,result);break}
      }
    }
    if(!output)return source;
    output=output.replace(/\b1 (files|input files|additions|deletions)\b/g,(_,plural)=>"1 "+plural.slice(0,-1));
    return source.slice(0,source.indexOf(key))+output+source.slice(source.indexOf(key)+key.length);
  }
  function localize(node,attr){
    const text=attr==="";
    const value=text?node.data:node.getAttribute(attr);
    if(!value)return;
    const old=originals.get(node)?.[attr];
    const source=old?.shown===value?old.source:value;
    // User-edited responsibilities, names and model identifiers can also be
    // valid command labels. Only localize the bundled role descriptions.
    if(text&&node.parentElement.matches(".node-tail small")){
      const role=node.parentElement.closest("[data-role]")?.dataset.role;
      if(source===state?.roles?.[role]?.skill&&!defaultSkills.has(source))return;
    }
    let shown=translate(source);
    if(language==="en"&&attr==="title"&&node.matches(".node,.chat-title")){
      shown=source.split(" · ").map((part,i)=>i&&(defaultSkills.has(part)||part==="引擎默认"||part==="待选模型"||
        (node.matches(".chat-title")&&part==="负责人"))?translate(part):part).join(" · ");
    }
    if(language==="en"&&text&&node.parentElement.classList.contains("route-desc")&&source.startsWith("确认后，"))shown=shown.replaceAll("、",", ");
    if(shown===value)return;
    if(!originals.has(node))originals.set(node,Object.create(null));
    originals.get(node)[attr]={source,shown};
    if(text)node.data=shown;
    else node.setAttribute(attr,shown);
  }
  function update(node){
    const text=node.nodeType===3;
    const parent=text?node.parentElement:node;
    if(!parent||!parent.isConnected||text&&!node.data.trim())return;
    if(language!=="en"&&!originals.has(node)&&text)return;
    if(parent.nodeType===1){
      if(parent.closest(skip)||parent.closest(projectData))return;
      if(state?.project&&parent.closest("#project,.project-summary>div,.project-route h2"))return;
      if(text){
        if(parent.matches("textarea,option:not([value])"))return;
        localize(node,"");
        return;
      }
      for(const name of attributes)if(parent.hasAttribute(name))localize(parent,name);
    }
    if(node.nodeType===1||node.nodeType===11)
      for(const child of node.childNodes)update(child);
  }
  function watch(root){
    const observer=new MutationObserver(list=>{
      // Only look at changed nodes, even during a streaming response.
      const seen=new Set();
      for(const change of list){
        if(change.type==="childList"){
          for(const node of change.addedNodes)seen.add(node);
        }else seen.add(change.target);
      }
      for(const n of seen)if(!seen.has(n.parentNode))update(n);
    });
    observer.observe(root,{subtree:true,childList:true,characterData:true,attributeFilter:attributes});
  }
  function refreshLanguage(){
    document.documentElement.lang=language;
    host.lang=language;
    update(document.body);
  }
  function choose(code){
    if(!["zh-CN","en"].includes(code)||code===language)return;
    language=code;
    pref("language",language);
    refreshLanguage();
    for(const fn of listeners)fn();
    requestAnimationFrame(()=>{if(state){resizePrompt();paintGraph();if(follow)scrollLatest(true)}});
  }
  refreshLanguage();
  watch(document.body);
  return {text:source=>translate(source),read:()=>language,subscribe:fn=>{listeners.add(fn);return ()=>listeners.delete(fn)},choose};
}
