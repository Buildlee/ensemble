"""Exercise deployed UI components on the desktop worker's isolated profile."""
from .picker_fixture import fixture_picker, load_fixture
from .browser import appearance, button, case, isolated, snap
from .display import close, resize
from .workbench import fit


def picker(page,root,name,shot=None):
    field=page.locator("#"+name)
    field.scroll_into_view_if_needed()
    previous=field.input_value()
    field.click()
    page.wait_for_function("(id)=>document.getElementById(id).matches(':open')",arg=name)
    metrics=field.evaluate("""e=>{
      const pop=getComputedStyle(e,'::picker(select)'), r=e.getBoundingClientRect();
      return {surface:pop.backgroundColor,field:getComputedStyle(e).backgroundColor,
              appearance:pop.appearance,width:r.width,fg:pop.color,
              label:e.labels.length||e.getAttribute("aria-label")};
    }""")
    assert metrics["surface"]==metrics["field"] and metrics["appearance"]=="base-select",(name,metrics)
    assert metrics["width"]>70 and metrics["label"] and metrics["fg"]!=metrics["surface"]
    if shot:snap(page,root,shot)
    page.keyboard.press("Escape")
    assert field.input_value()==previous and not field.evaluate("e=>e.matches(':open')")


def box_fit(page):
    page.locator("#modelPopup").wait_for(state="visible")
    result=page.locator("#modelPopup").evaluate("""e=>{
      const r=e.getBoundingClientRect(),input=document.getElementById("memberModel"),
            anchor=input.getBoundingClientRect(),list=e.querySelector('[role=listbox]');
      const bottom=document.getElementById("drawerFoot").getBoundingClientRect().top;
      const inside=r.left>=0&&r.top>=0&&r.right<=innerWidth+.5&&r.bottom<=Math.min(bottom,innerHeight)+.5;
      const active=document.getElementById(input.getAttribute("aria-activedescendant"));
      const hit=!!list.contains(document.elementFromPoint(r.left+r.width/2,r.top+18));
      return [inside,hit,r.bottom<=anchor.top||r.top>=anchor.bottom,
        getComputedStyle(e).backgroundColor===getComputedStyle(input).backgroundColor,
        !active||list.contains(active),list.scrollWidth<=list.clientWidth+2,
        list.clientHeight>=32,r.toJSON(),anchor.toJSON()];
    }""")
    assert all(result[:7]),(page.viewport_size,result)


def general(page,root,tag):
    page.locator("#settings").click()
    page.locator("[data-pane=engines]").click()
    before=page.locator("#catalogRows article").count()
    assert before>=4 and page.locator(".engine-count").count()==before
    button(page,"detect").click()
    page.wait_for_function("()=>!busy")
    assert page.locator("#catalogRows article").count()==before
    assert page.locator("#dialogStatus").is_visible() and not page.locator("#toast").inner_text()
    snap(page,root,"engines-"+tag)
    page.locator("[data-pane=general]").click()
    snap(page,root,"general-"+tag)
    page.locator("[data-pane=engines]").click()
    button(page,"register").click()
    picker(page,root,"toolKind","toolKind-"+tag)
    page.locator("#toolKind").select_option("cli")
    picker(page,root,"toolParser","toolParser-"+tag)
    snap(page,root,"extension-"+tag)
    close(page)
    page.locator("#project").click()
    snap(page,root,"project-"+tag)
    close(page)
    page.locator("#toggleSidebar").click()
    snap(page,root,"sidebar-"+tag)
    page.locator("#history").click()
    snap(page,root,"history-"+tag)
    close(page)
    if not page.locator("#sidebar").is_visible():page.locator("#toggleSidebar").click()
    button(page,"help").click()
    english = page.locator("html").get_attribute("lang") == "en"
    assert page.title() == "Ensemble"
    assert page.locator("#drawerTitle").inner_text() == ("Ensemble Help" if english else "Ensemble 使用帮助")
    page.locator("#drawerTitle img").evaluate("el => el.decode()")
    assert page.locator("#drawerTitle img").get_attribute("src") == "ensemble.svg"
    snap(page,root,"help-"+tag)
    close(page)
    if page.locator("#sidebar").is_visible():page.locator("#closeSidebar").click()
    # Exercise the actual error renderer without submitting an image.
    page.evaluate("""()=>{
       const options=readerOptions();
       if(!options.length)throw Error("expected a local image reader");
       const prev=state;
       state={...state,status:"error",error:"Image read failed",queue:[{id:"sample",kind:"visual",role:options[0].id}]};
       paintGate();
       state=prev;
    }""")
    picker(page,root,"retryReader","retryReader-"+tag)
    page.evaluate("paintGate()")
    assert not page.locator("#retryReader").count()


