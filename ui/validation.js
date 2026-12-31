// Only receipts for the current revision are presented alongside its diff.
const validationPanel=(()=>{
  const labels={pending:"等待验证",running:"验证中",passed:"验证通过",failed:"验证未通过",partial:"部分已验证",
    skipped:"未执行",stale:"版本已变化",invalid:"验证记录不可用"};
  const stepLabels={unit:"单元测试",build:"生产构建",browser:"浏览器测试"};
  const tone=p=>p==="passed"?"positive":p==="failed"||p==="invalid"?"bad":p==="stale"?"needs-check":"";
  const glyph=p=>icon(p==="passed"?"check":["failed","invalid","stale"].includes(p)?"warn":"pulse",15);
  function followup(v){
    if(!v.atAcceptance)return "";
    const at=new Date(v.atAcceptance.at).toLocaleTimeString(displayLanguage.read(),{hour12:false});
    const prior=Object.entries(v.atAcceptance.steps).map(([k,step])=>
      `<span><span>${stepLabels[k]}</span> · <span>${labels[step.status]}</span></span>`).join("");
    return `<div class="proof-prior"><b><span>验收时</span> ${esc(at)}</b>${prior}</div>`;
  }
  const stamp=v=>v?v.id+"-"+v.status:"";
  function status(s){
    const v=s.validation;
    if(!v)return s.verification?.summary||"尚未运行项目测试";
    if(s.verification?.passed===false)return "内置测试未通过";
    return labels[v.status];
  }
  function compact(s){
    const v=s.validation;
    if(!v)return "";
    return `<button class="validation-open" data-act="proofOpen">
      ${v.atAcceptance?'<span class="sub">验收后补测</span>':""}
      <span class="${tone(v.status)}">${glyph(v.status)}<span>${labels[v.status]}</span></span>
      ${v.version?`<code>${esc(v.version.slice(0,10))}</code>`:""}
      <span class="spacer"></span>${v.images?.length?`<span>截图 ${v.images.length}</span>`:""}${icon("right",14)}</button>`
  }
  function summary(v){
    if(!v)return "";
    if(v.status==="invalid")return '<p class="bad">验证记录不完整，请重新验证。</p>';
    const steps=["unit","build","browser"].map(k=>{
      const entry=v.steps[k];
      return `<div class="validation-step">
        <span class="${tone(entry.status)}">${glyph(entry.status)}<b>${stepLabels[k]}</b></span>
        <span translate="no">${esc(entry.summary)}</span>
        <small class="${tone(entry.status)}">${labels[entry.status]}</small>
        <time>${entry.ms?((entry.ms/1000).toFixed(1)+" s"):"—"}</time>
      </div>`
    }).join("");
    const shots=v.images.map((shot,i)=>`<button data-act="proofImage" data-index="${i}" data-ref="${esc(v.id)}" class="proof-shot">
      <span translate="no">${esc(shot.title)}</span><small>${shot.width} × ${shot.height}</small>${icon("expand",14)}</button>`).join("");
    return `<details class="validation-panel" data-ref="${esc(stamp(v))}" ${v.status==="passed"||v.status==="pending"?"":"open"}>
      <summary>
        <span class="${tone(v.status)}">${labels[v.status]}</span>
        <span class="validation-version"><span>测试版本</span> <code>${esc(v.version.slice(0,12))}</code></span>
        ${v.images.length?`<span>截图 ${v.images.length}</span>`:""}
      </summary>
      <div class="proof-meta">
        <span>${v.atAcceptance?"验收后补测":v.historical?"验收时的记录":"独立副本"}</span>
        ${v.commit?`<span>Git <code>${esc(v.commit.slice(0,10))}</code></span>`:""}
        <span>${v.count} 个输入文件</span><time>${new Date(v.checkedAt).toLocaleString(displayLanguage.read(),{hour12:false})}</time>
        <button data-act="refreshProof" class="inline">${icon("refresh",14)}重新核对</button>
      </div>
      ${v.status==="stale"?'<p class="needs-check">当前文件与测试版本不一致，以下结果仅供参考。</p>':""}
      ${followup(v)}
      ${steps}
      <p class="proof-note" translate="no">${esc(v.note)}</p>
      ${shots?`<div class="proof-shots">${shots}</div>`:""}
    </details>`;
  }
  function changes(s){
    const manual=s.verification?testResult(s.verification):"";
    const none='<p class="sub checks-note">已进行标注的语法或文本检查，未运行项目测试。</p>';
    return `<div id="proofPanel" data-stamp="${esc(stamp(s.validation))}">${summary(s.validation)||(!manual?none:"")}</div>`+manual;
  }
  function reconcile(){
    if(dialogMode!=="diff"||!$("#proofPanel"))return;
    const button=$('#drawerFoot [data-act="accept"]');
    if(button&&button.dataset.key!==state.reviewKey){
      button.disabled=true;$("#dialogError").textContent="草稿已更新，请重新核对";return;
    }
    const box=$("#proofPanel"), d=box.querySelector("details");
    const key=stamp(state.validation);
    if(box.dataset.stamp===key)return;
    box.dataset.stamp=key;
    const open=d?.open;
    box.innerHTML=summary(state.validation)||'<p class="sub">尚未关联此版本的测试记录。</p>';
    if(open&&box.querySelector("details"))box.querySelector("details").open=true;
    if(button){
      button.dataset.evidence=key;
      if(button.dataset.override){
        delete button.dataset.override;
        button.innerHTML=icon("check")+"<span>验收并写入</span>";
      }
    }
  }
  async function refresh(){
    const key=state.reviewKey, id=state.id;
    const data=await command("validation",{key});
    if(id!==state.id||key!==state.reviewKey)throw Error("交付版本已变化，请重新查看");
    // The plugin's ordered event stream can arrive after the RPC reply.
    if(stamp(data.validation)!==stamp(state.validation)){
      state.validation=data.validation;
      paintGate();reconcile();
    }
  }
  async function showImage(i,ref){
    const v=state.validation, shot=v?.images?.[i],key=state.reviewKey;
    if(!shot||v.id!==ref)throw Error("验证结果已更新，请重新核对后验收");
    const result=await command("validationImage",{index:i,report:ref,key});
    if(key!==state.reviewKey||state.validation?.id!==ref||!result.data.startsWith("data:image/png;base64,"))throw Error("截图已变化");
    const btn=(n,caption)=>`<button data-act="proofImage" data-ref="${esc(ref)}" data-index="${n}" ${!v.images[n]?"disabled":""}>${caption}</button>`;
    modal("验证截图","expand",`<div class="proof-title"><b translate="no">${esc(shot.title)}</b>
      <small>${shot.width} × ${shot.height}</small><code>${esc(v.version.slice(0,12))}</code></div>
      <div class="proof-frame" tabindex="0"><img alt="${esc(shot.title)}" src="${esc(result.data)}"></div>`,
      `<button data-act="proofReturn">返回验收</button><div class="spacer"></div><button data-act="proofZoom">原始尺寸</button>
       ${btn(i-1,"上一张")}<span>${i+1} / ${v.images.length}</span>${btn(i+1,"下一张")}`,"proof",true);
  }
  async function act(b){
    const action=b.dataset.act;
    if(action==="proofImage")return showImage(Number(b.dataset.index),b.dataset.ref);
    if(action==="proofZoom"){b.textContent=$(".proof-frame").classList.toggle("actual")?"适应窗口":"原始尺寸";return}
    if(action==="refreshProof"){
      await refresh();
      toast("已核对验证记录");return;
    }
    await showChanges(action==="proofOpen"?0:diffIndex,action==="proofReturn"&&diffText);
    const panel=$("#proofPanel details");
    if(panel){panel.open=true;panel.scrollIntoView({block:"nearest"})}
  }
  return {changes,compact,status,refresh,reconcile,stamp,act,
    handles:id=>["proofOpen","proofReturn","proofImage","proofZoom","refreshProof"].includes(id)};
})();
