from .browser import button


def setup(page,path):
    page.locator("#settings").click()
    page.locator("[data-pane=engines]").click()
    button(page,"register").click()
    page.locator("#toolLabel").fill("离线协议验证")
    page.locator("#toolPath").fill(str(path))
    page.locator("#toolKind").select_option("cli")
    page.locator("#toolModels").fill("fixture/local")
    button(page,"preview").click()
    button(page,"trust").click()
    button(page,"backTeam").click()
    while page.locator(".member-entry").count()>1:
        button(page,"removeMember").click()
    page.locator("#memberEngine").select_option(label="离线协议验证")
    page.locator("#memberName").fill("单人团队")
    button(page,"saveTeam").click()
    page.locator("#drawer").wait_for(state="hidden")
    assert page.locator(".node").count()==1
