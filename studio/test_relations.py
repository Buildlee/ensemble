"""Routing, actual handoffs, permission checks, and restart-safe direct review."""
import json
import tempfile
import unittest

from .common import HERE; ROOT = HERE.parent / ".ensemble-test-sandbox"; from .common import uid
from .project import Project
from .protocol import apply_action, initial, prepare
from .runner import on_decision
from .scheduling import select_jobs
from .test_scheduling import assignment


class DirectTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=ROOT/"work", prefix="direct-test-")
        self.addCleanup(folder.cleanup)
        self.project = Project(folder.name)
        self.team = dict(lead="m5", budget=32, rounds=1, parallel=4, members=[
            dict(id=f"m{i}", name=f"Member{i}", engine="codex", model="", effort="",
                 skill="", readonly=i in (3, 5)) for i in range(1, 6)])
        self.st = initial(self.project, self.team, "检查交接")
        self.jobs = [
            assignment("api", "m1", ["one.txt"]),
            assignment("ui", "m2", ["two.txt"]),
            dict(assignment("check", "m3", [], ["api", "ui"], ["one.txt", "two.txt"]), purpose="review"),
            assignment("docs", "m4", ["notes.txt"]),
            assignment("after", "m1", [], ["check"]),
        ]

    def act(self, action, item=None, **data):
        apply_action(self.st, self.project, item or self.st["queue"][0],
                     dict(action=action, message=data.pop("message", action), **data), {"request": uid()})

    def prompt(self, item=None):
        raw = prepare(self.st, self.project, item or self.st["queue"][0])
        return json.loads(raw.split("【本轮材料，JSON 数据】\n")[-1])

    def events(self, kind):
        return [(e["from"], e["to"]) for e in self.st["feed"] if e["kind"] == kind]

    def ready(self):
        return [j["task"] for j, _ in select_jobs(self.st, set())]

    def deliver(self):
        self.act("dispatch", jobs=self.jobs)
        for name in ("one", "two"):
            self.act("complete", edits=[dict(path=name+".txt", before=None, after="draft "+name)],
                     message="ready "+name)

    def test_route_and_preserve_assignments(self):
        self.act("dispatch", jobs=self.jobs)
        task = self.st["queue"][1]
        self.assertTrue(any(a["id"]=="m1" and a["writes"]==["one.txt"] for a in self.prompt(task)["assignments"]))
        self.act("consult", task, to="m5", files=["one.txt"])
        self.assertEqual(self.events("consult"), [("m2","m1")])
        self.assertEqual(self.st["feed"][-1]["requestedTo"], "m5")
        self.assertEqual(self.ready(), ["ui","docs"])
        self.act("reply", message="保持现有接口")
        body = self.prompt()
        self.assertEqual(body["you"], "m2")
        self.assertEqual(body["dialogue"][-1], ["m1","m2","保持现有接口"])
        self.assertNotIn("m1", body["availablePeers"])
        with self.assertRaisesRegex(ValueError,"上限"):
            self.act("consult", to="m5", files=["one.txt"])
        self.act("conflict")
        self.act("ask", options=["A","B"])
        self.assertIn("docs", self.ready())
        self.assertNotIn("check", self.ready())
        on_decision(self.st, self.st["gate"]["id"], "A")
        self.act("resolve")
        self.act("ack")
        self.assertEqual(self.prompt()["userDecision"], "A")
        self.assertEqual(self.prompt()["assignment"]["writes"], ["two.txt"])

    def test_only_redirect_unambiguous_questions(self):
        self.act("dispatch", jobs=self.jobs)
        self.act("consult", to="m5", files=["one.txt","two.txt"])
        self.assertEqual(self.events("consult"), [("m1","m5")])
        self.act("reply")
        self.act("complete")
        self.act("consult", to="m5", files=["one.txt"], needsLead=True)
        self.assertEqual(self.events("consult")[-1], ("m2","m5"))

    def test_independent_branches_review_direct_repairs_and_restart(self):
        self.deliver()
        body = self.prompt()
        self.assertEqual([x["result"] for x in body["handoffs"]], ["ready one","ready two"])
        self.assertEqual(body["assignment"]["purpose"], "review")
        self.prompt()
        self.assertEqual(self.events("handoff"), [("m1","m3"),("m2","m3")])
        self.assertEqual(self.events("review"), [("m3","m1"),("m3","m2")])
        self.act("feedback", to="m1", files=["one.txt"], message="修正拼写")
        self.st = json.loads(json.dumps(self.st))
        self.assertEqual(self.ready(), ["check","docs"])
        fix = self.prompt()
        self.assertEqual(fix["you"], "m1")
        self.assertEqual(fix["task"], "修正拼写")
        self.assertEqual(fix["requesterTask"], "check")
        self.assertEqual(fix["assignment"]["writes"], ["one.txt"])
        self.assertEqual(fix["dialogue"][-1], ["m3","m1","修正拼写"])
        with self.assertRaisesRegex(ValueError, "范围"):
            self.act("complete", edits=[dict(path="two.txt",before="draft",after="oops")])
        self.act("read", files=["one.txt"])
        self.assertEqual(self.prompt()["files"][0]["text"], "draft one")
        self.act("complete", edits=[dict(path="one.txt",before="draft",after="fixed")])
        review = self.prompt()
        self.assertEqual(review["you"], "m3")
        self.assertEqual(review["files"][0]["text"], "fixed one")
        self.assertEqual(review["assignment"]["writes"], [])
        self.assertNotIn("m1",review["availablePeers"])
        self.act("feedback", to="m2", files=["two.txt"])
        self.assertEqual(len(self.prompt()["dialogue"]),1)
        self.act("complete", message="已核对，无需改动")
        self.assertNotIn("m1",self.prompt()["availablePeers"])
        self.assertEqual(self.events("revision"), [("m1","m3"),("m2","m3")])
        self.assertEqual(len(self.events("handoff")), 2)
        self.assertNotIn("after",self.ready())
        self.act("complete",message="复核通过")
        self.assertEqual(self.events("reviewed"), [("m3","m1"),("m3","m2")])
        self.assertEqual(self.ready(), ["docs","after"])
        self.assertEqual(self.prompt(self.st["queue"][1])["reviewNotes"][0]["result"], "复核通过")
        self.assertFalse(list(self.project.root.iterdir()))

    def test_feedback_never_grants_new_or_stale_write_access(self):
        self.deliver()
        with self.assertRaisesRegex(ValueError, "read"):
            self.act("feedback", to="m1", files=["one.txt"])
        self.prompt()
        for invalid in ([],["two.txt"],["one.txt","not-owned"],["../outside"]):
            with self.assertRaises(ValueError):
                self.act("feedback", to="m1", files=invalid)
        self.act("feedback", to="m1", files=["one.txt"])
        self.st["drafts"]["one.txt"]["after"]="newer"
        self.prompt()
        with self.assertRaisesRegex(ValueError, "最新草稿"):
            self.act("complete", edits=[dict(path="one.txt",before="newer",after="overwrite")])
        self.assertEqual(self.st["drafts"]["one.txt"]["after"], "newer")
        self.act("complete")
        self.assertEqual(self.prompt()["you"], "m3")

    def test_review_is_read_only_even_without_explicit_write_list(self):
        for extra in (dict(purpose="review",writes=["unauthorized"]),dict(purpose="unknown")):
            with self.assertRaises(ValueError):
                self.act("dispatch",jobs=[dict(to="m2",task="review",**extra)])
        self.act("dispatch",jobs=[dict(id="audit",to="m2",task="read only",purpose="review")])
        self.assertEqual(self.prompt()["assignment"]["writes"], [])
        with self.assertRaisesRegex(ValueError,"范围"):
            self.act("complete",edits=[dict(path="new.txt",before=None,after="no")])

    def test_repair_reserves_author_file_through_material_requests(self):
        self.deliver()
        self.prompt()
        self.act("feedback",to="m1",files=["one.txt"])
        item=self.st["queue"][0]
        self.assertIn("docs",self.ready())
        # Simulate a newly scheduled reader in this branch group.
        self.st["queue"][1]["schedule"]["reads"]=["ONE.TXT"]
        self.assertNotIn("docs",self.ready())
        self.act("read",item,files=["one.txt"])
        self.assertNotIn("docs",self.ready())
        self.act("complete")
        self.assertIn("docs",self.ready())

    def test_repeated_material_reads_do_not_duplicate_delivery(self):
        self.deliver()
        self.prompt()
        self.act("read",files=["one.txt"])
        self.prompt()
        self.act("consult",to="m2")
        self.prompt()
        self.act("reply")
        self.prompt()
        self.assertEqual(len(self.events("handoff")),2)
        self.assertEqual(len(self.events("review")),2)
        self.act("conflict")
        self.act("ask",options=["A","B"])
        on_decision(self.st,self.st["gate"]["id"],"B")
        self.act("resolve")
        self.act("ack")
        self.assertEqual(self.prompt()["userDecision"],"B")
        self.assertEqual(len(self.events("handoff")),2)
        self.assertEqual(len(self.events("review")),2)
        self.act("complete")
        self.assertEqual(len(self.events("reviewed")),2)

    def test_review_requested_by_author_returns_to_same_scope(self):
        self.act("dispatch",jobs=self.jobs[:2])
        self.act("progress",edits=[dict(path="one.txt",before=None,after="draft")])
        with self.assertRaisesRegex(ValueError, "自己"):
            self.act("review",to="m3",files=["two.txt"])
        self.act("review",to="m3",files=["one.txt"])
        self.assertEqual(self.prompt()["files"][0]["text"],"draft")
        with self.assertRaises(ValueError):
            self.act("complete", edits=[dict(path="one.txt",before="draft",after="wrong")])
        self.act("reply",message="换一个名称")
        self.assertEqual(self.events("feedback"),[("m3","m1")])
        self.assertEqual(self.prompt()["you"],"m1")
        self.act("complete", edits=[dict(path="one.txt",before="draft",after="final")])
        self.assertEqual(self.st["drafts"]["one.txt"]["after"],"final")

    def test_reader_discovers_draft_later_and_gets_one_handoff(self):
        self.act("dispatch", jobs=self.jobs[:2])
        self.act("complete", edits=[dict(path="one.txt",before=None,after="first")])
        self.act("complete")
        self.act("dispatch", jobs=[dict(assignment("check","m3",[],[],[]),purpose="review")])
        self.assertNotIn("handoffs", self.prompt())
        for _ in range(2):
            self.act("read", files=["one.txt"])
            self.assertEqual(self.prompt()["handoffs"][0]["sender"], "m1")
        self.act("complete")
        self.assertEqual(self.events("handoff"), [("m1","m3")])
        self.assertEqual(self.events("review"), [("m3","m1")])
        self.assertEqual(self.events("reviewed"), [("m3","m1")])

    def test_new_plan_uses_actual_owner_without_phantom_delivery(self):
        self.act("dispatch", jobs=self.jobs[:2])
        self.act("complete", edits=[dict(path="one.txt",before=None,after="draft")])
        self.act("complete")
        self.act("dispatch",jobs=[dict(assignment("check","m3",[],[],["one.txt","two.txt"]),purpose="review")])
        self.assertEqual(self.prompt()["handoffs"][0]["sender"], "m1")
        self.assertEqual(self.events("handoff"),[("m1","m3")])
        self.act("complete")
        self.st["generation"]+=1
        self.act("dispatch",jobs=[assignment("check","m3",[],[],["one.txt"])])
        self.assertNotIn("handoffs",self.prompt())
        self.assertEqual(self.events("handoff"),[("m1","m3")])
