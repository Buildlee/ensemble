"""Unit tests for Ensemble-Dist portability, dual-directory paths, and API engine."""
import asyncio
import http.server
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

from studio import agy_proxy, api_adapter, api_providers, engines, paths, project
from studio.test_helpers import ensure_work_dir


class PortablePathsTests(unittest.TestCase):
    def test_env_override_takes_priority(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "custom-data"
            with mock.patch.dict(os.environ, {"ENSEMBLE_DATA_DIR": str(target)}):
                self.assertEqual(paths.data_dir(), target)
                self.assertEqual(paths.paths_mode(), "custom")
                self.assertEqual(paths.backups_dir(target), target / "backups")

    def test_rejects_drive_root_and_parent_traversal(self):
        self.assertIsNone(paths._valid_local_dir("C:\\"))
        self.assertIsNone(paths._valid_local_dir("..\\escape", base=Path.cwd()))
        self.assertIsNone(paths._valid_local_dir("../escape", base=Path.cwd()))
        self.assertIsNone(paths._valid_local_dir(r"\\server\share\data"))

    def test_project_root_path_allows_normal_project_dir(self):
        base = paths.APP_DIR.parent / ".ensemble-test-proj-tmp"
        base.mkdir(exist_ok=True)
        try:
            with tempfile.TemporaryDirectory(dir=base) as tmp:
                proj = Path(tmp) / "sample-app"
                proj.mkdir()
                self.assertEqual(project.root_path(str(proj)), proj.resolve())
        finally:
            try:
                base.rmdir()
            except OSError:
                pass


class ApiProvidersAndProxyTests(unittest.TestCase):
    def test_validate_base_url_security(self):
        self.assertEqual(
            api_providers.validate_base_url("https://api.deepseek.com/v1/"),
            "https://api.deepseek.com/v1",
        )
        self.assertEqual(
            api_providers.validate_base_url("http://127.0.0.1:11434/v1"),
            "http://127.0.0.1:11434/v1",
        )
        with self.assertRaises(ValueError):
            api_providers.validate_base_url("http://example.com/v1")
        with self.assertRaises(ValueError):
            api_providers.validate_base_url("https://user:pass@api.openai.com/v1")

    def test_save_and_delete_provider_without_writing_key_to_json(self):
        vault = {}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with mock.patch.object(api_providers, "set_key", side_effect=lambda k, v: vault.__setitem__(k, v)), \
                 mock.patch.object(api_providers, "get_key", side_effect=lambda k: vault.get(k, "")), \
                 mock.patch.object(api_providers, "delete_key", side_effect=lambda k: vault.pop(k, None)):
                saved = api_providers.save_provider({
                    "label": "TestAPI",
                    "baseUrl": "https://api.example.com/v1",
                    "apiKey": "sk-test-secret-value-1234567890",
                    "defaultModel": "demo-model",
                }, root=root)
                self.assertTrue(saved["hasKey"])
                raw_json = (root / "api_providers.json").read_text(encoding="utf-8")
                self.assertNotIn("sk-test-secret", raw_json)
                cat = engines.catalog({}, {}, api_providers.load_providers(root))
                self.assertTrue(cat[saved["id"]]["ready"])
                team = engines.starter_team(cat, saved["id"])
                self.assertEqual(len(team["members"]), 3)
                self.assertTrue(team["members"][2]["readonly"])
                api_providers.delete_provider(saved["id"], root=root)
                self.assertEqual(vault, {})

    def test_proxy_modes_and_environment(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            api_providers.save_proxy({"mode": "direct", "url": ""}, root=root)
            self.assertEqual(agy_proxy.environment(root), {})
            api_providers.save_proxy({"mode": "custom", "url": "http://127.0.0.1:7890", "regionCheck": False}, root=root)
            env = agy_proxy.environment(root)
            self.assertEqual(env["HTTPS_PROXY"], "http://127.0.0.1:7890")
            with self.assertRaises(ValueError):
                api_providers.save_proxy({"mode": "custom", "url": "http://user:pw@127.0.0.1:7890"}, root=root)


class ApiCliProtocolTests(unittest.TestCase):
    def test_mock_openai_endpoint_roundtrip_and_resume(self):
        received = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                received.append(body)
                resp = {
                    "model": "mock-model-snapshot",
                    "choices": [{"message": {"content": "```json\n{\"action\":\"finish\",\"message\":\"ok\"}\n```"}}],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 8},
                }
                raw = json.dumps(resp).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                sessions = root / "sessions"
                cwd = sessions / ("a" * 32)
                cwd.mkdir(parents=True)
                pid = "api_" + "1" * 12
                (root / "api_providers.json").write_text(json.dumps({
                    pid: {
                        "id": pid,
                        "label": "LocalMock",
                        "baseUrl": f"http://127.0.0.1:{port}/v1",
                        "models": ["mock-model"],
                        "defaultModel": "mock-model",
                    }
                }), encoding="utf-8")
                (root / "proxy.json").write_text(json.dumps({"mode": "direct", "url": ""}), encoding="utf-8")
                env = {
                    **os.environ,
                    "ENSEMBLE_DATA_DIR": str(root),
                    "STUDIO_WORK": str(sessions),
                    "PYTHONUTF8": "1",
                }
                script = str(paths.APP_DIR / "studio" / "api_cli.py")
                r1 = subprocess.run(
                    [sys.executable, "-I", "-B", script, "--provider", pid, "--model", "mock-model"],
                    input="first message".encode("utf-8"),
                    cwd=str(cwd), env=env, capture_output=True, timeout=15,
                )
                self.assertEqual(r1.returncode, 0, r1.stderr.decode("utf-8", "replace"))
                out1 = json.loads(r1.stdout.decode("utf-8").strip())
                self.assertEqual(out1["type"], "result")
                self.assertEqual(out1["model"], "mock-model")
                self.assertEqual(json.loads(out1["result"])["action"], "finish")
                sid = out1["session_id"]

                r2 = subprocess.run(
                    [sys.executable, "-I", "-B", script, "--provider", pid, "--model", "mock-model", "--resume", sid],
                    input="second message".encode("utf-8"),
                    cwd=str(cwd), env=env, capture_output=True, timeout=15,
                )
                self.assertEqual(r2.returncode, 0, r2.stderr.decode("utf-8", "replace"))
                out2 = json.loads(r2.stdout.decode("utf-8").strip())
                self.assertEqual(out2["session_id"], sid)
                self.assertEqual(len(received[1]["messages"]), 3)
        finally:
            server.shutdown()
            server.server_close()


class ApiAdapterStreamingTests(unittest.IsolatedAsyncioTestCase):
    def test_extract_json_text_tolerates_think_and_prose(self):
        raw = '<think>reasoning...</think>\n好的，这是结果：\n{"action":"finish","message":"ok"}\n祝好。'
        self.assertEqual(json.loads(api_adapter.extract_json_text(raw)), {"action": "finish", "message": "ok"})
        fenced = '说明前缀\n```json\n{"action":"ack","message":"done"}\n```'
        self.assertEqual(json.loads(api_adapter.extract_json_text(fenced)), {"action": "ack", "message": "done"})

    def test_normalize_usage_variants(self):
        self.assertEqual(
            api_adapter.normalize_usage({"prompt_tokens": 100, "completion_tokens": 25}),
            {"input_tokens": 100, "output_tokens": 25, "total_tokens": 125},
        )
        self.assertEqual(api_adapter.normalize_usage({"input_tokens": 0, "output_tokens": 0}), {})

    async def test_sse_streaming_retry_and_multimodal_payload(self):
        calls = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                calls.append(body)
                if len(calls) == 1:
                    self.send_response(429)
                    self.send_header("Retry-After", "0.2")
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"error":{"message":"rate limit"}}')
                    return
                if "response_format" in body or "stream_options" in body:
                    self.send_response(400)
                    self.send_header("Content-Type", "application/json")
                    self.end_headers()
                    self.wfile.write(b'{"error":{"message":"unsupported option"}}')
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                events = [
                    {"model": "mock-m", "choices": [{"delta": {"content": '<think>x</think>{"action":"finish",'}}]},
                    {"model": "mock-m", "choices": [{"delta": {"content": '"message":"stream-ok"}'}}],
                     "usage": {"prompt_tokens": 15, "completion_tokens": 9}},
                ]
                for evt in events:
                    self.wfile.write(f"data: {json.dumps(evt)}\n\n".encode("utf-8"))
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                cwd = root / "sessions" / ("b" * 32)
                cwd.mkdir(parents=True)
                pid = "api_" + "2" * 12
                (root / "api_providers.json").write_text(json.dumps({
                    pid: {
                        "id": pid,
                        "label": "MockStream",
                        "baseUrl": f"http://127.0.0.1:{port}/v1",
                        "models": ["mock-m"],
                        "defaultModel": "mock-m",
                        "jsonMode": True,
                        "supportsImage": True,
                    }
                }), encoding="utf-8")
                (root / "proxy.json").write_text(json.dumps({"mode": "direct", "url": ""}), encoding="utf-8")

                from agent_bridge.config import AgentConfig
                from agent_bridge.models import Session, Task
                adapter = api_adapter.ApiAdapter(AgentConfig(name=pid, protocol="cli", command=["python"]), root / "bridge")
                session = Session(session_id="s1", agent=pid, cwd=str(cwd), model="mock-m")
                prompt = "describe image"
                adapter.image_batches[prompt] = {
                    "agent": pid,
                    "cwd": str(cwd),
                    "pictures": [(Path("demo.png"), b"\x89PNG\r\n\x1a\n")],
                    "sent": False,
                }
                task = Task(task_id="t1", session_id="s1", agent=pid, message=prompt, cwd=str(cwd), model="mock-m")
                try:
                    res = await adapter.run_turn(session, task)
                    self.assertEqual(json.loads(res.text), {"action": "finish", "message": "stream-ok"})
                    self.assertEqual(res.usage, {"input_tokens": 15, "output_tokens": 9, "total_tokens": 24})
                    self.assertTrue(adapter.image_batches[prompt]["sent"])
                    self.assertEqual(calls[0]["messages"][0]["content"][1]["type"], "image_url")
                    self.assertGreaterEqual(len(calls), 3)
                    history = json.loads((cwd / api_adapter.HISTORY_DIR / (session.native_session_id + ".json")).read_text(encoding="utf-8"))
                    self.assertIn("[已附带图片]", history[0]["content"])
                finally:
                    await adapter.shutdown(session)
        finally:
            server.shutdown()
            server.server_close()


