"""Offline native-session CLI calls, real Bridge worker, interactive graph in Edge."""
from datetime import datetime
from .browser import appearance, button, case, isolated, pick, post, send, snap, wait_for
from .fixture import setup
from .nonblocking import COMMON, marker


PROGRAM = COMMON + r'''
who=body["you"]
if stage=="分析需求":
    response=dict(action="dispatch",message="同步字段，完成后审查。",jobs=[
        dict(id="api",to="m2",task="提供摘要字段",after=[],files=[],writes=["data.txt"]),
        dict(id="ui",to="m3",task="显示摘要",after=[],files=[],writes=["view.txt"]),
        dict(id="check",to="m4",task="核对两份草稿",after=["api","ui"],purpose="review",
             files=["data.txt","view.txt"],writes=[])])
elif stage=="执行分工" and who=="m2":
    response=dict(action="complete",message="摘要字段为 total。",edits=[dict(path="data.txt",before=None,after="total")])
elif stage=="执行分工" and who=="m3":
    response=dict(action="consult",message="哪一个字段是总数？",to="m1",files=["data.txt"])
elif stage=="回应协商":
    assert who=="m2" and body["sender"]=="m3"
    checkpoint("question","reply")
    response=dict(action="reply",message="使用 total，允许为 0。")
elif stage=="核对方案" and who=="m3":
    assert body["dialogue"][-1][:2]==["m2","m3"]
    response=dict(action="complete",message="已接入总数。",edits=[dict(path="view.txt",before=None,after="show(total || '-')")])
elif stage=="执行分工" and who=="m4":
    assert {v["sender"] for v in body["handoffs"]}=={"m2","m3"}
    checkpoint("auditing","feedback")
    response=dict(action="feedback",message="零值被替换了，请保留 0。",to="m3",files=["view.txt"])
elif stage=="处理审查反馈":
    assert who=="m3" and body["sender"]=="m4" and body["assignment"]["writes"]==["view.txt"]
    checkpoint("fixing","fix")
    response=dict(action="complete",message="仅在缺少值时显示占位符。",edits=[dict(path="view.txt",before="||",after="??")])
elif stage=="核对方案" and who=="m4":
    assert body["files"][0]["text"]=="show(total ?? '-')"
    checkpoint("recheck","pass")
    response=dict(action="complete",message="零值显示已复核。")
elif stage=="核对交付":
    assert who=="m1"
    response=dict(action="finish",message="两份草稿待验收。")
else: raise ValueError(stage)
print(json.dumps(dict(type="result",session_id=native.read_text(),model=args.model,result=json.dumps(response))))
'''


def hit_wire(page, pair):
    # Hit a real point on the stroke outside its label, not the SVG's bounding-box centre.
    xy = page.locator(f'.link-line[data-pair="{pair}"] .hit').evaluate("""path=>{
        for(let f=.12;f<.94;f+=.03){
          const pt=path.getPointAtLength(path.getTotalLength()*f).matrixTransform(path.getScreenCTM());
          if(document.elementFromPoint(pt.x,pt.y)===path)return [pt.x,pt.y];
        }
        return null;
    }""")
    assert xy, pair
    page.mouse.click(*xy)
    page.wait_for_function("key=>linkSelection===key",arg=pair)
    assert page.locator("#linkDetails").is_visible()


def check_geometry(page):
    failures=page.evaluate("""()=>{
      const rect=el=>el.getBoundingClientRect(), tags=[...document.querySelectorAll('#world button')];
      const {left,right,top,bottom}=rect(document.querySelector('#canvas'));
      const out=[];
      for(const [i,el] of tags.entries()){
        const a=rect(el);
        if(a.left<left-1||a.right>right+1||a.top<top-1||a.bottom>bottom+1)out.push(['overflow',i]);
        for(const other of tags.slice(i+1)){
          const b=rect(other);
          if(Math.min(a.right,b.right)-Math.max(a.left,b.left)>1&&
             Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>1)out.push(['overlap',i,other.textContent]);
        }
      }
      return out;
    }""")
    assert not failures, failures


