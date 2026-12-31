// Delivery paths come from the current project and the actual draft list.
// Never infer a write destination from a model's free-form report.
const deliveryPreview=(()=>{
  const html=path=>/\.html?$/i.test(path);
  function target(s,rel=""){
    const base=s.folder.replace(/[\\/]+$/,"");
    return base+(rel?"\\"+rel.replaceAll("/","\\"):"");
  }
  function location(s,files){
    const directories=files.map(f=>f.path.split("/").slice(0,-1));
    const count=new Set(directories.map(p=>p.join("/"))).size;
    const base=pathFor(s,files);
    const label=count>1?"共同上级目录":s.status==="done"?"已写入目录":"预计写入目录";
    return '<div class="delivery-location"><div><span>'+label+'</span>'+
      (count>1?'<span class="sub"> · '+count+' 个目录</span>':"")+
      (s.status==="done"?"":'<span class="sub"> · 未写入</span>')+
      '</div><div><code translate="no">'+esc(base)+'</code>'+
      '<button type="button" data-act="copyDelivery" class="soft" title="复制目录路径" aria-label="复制目录路径">'+
      '复制</button></div></div>';
  }
  function first(files){
    const index=files.findIndex(f=>/(^|\/)index\.html?$/i.test(f.path));
    if(index>=0)return index;
    return Math.max(0,files.findIndex(f=>html(f.path)));
  }
  function button(files,i){
    const idx=i??first(files);
    return '<button data-act="filePreview" data-index="'+idx+'">'+icon("expand",14)+
      '<span>预览文件</span></button>';
  }
  function pathFor(s,files){
    const dirs=files.map(f=>f.path.split("/").slice(0,-1));
    const common=dirs[0].slice();
    for(const dir of dirs)while(common.length&&common.some((v,i)=>dir[i]!==v))common.pop();
    return target(s,common.join("/"));
  }

  let active=null;
  function isCurrent(v){
    return v&&v.run===state.id&&v.key===state.reviewKey&&v.status===state.status&&
      v.root===state.folder&&v.generation===state.generation&&state.checks?.[v.index]?.path===v.path;
  }
  function reconcile(){
    if(dialogMode!=="files"){active=null;return}
    if(dialogMode==="files"&&active&&!isCurrent(active)){
      active=null;dismiss();toast("交付版本已变化，请重新查看",true);
    }
  }
  function note(src){
    const out=[];let fence="";
    for(const line of src.split(/\r?\n/)){
      const start=line.match(/^(\x60{3,}|~{3,})/);
      if(start&&(!fence||start[1].startsWith(fence))){
        out.push(fence?"</code></pre>":"<pre><code>");fence=fence?"":start[1];continue;
      }
      if(fence){out.push(esc(line)+"\n");continue}
      const title=line.match(/^(#{1,6})\s+(.+)$/);
      if(title){const n=Math.min(5,title[1].length+1);out.push("<h"+n+">"+esc(title[2])+"</h"+n+">");continue}
      const body=esc(line).replace(/\x60([^\x60]+)\x60/g,"<code>$1</code>").replace(/\*\*([^*]+)\*\*/g,"<strong>$1</strong>");
      out.push(!line.trim()?"<br>":"<div>"+body.replace(/^\s*[-*+]\s+/,"• ")+"</div>");
    }
    if(fence)out.push("</code></pre>");
    return out.join("");
  }
  async function show(index,source=false){
    const files=state.checks||[],file=files[index];
    if(!file)throw Error("文件已变化，请重新选择");
    const v={run:state.id,key:state.reviewKey,status:state.status,root:state.folder,generation:state.generation,index,path:file.path};
    const data=dialogMode==="files"&&isCurrent(active)&&active.index===index&&v.key?active.data:
      await command("diff",{path:v.path});
    if(!isCurrent(v)||data.reviewKey!==v.key||data.path!==v.path||typeof data.contents!=="string")
      throw Error("交付版本已变化，请重新查看");
    active={...v,data};
    const md=/\.(md|markdown)$/i.test(v.path);
    const destination=target(state,v.path);
    const switcher=files.map((f,i)=>'<button data-act="filePreview" data-index="'+i+
      '" aria-pressed="'+(i===index)+'" title="'+esc(f.path)+'"><span translate="no">'+esc(f.path)+'</span></button>').join("");
    const content=md&&!source?'<article class="draft-note" translate="no">'+note(data.contents)+'</article>':
      '<pre class="draft-source" translate="no">'+esc(data.contents)+'</pre>';
    modal("预览文件","expand",
      '<div class="draft-path"><div><span>'+(v.status==="done"?"验收时的文件":"验收后写入")+'</span><code translate="no">'+esc(destination)+'</code></div>'+
      '<button data-act="copyFilePath">复制路径</button></div>'+
      '<div class="draft-layout"><div class="draft-list">'+switcher+'</div>'+
      '<div class="draft-pane"><div class="draft-tools"><b translate="no">'+esc(file.path.split("/").at(-1))+'</b>'+
      (html(v.path)&&v.key&&["review","done"].includes(v.status)?
        '<button class="primary" data-act="previewWeb">'+icon("play",14)+'<span>打开网页预览</span></button>':"")+
      (md?'<button data-act="filePreview" data-index="'+index+'" data-source="'+(!source)+'">'+(source?"阅读":"原文")+'</button>':"")+
      '</div>'+(html(v.path)&&v.key?'<div class="draft-advice">仅加载交付中的本地网页和脚本。外部链接和弹窗已停用。</div>':"")+
      '<div id="draftContent" tabindex="0">'+content+'</div></div></div>',
      '<span class="sub">'+(v.status==="done"?"验收记录 · 只读":"预览不会写入项目")+'</span><div class="spacer"></div>'+
      '<button data-act="showDiff" data-index="'+index+'">查看差异</button><button data-act="dismiss">关闭</button>',"files",true);
    $('.draft-list [aria-pressed="true"]').scrollIntoView({block:"nearest",inline:"nearest"});
  }
  async function act(b){
    if(b.dataset.act==="previewWeb"){
      if(!isCurrent(active)||!active.key||!html(active.path))throw Error("交付版本已变化，请重新查看");
      const current=active;
      const result=await command("previewWeb",{path:current.path,key:current.key});
      if(!isCurrent(current)||result.path!==current.path||result.key!==current.key)throw Error("交付版本已变化，请重新查看");
      toast("预览已在独立窗口打开");return;
    }
    if(b.dataset.act==="copyDelivery")return copyText(pathFor(state,state.checks));
    if(b.dataset.act==="copyFilePath"){
      if(!isCurrent(active))throw Error("交付版本已变化，请重新查看");
      return copyText(target(state,active.path));
    }
    return show(Number(b.dataset.index),b.dataset.source==="true");
  }
  return {location,button,reconcile,act,handles:id=>["previewWeb","filePreview","copyFilePath","copyDelivery"].includes(id)};
})();
