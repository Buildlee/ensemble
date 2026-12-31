"""Scale, languages, narrow windows, saved model and lead, using no model calls."""
from .browser import appearance, button, case, isolated, pick, snap
from .workbench import fit


def show(page, name):
    return page.locator(name).is_visible()


def controls(page, selectors):
    for selector in selectors:
        area=page.locator(selector).evaluate("""e=>{
           const r=e.getBoundingClientRect();
           const inside=r.width>0 && r.height>0 && r.x>=-0.5 && r.right<=innerWidth+0.5 &&
             r.top>=0 && r.bottom<=innerHeight+0.5;
           return [inside,e.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2)),r.x,r.width];
        }""")
        assert all(area[:2]), (selector,page.viewport_size,area)


def resize(page,width,height):
    page.set_viewport_size({"width":width,"height":height})
    page.wait_for_timeout(110)


def close(page):
    page.keyboard.press("Escape")
    page.locator("#drawer").wait_for(state="hidden")


def fit_dialog(page):
    fit(page,["#drawer","#drawerBody",".prefs-layout","#prefsContent"])


from .picker_fixture import fixture_picker, load_fixture


def window_controls(page,root):
    for lang in ("zh-CN","en"):
        appearance(page,"lang",lang)
        for width in (1440,1250,1200,1199,1000,901,900,800,700,560,460,390,320,280):
            resize(page,width,795 if width>900 else (615 if width>390 else 390))
            controls(page,["#toggleSidebar","#project","#settings","#configTeam","#changes"])
            page.locator("#settings").click()
            page.locator("[data-pane=engines]").click()
            assert page.locator("#catalogRows article").first.get_attribute("data-engine")=="hermes"
            assert set(page.locator("#catalogRows article").evaluate_all("all=>all.map(a=>a.dataset.engine)"))>={"hermes","codex","antigravity","opencode"}
            fit_dialog(page)
            if width==390:snap(page,root,"compact-"+lang)
            page.locator("[data-pane=general]").click()
            fit_dialog(page)
            close(page)
            if width<=900:
                button(page,"mobileChat").click()
                controls(page,["#leadButton","#sendButton"])
                button(page,"mobileGraph").click()
            else:controls(page,["#leadButton","#sendButton"])
            if width in (1440,1200,1199,900,390):
                page.keyboard.press("Control+b")
                assert show(page,"#sidebar")
                assert page.locator("main").evaluate("e=>e.inert")==(width<1200)
                controls(page,["#closeSidebar"])
                page.keyboard.press("Escape")
                assert not show(page,"#sidebar")
                assert not page.locator("main").evaluate("e=>e.inert")
        for width,height in ((500,315),(384,276),(280,192)):
            resize(page,width,height)
            button(page,"mobileChat").click()
            controls(page,["#project","#settings","#configTeam","#prompt","#leadButton","#sendButton"])
            assert page.locator("#stream").evaluate("e=>e.clientHeight")>22
            page.locator("#settings").click()
            page.locator("[data-pane=general]").click()
            button(page,"pageLarger").click()
            button(page,"pageReset").click()
            close(page)
            page.locator("#configTeam").click()
            page.locator("#memberModel").click()
            assert page.locator("#memberModel").evaluate("e=>e===document.activeElement")
            assert show(page,"#modelPopup")
            page.keyboard.press("Escape")
            assert not show(page,"#modelPopup") and show(page,"#drawer")
            close(page)
        print(lang, "14 widths and 3 short viewports", flush=True)
        resize(page,1440,880)


