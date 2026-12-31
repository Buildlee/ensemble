"""Review service recovery against an isolated worker. Never start a live agent."""
from .browser import case, isolated, snap, appearance
from studio.test_availability import example
from studio.common import read, save
from studio import diagnostics, google_region


def run():
    root=case("region")
    before=example(root)
    with isolated(root,width=1390,height=886) as page:
        page.wait_for_function("()=>!!state?.providerIssue")
        page.wait_for_function("()=>document.querySelector('[data-act=serviceOptions]')")
        assert "当前访问地区" in page.locator("#gate").inner_text()
        assert "JSON" not in page.locator("#gate").inner_text()
        assert page.locator("#gate [data-act=retry]").count()==0
        snap(page,root,"region")
        page.locator("[data-step=paused] [data-act=serviceOptions]").click()
        page.locator("#drawer[data-mode=service]").wait_for()
        assert page.locator("#drawer [data-act=transferLead]").count()==1
        assert "Hermes" in page.locator("#drawer [data-act=transferLead]").inner_text()
        snap(page,root,"options")
        page.keyboard.press("Escape")
        page.locator("#drawer").wait_for(state="hidden")
        appearance(page,"lang","en")
        page.locator("#gate [data-act=serviceOptions]").click()
        page.locator("#drawer[data-mode=service]").wait_for()
        page.set_viewport_size({"width":675,"height":705})
        assert "Take over" in page.locator("#drawer [data-act=transferLead]").inner_text()
        assert page.locator("#drawerBody").evaluate("n=>n.scrollWidth<=n.clientWidth+2")
        snap(page,root,"small")
        # Verify what the button sends without triggering a paid call.
        page.evaluate("""()=>{window.confirmed=[];const send=command;
           command=async(action,data)=>{if(action!=='retry')return send(action,data);
           window.confirmed.push(data);return {}}}""")
        page.locator("#drawer [data-act=transferLead]").click()
        page.locator("#drawer").wait_for(state="hidden")
        assert page.evaluate("confirmed")==[dict(job=before["queue"][0]["id"],failed="r1",takeover="hm")]
    assert read(root/"runs"/(before["id"]+".json"))==before
    print("PASS old receipt recognized, no automatic retry, handoff and stale state controls")


def preflight():
    root=case("region-preflight")
    before=example(root)
    before["error"]=google_region.BLOCKED
    before["turns"][-1].update(engine="antigravity",error=google_region.BLOCKED,
                                 diagnostic=diagnostics.exception(google_region.BLOCKED))
    path=root/"runs"/(before["id"]+".json")
    save(path,before)
    with isolated(root,width=1240,height=810) as page:
        page.wait_for_function("()=>state?.providerIssue?.code==='REGION_CHECK'")
        page.evaluate("""()=>{window.retries=[];const send=command;
            command=async(action,data)=>{
                if(action!=="retry")return send(action,data);
                retries.push(data);return {};
            }}""")
        page.locator("#gate [data-act=showFailure]").click()
        page.locator("#drawer [data-act=serviceOptions]").click()
        page.locator("#drawer[data-mode=service]").wait_for()
        assert "REGION_CHECK" in page.locator("#drawer").inner_text()
        assert "HTTP 400" not in page.locator("#drawer").inner_text()
        assert page.evaluate("retries")==[]
        page.locator("#drawer [data-act=transferLead][data-id=hm]").click()
        page.locator("#drawer").wait_for(state="hidden")
        assert page.evaluate("retries")==[dict(job=before["queue"][0]["id"],failed="r1",takeover="hm")]
    assert read(path)==before
    print("PASS preflight transfer uses the selected member and preserves the original run")


if __name__=="__main__":
    run()
    preflight()
