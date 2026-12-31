"""Windows command starts must not block the scheduler or leave a second owner."""
import asyncio
from contextvars import ContextVar
import threading
from types import SimpleNamespace
import unittest

from .bridge import OneShotCommand

request = ContextVar("request", default="none")


class SimulatedCommand:
    def __init__(self):
        self.ready = threading.Event()
        self.cleaned = []

    async def run_turn(self, session, task):
        self.thread = threading.get_ident()
        self.context = request.get()
        if task.task_id == "fail":
            raise ValueError("launch failed")
        await self._write_prompt(None, "")
        self.ready.set()
        if task.task_id == "short":
            return "ok"
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            await self.cancel(session)
            return "cancelled"

    async def _write_prompt(self, proc, message):
        pass

    async def cancel(self, session):
        self.cleaned.append(threading.get_ident())


class LocalAdapter(OneShotCommand, SimulatedCommand):
    pass


class CommandTests(unittest.IsolatedAsyncioTestCase):
    async def start(self, adapter):
        call = asyncio.create_task(adapter.run_turn(None, SimpleNamespace(task_id="a")))
        self.assertTrue(await asyncio.to_thread(adapter.ready.wait, 5))
        self.assertNotEqual(adapter.thread, threading.get_ident())
        self.assertEqual(adapter.launch[0], "a")
        self.assertIsNotNone(adapter.launch[1])
        return call

    async def test_bridge_cancel_preserves_context_and_supports_resume(self):
        request.set("isolated")
        adapter = LocalAdapter()
        call = await self.start(adapter)
        self.assertEqual(adapter.context, "isolated")
        with self.assertRaisesRegex(RuntimeError, "同一会话"):
            await adapter.run_turn(None, SimpleNamespace(task_id="other"))
        await adapter.cancel(None)
        self.assertEqual(await call, "cancelled")
        self.assertEqual(adapter.cleaned, [adapter.thread])
        self.assertEqual(await adapter.run_turn(None, SimpleNamespace(task_id="short")), "ok")
        self.assertEqual(adapter.launch[0], "short")

    async def test_cancel_scheduling_task_waits_for_command_cleanup(self):
        adapter = LocalAdapter()
        call = await self.start(adapter)
        call.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await call
        self.assertEqual(adapter.cleaned, [adapter.thread])
        self.assertIsNone(adapter._worker)
        await adapter.cancel(None)
        self.assertEqual(len(adapter.cleaned), 1)

    async def test_start_failure_does_not_reuse_previous_launch_time(self):
        adapter = LocalAdapter()
        self.assertEqual(await adapter.run_turn(None, SimpleNamespace(task_id="short")), "ok")
        with self.assertRaisesRegex(ValueError, "launch failed"):
            await adapter.run_turn(None, SimpleNamespace(task_id="fail"))
        self.assertEqual(adapter.launch, ("fail", None))
        self.assertIsNone(adapter._worker)
