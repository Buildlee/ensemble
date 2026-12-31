"""End-to-end preview from the delivery card and review dialog. No acceptance."""
from .browser import case, isolated, button, snap, appearance
from studio.common import save, read, uid
from studio.project import Project, check
from studio.protocol import initial, say


def check_size(page):
    bad=page.evaluate("""()=>[...document.querySelectorAll(
      '#drawerBody,#drawerFoot,.draft-layout,.draft-pane,.draft-tools,#draftContent,.draft-path,.delivery-location,.preview-foot')]
      .filter(e=>e.clientWidth&&e.scrollWidth>e.clientWidth+2).map(e=>[e.className||e.id,e.clientWidth,e.scrollWidth])""")
    assert not bad, bad
    assert page.locator("#draftContent").bounding_box()["height"]>100


def run():
    root=case("preview")
    project=root/"预览示例"
    project.mkdir()
    person=dict(id="m1",engine="codex",model="",effort="",skill="设计",name="Example",readonly=False)
    team=dict(lead="m1",members=[person,{**person,"name":"Example B","id":"m2"}],rounds=2,parallel=2,budget=34)
    state=initial(Project(str(project)),team,"验收前预览")
    markdown="# 使用说明\n\n**操作**\n- 打开网页\n- 查看 \x60示例\x60\n<img src=x onerror=window.leaked=true>"
    sources={"remake/slides-part2.js":"let slides=[]", "remake/index.html":'<script src="./app.js"></script>',
             "remake/README.md":markdown, "remake/app.js":"window.leaked=true",
             "remake/styles.css":"body { color: red; }","remake/slides-part1.js":"// 本地示例"}
    drafts={path:dict(actor="m2",before=None,after=text) for path,text in sources.items()}
    state.update(drafts=drafts,checks=[check(k,v) for k,v in drafts.items()],status="review",reviewKey=uid(),
                 queue=[],report="已提交示例。")
    say(state,"m1","you",state["report"],"finish")
    runfile=root/"runs"/(state["id"]+".json")
    save(runfile,state)
    save(root/"library.json",dict(active=state["id"],engines={},models={},profiles={str(project):team},
                                   recent=[state["project"]],history=[],project=state["project"]))
    with isolated(root,width=1380,height=898) as page:
        page.wait_for_function("()=>state?.status==='review'")
        gate=page.locator("#gate section.review")
        assert gate.locator(".delivery-location code").inner_text()==str(project/"remake")
        assert "未写入" in gate.inner_text()
        page.evaluate("""()=>Object.defineProperty(navigator,'clipboard',{value:{writeText:s=>window.copied=s}})""")
        gate.locator("[data-act=copyDelivery]").click()
        assert page.evaluate("window.copied")==str(project/"remake")
        snap(page,root,"delivery")
        gate.locator("[data-act=filePreview]").click()
        page.locator("#draftContent").wait_for()
        assert page.locator(".draft-path code").inner_text()==str(project/"remake/index.html")
        assert page.locator(".draft-list button").count()==6
        assert page.locator("#draftContent").inner_text()==sources["remake/index.html"]
        assert page.locator("#drawer [data-act=previewWeb]").is_visible()
        assert not page.locator("#draftContent script").count()
        button(page,"copyFilePath").click()
        assert page.evaluate("window.copied")==str(project/"remake/index.html")
        check_size(page)
        snap(page,root,"index")
        for path,text in sources.items():
            page.locator(".draft-list button").filter(has_text=path).click()
            page.wait_for_function("p=>document.querySelector('.draft-path code').textContent===p",arg=str(project/path))
            if path.endswith(".md"):
                assert page.locator(".draft-note h2").inner_text()=="使用说明"
                assert not page.locator(".draft-note img").count()
                assert page.locator(".draft-note strong").inner_text()=="操作"
                snap(page,root,"readme")
                page.locator(".draft-tools [data-source=true]").click()
                page.locator("#draftContent pre.draft-source").wait_for()
            assert page.locator("#draftContent").text_content()==text
            assert not page.evaluate("!!window.leaked")
            check_size(page)
        button(page,"showDiff").click()
        page.locator('#drawer[data-mode=diff]').wait_for()
        assert page.locator(".patch-head").first.is_visible()
        assert page.locator("#drawer .delivery-location code").inner_text()==str(project/"remake")
        snap(page,root,"review")
        page.locator(".patch-head [data-act=filePreview]").first.click()
        page.locator("#draftContent").wait_for()
        assert page.locator(".draft-path code").inner_text()==str(project/"remake/slides-part1.js")
        page.keyboard.press("Escape")
        page.locator("#drawer").wait_for(state="hidden")
        appearance(page,"lang","en")
        gate.locator("[data-act=filePreview]").click()
        page.locator("#draftContent").wait_for()
        page.set_viewport_size({"width":720,"height":748})
        assert page.locator(".draft-tools button").inner_text()=="Preview page"
        check_size(page)
        snap(page,root,"narrow")
        examples=page.evaluate("""()=>['review','done'].map(status=>{
          const div=document.createElement('div');
          div.innerHTML=deliveryPreview.location({...state,status},[{path:'a/b/a.js'},{path:'a/c/b.js'}]);
          return div.querySelector('code').textContent
        })""")
        assert examples==[str(project/"a")]*2
        page.evaluate("()=>{state.reviewKey='changed';deliveryPreview.reconcile()}")
        page.locator("#drawer").wait_for(state="hidden")
    assert not list(project.iterdir())
    assert read(runfile)["status"]=="review"
    print("delivery card, path, raw, Markdown, switching all six files, diff, responsive view, stale protection passed")


if __name__=="__main__":
    run()