class AsyncPersistTests(unittest.IsolatedAsyncioTestCase):
    async def test_stale_deferred_write_never_overwrites_newer_sync_persist(self):
        from .app import App
        from .common import dump_json

        with tempfile.TemporaryDirectory(dir=ensure_work_dir(), prefix="persist-race-") as td:
            root = Path(td).resolve()
            app = App(root, None, notify=lambda _event: None)
            sid = "a" * 32
            app.st = {
                "id": sid, "rev": 1, "status": "running", "requirement": "v1",
                "project": {"name": "demo", "path": str(root)}, "team": {"members": [], "lead": ""},
                "queue": [], "turns": [], "feed": [], "drafts": {}, "notes": [], "verdicts": [],
            }
            run_path = root / "runs" / (sid + ".json")

            # Simulate an in-flight v1 background write paused right before acquiring the lock.
            stale_run_bytes = dump_json(app.st).encode("utf-8")
            stale_lib_bytes = dump_json(app.config).encode("utf-8")
            stale_run_gen = app._reserve_gen(run_path)
            stale_lib_gen = app._reserve_gen(app.library)

            app.st["requirement"] = "v2"
            app.persist(defer=False)

            wrote = app._write_snapshot_sync(
                run_path, stale_run_bytes, stale_run_gen,
                app.library, stale_lib_bytes, stale_lib_gen,
            )
            self.assertFalse(wrote)
            saved = json.loads(run_path.read_text(encoding="utf-8"))
            self.assertEqual(saved["requirement"], "v2")

            # A library-only write must not drop a pending run write.
            next_run_gen = app._reserve_gen(run_path)
            stale_lib_gen2 = app._reserve_gen(app.library)
            app._write_bytes_ordered(app.library, dump_json(app.config).encode("utf-8"))
            app.st["requirement"] = "v3"
            wrote_partial = app._write_snapshot_sync(
                run_path, dump_json(app.st).encode("utf-8"), next_run_gen,
                app.library, stale_lib_bytes, stale_lib_gen2,
            )
            self.assertTrue(wrote_partial)
            self.assertEqual(json.loads(run_path.read_text(encoding="utf-8"))["requirement"], "v3")

    async def test_deferred_flush_serializes_once_without_json_loads(self):
        from .app import App

        with tempfile.TemporaryDirectory(dir=ensure_work_dir(), prefix="persist-once-") as td:
            root = Path(td).resolve()
            app = App(root, None, notify=lambda _event: None)
            sid = "b" * 32
            app.st = {
                "id": sid, "rev": 1, "status": "running", "requirement": "single-pass",
                "project": {"name": "demo", "path": str(root)}, "team": {"members": [], "lead": ""},
                "queue": [], "turns": [], "feed": [], "drafts": {}, "notes": [], "verdicts": [],
            }
            with mock.patch("studio.app.json.loads", side_effect=AssertionError("unexpected json.loads")):
                app.persist(defer=True)
                await asyncio.sleep(0.25)
            saved = json.loads((root / "runs" / (sid + ".json")).read_text(encoding="utf-8"))
            self.assertEqual(saved["requirement"], "single-pass")
            self.assertIsNone(app._flush_task)


