"""Full UI on the private worker with a synthetic review. Never accept the project."""
from .browser import case, isolated, button, snap, appearance
from studio import evidence
from studio.common import save, read, now, uid
from studio.project import Project, check
from studio.protocol import initial, say


def no_clip(page):
    invalid=page.evaluate("""()=>[...document.querySelectorAll('#drawerBody, #prefsContent, #resourceBox, #drawerFoot, #resourceResults, .validation-step, .proof-shots')]
      .filter(e=>e.clientWidth&&e.scrollWidth>e.clientWidth+2).map(e=>[e.className||e.id,e.clientWidth,e.scrollWidth])""")
    assert not invalid,invalid


def run():
    root=case("native")
    project=root/"project"
    copy=root/"candidate"
    project.mkdir()
    copy.mkdir()
    (project/"Demo.css").write_text("main{width:60px}")
    (copy/"Demo.css").write_text("main{width:65px}")
    person=dict(id="m1",engine="codex",model="",effort="",skill="设计",name="Example",readonly=False)
    team=dict(lead="m1",members=[person,{**person,"name":"Example B","id":"m2"}],rounds=2,parallel=2,budget=34)
    state=initial(Project(str(project)),team,"隔离验证")
    entry=dict(actor="m2",before="main{width:60px}",after="main{width:65px}")
    state.update(drafts={"Demo.css":entry},checks=[check("Demo.css",entry)],status="review",reviewKey=uid(),
                 queue=[],report="仅用于独立界面检查。")
    say(state,"m1","you",state["report"],"finish")
    save(root/"runs"/(state["id"]+".json"),state)
    save(root/"library.json",dict(active=state["id"],engines={},models={},profiles={str(project):team},
                                   recent=[state["project"]],history=[],project=state["project"]))
    binding=evidence.prepare(root,state,copy,["Demo.css"])
    with isolated(root,width=1380,height=898) as page:
        page.wait_for_function("()=>state?.validation?.status==='pending'")
        page.locator("#settings").click()
        page.locator('[data-pane="resources"]').click()
        assert not page.locator('[data-act="nativeResource"]').count()
        button(page,"bindMember").click()
        page.locator("#resourceSearch").fill("impeccable")
        box=page.locator('#bind-hermes-skill-impeccable')
        box.check()
        assert page.locator("#boundCount").inner_text()=="1"
        page.locator("#resourceSearch").fill("")
        page.locator("#resource-source-ekko").click()
        page.locator("#resource-kind-mcp").click()
        page.locator("#bind-ekko-mcp-ekko-studio-api").check()
        assert page.locator("#resourceResults :disabled").count()>=1
        no_clip(page)
        snap(page,root,"native")
        button(page,"reloadResources").click()
        assert page.locator("#bind-ekko-mcp-ekko-studio-api").is_checked()
        button(page,"unbindResource").click()
        page.locator("#lookupLimit").fill("4")
        page.locator(".member-entry").nth(1).click()
        assert page.locator("#boundCount").inner_text()=="0"
        page.locator(".member-entry").first.click()
        assert page.locator("#boundCount").inner_text()=="1"
        button(page,"saveTeam").click()
        page.locator("#drawer").wait_for(state="hidden")
        config=read(root/"library.json")
        p=config["profiles"][str(project)]
        assert p["members"][0]["resources"]==["ekko:mcp:ekko-studio-api"] and p["lookups"]==4
        assert "resources" not in config["lastTeam"]["members"][0]
        assert read(root/"runs"/(state["id"]+".json"))==state
        assert not page.evaluate("state.team.members[0].resources")
        page.locator("#prompt").fill("保留输入内容")
        shot=root/"native.png"
        report=dict(note="示例记录，验证版本关联与图片切换。",steps={
             k:dict(status="passed",summary=s,ms=425) for k,s in zip(evidence.STEPS,["样例用例","样例产物","键盘操作与小屏幕示例"])},
             images=[dict(title=k,file=shot.name) for k in ("示例一","示例二")])
        evidence.publish(root,state,copy,binding,report,root)
        page.wait_for_function("()=>state?.validation?.status==='passed'")
        assert page.locator("#prompt").input_value()=="保留输入内容"
        button(page,"proofOpen").click()
        assert page.locator("#proofPanel details").evaluate("d=>d.open")
        assert page.locator(".validation-step").count()==3
        assert "尚未运行" not in page.locator("#drawer").inner_text()
        no_clip(page)
        snap(page,root,"proof")
        button(page,"proofImage").click()
        page.wait_for_function("()=>document.querySelector('.proof-frame img')?.naturalWidth>0")
        button(page,"proofZoom").click()
        assert page.locator(".proof-frame.actual").count()==1
        page.locator("#drawerFoot [data-index='1']").click()
        page.wait_for_function("()=>document.querySelector('.proof-title b')?.innerText==='示例二'")
        button(page,"proofReturn").click()
        assert page.locator("#proofPanel details").evaluate("d=>d.open")
        page.set_viewport_size({"width":660,"height":680})
        no_clip(page)
        snap(page,root,"small")
        page.keyboard.press("Escape")
        appearance(page,"theme","light")
        appearance(page,"lang","en")
        page.locator('[data-step="review"]').get_by_text("1 file · Passed",exact=True).wait_for()
        button(page,"mobileChat").click()
        button(page,"proofOpen").click()
        page.locator("#proofPanel").get_by_text("Browser tests",exact=True).wait_for()
        page.locator("#proofPanel").get_by_text("1 input file",exact=True).wait_for()
        assert "1 files" not in page.locator("#drawer").inner_text()
        no_clip(page)
        snap(page,root,"light-en")
        (project/"Demo.css").write_text("main{width:64px}")
        button(page,"refreshProof").click()
        page.wait_for_function("()=>state.validation.status==='stale'")
        assert read(root/"runs"/(state["id"]+".json"))==state
    # Reopen a separate, pre-accepted disposable fixture. No acceptance command.
    follow=case("late")
    (project/"Demo.css").write_text("main{width:60px}")
    binding=evidence.prepare(follow,state,copy,["Demo.css"])
    final=report["steps"]["browser"]
    report["steps"]["browser"]=dict(status="running",summary="进行中",ms=0)
    evidence.publish(follow,state,copy,binding,report,root)
    (project/"Demo.css").write_text(entry["after"])
    state.update(status="done",finished=now())
    say(state,"you","m1","隔离用例","accepted")
    save(follow/"runs"/(state["id"]+".json"),state)
    save(follow/"library.json",read(root/"library.json"))
    with isolated(follow,width=1360,height=860) as page:
        page.wait_for_function("()=>state?.validation?.status==='running' && state.validation.historical")
        button(page,"proofOpen").click()
        report["steps"]["browser"]=final
        evidence.publish(follow,state,copy,binding,report,root)
        page.wait_for_function("()=>state.validation?.status==='passed' && state.validation.atAcceptance")
        page.locator("#proofPanel").get_by_text("验收后补测",exact=True).wait_for()
        page.locator(".proof-prior").get_by_text("验证中",exact=True).wait_for()
        assert not page.locator('#drawerFoot [data-act="accept"]').count()
        no_clip(page)
        snap(page,follow,"follow-up")
        button(page,"proofImage").click()
        page.wait_for_function("()=>document.querySelector('.proof-frame img')?.naturalWidth>0")
        button(page,"proofReturn").click()
        page.locator(".proof-prior").wait_for()
        page.set_viewport_size({"width":660,"height":700})
        no_clip(page)
        page.keyboard.press("Escape")
        appearance(page,"lang","en")
        button(page,"mobileChat").click()
        button(page,"proofOpen").click()
        page.locator(".proof-prior").get_by_text("Validating",exact=True).wait_for()
        page.locator("#proofPanel").get_by_text("Follow-up tests",exact=True).wait_for()
        no_clip(page)
        assert read(follow/"runs"/(state["id"]+".json"))==state
    print("PASS: binding, original review preserved, refresh, two screenshots, stale result, signed-off snapshot and separate follow-up, EN/light and compact",flush=True)


if __name__=="__main__":
    run()
