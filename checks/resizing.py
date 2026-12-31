"""Divider interactions in an isolated copy of the desktop UI, without agent calls."""
from .attachments import drop
from .browser import appearance, button, case, isolated, pick, snap
from .display import controls, resize


def settle(page):
    page.evaluate("()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>requestAnimationFrame(()=>done()))))")


def measure(page, selector, key="height"):
    box=page.locator(selector).bounding_box()
    assert box, selector
    return round(box[key])


def drag(page, selector, dx=0, dy=0, cancel=False):
    box=page.locator(selector).bounding_box()
    assert box, selector
    x=box["x"]+box["width"]/2
    y=box["y"]+box["height"]/2
    page.mouse.move(x,y)
    page.mouse.down()
    page.mouse.move(x+dx,y+dy,steps=6)
    settle(page)
    if cancel:
        assert page.evaluate("()=>!!document.body.dataset.resizing")
        page.keyboard.press("Escape")
    page.mouse.up()
    settle(page)
    assert not page.evaluate("()=>!!document.body.dataset.resizing")


def sample(page):
    # Use the isolated engine list and a local, in-memory history with enough
    # rows to exercise scrolling, header drags, and live changes during editing.
    page.evaluate("""()=>{
      const peer=state.team.members.find(m=>m.id!==state.lead).id;
      const checks=Array.from({length:14},(_,i)=>({path:"src/page-"+i+".js",added:i+1,removed:i,ok:true}));
      const feed=checks.flatMap(({path},i)=>[
        {from:"you",to:state.lead,kind:"note",generation:1,message:"查看 "+path,at:Date.now()+2*i},
        {from:state.lead,to:peer,kind:"assign",generation:1,message:"检查 "+path,at:Date.now()+2*i+1}
      ]);
      paint({...state,id:"size-check",requirement:"检查工作区",status:"done",generation:1,
        created:Date.now(),checks,turns:[],feed,queue:[],pendingGates:[],gate:null,allowance:20});
      showTaskView(false);paintBottom();chatMode("map");
    }""")
    settle(page)


def desktop(page,root):
    appearance(page,"theme","light")
    page.keyboard.press("Control+b")
    sample(page)
    controls(page,["#railSplit","#split","#bottomSplit","#promptSplit"])
    initial=measure(page,"#bottom")
    rail=measure(page,"#sidebar","width")
    drag(page,"#railSplit",dx=73)
    assert measure(page,"#sidebar","width")==rail+73
    width=measure(page,"#conversation","width")
    drag(page,"#split",dx=-82)
    assert abs(measure(page,"#conversation","width")-width-82)<=1
    button(page,"plus").click()
    page.locator("#canvas").press("ArrowLeft")
    view=page.evaluate("()=>[zoom,dragX,dragY]")
    assert view[0]>1 and view[1]!=0
    drag(page,".bottomtabs>.spacer",dy=-150)
    assert measure(page,"#bottom")==initial+150
    assert page.evaluate("()=>[zoom,dragX,dragY]")==view
    button(page,"fit").click()
    page.locator('[data-tab="jobs"]').click()
    assert page.locator(".step.job").count()==14 and measure(page,"#bottom")==initial+150
    page.locator('[data-tab="files"]').click()
    assert page.locator("#steps .file-row").count()==14
    drag(page,"#bottomSplit",dy=71)
    assert measure(page,"#bottom")==initial+79
    button(page,"viewPath").click()
    settle(page)
    assert not page.locator("#steps").is_visible()
    page.locator("#timeline .earlier summary").first.click()
    settle(page)
    page.locator("#timeline").evaluate("e=>e.scrollTop=180")
    settle(page)
    drag(page,"#bottomSplit",dy=-260)
    assert page.locator("#timeline details.earlier[open]").count()==1
    assert abs(page.locator("#timeline").evaluate("e=>e.scrollTop")-180)<2
    controls(page,["#timeline","#steps","#bottomSplit"])
    page.locator("#bottomSplit").press("Home")
    assert not page.locator("#steps").is_visible()
    page.locator("#bottomSplit").press("ArrowUp")
    assert page.locator("#steps").is_visible()
    page.locator("#bottomSplit").press("Enter")
    button(page,"viewGraph").click()
    drag(page,"#bottomSplit",dy=-128)
    height=measure(page,"#bottom")
    assert height==initial+128
    button(page,"allLinks").click()
    settle(page)
    log=measure(page,"#linkDetails")
    drag(page,"#linkSplit",dy=-86)
    assert measure(page,"#linkDetails")==log+86
    page.locator("#linkLog .pair-row").first.click()
    assert page.locator("#linkLog .link-row").count()==14
    button(page,"closeLink").click()
    assert measure(page,"#bottom")==height

    editor=page.locator("#prompt")
    short=measure(page,"#prompt")
    content="保留光标、选区和草稿。\n"*18
    editor.fill(content)
    settle(page)
    auto=measure(page,"#prompt")
    assert auto>short+85
    editor.evaluate("e=>e.setSelectionRange(8,12)")
    drag(page,"#promptSplit",dy=-105)
    assert measure(page,"#prompt")==auto+105
    assert editor.evaluate("e=>[e===document.activeElement,e.selectionStart,e.selectionEnd]")==[True,8,12]
    drag(page,"#leadLine>.spacer",dy=100,cancel=True)
    assert measure(page,"#prompt")==auto+105 and page.locator("#sidebar").is_visible()
    page.evaluate("()=>paint({...state,version:state.version+1})")
    settle(page)
    assert editor.input_value()==content and measure(page,"#prompt")==auto+105
    assert editor.evaluate("e=>[e.selectionStart,e.selectionEnd]")==[8,12]
    page.locator("#stream").evaluate("e=>e.scrollTop=120")
    page.locator("#latest").wait_for()
    drag(page,"#promptSplit",dy=64)
    assert abs(page.locator("#stream").evaluate("e=>e.scrollTop")-120)<2
    assert page.evaluate("()=>$('#latest').getBoundingClientRect().bottom<$('#compose').getBoundingClientRect().top")
    button(page,"latest").click()
    page.locator("#promptSplit").press("ArrowUp")
    assert measure(page,"#prompt")==auto+53
    snap(page,root,"adjusted")
    # The normal WebView sends an initial snapshot after every navigation.
    snapshot=page.evaluate("()=>state")
    sizes=[measure(page,s,k) for s,k in TRACKED]
    page.reload()
    page.evaluate("s=>{onHostMessage({data:{state:s}});showTaskView(false);paintBottom()}",snapshot)
    settle(page)
    assert sizes==[measure(page,s,k) for s,k in TRACKED]
    button(page,"allLinks").click()
    settle(page)
    assert measure(page,"#linkDetails")==log+86
    button(page,"closeLink").click()
    return sizes


