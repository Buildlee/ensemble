"""Exercise assignment matching, directional deliveries and the actual diff entry point."""
from .browser import appearance, button, case, isolated, pick, post, send, wait_for
from .fixture import setup
from .relations import PROGRAM, check_geometry


def demo_history(page):
    # Legacy replies only named a turn. The two follow-ups complete in reverse
    # order, share a path, and have different bridge job ids from the dispatch.
    page.evaluate("""()=>{
        const members=['Lead','Writer','Reviewer','Notes'].map((name,i)=>({
          ...state.team.members[0],id:'m'+(i+1),name
        }));
        const roles=Object.fromEntries(members.map(p=>[p.id,p]));
        const plan=(key,extra={})=>({group:"v1",key,writes:[],reads:[],...extra});
        const feed=[],turns=[];
        let now=Date.now()-40000;
        function add(from,to,kind,message,extra={}){
          feed.push({at:++now,from,to,kind,message,generation:2,...extra});
        }
        function receipt(role,job,request,key){
          turns.push({role,job,request,generation:2,status:"completed",kind:"work",title:"执行分工",
            start:++now,end:++now,source:"m1",action:"complete",schedule:plan(key)});
        }
        add("m2","m1","complete","上一轮",{generation:1,paths:["previous.txt"]});
        add("m1","you","plan","两项独立任务");
        add("m1","m2","assign","增加筛选。仅改列表。",{schedule:plan("a",{writes:["unused.txt"]}),job:"one"});
        add("m1","m2","assign","保留滚动位置。检查返回行为。",{schedule:plan("b"),job:"two"});
        receipt("m2","two-new","response-b","b");
        add("m2","m1","complete","返回时保留位置。",{turn:"response-b",paths:["src/view.vue"]});
        add("m2","m1","progress","草稿已保存。",{schedule:plan("a"),paths:["src/filter.ts"]});
        receipt("m2","one-new","response-a","a");
        add("m2","m1","complete","列表可按标签筛选。<img src=x onerror=alert(1)>",{
          turn:"response-a",paths:["src/view.vue","src/filter.ts"]});
        add("m1","m3","assign","只读复核筛选和返回操作。1) src/other.ts：检查历史记录。"+
          "2) src/filter.ts：保留筛选条件。"+"重复核对其他行为。".repeat(16),{
          schedule:plan("c",{reads:["src/filter.ts"]}),job:"check"});
        receipt("m3","check","response-c","c");
        add("m3","m1","complete","复核结论：仍需验证窄屏。",{turn:"response-c"});
        add("m1","m4","assign","核对格式。");
        add("m4","m1","complete","没有可匹配任务编号的旧记录。");
        add("m1","you","finish","模型自述 7 个文件。");
        const checks=["src/view.vue","src/filter.ts"].map(path=>({actor:"m2",path,ok:true,added:2,removed:1}));
        paint({...state,id:"legacy",generation:2,version:20,team:{...state.team,lead:"m1",members},
          lead:"m1",roles,feed,turns,checks,queue:[],status:"done",requirement:"验证分工与交付",
          pendingGates:[],gate:null,created:now-1000,report:"已验收"});
        showTaskView(false);paintBottom();chatMode("map");
    }""")
    page.wait_for_timeout(190)
    check_geometry(page)
    assert page.locator("#deliveryTab").get_attribute("aria-pressed") == "true"
    assert page.locator("#steps .delivery-row").count() == 3
    assert "2 个文件" in page.locator(".node.chief").inner_text()
    assert not page.locator("#world .node-model").count()
    assert not page.locator('#world [data-pair="m2:m3"]').count()
    assert not page.locator("#steps img").count()
    assert "unused.txt" not in page.locator("#steps").text_content()
    assert "previous.txt" not in page.locator("#steps").text_content()
    assert page.evaluate("()=>workIndex.jobs.map(j=>j.result?.turn||null)") == [
        "response-a", "response-b", "response-c", None]
    delivery=page.locator('#steps [data-work$=":m2:m1"]')
    assert delivery.locator(".delivery-count").inner_text() == "2 个文件"
    assert delivery.locator(".work-route").first.locator("b").all_text_contents() == ["Writer","Lead"]
    delivery.locator("summary").first.press("Enter")
    assert "<img" in delivery.inner_text() and "返回时保留位置" in delivery.inner_text()
    assert delivery.locator(".delivery-body > .work-files .file-ref").count() == 2
    page.locator("#assignmentTab").click()
    assert page.locator("#steps .job").count()==4
    job=page.locator('#steps .job[data-work$=":0"]')
    job.locator("summary").press("Enter")
    source=job.locator(".work-original").inner_text()
    assert "增加筛选" in source and "按标签筛选" in source and "返回时" not in source
    assert "未记录结果" in page.locator("#steps .job").first.inner_text()
    page.evaluate("""()=>paint({...state,version:21,feed:state.feed.concat({
        generation:2,kind:"assign",from:"m1",to:"m4",message:"核对标点",at:Date.now(),job:"more"
    })})""")
    assert job.evaluate("el=>el.open && el.querySelector('summary')===document.activeElement")
    button(page,"allLinks").click()
    page.locator('#linkLog [data-pair="m2:m3"]').press("Enter")
    note=page.locator("#linkLog .link-row").first
    assert "未记录直接对话" in note.inner_text()
    assert note.locator(".work-route b").all_text_contents()==["Lead","Reviewer"]
    assert "Writer 的草稿" in note.inner_text()
    assert "保留筛选条件" in note.inner_text() and "检查历史记录" not in note.inner_text()
    note.locator(".link-copy > summary").click()
    assert "检查历史记录" in note.inner_text()
    appearance(page,"lang","en")
    assert note.locator(".link-copy").evaluate("el=>el.open")
    appearance(page,"lang","zh-CN")
    assert "检查历史记录" in note.inner_text()
    page.locator("#linkLog").press("Escape")
    assert page.locator("#linkDetails").is_hidden()
    page.locator("#deliveryTab").click()
    for language in ("en","zh-CN"):
        appearance(page,"lang",language)
        assert ("From → To" if language=="en" else "交付方向") in page.locator("#steps").inner_text()
        assert "列表可按标签筛选" in delivery.inner_text()
        for w,h in ((1280,800),(820,710),(410,775)):
            page.set_viewport_size({"width":w,"height":h})
            if w<=900:button(page,"mobileGraph").click()
            page.wait_for_timeout(140)
            check_geometry(page)
            assert page.evaluate("""()=>["#bottom","#steps",".bottomtabs",".delivery-list"].every(sel=>{
                const el=$(sel);
                return el.clientWidth && el.scrollWidth<=el.clientWidth+2
            })"""),(w,h,language)
        page.set_viewport_size({"width":1490,"height":930})
    button(page,"viewPath").click()
    page.locator("#timeline .earlier>summary").first.click()
    first=page.locator("#timeline .earlier .plan-preview").first
    first.wait_for(state="visible")
    assert "增加筛选" in first.inner_text() and "保留滚动位置" in first.inner_text(), first.inner_text()


