function mountMaterials({root,box,input,bar,readers,changed,notify,demo=false,locked=()=>false}){
  const node=(tag,cls,text)=>{
    const el=document.createElement(tag);
    if(cls)el.className=cls;
    if(text!==undefined)el.textContent=text;
    return el;
  };
  const svg=(name,size=17)=>{
    const paths={
      add:"M12 5v14M5 12h14",close:"M6 6l12 12M6 18 18 6",
      image:"M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2ZM3 16l5-5 5 5 3-3 5 5M17 9a1.5 1.5 0 1 1-3 0 1.5 1.5 0 0 1 3 0Z",
      text:"M6 3h8l5 5v13H5V3zM14 3v6h5m-10 4h6m-6 4h4",code:"m7 7-5 5 5 5m10-10 5 5-5 5m-3-14-4 18"
    };
    return `<svg aria-hidden="true" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="${paths[name]}"/></svg>`;
  };
  const button=(cls,title,icon,label=false)=>{
    const b=node("button",cls);b.type="button";b.title=title;b.setAttribute("aria-label",title);
    if(icon)b.innerHTML=svg(icon,icon==="add"?20:icon==="close"?15:17);
    if(label)b.append(document.createTextNode(title));
    return b;
  };
  const tools=node("div","mat-tools"),plus=button("mat-add","添加附件","add"),pop=node("div","mat-pop");
  const shelf=node("div","mat-shelf"),line=node("div","mat-line"),route=node("div","mat-route");
  const file=node("input"),dlg=node("dialog","mat-dialog");
  const drafts=new Map(),types=".txt,.md,.mdx,.log,.json,.jsonl,.yaml,.yml,.csv,.tsv,.xml,.html,.css,.scss,.sql,.js,.jsx,.mjs,.cjs,.ts,.tsx,.vue,.svelte,.py,.rs,.go,.c,.h,.cpp,.hpp,.cs,.java,.kt,.swift,.sh,.ps1,.rb,.php,.toml,.ini,.diff,.patch,.dart,.lua,.gradle,.properties";
  file.type="file";file.multiple=true;file.hidden=true;file.setAttribute("aria-label","选择附件");
  plus.setAttribute("aria-expanded","false");pop.hidden=true;pop.setAttribute("role","group");pop.setAttribute("aria-label","添加附件");
  tools.append(plus,pop,file);bar.prepend(tools);
  shelf.id="attachmentShelf";shelf.setAttribute("role","group");
  shelf.hidden=true;shelf.append(line,route);box.prepend(shelf);

  const empty=()=>({items:[],reader:"",loading:false});
  let key="",draft=empty(),signature="";
  function toggle(show){
    pop.hidden=!show;plus.setAttribute("aria-expanded",String(show));
    if(show)pop.querySelector("button").focus({preventScroll:true});
  }
  plus.onclick=()=>toggle(pop.hidden);
  for(const [kind,title,extra] of [["image","图片","截图、设计稿"],["text","文本文件","文档、代码、日志"],["code","代码片段",""]]){
    const b=button("mat-pick",title,kind,true);b.dataset.material=kind;
    if(extra)b.append(node("span",null,extra));
    b.onclick=()=>{
      toggle(false);plus.focus({preventScroll:true});
      if(kind==="code")openPreview({kind,name:"代码片段",data:""},-1);
      else{file.accept=kind==="image"?"image/png,image/jpeg,image/webp":types;file.click()}
    };
    pop.append(b);
  }
  pop.append(node("div","mat-tip","可直接粘贴截图，或拖入文件"));
  root.addEventListener("pointerdown",e=>{if(!pop.hidden&&!tools.contains(e.target))toggle(false)},true);
  root.addEventListener("focusin",e=>{if(!pop.hidden&&!tools.contains(e.target))toggle(false)});
  tools.addEventListener("keydown",e=>{
    if(pop.hidden)return;
    if(e.key==="Escape"){e.preventDefault();e.stopPropagation();toggle(false);plus.focus()}
    if(["ArrowDown","ArrowUp"].includes(e.key)){
      const bs=[...pop.querySelectorAll("button")];e.preventDefault();
      bs[(bs.indexOf(e.target)+(e.key==="ArrowUp"?-1:1)+bs.length)%bs.length].focus();
    }
  });
  dlg.addEventListener("keydown",e=>e.stopPropagation());
  dlg.onclick=e=>{if(e.target===dlg){const r=dlg.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)dlg.close()}};
  dlg.addEventListener("close",()=>{if(!dlg.open){dlg.replaceChildren();dlg.remove()}});
  function openPreview(a,index){
    const editing=a.kind==="code"&&index!=null,target=draft;
    const header=node("div","mat-title"),content=node("div","mat-content"),foot=node("div","mat-foot");
    const close=button("mat-close","关闭","close");close.onclick=()=>dlg.close();
    header.append(node("strong",null,index===-1?"添加代码片段":a.name),close);
    if(a.kind==="image"){
      const img=node("img");img.src="data:image/png;base64,"+a.data;img.alt=a.name;content.append(img);
      foot.append(node("span",null,a.width+" × "+a.height+" px · PNG"));
    }else if(editing){
      const code=node("textarea"),info=node("span"),ok=button("mat-ok",index===-1?"添加":"保存",null,true);
      code.value=a.data;code.spellcheck=false;code.placeholder="粘贴代码或错误堆栈";code.setAttribute("aria-label","代码片段");code.autofocus=true;
      const count=()=>{
        const n=target.items.reduce((n,t,i)=>n+(t.kind==="image"||i===index?0:t.data.length),0)+code.value.length;
        info.textContent=`${n} / 8,000 字`;ok.disabled=!code.value.trim()||n>8000||target.loading||locked();
      };
      code.oninput=count;count();content.append(code);foot.append(info,ok);
      ok.onclick=()=>{
        if(draft!==target||draft.loading||locked()){dlg.close();notify("当前任务已变化，请重新添加");return}
        const data=code.value;
        if(index<0&&draft.items.length>=4){info.textContent="每条消息最多 4 个附件";return}
        if(/\x00/.test(data)){info.textContent="请使用纯文本";return}
        if(index<0)draft.items.push({...a,data});else draft.items[index]={...a,data};
        dlg.close();render();input.focus();
      };
    }else{content.append(node("pre",null,a.data));foot.append(node("span",null,`${a.data.length} 字`))}
    (root.body||root).append(dlg);
    dlg.replaceChildren(header,content,foot);dlg.setAttribute("aria-label",a.name);dlg.showModal();
  }
  function hasImage(){return draft.items.some(a=>a.kind==="image")}
  function render(){
    const choices=readers();
    const images=hasImage();
    if(!images)draft.reader="";
    if(images&&!choices.some(c=>c.id===draft.reader))draft.reader=choices[0]?.id||"";
    signature=JSON.stringify(choices);
    plus.disabled=input.disabled||draft.loading||locked()||draft.items.length>=4;
    shelf.hidden=!draft.items.length&&!draft.loading;
    box.classList.toggle("with-materials",!shelf.hidden);
    line.replaceChildren();route.replaceChildren();
    for(const [i,a] of draft.items.entries()){
      const item=node("div","mat-chip"),view=button("mat-view","预览 "+a.name,a.kind==="image"?null:a.kind);
      if(a.kind==="image"){
        const img=node("img");img.alt="";img.src="data:image/png;base64,"+a.data;view.append(img);
      }
      const name=node("span","mat-name",a.name);
      name.append(node("small",null,a.kind==="image"?`${a.width} × ${a.height}`:`${a.data.length} 字`));
      view.append(name);view.onclick=()=>openPreview(a,i);
      const x=button("mat-remove","移除 "+a.name,"close");
      x.onclick=()=>{if(draft.loading||locked())return;draft.items.splice(i,1);render();(line.querySelectorAll(".mat-remove")[i]||input).focus()};
      item.append(view,x);line.append(item);
    }
    if(draft.loading)line.append(node("span","mat-loading","正在处理附件…"));
    if(images&&draft.reader){
      const label=node("label",null,"图片识别"),sel=node("select");
      sel.id="imageReader";
      sel.setAttribute("aria-label","选择识图成员");
      for(const c of choices)sel.add(new Option(c.title,c.id,false,c.id===draft.reader));
      sel.title=sel.selectedOptions[0].text;sel.onchange=()=>{draft.reader=sel.value;sel.title=sel.selectedOptions[0].text;changed()};
      label.append(sel);route.append(label);
    }
    const note=images&&!draft.reader?"请先在团队中添加 Codex 或支持图片的 ACP 成员":demo?"仅在本页预览":images?"团队可见识别结果"+(draft.items.some(a=>a.kind!=="image")?"及文本":""):"团队可见文本内容";
    route.append(node("span",images&&!draft.reader?"mat-warn":null,note));
    changed();
  }
  function bind(k){
    if(key!==k){
      if(draft.items.length||draft.loading)drafts.set(key,draft);else drafts.delete(key);
      if(drafts.size>10)drafts.delete(drafts.keys().next().value);
      key=k;draft=drafts.get(k)||empty();toggle(false);
      if(dlg.open)dlg.close();
      render();
    }else if(signature!==JSON.stringify(readers()))render();
    plus.disabled=input.disabled||draft.loading||locked()||draft.items.length>=4;
  }
  async function picture(f,name){
    if(f.size>12*1024*1024)throw Error("图片请控制在 12 MB 以内");
    let img;
    try{img=await createImageBitmap(f)}catch{throw Error("无法读取图片，请选择有效的 PNG、JPEG 或 WebP")}
    try{
      if(img.width*img.height>32000000)throw Error("图片过大，请先裁剪到需要的区域");
      const canvas=document.createElement("canvas");let scale=Math.min(1,2048/Math.max(img.width,img.height));
      const ctx=canvas.getContext("2d");
      for(let i=0;i<8;i++){
        const width=canvas.width=Math.max(1,Math.round(img.width*scale)),height=canvas.height=Math.max(1,Math.round(img.height*scale));
        ctx.imageSmoothingQuality="high";ctx.drawImage(img,0,0,width,height);
        const data=canvas.toDataURL("image/png").split(",")[1];
        if(data&&data.length<=1398100)return {kind:"image",name,data,width,height};
        scale*=.8;
      }
      throw Error("图片压缩后仍过大，请先裁剪");
    }finally{img.close()}
  }
  async function addFiles(files){
    if(!files.length||input.disabled||locked()||draft.loading)return;
    const target=draft;
    if(files.length+target.items.length>4){notify("每条消息最多 4 个附件");return}
    target.loading=true;render();
    try{
      const batch=target.items.slice();
      for(const f of files){
        const name=f.name||"截图.png";
        if(name.length>120||/[\u0000-\u001f\u007f<>:"/\\|?*\u202a-\u202e\u2066-\u2069]/.test(name)||/(^|[._-])(env|credentials?|secrets?|id_rsa|id_ed25519|npmrc|netrc|private[-_]?key)([._-]|$)/i.test(name))throw Error("请移除敏感文件，或检查文件名");
        if(!f.size)throw Error("请选择非空文件");
        if(/^image\/(png|jpeg|webp)$/i.test(f.type)||!f.type&&/\.(png|jpe?g|webp)$/i.test(name)){
          if(batch.filter(a=>a.kind==="image").length>=2)throw Error("每条消息最多 2 张图片");
          batch.push(await picture(f,name));
        }else{
          if(!types.split(",").includes(name.slice(name.lastIndexOf(".")).toLowerCase()))throw Error("支持 PNG、JPEG、WebP 及常用文本、代码、日志文件");
          if(f.size>32000)throw Error("文件较大，请摘取相关内容。文本附件合计最多 8,000 字");
          let data;
          try{data=new TextDecoder("utf-8",{fatal:true}).decode(await f.arrayBuffer())}catch{throw Error("请使用 UTF-8 文本文件")}
          if(!data.trim()||data.includes("\x00"))throw Error("请选择有效的 UTF-8 文本文件");
          batch.push({kind:"text",name,data});
        }
      }
      if(batch.reduce((n,a)=>n+(a.kind==="image"?0:a.data.length),0)>8000)throw Error("文本与代码合计最多 8,000 字");
      target.items=batch;
    }catch(e){if(target===draft)notify(e.message||"无法读取附件")}
    finally{
      target.loading=false;
      if(target===draft){render();line.scrollLeft=line.scrollWidth;input.focus({preventScroll:true})}
    }
  }
  file.onchange=()=>{const files=[...file.files];file.value="";addFiles(files)};
  box.addEventListener("paste",e=>{
    const files=[...(e.clipboardData?.files||[])];
    if(files.length){e.preventDefault();addFiles(files)}
  });
  const area=box.closest(".dialogue-pane,#conversation")||box;
  for(const kind of ["dragenter","dragover","dragleave","drop"]){
    area.addEventListener(kind,e=>{
      if(kind==="dragleave"||kind==="drop")box.classList.remove("mat-drag");
      if(!e.dataTransfer?.types.includes("Files"))return;
      e.preventDefault();
      if(kind==="drop")addFiles([...e.dataTransfer.files]);
      else if(kind!=="dragleave"&&!input.disabled&&!locked()){box.classList.add("mat-drag");e.dataTransfer.dropEffect="copy"}
    });
  }
  return {
    bind,has:()=>!!draft.items.length,
    unsent:()=>[draft,...drafts.values()].some(item=>item.loading||item.items.length>0),
    ready:()=>!draft.loading&&(!hasImage()||!!draft.reader),
    get:()=>draft.items.length?{attachments:draft.items.slice(),reader:draft.reader}:{},
    clear:(k=key)=>{drafts.delete(k);if(k===key){draft=empty();render()}},
    preview:openPreview
  };
}