class OnboardingAndFallbackTests(unittest.IsolatedAsyncioTestCase):
    def test_git_project_falls_back_without_git_binary(self):
        with tempfile.TemporaryDirectory(dir=ensure_work_dir(), prefix="nogit-") as td:
            root = Path(td).resolve()
            (root / ".git").mkdir()
            (root / ".gitignore").write_text("ignored.txt\nbuild/\n", encoding="utf-8")
            (root / "keep.py").write_text("x = 1\n", encoding="utf-8")
            (root / "ignored.txt").write_text("skip\n", encoding="utf-8")
            (root / "build").mkdir()
            (root / "build" / "out.js").write_text("1", encoding="utf-8")
            with mock.patch("studio.project.shutil.which", return_value=None):
                proj = project.Project(str(root))
                meta = proj.meta()
                self.assertTrue(meta["git"])
                self.assertTrue(meta["gitFallback"])
                self.assertEqual(meta["branch"], "")
                self.assertIn("keep.py", proj.files.values())
                self.assertNotIn("ignored.txt", proj.files.values())
                self.assertNotIn("build/out.js", proj.files.values())
                self.assertEqual(proj.path("new_file.py", new=True), root / "new_file.py")

    def test_create_playground_is_safe_and_preserves_existing_readme(self):
        with tempfile.TemporaryDirectory(dir=ensure_work_dir(), prefix="pg-data-") as td:
            data_dir = Path(td).resolve() / "data"
            pg = project.create_playground(data_dir)
            self.assertEqual(project.root_path(str(pg)), pg)
            readme = pg / "README.md"
            self.assertTrue(readme.is_file())
            readme.write_text("custom", encoding="utf-8")
            pg2 = project.create_playground(data_dir)
            self.assertEqual(pg2, pg)
            self.assertEqual(readme.read_text(encoding="utf-8"), "custom")

            portable_app = Path(td).resolve() / "PortableApp"
            portable_data = portable_app / "data"
            portable_data.mkdir(parents=True)
            with mock.patch.object(project, "HERE", portable_app):
                pg_portable = project.create_playground(portable_data)
            self.assertEqual(pg_portable, Path(td).resolve() / "Ensemble-Playground")

    def test_detect_local_services_bypasses_proxy_and_ignores_closed_ports(self):
        seen_kwargs = {}

        class FakeResp:
            def __init__(self, code, data):
                self.status_code = code
                self._data = data

            def json(self):
                return self._data

        class FakeClient:
            def __init__(self, **kwargs):
                seen_kwargs.update(kwargs)

            def __enter__(self):
                return self

            def __exit__(self, *_exc):
                return False

            def get(self, url, headers=None):
                if "11434" in url:
                    return FakeResp(200, {"models": [{"name": "qwen2.5-coder:7b"}]})
                raise ConnectionError("closed")

        with mock.patch("httpx2.Client", FakeClient):
            found = api_providers.detect_local_services()
        self.assertIsNone(seen_kwargs.get("proxy"))
        self.assertFalse(seen_kwargs.get("trust_env"))
        self.assertEqual(seen_kwargs.get("timeout"), 0.5)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["kind"], "ollama")
        self.assertEqual(found[0]["models"], ["qwen2.5-coder:7b"])

    async def test_api_provider_save_probe_failure_is_non_blocking(self):
        from .app import App

        with tempfile.TemporaryDirectory(dir=ensure_work_dir(), prefix="ob-probe-") as td:
            root = Path(td).resolve()
            app = App(root, None, notify=lambda _event: None)
            with mock.patch("studio.api_providers.set_key"), \
                 mock.patch("studio.api_providers.get_key", return_value="sk-demo-key"), \
                 mock.patch("studio.api_providers.probe_models", side_effect=RuntimeError("timeout")):
                reply = await app.command({
                    "id": "",
                    "action": "apiProviderSave",
                    "createStarter": True,
                    "probe": True,
                    "provider": {
                        "label": "DemoAPI",
                        "baseUrl": "https://api.example.com/v1",
                        "defaultModel": "demo-m",
                        "apiKey": "sk-demo-key",
                    },
                })
            self.assertTrue(reply["starterCreated"])
            self.assertFalse(reply["probeOk"])
            self.assertIn("timeout", reply["probeWarning"])

    async def test_api_provider_save_probe_backfills_discovered_models(self):
        from .app import App

        with tempfile.TemporaryDirectory(dir=ensure_work_dir(), prefix="ob-backfill-") as td:
            root = Path(td).resolve()
            app = App(root, None, notify=lambda _event: None)
            with mock.patch("studio.api_providers.set_key"), \
                 mock.patch("studio.api_providers.get_key", return_value="sk-demo-key"), \
                 mock.patch("studio.api_providers.probe_models", return_value={
                     "models": ["demo-m", "demo-pro", "demo-r1"], "current": "demo-m",
                 }):
                reply = await app.command({
                    "id": "",
                    "action": "apiProviderSave",
                    "createStarter": True,
                    "probe": True,
                    "provider": {
                        "label": "DemoAPI",
                        "baseUrl": "https://api.example.com/v1",
                        "defaultModel": "demo-m",
                        "apiKey": "sk-demo-key",
                    },
                })
            pid = reply["provider"]["id"]
            self.assertTrue(reply["probeOk"])
            self.assertEqual(reply["provider"]["models"], ["demo-m", "demo-pro", "demo-r1"])
            self.assertEqual(app.engines[pid]["models"], ["demo-m", "demo-pro", "demo-r1"])
            self.assertEqual(api_providers.load_providers(root, include_key_status=False)[pid]["models"],
                             ["demo-m", "demo-pro", "demo-r1"])
            self.assertIn("回填 3", reply["probeWarning"])

    def test_runtime_changed_emits_compact_patch_after_full_state(self):
        from .app import App

        events = []
        with tempfile.TemporaryDirectory(dir=ensure_work_dir(), prefix="patch-") as td:
            root = Path(td).resolve()
            app = App(root, None, notify=events.append)
            sid = "c" * 32
            app.st = {
                "id": sid, "rev": 1, "generation": 2, "status": "running", "requirement": "demo",
                "project": {"name": "demo", "path": str(root)}, "team": {"members": [], "lead": ""},
                "queue": [], "turns": [{"role": "m1", "session": "s1"}], "feed": [], "drafts": {},
                "notes": [], "verdicts": [],
            }
            app.reg = type("FakeReg", (), {"runtime": lambda _self, s: {"state": "busy", "session": s}})()
            # Before any full state is emitted, runtime_changed sends a full snapshot.
            app.runtime_changed()
            self.assertIn("state", events[-1])
            self.assertEqual(events[-1]["state"]["version"], 1)
            # Subsequent transient updates for the same (id, generation) emit a compact patch only.
            app.runtime_changed()
            self.assertIn("patch", events[-1])
            self.assertNotIn("state", events[-1])
            patch = events[-1]["patch"]
            self.assertEqual(patch["version"], 2)
            self.assertEqual(patch["id"], sid)
            self.assertEqual(patch["generation"], 2)
            self.assertEqual(patch["runtime"], {"m1": {"state": "busy", "session": "s1"}})
            # Switching generation forces a full snapshot again.
            app.st["generation"] = 3
            app.runtime_changed()
            self.assertIn("state", events[-1])
            self.assertEqual(events[-1]["state"]["version"], 3)


if __name__ == "__main__":
    unittest.main()
