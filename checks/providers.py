"""Opt-in test of real local providers. No prompts or model inference."""
from checks.browser import case, isolated,button,snap
import json
from collections import Counter
from checks.controls import box_fit
root=case('live-providers')
counts={}
with isolated(root,1320,900) as page:
 page.set_default_timeout(52500)
 page.locator("#configTeam").click()
 model=page.locator("#memberModel")
 for key in ["hermes","codex","antigravity","opencode"]:
  if key!="hermes":page.locator("#memberEngine").select_option(key)
  model.click()
  page.wait_for_function("key=>!!state.engines[key].modelCheckedAt&&!pendingModels.size",arg=key)
  n=page.locator("#modelList .picker-row").count()
  print(key,n,page.locator("#modelCount").inner_text(),page.locator("#modelList .picker-provider").all_text_contents(),flush=True)
  assert n and n==page.evaluate("key=>state.engines[key].models.length",key)
  assert page.locator("#modelList [role=option]").count()==n
  assert page.locator("#modelPopup").is_visible()
  box_fit(page)
  snap(page,root,key)
  counts[key]=dict(Counter(page.evaluate("key=>state.engines[key].modelProviders",key)))
  assert counts[key] and sum(counts[key].values())==n
  if key=="opencode":
   assert set(page.evaluate("state.engines.opencode.modelProviders"))=={"opencode-go"}
  if key=="hermes":
   assert page.locator("#modelProvider").count()
   model.press("Escape")
   page.locator("#modelProvider").select_option("deepseek")
   assert page.locator("#modelList .picker-row").count()==counts[key]["deepseek"]
   assert all(v.startswith("deepseek/") for v in page.locator("#modelList .picker-row span").all_text_contents())
   snap(page,root,"deepseek")
   model.press("Escape")
   page.locator("#modelProvider").select_option("opencode-go")
   model.fill("deepseek-v4.1-flash")
   assert page.locator('#modelList .picker-row').get_by_text("opencode-go/deepseek-v4.1-flash",exact=True).count()==1
   model.press("Enter")
   assert model.input_value()=="opencode-go/deepseek-v4.1-flash"
   page.locator("#unlisted summary").click()
   snap(page,root,"excluded")
   page.locator("#unlisted summary").click()
  else:
   model.press("Escape")
  assert not page.locator("#dialogError").inner_text()
 page.locator("#memberEngine").select_option("hermes")
 model.click()
 model.fill("opencode-go/deepseek-v4.1-flash")
 model.press("Enter")
 assert model.input_value()=="opencode-go/deepseek-v4.1-flash"
 button(page,"saveTeam").click()
 page.locator("#drawer").wait_for(state="hidden")
 assert page.evaluate("state.team.members[0].model")=="opencode-go/deepseek-v4.1-flash"
 assert not page.evaluate("state.turns.length")
with isolated(root,1320,900) as page:
 assert page.evaluate("state.team.members[0].model")=="opencode-go/deepseek-v4.1-flash"
 assert page.evaluate("Object.values(state.engines).every(e=>!e.models.length&&!e.modelCheckedAt)")
 assert not page.evaluate("state.turns.length")
 print("PASS live providers, filtered membership, team persistence, no saved listings")
 (root/"provider-counts.json").write_text(json.dumps(counts),encoding="utf8")
