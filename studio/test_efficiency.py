"""Native resource assignment, bounded lookup, and idle release invariants."""
import asyncio
from enum import Enum
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from . import resources, native_mcp
from .common import HERE; ROOT = HERE.parent / ".ensemble-test-sandbox"; from .common import uid
from .idle import AdaptiveIdle
from .project import Project
from .protocol import initial, apply_action, prepare
from .runner import on_decision, turn_resource
from .scheduling import select_jobs


class CorrectionTests(unittest.IsolatedAsyncioTestCase):
    def fixture(self, ref):
        prior = dict(session="bridge", native="native")
        current = dict(role="m1", id="task", correction="format", resourceRequest=ref)
        member = dict(resources=[ref])
        receipt = dict(ref=ref, op="read", ok=True, characters=55, private="ignore", text="discard")
        failed = dict(generation=2, role="m1", job="task", status="failed", resource=receipt, **prior)
        state = dict(turns=[failed, dict(role="m2")], generation=2)
        return state, current, member, prior

    async def test_correction_uses_only_matching_receipt(self):
        args = self.fixture("hermes:skill:test")
        with patch("studio.resources.fetch", side_effect=AssertionError("repeated lookup")):
            data, receipt = await turn_resource(*args)
        self.assertIsNone(receipt)
        self.assertTrue(data["ok"])
        self.assertEqual(data["characters"], 55)
        self.assertEqual(set(data), {"ref","op","ok","characters","notice"})

    async def test_no_mcp_repeat_including_failed_call(self):
        for value in (True, False):
            args = self.fixture("ekko:mcp:ekko-studio-api")
            args[0]["turns"][0]["resource"].update(ok=value, op="health")
            with patch("studio.resources.fetch", side_effect=AssertionError("attempted a second probe")):
                data, receipt = await turn_resource(*args)
            self.assertIsNone(receipt)
            self.assertEqual(data["ok"], value)
            self.assertNotIn("http", data)

    async def test_no_reuse_across_jobs_or_sessions(self):
        for change in (dict(session="different"), dict(native="different"), dict(generation=1),
                       dict(job="different"), dict(role="m2"), dict(status="completed")):
            args = self.fixture("ekko:skill:test")
            args[0]["turns"][0].update(change)
            with patch("studio.resources.fetch", return_value=("fresh","receipt")) as call:
                self.assertEqual(await turn_resource(*args), ("fresh","receipt"))
                call.assert_called_once_with("ekko:skill:test", ["ekko:skill:test"])
        args = self.fixture("ekko:skill:test")
        args[2]["resources"] = []
        with self.assertRaisesRegex(ValueError, "资源未分配"):
            await turn_resource(*args)


