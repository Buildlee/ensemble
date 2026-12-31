"""Offline paging, stale replies, and the one-time resume path."""
import json
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest

from .common import HERE; ROOT = HERE.parent / ".ensemble-test-sandbox"
from .project import Project
from .protocol import initial, job
from .receipts import LIMIT, PAGE, read_result, recover_work


class Bridge:
    def __init__(self, body):
        self.body = body
        self.calls = []
        self.sessions = {"s": SimpleNamespace(agent="antigravity", native_session_id="native")}
        self._requests = {"request": ("fp", "task")}
        self.override = {}

    async def get_result(self, task, cursor=0, max_chars=PAGE):
        self.calls.append(cursor)
        end = min(len(self.body), cursor + max_chars)
        more = end < len(self.body)
        page = dict(task_id=task, session_id="s", model="demo", agent="antigravity",
                    observed_model="demo", status="completed", started_at="a", finished_at="b",
                    result_complete=True, result_source="artifact", result_total_chars=len(self.body),
                    result_text=self.body[cursor:end], result_offset=cursor, result_truncated=more,
                    next_cursor=end if more else None, has_more=more)
        if cursor:
            page.update(self.override)
        return page


class Receipts(unittest.IsolatedAsyncioTestCase):
    async def test_boundaries_and_unicode(self):
        for n in (0, PAGE, PAGE+1, 2*PAGE+7, LIMIT, LIMIT+1):
            reg = Bridge(("中🚀" * (n//2+1))[:n])
            out = await read_result(reg, "task")
            self.assertEqual(bool(out["has_more"]), n > LIMIT)
            self.assertEqual(out["result_text"], reg.body if n <= LIMIT else reg.body[:PAGE])
            self.assertEqual(reg.calls, list(range(0, n, PAGE)) if 0 < n <= LIMIT else [0])

    async def test_bad_or_mixed_pages_stay_truncated(self):
        for k, v in dict(task_id="other", session_id="other", model="other",
                         result_total_chars=1, result_offset=1, result_complete=False,
                         result_source="legacy_state", result_text="", next_cursor=0,
                         has_more=True, result_truncated=True).items():
            with self.subTest(k=k):
                reg = Bridge("x" * (PAGE+5))
                reg.override[k] = v
                out = await read_result(reg, "task")
                self.assertTrue(out["has_more"])
                self.assertEqual(len(out["result_text"]), PAGE)
                self.assertEqual(reg.calls, [0, PAGE])

    def delivery(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT/"work", prefix="receipt-")
        self.addCleanup(temp.cleanup)
        project = Project(str(Path(temp.name)))
        member = dict(id="a", name="Agent", model="demo", engine="antigravity", readonly=False)
        st = initial(project, dict(lead="a", budget=9, members=[member], rounds=2), "test")
        current = job("work", "a", "new document", "a", correction="truncated",
                      schedule=dict(writes=["file.md"]))
        st["queue"] = [job("consult", "a", "review", "b"), current, job("summary", "a", "final", "team")]
        st["turns"] = [dict(job=current["id"], request="request", task="task", kind="work",
                            incoming=current["task"], role="a", source="a", schedule=current["schedule"],
                            end=2, status="failed", verified=True, native="native", session="s",
                            engine="antigravity", model="demo", observed="demo", correcting=True,
                            bridgeStarted="a", bridgeFinished="b", diagnostic=dict(code="TRUNCATED", chars=PAGE))]
        body = json.dumps(dict(action="complete", message="draft only",
                               edits=[dict(path="file.md", before=None, after="x"*(PAGE+10))]))
        return Bridge(body), st, project

    async def test_recover_draft_once_no_new_call_or_write(self):
        reg, st, project = self.delivery()
        self.assertTrue(await recover_work(reg, st, project))
        self.assertFalse(await recover_work(reg, st, project))
        self.assertEqual(reg.calls, [0, PAGE])
        self.assertEqual(len(st["turns"]), 1)
        self.assertEqual(st["turns"][0]["recoveredDiagnostic"]["code"], "TRUNCATED")
        self.assertEqual(st["turns"][0]["status"], "completed")
        self.assertEqual(st["drafts"]["file.md"]["after"], "x"*(PAGE+10))
        self.assertFalse((Path(st["project"]["path"])/"file.md").exists())
        self.assertEqual([j["kind"] for j in st["queue"]], ["consult","summary"])

    async def test_no_stale_or_unsafe_replay(self):
        for change in ("binding", "generation", "session", "job", "role", "model", "start", "scope",
                       "exists", "gate", "sent", "action", "malformed", "credential", "truncated"):
            with self.subTest(change=change):
                reg, st, project = self.delivery()
                t = st["turns"][0]
                if change == "binding": reg._requests.clear()
                if change == "generation": st["generation"] = 2
                if change == "session": reg.sessions["s"].native_session_id = "other"
                if change == "job": t["job"] = "other"
                if change == "role": t["role"] = "other"
                if change == "model": t["model"] = "other"
                if change == "start": t["bridgeStarted"] = "x"
                if change == "scope": reg.body = reg.body.replace("file.md", "other.md")
                if change == "exists": st["drafts"]["file.md"] = {"after": "untouched"}
                if change == "gate": st["gate"] = {"kind": "choice"}
                if change == "sent": t.pop("end")
                if change == "action": reg.body = reg.body.replace("complete", "progress")
                if change == "malformed": reg.body = reg.body[:-1]
                if change == "credential": reg.body = reg.body.replace("draft only", "sk-"+"a"*20)
                if change == "truncated": reg.override["result_complete"] = False
                original = json.dumps(st)
                self.assertFalse(await recover_work(reg, st, project))
                self.assertEqual(original, json.dumps(st))