def run():
    root=case("direct-links")
    project=root/"字段显示"
    project.mkdir()
    program=root/"direct.py"
    program.write_text(PROGRAM,encoding="utf-8")
    with isolated(root,1550,960) as page:
        pick(page,project)
        setup(page,program)
        sample=page.evaluate("()=>state.team.members[0]")
        team=dict(lead="m1",budget=20,rounds=1,parallel=3,members=[
            {**sample,"id":f"m{i}","name":name,"readonly":i in (1,4)}
            for i,name in enumerate(("协调","接口","界面","审查"),1)])
        assert post(page,dict(id="",action="team",team=team))
        page.wait_for_function("()=>state.team.members.length===4")
        send(page,"展示总数，包括 0。")
        marker(page,root,"question")
        button(page,"viewGraph").click()
        page.wait_for_function("()=>links.has('m2:m3')")
        page.locator("#prompt").fill("保留输入草稿")
        hit_wire(page,"m2:m3")
        log=page.locator("#linkLog")
        assert "哪一个字段" in log.inner_text()
        assert "分配任务" not in log.inner_text()
        (root/"reply").touch()
        marker(page,root,"auditing")
        page.wait_for_function("()=>document.querySelector('#linkLog').textContent.includes('使用 total')")
        page.wait_for_function("()=>links.size===6")
        assert page.locator("#prompt").input_value()=="保留输入草稿"
        check_geometry(page)
        snap(page,root,"discussion")
        button(page,"mentions").click()
        icons=page.locator('#drawer .list-entry .avatar')
        assert icons.count()==4
        assert icons.evaluate_all("xs=>xs.every(x=>x.offsetWidth===28&&x.offsetHeight===28)")
        assert page.locator('#drawer .member-copy').evaluate_all("xs=>new Set(xs.map(x=>x.offsetLeft)).size===1")
        page.keyboard.press("Escape")
        assert page.locator("#linkDetails").is_visible()
        page.locator('button[data-pair="m3:m4"]').press("Enter")
        assert "核对两份草稿" in log.inner_text() and "已接入总数" in log.inner_text()
        (root/"feedback").touch()
        marker(page,root,"fixing")
        page.wait_for_function("()=>document.querySelector('#linkLog').textContent.includes('零值被替换')")
        snap(page,root,"feedback")
        (root/"fix").touch()
        marker(page,root,"recheck")
        page.wait_for_function("()=>document.querySelector('#linkLog').textContent.includes('缺少值')")
        (root/"pass").touch()
        s=wait_for(root,page,"review")
        assert "零值显示已复核" in log.inner_text()
        assert "哪一个字段" not in log.inner_text()
        assert "团队动态" in page.locator("#messages .digest .meta").last.inner_text()
        page.locator('[data-filter="peers"]').click()
        assert "零值被替换" in page.locator('#messages [data-kind="feedback"]').inner_text()
        assert page.locator('#messages [data-kind="handoff"]').count()==2
        assert page.locator('#messages [data-kind="reviewed"]').count()==2
        assert page.locator("#prompt").input_value()=="保留输入草稿"
        page.locator('[data-filter="all"]').click()
        assert log.is_visible()
        log.focus()
        assert not list(project.iterdir()) and s["drafts"]["view.txt"]["after"]=="show(total ?? '-')"
        assert all(t["status"]=="completed" for t in s["turns"])
        for t in s["turns"]:
            accepted, launched, closed = [datetime.fromisoformat(t[k]) for k in
                                         ("bridgeStarted", "commandStarted", "bridgeFinished")]
            assert accepted <= launched <= closed
        assert [t["kind"] for t in s["turns"] if t["role"]=="m1"]==["plan","summary"]
        assert len({t["native"] for t in s["turns"]})==4
        assert all(t["verified"] for t in s["turns"] if t["resume"])
        assert [(e["from"],e["to"]) for e in s["feed"] if e["kind"]=="consult"]==[("m3","m2")]
        assert len([e for e in s["feed"] if e["kind"]=="handoff"])==2
        page.keyboard.press("Escape")
        assert not page.locator("#linkDetails").is_visible()
        for pair in ("m1:m1","m1:m2","m1:m3","m1:m4","m2:m3","m2:m4","m3:m4"):
            if pair=="m1:m1":
                assert not page.locator('.link-line[data-pair="m1:m1"]').count()
                continue
            hit_wire(page,pair)
        button(page,"allLinks").click()
        assert page.locator("#linkLog .pair-row").count()==6
        page.locator('#linkLog button[data-pair="m3:m4"]').click()
        assert "零值显示已复核" in log.inner_text()
        button(page,"closeLink").click()
        button(page,"allLinks").click()
        assert page.locator("#linkLog .pair-row").count()==6
        page.keyboard.press("Escape")
        button(page,"viewPath").click()
        assert page.locator("#timeline").is_visible()
        button(page,"viewGraph").click()
        appearance(page,"theme","light")
        appearance(page,"lang","en")
        assert page.locator('[data-filter="peers"]').inner_text()=="Interactions"
        assert "Team activity" in page.locator("#messages .digest .meta").last.inner_text()
        for width,height in ((1700,1000),(1366,768),(1100,760),(860,740),(420,780)):
            page.set_viewport_size({"width":width,"height":height})
            if width<=860: button(page,"mobileGraph").click()
            page.wait_for_timeout(240)
            check_geometry(page)
            assert page.locator("#mobileState").text_content().strip()=="· Review"
            hit_wire(page,"m2:m4")
            assert "摘要字段为 total" in log.inner_text()
            page.keyboard.press("Escape")
            snap(page,root,"graph-"+str(width))
        # A narrow window is already single-pane. Exercise the desktop expander
        # after returning to the two-pane layout.
        page.set_viewport_size({"width":1460,"height":900})
        button(page,"expand").click()
        assert page.locator("main.expanded").count()==1
        page.wait_for_timeout(200)
        hit_wire(page,"m2:m3")
        assert "使用 total" in log.inner_text()
        print("verified",len(s["turns"]),"receipts, four native sessions, all six pairs",flush=True)


if __name__=="__main__":
    run()