class NativeTests(unittest.TestCase):
    def setUp(self):
        sandbox = tempfile.TemporaryDirectory(dir=ROOT/"work", prefix="native-test-")
        self.addCleanup(sandbox.cleanup)
        self.home = Path(sandbox.name)
        self.yaml = self.home/"config.yaml"
        self.yaml.write_text('skills:\n  disabled: [offskill]\nmcp_servers:\n  x:\n    enabled: true\n    command: arbitrary\n    env: {secret: privatevalue}\n  gone: {enabled: false}\n', encoding="utf8")
        for sub in ["on", "offskill", ".archive/old", ".hub/cached", "book/dupe", "demo/dupe"]:
            file = self.home/"skills"/sub/"SKILL.md"
            file.parent.mkdir(parents=True)
            file.write_text("# Demo\nprivate body", encoding="utf8")
        self.ekko = self.home/".hermes-web-ui"/".ekko"
        (self.ekko/"config").mkdir(parents=True)
        (self.ekko/"config"/"config.json").write_text(json.dumps({
            "skills":{"enabled":True, "profiles":{"default":{"disabled":["other"]}}},
            "mcp":{"enabled":False,"profiles":{"default":{"servers":{"out":{}}}}}}))
        for sub in ["default/ok","default/other","personal/not-mine"]:
            path = self.ekko/"skills"/sub/"SKILL.md"
            path.parent.mkdir(parents=True)
            path.write_text("OK")
        self.ref = "hermes:skill:on"
        self.person = dict(id="m1",name="One",engine="codex",model="",skill="implementation",
                           resources=[self.ref],readonly=False)
        self.team = dict(lead="m1", budget=24, lookups=2, parallel=3, rounds=1,
                         members=[self.person,dict(self.person,id="m2",name="Two",resources=[])])

    def test_native_filter_and_revocation(self):
        c = resources.catalog(self.home)
        self.assertEqual({i["ref"] for i in c["items"]},{self.ref,"hermes:mcp:x","ekko:skill:ok"})
        for hidden in ["private","arbitrary","secret",str(self.home)]:
            self.assertNotIn(hidden,json.dumps(c))
        self.assertNotIn("resources",resources.independent(self.team)["members"][0])
        resources.check(self.team,self.home)
        data,receipt = resources.fetch(self.ref,[self.ref],self.home)
        self.assertTrue(receipt["ok"])
        self.assertEqual(data["text"],"# Demo\nprivate body")
        self.yaml.write_text("skills: {disabled: ['on']}")
        with self.assertRaises(ValueError):
            resources.check(self.team,self.home)
        self.assertFalse(resources.fetch(self.ref,[self.ref],self.home)[1]["ok"])

    def test_denied_and_invalid_sources(self):
        for ref in [["other:skill:on"],["hermes:skill:../x"], [self.ref,self.ref], "skill", [None]]:
            with self.assertRaises(ValueError):
                resources.validate(ref)
        with self.assertRaises(ValueError):
            resources.fetch(self.ref,[],self.home)
        with patch("studio.native_mcp.probe",side_effect=AssertionError("no external tool")):
            self.assertFalse(resources.fetch("hermes:mcp:x",["hermes:mcp:x"],self.home)[1]["ok"])
        (self.home/"skills"/"on"/"SKILL.md").write_text("password: private-value-123456")
        body,receipt = resources.fetch(self.ref,[self.ref],self.home)
        self.assertFalse(receipt["ok"])
        self.assertNotIn("private-value",str(body))
        self.yaml.write_text("bad: [privatevalue")
        c = resources.catalog(self.home)
        self.assertEqual(c["unavailable"],["hermes"])
        self.assertNotIn("privatevalue",str(c))

    def test_windows_script_casing_requires_same_file(self):
        name = "ekko-studio-api"
        with tempfile.TemporaryDirectory(dir=ROOT/"work") as directory:
            entry = Path(directory).resolve()/"Ekko-Studio-MCP.mjs"
            entry.write_text("// fixture",encoding="utf-8")
            fake_node = entry.parent/"node.exe"
            cfg = dict(command=str(fake_node), args=[str(entry).lower(),"api"],
                       env={"HERMES_WEB_UI_URL":native_mcp.URL})
            with patch.object(native_mcp,"NODE",fake_node), patch.object(native_mcp,"SCRIPT",entry):
                if native_mcp.os.name == "nt":
                    self.assertEqual(native_mcp.operation(name,cfg),"health")
                else:
                    self.assertIsNone(native_mcp.operation(name,cfg))
                with patch.object(Path,"samefile",return_value=False):
                    self.assertIsNone(native_mcp.operation(name,cfg))
                for args in ([],[None,"api"],[str(entry.parent/"other.mjs"),"api"],
                             [str(entry).lower(),"other"],[str(entry),"api","extra"]):
                    self.assertIsNone(native_mcp.operation(name,dict(cfg,args=args)))

    def test_native_tool_boundary(self):
        name = "ekko-studio-api"
        fake_node = Path(r"C:\fixture\node.exe")
        fake_script = Path(r"C:\fixture\ekko-studio-mcp.mjs")
        conf = {"command":str(fake_node), "args":[str(fake_script),"api"],
                "env":{"HERMES_WEB_UI_URL":native_mcp.URL}}
        with patch.object(native_mcp,"NODE",fake_node), patch.object(native_mcp,"SCRIPT",fake_script):
            self.assertEqual(native_mcp.operation(name,conf),"health")
            for change in ({"command":"cmd"}, {"args":["--eval", "whoami"]}, {"tools":[]},
                           {"env":{"HERMES_WEB_UI_URL":"https://example.com"}}):
                self.assertIsNone(native_mcp.operation(name,dict(conf, **change)))
        with self.assertRaises(ValueError):
            native_mcp.probe("ekko-studio-browser","health")
        with patch("studio.native_mcp._exchange",side_effect=[
                {"capabilities":{"tools":{}}}, None,
                {"tools":[{"name":"ekko_studio_api_request"}]},
                {"content":[{"text":'{"status":200,"headers":{"sensitive":"omit"}}'}]}]) as calls:
            data=native_mcp._call(None,"health")
            self.assertNotIn("sensitive",str(data))
            self.assertEqual(calls.call_args.args[2]["arguments"], {"path":"/health","method":"GET"})

    def test_dispatch_guides_short_assignment_and_current_dependencies(self):
        directory = self.home/"project"
        directory.mkdir()
        project = Project(str(directory))
        st = initial(project, self.team, "请 @Two 参与审查")
        st["notes"] = ["重要的补充信息"]
        prompt = prepare(st,project,st["queue"][0])
        self.assertIn("最多 1800 字",prompt)
        self.assertIn("同一次 jobs",prompt)
        self.assertIn("核对参与结果",prompt)
        self.assertIn("重要的补充信息",prompt)
        self.assertEqual(len(st["queue"]),1)

    def _plan(self):
        directory = self.home/"project"
        directory.mkdir()
        (directory/"ok.txt").write_text("1\n2\n3\n4")
        self.project = Project(str(directory))
        self.st = initial(self.project,self.team,"develop")
        self.step("dispatch",jobs=[
            {"id":"a","to":"m1","task":"a","files":[],"writes":["a.js"]},
            {"id":"b","to":"m2","task":"b","files":[],"writes":["b.js"]},
            {"id":"c","to":"m2","task":"c","after":["a"],"files":[],"writes":[]}])

    def step(self, action, **params):
        row={"request":uid()}
        apply_action(self.st,self.project,self.st["queue"][0],dict(action=action,message=action,**params),row)
        return row

    def test_resource_dispatch(self):
        self._plan()
        with self.assertRaises(ValueError):
            self.step("resource",ref="ekko:skill:ok")
        self.step("resource",ref=self.ref)
        job=self.st["queue"][0]
        self.assertEqual(job["resourceRequest"],self.ref)
        content=resources.fetch(self.ref,[self.ref],self.home)[0]
        self.assertIn("private body",prepare(self.st,self.project,job,content))
        self.step("read",files=["ok.txt"])
        self.assertNotIn("resourceRequest",self.st["queue"][0])
        self.assertNotIn("private body",json.dumps(self.st))

    def test_duplicate_blocks_only_its_dependency_chain(self):
        self._plan()
        self.step("read",files=["ok.txt"])
        dup=self.step("read",files=["ok.txt"])
        self.assertEqual(dup["lookup"]["reason"],"duplicate")
        self.assertTrue(dup["lookup"]["skipped"])
        self.assertNotIn("ok.txt",[x.get("path") for x in self.st["queue"][0]["files"]])
        self.assertIn("查阅已结束",prepare(self.st,self.project,self.st["queue"][0]))
        self.step("list",query="q")
        s = self.st
        self.assertEqual(s["gate"]["kind"],"research")
        self.assertEqual([j["task"] for j,_ in select_jobs(s,{})],["b"])
        on_decision(s,s["gate"]["id"],"使用现有资料")
        self.assertEqual(s["queue"][0]["role"],"m1")
        self.assertNotIn("lookup",s["queue"][0])
        self.assertEqual(s["queue"][0]["schedule"]["key"],"a")
        self.assertNotIn("complete",[e["kind"] for e in s["feed"]])

    def test_stopped_lookups_do_not_reopen_sources(self):
        self._plan()
        self.step("list", query="")
        self.step("read", files=["ok.txt"])
        with patch.object(Project, "source", side_effect=AssertionError("unexpected source read")):
            blocked = self.step("read", files=["ok.txt"])
        self.assertTrue(blocked["lookup"]["skipped"])
        self.assertFalse(self.st["queue"][0]["files"])

    def test_pages_versions_and_productive_action(self):
        self._plan()
        self.step("read",files=["ok.txt"])
        (self.project.root/"ok.txt").write_text("2\n3")
        changed=self.step("read",files=["ok.txt"])
        self.assertEqual(changed["lookup"]["reason"],"limit")
        self.assertFalse(changed["lookup"]["skipped"])
        self.step("complete")
        self.assertNotIn("lookup",self.st["queue"][0])
        self.step("read",files=["ok.txt"])
        self.assertFalse(self.step("read",files=[{"path":"ok.txt","line":2}])["lookup"]["skipped"])
        self.step("complete")
        self.assertIsNone(self.st["gate"])


