"""Exact UI paths for historical and active failures. Isolated browser and worker only."""
from .browser import case, isolated, snap, appearance
from studio.common import read, save
from studio.test_availability import example, MESSAGE


def run():
    root=case("diagnostics")
    st=example(root)
    # One old and two recent attempts, plus an unrelated engine in another job.
    first=st["turns"][0]
    first.update(start=1797949166046,end=1797949170078,model="gemini-helium",observed="gemini-helium")
    st["turns"]=[
        dict(first,request="r0",job="other",task="task_a000000000",role="hm",generation=1,
             observed="",model="example-model",error="The server timed out",native="do-not-copy"),
        dict(first,request="r2",task="task_fedcba9876",correcting=True,start=first["start"]-5000,end=first["start"]-1000),
        first]
    (root/"bridge"/"results"/"task_fedcba9876.txt").write_text(MESSAGE,encoding="utf-8")
    path=root/"runs"/(st["id"]+".json")
    save(path,st)
    original=path.read_bytes()
    with isolated(root,width=1360,height=900) as page:
        page.wait_for_function("()=>!!state?.providerIssue")
        page.evaluate("""()=>{
          window.copies=[];
          Object.defineProperty(navigator,"clipboard",{value:{writeText:async s=>copies.push(s)}, configurable:true});
          const send=command;
          window.actions=[];
          command=async(action,data)=>{
            if(["retry","accept","revise","start","send"].includes(action)){
              actions.push(action);throw Error("unexpected action")
            }return send(action,data)
          }
        }""")
        dlg=page.locator('#drawer')
        def close():
            page.keyboard.press("Escape")
            dlg.wait_for(state="hidden")
        def fits():
            assert page.locator("#drawerBody").evaluate("n=>n.scrollWidth<=n.clientWidth+2")
            assert page.locator("#drawerFoot").evaluate("n=>n.scrollWidth<=n.clientWidth+2")
        page.locator("#gate [data-act=showFailure]").click()
        page.locator('#drawer[data-mode=diagnostic]').wait_for()
        info=dlg.inner_text()
        assert all(s in info for s in ("错误详情","Antigravity","gemini-helium","FAILED_PRECONDITION",
               "HTTP 400","User location is not supported","task_0123456789","2 次失败")),info
        assert not any(s in info for s in ("回复不是完整 JSON","补充要求","会话材料"))
        fits()
        snap(page,root,"diagnostic")
        dlg.locator("[data-act=copyFailure]").click()
        page.wait_for_function("()=>copies.length===1")
        payload=page.evaluate("copies[0]")
        for value in ["FAILED_PRECONDITION","HTTP 400","User location","task_fedcba9876","task_0123456789","gemini-helium"]:
            assert value in payload,value
        for value in ["补充要求","do-not-copy","ag-1","task_a000000000","example-model",str(root)]:
            assert value not in payload,value
        dlg.locator("#errorAttempts summary").click()
        dlg.locator("#errorAttempts button[data-request=r2]").click()
        assert "task_fedcba9876" in dlg.inner_text()
        assert dlg.locator("#errorAttempts").evaluate("el=>el.open")
        assert dlg.locator("[data-act=serviceOptions]").count()==0
        snap(page,root,"retries")
        close()
        page.locator("#pathLog").click()
        dlg.locator("#record-errors").click()
        assert dlg.locator(".error-entry").count()==2
        dlg.locator(".error-entry[data-request=r0]").click()
        assert "The server timed out" in dlg.inner_text()
        assert "example-model" in dlg.inner_text()
        dlg.locator("[data-act=recordPage]").click()
        assert dlg.locator("#record-errors").get_attribute("aria-pressed")=="true"
        dlg.locator("#record-calls").click()
        dlg.locator("[data-act=callReceipt][data-request=r1]").click()
        dlg.locator("[data-act=showFailure]").click()
        dlg.locator("[data-act=callReceipt]").click()
        dlg.locator("[data-act=recordPage]").click()
        assert dlg.locator("#record-calls").get_attribute("aria-pressed")=="true"
        close()
        appearance(page,"lang","en")
        page.locator("[data-step=paused] [data-act=showFailure]").click()
        page.set_viewport_size({"width":430,"height":666})
        page.wait_for_function("()=>document.getElementById('drawerTitle').textContent.includes('Error details')")
        assert 'Access unavailable' in dlg.inner_text()
        assert 'Copy diagnostics' in dlg.inner_text()
        fits()
        snap(page,root,"narrow")
        dlg.locator("[data-act=serviceOptions]").click()
        assert "Take over" in dlg.inner_text()
        fits()
        close()
        assert page.evaluate("actions")==[]
        assert page.evaluate("state.status")=="error"
        assert len(page.evaluate("state.turns"))==3
    assert path.read_bytes()==original
    assert read(path)==st
    print("PASS active and historical call details, retry history, safe copy, EN/zh, narrow view, no action")


