"""Unit tests for Ensemble-Dist portability, dual-directory paths, and API engine."""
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

from studio import agy_proxy, api_providers, engines, paths, project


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


if __name__ == "__main__":
    unittest.main()