def routine(page,root,tag):
    load_fixture(page)
    page.locator("#leadButton").click()
    model=page.locator("#memberModel")
    assert model.get_attribute("role")=="combobox"
    assert not page.locator("datalist, #choicesModel, input[list]").count()
    assert page.locator("#template").is_disabled()==(tag=="dark")
    if tag=="dark":
        button(page,"templateForm").click()
        page.locator("#templateName").fill("Local team")
        button(page,"saveTemplate").click()
        page.locator("#template:not(:disabled)").wait_for()
        button(page,"readModels").click()
        page.wait_for_function("()=>!busy")
    picker(page,root,"template","template-"+tag)
    picker(page,root,"memberEngine","memberEngine-"+tag)
    snap(page,root,"team-"+tag)
    assert not page.locator("#memberRO").is_checked()
    page.locator("#memberRO").focus()
    page.keyboard.press("Space")
    assert page.locator("#memberRO").is_checked()
    page.keyboard.press("Space")
    original=model.input_value()
    page.locator("#modelToggle").click()
    box_fit(page)
    assert model.get_attribute("aria-expanded")=="true"
    count=page.evaluate("state.engines.hermes.models.length")
    assert page.locator("#modelList [role=option]").count()==count
    assert page.locator("#modelList [aria-selected=true]").count()==1
    assert page.locator("#modelList [role=group]").count()==2
    snap(page,root,"models-"+tag)
    model.press("Control+a")
    page.keyboard.type("deepseek")
    box_fit(page)
    assert page.locator("#modelList .picker-row").count()>=1
    assert page.locator("#modelList .picker-row").evaluate_all("a=>a.every(e=>e.innerText.toLowerCase().includes('deepseek'))")
    snap(page,root,"filtered-"+tag)
    model.press("Escape")
    assert model.input_value()==original and page.locator("#drawer").is_visible()
    assert not page.locator("#modelPopup").is_visible()
    model.press("ArrowDown")
    model.press("ArrowDown")
    active=model.get_attribute("aria-activedescendant")
    expected=page.locator("#"+active+" span").inner_text()
    model.press("Enter")
    assert model.input_value()==expected and not page.locator("#modelPopup").is_visible()
    assert page.locator(".member-entry.on small").get_attribute("title")==expected
    page.locator("#memberName").fill("Custom name")
    assert page.locator(".member-entry.on b").inner_text()=="Custom name"
    page.locator("#memberSkill").fill("Custom skill")
    model.fill("local/no-result-widget")
    assert page.locator("#modelList .model-empty").is_visible()
    snap(page,root,"empty-"+tag)
    model.press("Tab")
    assert model.input_value()=="local/no-result-widget"
    button(page,"readModels").click()
    page.wait_for_function("()=>!busy")
    assert model.input_value()=="local/no-result-widget"
    assert page.locator("#memberName").input_value()=="Custom name"
    assert page.locator(".member-entry.on b").inner_text()=="Custom name"
    assert page.locator("#memberSkill").input_value()=="Custom skill"
    assert page.locator("#modelNotice").is_visible() and not page.locator("#dialogError").inner_text()
    model.click()
    page.locator(".picker-row").get_by_text(original,exact=True).click()
    assert model.input_value()==original
    model.click()
    assert model.evaluate("""e=>e.dispatchEvent(new KeyboardEvent('keydown',
      {key:'Enter', bubbles:true, cancelable:true, isComposing:true}))""")
    assert model.get_attribute("aria-expanded")=="true"
    page.locator("#memberName").click()
    assert model.get_attribute("aria-expanded")=="false"
    page.locator("#memberEngine").select_option("codex")
    assert model.input_value()==""
    model.click()
    box_fit(page)
    page.wait_for_function("()=>!pendingModels.size")
    snap(page,root,"codex-"+tag)
    values=page.evaluate("state.engines.codex.modelEfforts")
    for key,levels in list(values.items())[:2]:
        model.fill(key)
        model.press("Enter")
        assert page.locator("#memberEffort").evaluate("e=>Array.from(e.options).slice(1).map(o=>o.value)")==levels
    if values:picker(page,root,"memberEffort","memberEffort-"+tag)
    assert not page.locator("#dialogError").inner_text()
    close(page)


def compact(page,root,tag):
    page.locator("#configTeam").click()
    for w,h in ((1180,760),(904,640),(880,600),(600,500),(390,580),(320,390),(280,192)):
        resize(page,w,h)
        fit(page,["#drawer","#drawerBody",".team-layout",".teamFields","#modelFields",".limits"])
        field=page.locator("#memberModel")
        field.evaluate("e=>e.scrollIntoView({block:'center'})")
        field.click()
        box_fit(page)
        if w in (390,904,280):snap(page,root,tag+"-narrow-"+str(w))
        field.press("Escape")
        assert not page.locator("#modelPopup").is_visible()
    close(page)
    resize(page,1440,900)


def run():
    root=case("controls")
    with isolated(root,1440,900) as page:
        fixture_picker(page)
        for tag,lang in (("dark","zh-CN"),("light","en")):
            appearance(page,"theme",tag)
            appearance(page,"lang",lang)
            snap(page,root,"start-"+tag)
            general(page,root,tag)
            routine(page,root,tag)
            compact(page,root,tag)
            assert not page.evaluate("state.id||state.project||state.turns.length")
            print(tag,"menus, keyboard, search, refresh, drafts and 7 sizes",flush=True)
    with isolated(root,1176,760,scale=1.5) as page:
        fixture_picker(page)
        load_fixture(page)
        page.locator("#configTeam").click()
        page.locator("#memberModel").click()
        box_fit(page)
        assert page.evaluate("devicePixelRatio")==1.5
        snap(page,root,"scale-150")
        page.emulate_media(forced_colors="active",reduced_motion="reduce")
        field=page.locator("#memberModel")
        field.press("ArrowDown")
        box_fit(page)
        assert page.locator("#modelList .active").evaluate("e=>getComputedStyle(e).outlineStyle!='none'")
        assert page.locator("#modelToggle svg").evaluate("e=>getComputedStyle(e).transitionDuration=='0s'")
        snap(page,root,"forced-colors")
        field.press("Escape")
        close(page)
    print("PASS: picker surfaces, all settings, help, templates, model filtering and image retry UI")


if __name__=="__main__":
    run()
