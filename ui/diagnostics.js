// One read-only inspector for every engine. Use receipt fields only: no
// command line, native session, local path, prompt or full response in copies.
const callErrors=(()=>{
  const key=t=>t.request||"launch-"+t.start+"-"+(t.job||"bridge");
  const scope=t=>[t.generation||1,t.job||key(t),t.role||"bridge"].join("/");
  const all=()=>[...(state.launchFailures||[]),...state.turns.filter(t=>t.status==="failed")];
  const stamp=t=>t.end||t.start;
  function pending(){
    if(state.status!=="error")return [];
    const found=new Map();
    for(const t of state.turns){
      if((t.generation||1)===(state.generation||1))found.set(t.job,t);
    }
    const latest=state.queue.map(j=>found.get(j.id)).filter(t=>t?.status==="failed"&&!t.correcting&&
      !state.launchFailures?.some(f=>!f.job||f.job===t.job));
    return [...(state.launchFailures||[]),...latest].sort((a,b)=>stamp(b)-stamp(a));
  }
  function openButton(item,where="",text="错误详情"){
    if(!item)return "";
    return '<button type="button" data-act="showFailure" data-request="'+esc(key(item))+
      '" data-from="'+esc(where)+'"'+(where==="flow"?' class="route-link"':'')+'>'+esc(text)+'</button>';
  }
  function button(where=""){
    const items=pending();
    if(!items.length)return "";
    if(items.length===1)return openButton(items[0],where);
    return '<button data-act="recordPage" data-page="errors"'+(where==="flow"?' class="route-link"':'')+'>错误详情</button>';
  }
  function groups(){
    const rows=new Map();
    for(const t of all().sort((a,b)=>stamp(b)-stamp(a))){
      const id=scope(t);
      if(!rows.has(id))rows.set(id,[]);
      rows.get(id).push(t);
    }
    return [...rows.values()];
  }
  function record(items){
    const t=items[0],d=t.diagnostic||{},name=state.roles[t.role]?.name||"Bridge";
    return '<button class="list-entry error-entry" data-act="showFailure" data-from="errors" data-request="'+esc(key(t))+'">'+
      '<span><strong><span translate="no">'+esc(name)+'</span> · <span>'+esc(d.reason||"调用失败")+'</span></strong>'+
      '<small translate="no">'+esc([recordTime(stamp(t)),d.code].filter(Boolean).join(" · "))+'</small></span>'+
      '<span class="error-count">'+items.length+'</span>'+icon("right",14)+'</button>';
  }
  function fields(t,full=false){
    const d=t.diagnostic||{},p=state.roles[t.role],engine=t.engine||p?.engine;
    const name=state.engines[engine]?.label||engine||"Bridge";
    const model=t.model??p?.model,same=model&&model===t.observed;
    const job=state.queue.find(j=>j.id===t.job);
    return [
      ["成员",full?p?.name:""],["引擎",full||name!==p?.name?name:""],
      [same&&!full?"模型":"请求模型",model||(p?"引擎默认":""),!!p&&!model],
      ["回执模型",same&&!full?"":t.observed],["步骤",job?.title||t.title,true],["调用时间",recordTime(t.start)],
      ["耗时",t.end&&t.end>=t.start?markTime(t.end-t.start):""],
      ["调用编号",t.task],["请求编号",t.request],["回复字符数",d.chars],
      ["行号",d.line],["列号",d.column]
    ].filter(([,v])=>v!=null&&v!=="");
  }
  const msg=t=>t.diagnostic?.detail||t.error||"";
  const get=id=>all().find(t=>key(t)===id);
  const retries=t=>t.request?state.turns.filter(row=>scope(row)===scope(t)):[];
  function attempt(item,selected,from){
    const index=state.turns.indexOf(item)+1,enabled=item.status==="failed"&&item!==selected;
    const part=item.diagnostic?.code||turnNames[item.status]||item.status;
    const label=selected===item?"当前记录":item.correcting?"自动重试":turnNames[item.status]||item.status;
    const body='<b>#'+index+'</b><time translate="no">'+esc(new Date(item.start).toTimeString().slice(0,8))+
      '</time><span>'+esc(part)+'</span><small>'+esc(label)+'</small>';
    return enabled?'<button type="button" class="attempt" data-act="showFailure" data-from="'+esc(from)+
      '" data-request="'+esc(key(item))+'">'+body+'</button>':
      '<div class="attempt"'+(selected===item?' aria-current="true"':'')+'>'+body+'</div>';
  }
  function show(t,from){
    const d=t.diagnostic||{},p=state.roles[t.role],rows=retries(t),errors=rows.filter(t=>t.status==="failed");
    const again=dialogMode==="diagnostic"&&$("#errorAttempts")?.open;
    const corrections=rows.filter(row=>row.correcting).length;
    const count=corrections?'<small><span>自动重试</span> × '+corrections+'</small>':"";
    const title='<div class="error-actor">'+(p?avatar(p,30):icon("pulse",18))+
      '<strong translate="no">'+esc(p?.name||"Bridge")+'</strong><span>'+esc(d.category||"引擎调用")+'</span>'+
      (d.code?'<code translate="no">'+esc(d.code)+'</code>':'')+'</div>';
    const info='<section class="error-report">'+title+'<h3>'+esc(d.reason||"调用失败")+'</h3>'+
      (d.hint?'<p>'+esc(d.hint)+'</p>':'')+(msg(t)?'<div class="error-text"><span>'+
       (d.category==="服务响应"?"服务返回":"错误信息")+'</span><code translate="no">'+esc(msg(t))+'</code></div>':'')+
      '<dl>'+fields(t).map(([label,value,localized])=>'<dt>'+esc(label)+'</dt><dd'+(localized?'':' translate="no"')+'>'+esc(value)+'</dd>').join("")+'</dl>'+
      (rows.length>1?'<details id="errorAttempts"'+(again?' open':'')+'><summary><span>同一任务的调用</span>'+count+'<span class="error-count">'+
        errors.length+' <span>次失败</span></span></summary><div class="error-attempts">'+
        rows.toReversed().map(r=>attempt(r,t,from)).join("")+'</div></details>':'')+'</section>';
    const back=from==="errors"?'<button data-act="recordPage" data-page="errors" data-back="'+esc(key(t))+'">返回记录</button>':
      from==="call"||from==="calls"?'<button data-act="callReceipt" data-request="'+esc(key(t))+'" data-record="'+(from==="calls")+'">返回回执</button>':
      '<button data-act="dismiss">关闭</button>';
    const options=state.providerIssue?.failed===t.request&&t.request?'<button class="primary" data-act="serviceOptions">查看处理方式</button>':"";
    modal("错误详情","warn",info,back+'<span class="spacer"></span><button data-act="copyFailure" data-request="'+esc(key(t))+
      '">复制诊断信息</button>'+options,"diagnostic");
    if(again)$("#errorAttempts summary")?.focus({preventScroll:true});
  }
  function copy(t){
    const tr=displayLanguage.text, d=t.diagnostic||{},rows=retries(t);
    const lines=["Ensemble · "+tr("错误详情"),tr(d.reason||"调用失败"),d.code,
      ...fields(t,true).map(([name,value,localized])=>tr(name)+"  "+(localized?tr(value):value)),msg(t)];
    if(rows.length>1){
      lines.push(tr("同一任务的调用")+"  "+rows.length);
      for(const row of rows)lines.push([recordTime(row.start),row.task||row.request,
        row.diagnostic?.code,tr(turnNames[row.status]||row.status),row.correcting?tr("自动重试"):""].filter(Boolean).join(" · "));
    }
    return copyText(lines.filter(Boolean).join("\n"),"诊断信息已复制","请选中错误信息后复制");
  }
  function act(b){
    const t=get(b.dataset.request);
    if(!t)throw Error("调用记录已变化，请重新查看");
    if(b.dataset.act==="copyFailure")return copy(t);
    show(t,b.dataset.from);
  }
  return {button,openButton,record,groups,act};
})();