def mixed():
    """Concurrent failures must lead to the right member and the right task."""
    from studio import diagnostics
    from studio.protocol import unpack
    root=case("mixed-diagnostics")
    state=example(root)
    sample=state["turns"][0]
    base=state["queue"][0]
    members=state["team"]["members"]
    members.append(dict(members[1],id="oc",name="OpenCode",engine="opencode"))
    members[2]["name"]="Codex"
    try:
        unpack('{"action":"complete",\n}')
    except ValueError as exc:
        malformed=diagnostics.response(exc,'{"action":"complete",\n}')
    rows=[
        ("hm",diagnostics.service("HTTP 429: Too many requests")),
        ("read",diagnostics.exception(TimeoutError("Request timed out"))),
        ("oc",malformed),
        ("ag",diagnostics.service("HTTP 401: Authorization: Bearer private-value"))]
    state.update(turns=[],queue=[],error="多项调用失败")
    for i,(member,report) in enumerate(rows):
        tag="offline"+str(i)
        state["turns"].append(dict(sample, role=member, request=tag,job=tag, task="task_"+tag,
               title="执行分工",kind="work",error=report["reason"],diagnostic=report,start=1700000000000+i,
               end=1700000001000+i, incoming="do-not-copy-this-message"))
        state["queue"].append(dict(base,role=member,id=tag,kind="work",source="ag"))
    path=root/"runs"/(state["id"]+".json")
    save(path,state)
    original=path.read_bytes()
    with isolated(root,width=1190,height=770) as page:
        page.wait_for_function("()=>state?.turns?.length===4")
        page.evaluate("""()=>{
          window.out=[];
          Object.defineProperty(navigator,"clipboard",{value:{writeText:async s=>out.push(s)}, configurable:true});
          window.sent=[];command=async action=>{sent.push(action);throw Error("unexpected command")};
        }""")
        page.locator("#gate [data-page=errors]").click()
        assert page.locator(".error-entry").count()==4
        snap(page,root,"all-errors")
        for i,(member,report) in enumerate(rows):
            page.locator(".error-entry[data-request=offline"+str(i)+"]").click()
            drawer=page.locator("#drawer[data-mode=diagnostic]")
            drawer.wait_for()
            name=next(p["name"] for p in members if p["id"]==member)
            card=drawer.inner_text()
            assert name in card and report["code"] in card and "task_offline"+str(i) in card
            assert "private-value" not in card
            if member=="oc":
                assert "行号" in card and "列号" in card and "Expecting" in card
            if member=="ag":
                assert diagnostics.HIDDEN in card
            drawer.locator("[data-act=copyFailure]").click()
            page.wait_for_function("(n)=>out.length===n",arg=i+1)
            payload=page.evaluate("out.at(-1)")
            assert name in payload and report["code"] in payload
            assert "private-value" not in payload and "do-not-copy" not in payload
            assert all(("task_offline"+str(n) in payload)==(n==i) for n in range(len(rows)))
            drawer.locator("[data-act=recordPage]").click()
        assert page.evaluate("sent")==[]
    assert path.read_bytes()==original
    print("PASS simultaneous errors, service/timeout/JSON coordinates, redacted copy, zero dispatches")


if __name__=="__main__":
    run()
    mixed()