TRACKED=[("#sidebar","width"),("#conversation","width"),("#bottom","height"),("#prompt","height")]


def constrained(page,root,sizes):
    editor=page.locator("#prompt")
    editor.fill("测试附件与长文本\n"*16)
    drop(page,"# Markdown 资料")
    page.locator(".mat-chip").wait_for()
    for w,h in ((1200,630),(901,500),(890,584),(390,720),(420,346),(384,275),(280,192)):
        resize(page,w,h)
        if w<=900:
            button(page,"mobileGraph").click()
            settle(page)
            assert not page.locator("#split").is_visible()
            assert page.evaluate("""()=>{
              const dock=$('#compose').getBoundingClientRect(), pane=$('#mapPane').getBoundingClientRect();
              return pane.bottom<=dock.top+1 && pane.height>0 && $('#canvas').clientHeight>=200;
            }"""),(w,h)
            button(page,"mobileChat").click()
            settle(page)
        controls(page,["#sendButton","#prompt"])
        assert measure(page,"#stream")>=22,(w,h)
        assert page.locator(".mat-chip").count()==1
        assert editor.input_value().startswith("测试附件")
        assert page.evaluate("()=>document.body.scrollWidth<=innerWidth && $('#compose').getBoundingClientRect().bottom<=innerHeight+.5")
    resize(page,1550,1044)
    assert sizes==[measure(page,s,k) for s,k in TRACKED]
    controls(page,[".mat-remove","#sendButton","#promptSplit",".mat-add"])
    page.locator("#promptSplit").press("End")
    assert measure(page,"#stream")>=170
    controls(page,[".mat-remove","#sendButton","#promptSplit"])
    page.locator("#bottomSplit").press("End")
    assert measure(page,"#canvas")>=260
    page.locator("#promptSplit").press("Home")
    assert 21<=measure(page,"#prompt")<44
    page.locator(".mat-remove").click()
    appearance(page,"lang","en")
    appearance(page,"theme","dark")
    for selector in ("#promptSplit","#railSplit","#split","#bottomSplit"):
        handle=page.locator(selector)
        assert handle.get_attribute("aria-label").startswith("Resize")
        assert "Double-click" in handle.get_attribute("title")
        handle.dblclick()
        settle(page)
    assert measure(page,"#sidebar","width")==223
    assert abs(measure(page,"#conversation","width")-1327*.42)<1
    assert measure(page,"#bottom")<sizes[2]
    editor.fill("short")
    settle(page)
    assert 40<=measure(page,"#prompt")<50
    editor.fill("line\n"*18)
    settle(page)
    assert measure(page,"#prompt")>160
    page.locator("#promptSplit").press("ArrowDown")
    manual=measure(page,"#prompt")
    editor.fill("small")
    settle(page)
    assert measure(page,"#prompt")==manual
    page.locator("#promptSplit").press("Enter")
    assert measure(page,"#prompt")<50
    assert editor.input_value()=="small"
    snap(page,root,"reset-en")


def run():
    root=case("resizing")
    with isolated(root,1550,1044,scale=1.5) as page:
        project=root/"project"
        project.mkdir()
        pick(page,project)
        sizes=desktop(page,root)
        constrained(page,root,sizes)
    print("PASS: keyboard and pointer dividers, isolated preferences, drafts, attachments, scroll and compact layouts")


if __name__=="__main__":
    run()