def run():
    root=case("deliveries")
    project=root/"验收入口"
    project.mkdir()
    program=root/"direct.py"
    program.write_text(PROGRAM,encoding="utf-8")
    for key in ("reply","feedback","fix","pass"):
        (root/key).touch()
    with isolated(root,1490,930,scale=1.5) as page:
        pick(page,project)
        setup(page,program)
        sample=page.evaluate("()=>state.team.members[0]")
        team=dict(lead="m1",budget=20,rounds=1,parallel=3,members=[
            {**sample,"id":f"m{i}","name":name,"readonly":i in (1,4)}
            for i,name in enumerate(("协调","接口","界面","审查"),1)])
        assert post(page,dict(id="",action="team",team=team))
        page.wait_for_function("()=>state.team.members.length===4")
        send(page,"独立验证总数显示。")
        wait_for(root,page,"review")
        button(page,"viewGraph").click()
        check_geometry(page)
        assert page.evaluate("()=>workIndex.jobs.filter(j=>j.result).length")==3
        handoff=page.locator('#steps [data-work$=":m3:m4"]')
        assert handoff.locator(".delivery-count").inner_text()=="view.txt"
        assert page.locator('#steps [data-work$=":m4:m3"] .delivery-count').inner_text()=="审查结论"
        handoff.locator("summary").first.click()
        assert "已接入总数" in handoff.inner_text() and "仅在缺少值" in handoff.inner_text()
        handoff.locator("button.file-ref").first.click()
        page.locator('#drawer[open] .codeView').wait_for()
        assert "view.txt" in page.locator(".codeView .path").inner_text()
        assert "??" in page.locator("#codeBlock").inner_text()
        page.keyboard.press("Escape")
        assert not list(project.iterdir())
        print("PASS opposite directions, corrected draft diff, no project writes",flush=True)
        demo_history(page)
        print("PASS legacy matching, references, keyboard, live updates, languages and compact layouts")


if __name__=="__main__":
    run()