class Proc(Enum):
    ready = "ready"
    idle_unloaded = "idle_unloaded"


class Stub:
    def __init__(self):
        self._stopping=False
        self._adapters={}
        self.sessions={}
        self.busy=set()
        self.events=[]

    def _busy_task(self,sid):
        return sid in self.busy

    def _cancel_idle(self,sid):
        pass

    def _schedule_idle(self,sid):
        self.events.append("normal")

    def save(self):
        self.events.append("saved")

    async def dispatch_task(self,agent,message,cwd=None,session_id=None):
        self.events.append("dispatched-"+session_id)

    async def stop(self):
        self.events.append("stop")


class SampleRegistry(AdaptiveIdle, Stub):
    pass


class IdleTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.reg=r=SampleRegistry()
        self.adapter=SimpleNamespace(resident=True,can_revive=lambda:True,shutdown=AsyncMock())
        r._adapters["s"]=self.adapter
        r.sessions["s"]=SimpleNamespace(agent="opencode", native_session_id="same",proc_state=Proc.ready)
        r._schedule_idle("s")
        self.addAsyncCleanup(r.stop)

    async def test_retime_and_cancel(self):
        r=self.reg
        st=dict(status="running",turns=[{"role":"a","session":"s"}],queue=[{"role":"a"}])
        r.retime(st)
        self.assertEqual(r.runtime("s")["delay"],120)
        st["queue"]=[]
        r.retime(st)
        self.assertEqual(r.runtime("s")["delay"],60)
        st["status"]="review"
        r.retime(st)
        self.assertEqual(r.runtime("s")["delay"],20)
        lease=r.leases["s"]
        await r.dispatch_task("opencode","hi",session_id="s")
        r._expire("s",lease)
        self.adapter.shutdown.assert_not_awaited()
        self.assertNotIn("s",r.leases)

    async def test_release_and_concurrent_resume(self):
        r=self.reg
        paused=asyncio.Event()
        async def wait(s):
            await paused.wait()
        self.adapter.shutdown.side_effect=wait
        r._expire("s",r.leases["s"])
        resuming=asyncio.create_task(r.dispatch_task("opencode","resume",session_id="s"))
        await r.dispatch_task("other","hi",session_id="t")
        await asyncio.sleep(0)
        self.assertEqual(r.runtime("s")["state"],"releasing")
        self.assertEqual(r.events,["dispatched-t"])
        paused.set()
        await resuming
        self.assertEqual(r.events,["dispatched-t","saved","dispatched-s"])
        self.assertEqual(r.sessions["s"].native_session_id,"same")
        self.assertEqual(r.runtime("s")["state"],"released")

    async def test_busy_and_nonrevivable(self):
        r=self.reg
        r.busy.add("s")
        r._expire("s",r.leases["s"])
        self.adapter.shutdown.assert_not_awaited()
        self.adapter.can_revive=lambda:False
        r._schedule_idle("s")
        self.assertNotIn("s",r.leases)
        self.assertIn("normal",r.events)
