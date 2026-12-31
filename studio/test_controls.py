"""Durable user choice, read-only comparison, and attachment order."""
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from .app import App
from .common import HERE; ROOT = HERE.parent / ".ensemble-test-sandbox"
from .project import Project
from .protocol import initial, job, prepare, apply_action
from .test_materials import image


class ControlsTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=ROOT/"work", prefix="flow-test-")
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        folder = self.root/"project"
        folder.mkdir()
        self.project = Project(str(folder))
        self.engines = {key:dict(kind=key,ready=True,image=True) for key in ("hermes","codex")}
        team = [dict(id=k, engine=k, skill=k, model="", effort="", name=k, readonly=True) for k in self.engines]
        state = initial(self.project, dict(members=team, lead="hermes", budget=20, rounds=2), "期末统计")
        state["queue"].append(job("summary","hermes","核对交付","team"))
        apply_action(state,self.project,state["queue"][0],dict(action="clarify",subject="保留几位小数？",
            message="预览和导出需要统一",options=["一位","两位"]),dict(request="start"))
        self.state = state
        self.base = dict(id=state["id"],gate=state["gate"]["id"])
        self.work = App(self.root,None,lambda data:None)
        self.work.st, self.work.engines, self.work.project = state, self.engines, self.project

    async def test_pending_picture(self):
        with patch.object(self.work,"run") as run:
            await self.work.command(dict(self.base,action="supplement",message="按截图调整",reader="codex",
                                         attachments=[image()]))
            run.assert_not_called()
            self.assertEqual(self.state["status"],"waiting")
            self.assertFalse(self.state["verdicts"])
            self.assertEqual(self.state["pendingImages"][0]["kind"],"visual")
            self.assertEqual(self.state["queue"][0]["kind"],"summary")
            with self.assertRaises(ValueError):
                await self.work.command(dict(self.base,action="decide",gate="old",message="一位"))
            await self.work.command(dict(self.base,action="decide",message="两位"))
            run.assert_called_once()
            self.assertEqual(self.state["queue"][0]["choice"],"两位")
            self.assertIn("保留几位小数",self.state["verdicts"][0]["question"])

    async def test_compare_requires_specific_consequences(self):
        with patch.object(self.work,"run"):
            await self.work.command(dict(self.base,action="compare"))
        s=self.state
        s["status"]="running"
        planned=copy.deepcopy(s)
        current=s["queue"][0]
        self.assertIn("pendingQuestion",prepare(s,self.project,current))
        for value in (None,[],[{}],[{},{}],[dict(benefit="显示",cost="修改",verify="预览")]*2):
            with self.subTest(value=value), self.assertRaises(ValueError):
                apply_action(s,self.project,current,dict(action="comparison",message="收到",details=value),dict(request="x"))
            self.assertEqual(planned,s)
        with self.assertRaises(ValueError):
            apply_action(s,self.project,current,dict(action="resolve",message="采用一位"),dict(request="x"))
        apply_action(s,self.project,current,dict(action="comparison",message="舍入精度不同",details=[
            dict(benefit="更短",cost="精度较低",verify="检查 1.25 的显示"),
            dict(benefit="保留第二位",cost="更宽",verify="检查窄屏预览")]),dict(request="x"))
        self.assertEqual(s["gate"]["id"],self.base["gate"])
        self.assertEqual(s["queue"],planned["queue"][1:])
        self.assertFalse(s["verdicts"])
        self.assertEqual(s["status"],"waiting")
        self.assertIn("窄屏",s["feed"][-1]["message"])

    async def test_comparison_can_be_cancelled(self):
        with patch.object(self.work,"run"):
            await self.work.command(dict(self.base,action="compare"))
        self.state["status"]="error"
        await self.work.command(dict(self.base,action="cancelCompare"))
        self.assertEqual(self.state["status"],"waiting")
        self.assertEqual(self.state["queue"][0]["kind"],"summary")
        self.assertFalse(self.state["verdicts"])
        self.assertEqual(self.state["gate"]["id"],self.base["gate"])


    async def test_followup_cannot_decide_or_edit(self):
        s=self.state
        cmd=dict(self.base,action="inquire",generation=1,stage="waiting",role="hermes",message="两种精度有何影响？")
        with self.assertRaises(ValueError):
            await self.work.command(cmd)
        s["turns"]=[dict(role="hermes",native="first",session="base")]
        old=copy.deepcopy(s)
        with patch.object(self.work,"run"):
            await self.work.command(cmd)
        self.assertEqual(self.work.view()["inquiry"],"hermes")
        self.assertEqual(s["status"],"running")
        with self.assertRaises(ValueError):
            await self.work.command(dict(cmd,stage="running"))
        for bad in (dict(action="resolve"),dict(action="complete"),dict(action="dispatch"),
                    dict(action="response", edits=[dict(path="x.txt",after="update")])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                apply_action(s,self.project,s["queue"][0],dict(message="不能越权选择",**bad),dict(request="blocked"))
        apply_action(s,self.project,s["queue"][0],dict(action="list",message="核对文件"),dict(request="entry"))
        apply_action(s,self.project,s["queue"][0],dict(action="response",message="更多位数更精确"),dict(request="exit"))
        self.assertFalse(self.work.view()["inquiry"])
        for k in ("gate","queue","verdicts","drafts","status","team"):
            self.assertEqual(s[k],old[k],k)

    async def test_cancel_followup_keeps_review(self):
        s=self.state
        s.update(status="review",report="等待最终确认",gate=None,queue=[],reviewKey="version1",
                 verification={"summary":"本地验证通过"},conflicts=["pending.txt"],error="有本地修改",
                 turns=[dict(role="hermes",native="first",session="base")])
        orig=copy.deepcopy(s)
        cmd=dict(id=s["id"],action="inquire",generation=1,stage="review",role="hermes",message="哪些内容已验证？")
        with self.assertRaises(ValueError):
            await self.work.command(dict(cmd,key="version0"))
        with patch.object(self.work,"run"):
            await self.work.command(dict(cmd,key="version1"))
        s.update(status="error",verification=None,conflicts=[],error="调用失败")
        with self.assertRaises(ValueError):
            await self.work.command(dict(id=s["id"],action="endInquiry",job="unknown"))
        await self.work.command(dict(id=s["id"],action="endInquiry",job=s["queue"][0]["id"]))
        for k in ("status","queue","verification","conflicts","report","reviewKey","error","verdicts"):
            self.assertEqual(s[k],orig[k],k)


if __name__=="__main__":
    unittest.main()
