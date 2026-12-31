"""Offline failure coverage for all engine adapters. No CLI or network access."""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import json
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock

from . import availability, diagnostics
from .app import App
from .common import HERE; ROOT = HERE.parent / ".ensemble-test-sandbox"
from .project import Project
from .runner import Runner
from .test_availability import example, MESSAGE


class Diagnostics(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=ROOT/"work", prefix="diagnostics-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.example = example(self.root)
        self.app = App(self.root, None, notify=lambda ev: None)

    async def run_engine(self, engine, *, output=None, failed=None, exception=None, truncated=False):
        st = deepcopy(self.example)
        st.update(status="running",turns=[],error="",workdirs={"ag":"1"*32})
        person = st["team"]["members"][0]
        person.update(engine=engine,name=engine.title())
        job = st["queue"][0]
        job.pop("attempt")
        job.pop("correction")
        session = SimpleNamespace(native_session_id="same",agent=engine,cwd=str(self.root/"sessions"/("1"*32)))
        snap = {"status":"failed","error":failed} if failed else {"status":"completed"}
        reg = SimpleNamespace(dispatch_task=AsyncMock(return_value={"task_id":"t","session_id":"p"},side_effect=exception),
            check_task=AsyncMock(return_value=snap),
            get_result=AsyncMock(return_value={"result_text":output,"observed_model":"demo","result_truncated":truncated}),
            sessions={"p":session})
        runner = Runner(reg,self.root,st,Project(str(self.root/"project")),lambda:None,{})
        await runner.run()
        self.assertEqual(st["status"],"error")
        self.assertEqual(st["drafts"],{})
        self.assertEqual(len(st["turns"]),reg.dispatch_task.await_count)
        self.assertTrue(all("prompt" not in r for r in st["turns"]))
        return st

    async def test_each_engine_stops_on_service_rejection(self):
        for engine, body, code in [
                ("antigravity",MESSAGE,"HTTP 400 · FAILED_PRECONDITION"),
                ("hermes","HTTP 401: Unauthorized","HTTP 401"),
                ("codex",'{"error":{"status":"RESOURCE_EXHAUSTED","code":429,"message":"Too many requests"}}',
                 "HTTP 429 · RESOURCE_EXHAUSTED"),
                ("opencode","API Error: 503 - Service Unavailable","HTTP 503")]:
            with self.subTest(engine=engine):
                st = await self.run_engine(engine,output=body)
                self.assertEqual(len(st["turns"]),1)
                t = st["turns"][0]
                self.assertEqual(t["diagnostic"]["code"],code)
                self.assertEqual(t["engine"],engine)
                self.assertNotIn("correction",st["queue"][0])
                self.assertNotIn("attempt",st["queue"][0])
                self.assertNotIn("JSON",st["error"])

    async def test_bridge_and_dispatch_failures(self):
        for args, code in [
            ({"failed":"process exited with code 17"},"EXIT 17"),
            ({"failed":"connect ECONNREFUSED"},"ECONNREFUSED"),
            ({"failed":"HTTP 403 Forbidden"},"HTTP 403"),
            ({"exception":TimeoutError("request timed out")},"TIMEOUT")]:
            with self.subTest(code=code):
                st = await self.run_engine("hermes",**args)
                self.assertEqual(len(st["turns"]),1)
                t = st["turns"][0]
                self.assertEqual(t["diagnostic"]["code"],code)
                self.assertEqual("task" in t,"exception" not in args)
                self.assertNotIn("providerIssue",t)

    async def test_failure_before_dispatch_does_not_count_as_a_call(self):
        st = self.app.st
        st.update(status="running",error="",unavailableEngine="antigravity")
        count=len(st["turns"])
        reg=SimpleNamespace(dispatch_task=AsyncMock())
        await Runner(reg,self.root,st,Project(str(self.root/"project")),lambda:None,{}).run()
        self.assertEqual(st["status"],"error")
        self.assertEqual(len(st["turns"]),count)
        reg.dispatch_task.assert_not_called()
        launch = self.app.view()["launchFailures"][0]
        self.assertEqual(launch["role"],"ag")
        self.assertNotIn("prompt",launch)
        self.assertNotIn("task",launch)

    async def test_json_error_coordinates_without_echo(self):
        st = await self.run_engine("opencode",output='{"action":"finish","message":"do-not-share",\n}')
        self.assertEqual(len(st["turns"]),3)
        for t in st["turns"]:
            detail = t["diagnostic"]
            self.assertEqual(detail["code"],"INVALID_JSON")
            self.assertEqual((detail["line"],detail["column"]),(2,1))
            self.assertNotIn("do-not-share",json.dumps(t))
        st = await self.run_engine("opencode",output="HTTP 429: incomplete",truncated=True)
        self.assertEqual(st["turns"][0]["diagnostic"]["code"],"TRUNCATED")

    async def test_sensitive_driver_error_is_not_added_to_state(self):
        for message in ("HTTP 401: Authorization: Bearer private-value",
                        "Authorization: Bearer private-value", "HTTP 503: https://local.invalid/?token=private-value",
                        "HTTP 500: /Users/private-value/data", "HTTP 400: name+private-value@example.invalid",
                        r"Error opening E:\private-value\session", "error: API_KEY=private-value"):
            with self.subTest(kind=message[:8]):
                st = await self.run_engine("hermes",failed=message)
                self.assertNotIn("private-value",json.dumps(st))
                self.assertEqual(st["turns"][0]["diagnostic"]["detail"],diagnostics.HIDDEN)

    def test_only_entire_error_envelopes_are_recognized(self):
        for text in (None,"429","I saw HTTP 429",MESSAGE+"{}","HTTP 429: busy\nMore text",
                     json.dumps({"action":"finish","error":{"message":"unavailable","code":503}}),
                     json.dumps({"error":"unauthorized"})):
            self.assertIsNone(diagnostics.service(text))

    def test_history_checks_each_receipt_and_does_not_infer_latest(self):
        old = deepcopy(self.example)
        first = old["turns"][0]
        old["turns"].append(dict(first,request="r2",task="task_fffffffff0"))
        availability.recover_legacy(self.root,old)
        self.assertEqual(first["diagnostic"]["code"],"HTTP 400 · FAILED_PRECONDITION")
        self.assertNotIn("diagnostic",old["turns"][1])
        self.assertIn("JSON",old["error"])
        self.assertIn("correction",old["queue"][0])
        self.assertIsNone(availability.issue(old))

    async def test_stale_service_retry(self):
        st=self.app.st
        self.app.run=Mock()
        cmd=dict(action="retry",id=st["id"],job=st["queue"][0]["id"],failed="stale")
        with self.assertRaises(ValueError):
            await self.app.command(cmd)
        self.app.run.assert_not_called()
        self.assertEqual(st["status"],"error")
