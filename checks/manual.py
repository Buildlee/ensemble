"""Exercise the offline guide from its final file URL. No external resources."""
from playwright.sync_api import sync_playwright
from studio.common import HERE
from .browser import case, snap


def run():
    root=case("guide")
    errors=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",headless=True)
        page=browser.new_page(viewport=dict(width=1280,height=840),color_scheme="light",offline=True)
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:errors.append("nonlocal request") if r.url.startswith(("http:", "https:")) else None)
        page.goto((HERE/"使用说明.html").as_uri())
        assert page.title()=="Ensemble · 使用说明与实测"
        assert page.locator("header b").inner_text()=="Ensemble"
        assert "Ensemble.exe" in page.locator("#use").inner_text()
        logo=page.locator("header img")
        assert logo.evaluate("img=>img.complete && img.naturalWidth>0")
        assert logo.get_attribute("src")==page.locator("link[rel=icon]").get_attribute("href")
        assert page.locator(".scene img").count()==7
        assert page.locator(".scene img").evaluate_all("imgs=>imgs.every(i=>i.complete && i.naturalWidth>=1050)")
        assert page.locator("tbody tr").count()==4
        assert "{{" not in page.locator("body").inner_text()
        assert page.locator("a").evaluate_all("a=>a.every(i=>i.hash.length>0 && document.querySelector(i.hash))")
        snap(page,root,"guide")
        for i in range(7):
            page.locator("#tab"+str(i)).click()
            assert page.locator(".scene:visible").get_attribute("id")=="scene"+str(i)
            page.locator(".scene:visible .photo").click()
            page.locator("#zoom").click()
            assert page.locator(".zoomPane.full img").evaluate("img=>img.width===img.naturalWidth")
            page.keyboard.press("Escape")
            assert not page.locator("#viewer").is_visible()
        page.locator("#next").click()
        assert page.locator("#scene0").is_visible()
        page.locator("#tab0").focus()
        page.keyboard.press("ArrowRight")
        assert page.locator("#scene1").is_visible()
        page.emulate_media(color_scheme="dark")
        for width in (960,390,320):
            page.set_viewport_size(dict(width=width,height=795))
            for i in range(7):
                page.locator("#tab"+str(i)).click()
                assert page.evaluate("()=>document.documentElement.scrollWidth<=innerWidth+1"),(width,i)
            page.evaluate("scrollTo(0,0)")
            if width==390:snap(page,root,"narrow")
            page.locator(".scene:visible .photo").click()
            page.locator("#zoom").click()
            assert page.locator(".zoomPane").evaluate("e=>e.scrollWidth>e.clientWidth")
            page.locator("#dismiss").click()
        assert not errors,errors
        browser.close()
    print("PASS offline local file, all 7 screenshots, navigation, full size, Escape, light/dark, 320–1280px")


if __name__=="__main__":
    run()