def run():
    root=case("display")
    project=root/"设置"
    project.mkdir()
    with isolated(root,1440,880) as page:
        assert page.evaluate("state.engines.hermes.models.length")==0
        fixture_picker(page)
        load_fixture(page)
        window_controls(page,root)
        appearance(page,"lang","zh-CN")
        pick(page,project)
        page.locator("#prompt").fill("团队 · Settings. 请保留原文。")
        page.keyboard.press("Control+b")
        snap(page,root,"sidebar")
        button(page,"sidebar").click()
        button(page,"viewGraph").click()
        page.wait_for_timeout(280)
        graph_zoom=page.locator("#zoom").text_content()
        page.locator("#canvas").dispatch_event("wheel",dict(ctrlKey=True,deltaY=-100))
        page.wait_for_function("()=>pageScale===110")
        assert page.locator("#zoom").text_content()==graph_zoom
        page.keyboard.press("Control+Equal")
        page.wait_for_function("()=>pageScale===125")
        page.keyboard.press("Control+Minus")
        page.wait_for_function("()=>pageScale===110")
        page.keyboard.press("Control+0")
        page.wait_for_function("()=>pageScale===100")
        page.keyboard.press("Control+,")
        page.locator("[data-pane=general]").click()
        assert page.locator("#pageScale").inner_text()=="100%"
        for size in (110,125,140,150,175,200):
            button(page,"pageLarger").click()
            page.evaluate("onHostMessage({data:{scale:90,requested:90}})")
            assert page.locator("#pageScale").inner_text()==f"{size}%",(size,page.locator("#pageScale").inner_text())
        assert page.locator("#pageScale").inner_text()=="200%" and button(page,"pageLarger").is_disabled()
        button(page,"pageReset").click()
        for _ in range(3):button(page,"pageSmaller").click()
        assert page.locator("#pageScale").inner_text()=="75%" and button(page,"pageSmaller").is_disabled()
        button(page,"pageReset").click()
        close(page)
        load_fixture(page)
        page.locator("#leadButton").click()
        assert page.locator("#memberEngine").input_value()=="hermes"
        assert page.locator("#memberModel").input_value().endswith("/deepseek-v4.1-flash")
        page.locator("#memberModel").fill("qa/alternate")
        button(page,"saveTeam").click()
        page.locator("#drawer").wait_for(state="hidden")
        assert "alternate" in page.locator("#leadButton").inner_text()
        page.locator("#settings").click()
        page.locator("[data-pane=engines]").click()
        assert "qa/alternate" in page.locator("article[data-engine=hermes]").inner_text()
        page.locator("[data-engine-id=opencode]").click()
        assert page.locator("#memberEngine").input_value()=="opencode"
        page.locator("#memberName").fill("设置")
        page.locator("#memberSkill").fill("协作测试")
        page.locator("#memberModel").fill("qa/dry-run")
        button(page,"lead").click()
        button(page,"saveTeam").click()
        page.locator("#drawer").wait_for(state="hidden")
        assert page.locator("#address").text_content()=="设置"
        assert "dry-run" in page.locator("#leadButton").inner_text()
        appearance(page,"theme","light")
        appearance(page,"lang","en")
        assert page.locator("#address").text_content()=="设置"
        assert page.locator("#project b").text_content()=="设置"
        assert page.locator("#prompt").input_value()=="团队 · Settings. 请保留原文。"
        page.locator("#settings").click()
        page.locator("[data-pane=engines]").click()
        assert page.locator("#catalogRows article").first.get_attribute("data-engine")=="opencode"
        close(page)
        page.evaluate("requestClose()")
        assert show(page,"#closeCheck")
        page.locator("[data-exit=cancel]").click()
        assert not show(page,"#closeCheck")
        assert page.locator("#prompt").input_value()=="团队 · Settings. 请保留原文。"
        assert not page.evaluate("state.id")
        assert not any(project.iterdir())
    with isolated(root) as page:
        assert page.locator("#project b").text_content()==project.name
        assert page.locator("#address").text_content()=="设置"
        assert page.locator("#teamCount").text_content()=="4"
        page.locator("#leadButton").click()
        assert page.locator("#memberEngine").input_value()=="opencode"
        assert page.locator("#memberModel").input_value()=="qa/dry-run"
        assert not any(project.iterdir())
    print("PASS: zoom, language, settings, sidebar, model update, lead assignment, persistence and unsent prompt guard")


if __name__=="__main__":
    run()
