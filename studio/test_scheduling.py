"""Deterministic coverage of scheduling, gates, recovery and draft collisions."""
import asyncio
import json
import tempfile
import unittest

from .common import HERE; ROOT = HERE.parent / ".ensemble-test-sandbox"; from .common import uid
from .project import Project
from .protocol import initial, prepare, apply_action, agent_action, job
from .runner import Runner, on_decision
from .scheduling import select_jobs, pending_dependencies, held_jobs, can_decide
from .engines import validate_team


def assignment(key, role, paths=(), after=(), files=()):
    return dict(id=key, to=role, task=key, after=list(after), files=list(files), writes=list(paths))


class SchedulerTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=ROOT/"work", prefix="schedule-test-")
        self.addCleanup(folder.cleanup)
        self.project = Project(folder.name)
        self.team = dict(lead="m1", budget=24, rounds=1, parallel=3, members=[
            dict(id=f"m{i}", name=f"Agent{i}", engine="codex", model="", effort="", skill="", readonly=i in (1,4))
            for i in range(1,6)])
        self.st = initial(self.project, self.team, "Demo")
        self.plan = [assignment("api","m2",["server.js"]), assignment("ui","m3",["app.js"]),
                     assignment("review","m4",[],["api","ui"],["server.js","app.js"])]

    def dispatch(self, plan=None):
        self.action(self.st["queue"][0], "dispatch", jobs=plan or self.plan)

    def action(self, item, name, **data):
        apply_action(self.st, self.project, item, dict(action=name, message=name, **data), {"request":uid()})

    def ready(self, *active):
        return [j["task"] for j, _ in select_jobs(self.st, set(active))]

    def test_independent_completion_and_readonly(self):
        self.dispatch()
        a,b,c = self.st["queue"][:3]
        self.assertEqual(self.ready(), ["api","ui"])
        self.action(b,"complete",edits=[dict(path="app.js",before=None,after="let a=1;")])
        self.assertEqual(self.ready(a["id"]), [])
        self.assertEqual(pending_dependencies(self.st["queue"],c), ["api"])
        self.action(a,"complete",edits=[dict(path="server.js",before=None,after="let b=2;")])
        self.assertEqual(set(self.st["drafts"]), {"app.js","server.js"})
        self.assertFalse(list(self.project.root.iterdir()))
        self.assertEqual(self.ready(), ["review"])
        with self.assertRaises(ValueError):
            self.action(c,"complete",edits=[dict(path="extra",before=None,after="tamper")])
        with self.assertRaises(ValueError):
            self.action(b, "complete")

    def test_scope_and_validation(self):
        for bad in ([assignment("api","m2",[],["ui"]), assignment("ui","m3",[],["api"])],
                    [assignment("api","m2",[],["missing"])],
                    [assignment("x","m4",["not-ok"])],
                    [assignment("x","m2",["../etc"])],
                    [self.plan[0],self.plan[0]]):
            with self.assertRaises(ValueError):
                self.dispatch(bad)
            self.assertEqual(len(self.st["queue"]),1)
        self.dispatch()
        with self.assertRaisesRegex(ValueError, "范围"):
            self.action(self.st["queue"][0],"complete",edits=[dict(path="app.js",before=None,after="excess")])
        self.assertFalse(self.st["drafts"])

    def test_file_directory_conflict_on_windows(self):
        with self.assertRaisesRegex(ValueError, "目录"):
            self.dispatch([assignment("a","m2",["Config.js"]),assignment("b","m3",["config.js/ui/t.json"])])
        with self.assertRaisesRegex(ValueError, "目录"):
            self.project.stage({},[dict(path="Config.js",before=None,after="abc"),
                                  dict(path="config.js/ui/x.json",before=None,after="{}")],"m2",{})
        self.assertFalse(list(self.project.root.iterdir()))

    def test_ambiguous_receipts_block_dispatch(self):
        self.dispatch()
        first=self.st["queue"][0]
        row={"job":first["id"],"task":"receipt"}
        for broken in ({"job":"missing","task":"orphan"},{"job":first["id"],"task":"other"}):
            self.st["turns"]=[row,broken]
            with self.assertRaisesRegex(ValueError, "回执"):
                select_jobs(self.st,{})

    def test_exclusion_and_legacy(self):
        self.dispatch([self.plan[0], assignment("second","m2",["other.js"]),
                       assignment("writer","m3",["Server.js"]), assignment("reader","m4",[],[],["SERVER.js"]),
                       assignment("other","m5",["other.js"])])
        self.assertEqual(self.ready(), ["api","other"])
        self.set_serial()

    def set_serial(self):
        self.st = initial(self.project, self.team, "old plan")
        self.dispatch([dict(to="m2",task="old1"),dict(to="m3",task="old2")])
        self.assertEqual(self.ready(), ["old1"])
        self.assertEqual(self.ready(self.st["queue"][0]["id"]), [])

    def test_budget_and_recovery(self):
        self.dispatch()
        a,b = self.st["queue"][:2]
        self.st["allowance"] = 1
        self.assertEqual(self.ready(),["api"])
        self.assertEqual(self.ready(a["id"]),[])
        self.st["turns"] = [{"job":a["id"],"task":"old_ticket"}]
        self.assertEqual(select_jobs(self.st,{}), [(a,self.st["turns"][0])])
        self.assertEqual(self.ready(a["id"]),[])
        self.st["allowance"] = 2
        self.st["turns"].append({"job":b["id"],"task":"second_ticket"})
        self.assertEqual(self.ready(), ["api","ui"])
        self.assertEqual(self.ready(a["id"]), ["ui"])

    def test_capacity_is_an_integer(self):
        engines = {"codex":{"ready":True,"kind":"cli"}}
        for invalid in (True,0,9,None,"1"):
            with self.assertRaises(ValueError):
                validate_team({**self.team,"parallel":invalid}, engines)
        self.team["parallel"] = 1
        self.dispatch()
        self.assertEqual(self.ready(),["api"])

    def test_consultation_blocks_review_through_decision(self):
        self.dispatch()
        a,b,c = self.st["queue"][:3]
        self.action(b,"consult",to="m2")
        self.assertEqual(self.ready(a["id"]),[])
        self.action(a,"complete")
        for action, data in [("reply",{}),("conflict",{}),("ask",{"options":["X","Y"]})]:
            self.assertEqual(pending_dependencies(self.st["queue"],c),["ui"])
            self.action(self.st["queue"][0],action,**data)
        self.assertEqual(self.st["status"],"waiting")
        on_decision(self.st,self.st["gate"]["id"],"X")
        self.st["status"]="running"
        for action in ("resolve","ack","complete"):
            self.assertEqual(pending_dependencies(self.st["queue"],c),["ui"])
            self.action(self.st["queue"][0],action)
        self.assertEqual(self.ready(),["review"])

    def test_latest_partial_draft_is_delivered_after_disagreement(self):
        self.dispatch()
        a,b = self.st["queue"][:2]
        self.action(a,"complete")
        self.action(b,"consult",to="m2")
        self.action(self.st["queue"][0],"reply")
        self.action(self.st["queue"][0],"progress",edits=[
            dict(path="app.js",before=None,after="let key = 'oldName';")])
        self.action(self.st["queue"][0],"conflict")
        self.action(self.st["queue"][0],"ask",options=["first","second"])
        on_decision(self.st,self.st["gate"]["id"],"first")
        self.st["status"]="running"
        self.action(self.st["queue"][0],"resolve")
        self.action(self.st["queue"][0],"ack")
        item=self.st["queue"][0]
        self.assertFalse(item["files"])
        prompt=prepare(self.st,self.project,item)
        self.assertIn("let key = 'oldName';",prompt)
        self.assertIn("app.js",self.st["seen"]["m3"])
        self.action(item,"complete",edits=[dict(path="app.js",before="oldName",after="newName")])
        self.assertIn("newName",self.st["drafts"]["app.js"]["after"])
        self.assertEqual(self.ready(),["review"])

    async def test_a_freed_slot_starts_dependents_without_waiting_for_all(self):
        self.dispatch([*self.plan, assignment("doc","m5",["help.md"],["api"])])
        started, released = asyncio.Event(), asyncio.Event()
        order=[]
        async def call(j,r):
            name=j["task"]
            order.append(name)
            if name=="api":
                await started.wait()
            elif name=="ui":
                started.set()
                await released.wait()
            elif name=="doc":
                released.set()
            self.action(j, "finish" if j["kind"]=="summary" else "complete")
        runner=Runner(None,None,self.st,self.project,lambda:None,{})
        runner.turn=call
        await asyncio.wait_for(runner.run(),2)
        self.assertEqual(self.st["status"],"review")
        self.assertEqual(order[:4],["api","ui","doc","review"])

    async def test_failure_or_pause_retains_other_receipts(self):
        for fail in (True, False):
            self.st = initial(self.project,self.team,"demo")
            self.dispatch()
            called=[]
            async def call(j,r):
                called.append(j["task"])
                if j["task"]=="api":
                    if fail:
                        raise ValueError("mock failure")
                    self.st["pauseRequested"]=True
                await asyncio.sleep(.01)
                self.action(j, "complete")
            runner=Runner(None,None,self.st,self.project,lambda:None,{})
            runner.turn=call
            await runner.run()
            self.assertEqual(called,["api","ui"])
            self.assertEqual(self.st["status"],"error" if fail else "paused")
            self.assertEqual(self.ready(),["api"] if fail else ["review"])

    async def test_stop_joins_every_child(self):
        self.dispatch()
        both=asyncio.Event()
        running=set()
        async def call(j,r):
            running.add(j["task"])
            if len(running)==2:
                both.set()
            try:
                await asyncio.Event().wait()
            finally:
                running.remove(j["task"])
        runner=Runner(None,None,self.st,self.project,lambda:None,{})
        runner.turn=call
        outer=asyncio.create_task(runner.run())
        await asyncio.wait_for(both.wait(),2)
        outer.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await outer
        self.assertEqual(running,set())
        self.assertEqual(self.st["status"],"paused")
        self.assertEqual(self.ready(),["api","ui"])

    def raise_question(self, work, peer):
        self.action(work,"consult",to=peer)
        self.action(self.st["queue"][0],"reply")
        self.action(self.st["queue"][0],"conflict")
        self.action(self.st["queue"][0],"ask",subject=work["task"]+"?",options=["X","Y"])
        self.st["status"]="running"

    def test_two_questions_hold_their_own_dependencies_across_restart(self):
        self.dispatch([*self.plan,assignment("manual","m5",["manual.md"]),
                       assignment("scan","m4",[],[],["app.js"])])
        a,b,c,independent=self.st["queue"][:4]
        self.raise_question(a,"m3")
        first=self.st["gate"]["id"]
        self.raise_question(b,"m2")
        self.st=json.loads(json.dumps(self.st))
        gates=self.st["gateBacklog"]
        self.assertEqual(len(gates),1)
        second=gates[0]["id"]
        self.assertNotEqual(second,first)
        self.assertEqual(self.ready(),["manual"])
        self.assertEqual(pending_dependencies(self.st["queue"],c,held_jobs(self.st)),["api","ui"])
        self.action(independent,"complete")
        self.assertEqual(self.ready(),[])
        with self.assertRaises(ValueError):
            on_decision(self.st,second,"Y")
        on_decision(self.st,first,"X")
        self.assertEqual(self.st["gate"]["id"],second)
        self.assertTrue(can_decide(self.st))
        with self.assertRaises(ValueError):
            on_decision(self.st,first,"Y")
        for action in ("resolve","ack","complete"):
            self.assertEqual(self.ready(),["api"])
            self.assertEqual(self.st["queue"][0]["choice"],"X")
            self.action(self.st["queue"][0],action)
        self.assertEqual(self.ready(),[])
        self.assertEqual(pending_dependencies(self.st["queue"],c,held_jobs(self.st)),["ui"])
        on_decision(self.st,second,"Y")
        self.assertFalse(held_jobs(self.st))
        self.assertFalse(can_decide(self.st))
        for action in ("resolve","ack","complete"):
            self.assertEqual(self.ready(),["ui"])
            self.assertEqual(self.st["queue"][0]["choice"],"Y")
            self.action(self.st["queue"][0],action)
        self.assertEqual(self.ready(),["review"])
        self.action(self.st["queue"][0],"complete")
        self.assertEqual(self.ready(),["scan"])

    def test_peer_unavailable_keeps_files_but_not_unrelated_sessions(self):
        self.dispatch([*self.plan,assignment("scan","m4",[],[],["APP.js"]),
                       assignment("outside","m5",["manual.md"])])
        a,b=self.st["queue"][:2]
        self.action(b,"consult",to="m2")
        self.assertEqual(self.ready(a["id"]),["outside"])
        self.action(a,"complete")
        self.assertEqual(self.ready(),["ui","outside"])
        self.action(self.st["queue"][0],"reply")
        self.assertEqual(self.ready(),["ui","outside"])

    def test_held_branch_reuses_spare_session_but_not_call_budget(self):
        self.st["team"]["parallel"]=1
        self.dispatch([*self.plan,assignment("extra","m2",["help.md"])])
        a,b=self.st["queue"][:2]
        self.raise_question(a,"m3")
        self.assertEqual(self.ready(),["ui"])
        self.assertEqual(self.ready(b["id"]),[])
        self.action(b,"complete")
        self.assertEqual(self.ready(),["extra"])
        self.st["allowance"]=len(self.st["turns"])
        self.assertEqual(self.ready(),[])

    async def test_summary_cannot_run_during_confirmation(self):
        self.dispatch([self.plan[0]])
        self.raise_question(self.st["queue"][0],"m3")
        self.assertEqual(self.ready(),[])
        runner=Runner(None,None,self.st,self.project,lambda:None,{})
        await asyncio.wait_for(runner.run(),2)
        self.assertEqual(self.st["status"],"waiting")
        self.assertEqual(len(self.st["turns"]),0)
        with self.assertRaises(ValueError):
            self.action(self.st["queue"][0],"finish")

    def test_side_calls_do_not_block_other_work_or_let_decisions_overtake_images(self):
        self.dispatch()
        a,b=self.st["queue"][:2]
        self.raise_question(a,"m3")
        q=job("compare","m1","compare","you")
        self.st["queue"].insert(0,q)
        self.assertFalse(can_decide(self.st))
        self.assertEqual(self.ready(),["compare","ui"])
        self.assertEqual(self.ready(q["id"]),["ui"])
        self.st["queue"].pop(0)
        on_decision(self.st,self.st["gate"]["id"],"X")
        self.st["queue"][:0]=[job("inquiry","m4","question","you"),job("visual","m5","image","you")]
        self.assertEqual(self.ready(),["question","ui"])
        self.st["queue"].pop(0)
        self.assertEqual(self.ready(),["image","ui"])
        self.st["queue"].pop(0)
        self.assertEqual(self.ready(),["api","ui"])

    def test_opencode_inert_progress_echo_never_runs_as_an_action(self):
        self.dispatch()
        item=self.st["queue"][1]
        request={"action":"read","message":"check","files":["server.js"]}
        echo={"action":"progress","message":"","edits":[],"files":["app.js"]}
        def combine(a,b):
            return json.dumps(a)+"\n\n<system>"+json.dumps(b)+"</system>"
        raw=combine(request,echo)
        self.assertEqual(agent_action(raw,"opencode",item),(request,True))
        self.assertEqual(agent_action(json.dumps(request),"opencode",item),(request,False))
        with self.assertRaises(ValueError):
            agent_action(raw,"codex",item)
        for bad in [combine(request,{**echo,"edits":[{"after":"ignore"}]}),
                    combine(request,{**echo,"files":["other"]}),combine(request,{**echo,"message":"do more"}),
                    combine(request,{**echo,"extra":1}),combine({**request,"action":"complete"},echo),
                    raw+" extra",json.dumps(request)+json.dumps(echo),raw+raw,
                    '{"action":"read","action":"list"}',"<system>"+json.dumps(request)+"</system>"]:
            with self.subTest(data=bad), self.assertRaises(ValueError):
                agent_action(bad,"opencode",item)
        self.assertFalse(self.st["drafts"])
