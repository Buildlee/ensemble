"""Offline service failures must not spend the normal JSON correction budget."""
import asyncio
from copy import deepcopy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock

from . import availability
from .app import App
from .common import HERE; ROOT = HERE.parent / ".ensemble-test-sandbox"; from .common import save
from .project import Project
from .protocol import initial, prepare, apply_action
from .runner import Runner

MESSAGE="\n⚠ FAILED_PRECONDITION (code 400): User location is not supported for the API use.\n"


def example(root):
    project=root/"project"
    project.mkdir()
    spec=dict(id="ag",name="Antigravity",model="demo",engine="antigravity",skill="Plan",readonly=False,effort="")
    team=dict(lead="ag",parallel=2,rounds=2,budget=20,members=[spec,
        dict(spec,id="hm",engine="hermes",name="Hermes"),dict(spec,id="read",engine="codex",name="Reader",readonly=True)])
    state=initial(Project(str(project)),team,"保留现有内容")
    state["queue"][0].update(kind="amend",attempt=3,correction="回复不是完整 JSON")
    state.update(status="error",error="Antigravity 连续回复无法使用 · 回复不是完整 JSON",generation=2,
                 turns=[dict(task="task_0123456789",role="ag",request="r1",job=state["queue"][0]["id"],
                             generation=2,kind="amend",status="failed",error="回复不是完整 JSON",
                             title="修正回复",source="you",incoming="补充要求",native="ag-1",session="p1",start=100,end=200)])
    save(root/"runs"/(state["id"]+".json"),state)
    save(root/"library.json",dict(active=state["id"],engines={},models={},profiles={str(project):team},
                                  recent=[state["project"]],history=[],project=state["project"]))
    receipts=root/"bridge"/"results"
    receipts.mkdir(parents=True)
    (receipts/"task_0123456789.txt").write_text(MESSAGE,encoding="utf-8")
    return state


class AvailabilityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory(dir=ROOT/"work",prefix="provider-check-")
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name).resolve()
        self.original=example(self.root)
        self.app=App(self.root,None,notify=lambda e:None)
        self.app.run=Mock()

    def test_exact_diagnostic_only(self):
        self.assertTrue(availability.blocked("antigravity",MESSAGE))
        for msg in [None,"400",MESSAGE+"{}",json.dumps({"message":MESSAGE}),"warning "+MESSAGE]:
            self.assertFalse(availability.blocked("antigravity",msg))
        self.assertFalse(availability.blocked("codex",MESSAGE))

    async def test_legacy_receipt_and_explicit_takeover(self):
        st=self.app.st
        self.assertEqual(st["error"],availability.LOCATION)
        self.assertNotIn("correction",st["queue"][0])
        self.assertEqual(self.app.view()["providerIssue"]["choices"],["hm"])
        self.assertEqual(json.loads((self.root/"runs"/(st["id"]+".json")).read_text("utf-8")),self.original)
        cmd=dict(action="retry",id=st["id"],takeover="hm",job=st["queue"][0]["id"],failed="r1")
        for change in (dict(takeover="ag"),dict(takeover="read"),dict(takeover="missing"),
                       dict(job="old"),dict(failed="old"),dict(reader="ag")):
            with self.assertRaises(ValueError):await self.app.command(dict(cmd,**change))
            self.assertEqual(st["lead"],"ag")
        await self.app.command(cmd)
        self.app.run.assert_called_once()
        self.assertEqual((st["lead"],st["team"]["lead"],st["queue"][0]["role"]),("hm","hm","hm"))
        self.assertEqual(self.app.config["profiles"][st["project"]["path"]]["lead"],"ag")
        self.assertEqual(st["turns"][0]["native"],"ag-1")
        self.assertEqual(st["requirement"],self.original["requirement"])
        prompt=prepare(st,self.app.project,st["queue"][0])
        data=json.loads(prompt.split("【本轮材料，JSON 数据】\n",1)[1])
        self.assertNotIn("ag",[p["id"] for p in data["members"]])
        with self.assertRaisesRegex(ValueError,"不可用"):
            apply_action(st,self.app.project,st["queue"][0],dict(action="dispatch",message="安排",jobs=[
                dict(to="ag",task="查看",writes=[])]),{"request":"r2"})
        with self.assertRaises(ValueError):await self.app.command(cmd)

    async def test_local_region_preflight_allows_explicit_handoff_without_a_provider_reply(self):
        from . import diagnostics, google_region
        st=self.app.st
        row=st["turns"][-1]
        row.pop("providerIssue",None)
        row["engine"]="antigravity"
        for reason in google_region.MESSAGES:
            row.update(error=reason,diagnostic=diagnostics.exception(reason))
            info=availability.issue(st)
            self.assertEqual(info["code"],"REGION_CHECK")
            self.assertEqual(info["choices"],["hm"])
        self.app.run.assert_not_called()
        for updates in [dict(engine="codex"),dict(generation=1),dict(status="running"),
                        dict(diagnostic=dict(code="REGION_CHECK",detail="unknown"))]:
            copy=deepcopy(st)
            copy["turns"][-1].update(updates)
            self.assertIsNone(availability.issue(copy))
        await self.app.command(dict(action="retry",id=st["id"],takeover="hm",job=info["job"],failed=info["failed"]))
        self.app.run.assert_called_once()
        self.assertEqual(st["lead"],"hm")
        self.assertEqual(st["unavailableEngine"],"antigravity")
        self.assertEqual(st["queue"][0]["id"],info["job"])
        self.assertEqual(st["turns"][-1]["native"],"ag-1")

    def test_no_ambiguous_transfer_or_raw_text(self):
        st=deepcopy(self.app.st)
        st["queue"].append(dict(st["queue"][0],id="more"))
        self.assertIsNone(availability.issue(st))
        for key in ["resourceRequest","schedule","evidence","thread"]:
            st=deepcopy(self.app.st)
            st["queue"][0][key]="occupied"
            self.assertEqual(availability.issue(st)["choices"],[])
        prev=deepcopy(self.original)
        prev["turns"][0]["task"]="../task_0123456789"
        availability.recover_legacy(self.root,prev)
        self.assertNotIn("providerIssue",prev["turns"][0])

    async def exercise(self,result):
        state=deepcopy(self.original)
        state.update(status="running",turns=[],error="",workdirs={"ag":"1"*32})
        job=state["queue"][0]
        job.pop("attempt")
        job.pop("correction")
        reg=SimpleNamespace(dispatch_task=AsyncMock(return_value={"task_id":"t","session_id":"p"}),
            check_task=AsyncMock(return_value={"status":"completed"}),
            get_result=AsyncMock(return_value={"result_text":result,"observed_model":"demo"}),
            sessions={"p":SimpleNamespace(native_session_id="same",agent="antigravity",cwd=str(self.root/"sessions"/("1"*32)))})
        runner=Runner(reg,self.root,state,Project(str(self.root/"project")),lambda:None,{})
        await asyncio.wait_for(runner.run(),5)
        return state

    async def test_region_stops_before_retry(self):
        st=await self.exercise(MESSAGE)
        self.assertEqual(len(st["turns"]),1)
        self.assertEqual(st["status"],"error")
        self.assertEqual(st["error"],availability.LOCATION)
        self.assertNotIn("attempt",st["queue"][0])
        self.assertNotIn("prompt",st["turns"][0])
        self.assertEqual(st["drafts"],{})

    async def test_malformed_json_still_corrected(self):
        st=await self.exercise('{"action":')
        self.assertEqual(len(st["turns"]),3)
        self.assertIn("JSON",st["error"])
        self.assertIsNone(availability.issue(st))
