import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from .common import HERE; ROOT = HERE.parent / ".ensemble-test-sandbox"; from .common import read
from .project import Project, check, diff, filename, git


class GitChannelTests(unittest.TestCase):
    @patch("studio.project.shutil.which", return_value="git.exe")
    @patch("studio.project.subprocess.run")
    def test_git_does_not_inherit_worker_input(self, invoke, which):
        invoke.return_value.returncode = 0
        invoke.return_value.stdout = b"ok"
        self.assertEqual(git(ROOT, ["rev-parse", "--verify", "HEAD"]), b"ok")
        self.assertEqual(invoke.call_args.kwargs["stdin"], subprocess.DEVNULL)
        for paths in (b"search.vue\0", b""):
            git(ROOT, ["check-ignore", "--stdin", "-z"], paths)
            self.assertIsNone(invoke.call_args.kwargs["stdin"])
            self.assertEqual(invoke.call_args.kwargs["input"], paths)


class DraftTests(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory(dir=ROOT / "work", prefix="bridge-source-")
        self.addCleanup(box.cleanup)
        self.folder = Path(box.name).resolve()
        self.path = self.folder/"项目"
        self.path.mkdir()
        (self.path/".env").write_text("password=123", encoding="utf-8")
        (self.path/"read.py").write_bytes("\ufeffa = 1\r\nb = 2\r\n".encode())
        (self.path/"data.json").write_bytes(b'{"x": 1}')
        (self.path/"creds.py").write_text('password = "do-not-upload-this"', encoding="utf-8")
        (self.path/"ignored.py").write_bytes(b"q = 1")
        (self.path/".agetorignore").write_text("ignored.py\nscratch/\n", encoding="utf-8")
        self.project = Project(str(self.path))
        self.version = self.project.context(["read.py"], {}, 2000)[1]
        self.edits = [dict(path="read.py", before="a = 1", after="a = 10"),
                      dict(path="src/app.py", before=None, after="a = 2\n")]

    def stage(self):
        return self.project.stage({}, self.edits, "m3", self.version)[0]

    def test_apply_confirmed_draft(self):
        changes = self.stage()
        self.assertEqual(self.project.source("read.py", changes), "a = 10\nb = 2\n")
        self.assertFalse((self.path/"src").exists())
        self.assertIn("+a = 10", diff("read.py", changes["read.py"]))
        backup = self.folder/"backup"
        self.project.apply(changes, backup)
        self.assertEqual((self.path/"read.py").read_bytes(), "\ufeffa = 10\r\nb = 2\r\n".encode())
        self.assertEqual((backup/"original/read.py").read_bytes(), "\ufeffa = 1\r\nb = 2\r\n".encode())
        self.assertEqual(read(backup/"manifest.json")["state"], "applied")
        self.assertEqual((self.path/"src/app.py").read_bytes(), b"a = 2\n")

    def test_excludes(self):
        for rel in ("../test.py", "C:\\temp\\a.py", "CON.py", "a.py:b.py", "a/.git/a.py",
                    "//server/a.py", "folder/.env", "tests/api-key.json", "p/../update.py", "file.exe"):
            with self.subTest(rel=rel), self.assertRaises(ValueError):
                filename(rel)
        for rel in ("creds.py", "ignored.py", "scratch/a.py", ".env"):
            with self.subTest(rel=rel), self.assertRaises(ValueError):
                self.project.source(rel, {})
        self.assertFalse(self.project.search("do-not-upload", {})["hits"])
        self.assertFalse(self.project.listing({}, ".env")["paths"])

    def test_hardlinks(self):
        os.link(self.path/"read.py", self.path/"other.py")
        with self.assertRaises(ValueError):
            self.stage()

    def test_stale_or_unseen(self):
        with self.assertRaises(ValueError):
            self.project.stage({}, self.edits, "m3", {})
        with self.assertRaises(ValueError):
            self.project.stage(self.stage(), self.edits, "m3", self.version)
        with self.assertRaises(ValueError):
            self.project.stage({}, [dict(path="read.py", before=None, after="oops")], "m3", {})

    def test_atomic_edit_batch(self):
        before = self.stage()
        with self.assertRaises(ValueError):
            self.project.stage(before, [dict(path="x.py", before=None, after="abc"), dict(
                path="read.py", before="2", after="too late")], "m4", {})
        self.assertNotIn("x.py", before)

    def test_conflict_no_overwrite(self):
        changes = self.stage()
        (self.path/"src").mkdir()
        (self.path/"src/app.py").write_bytes(b"external")
        with self.assertRaises(ValueError):
            self.project.apply(changes, self.folder/"backup")
        self.assertEqual((self.path/"src/app.py").read_bytes(), b"external")
        self.assertIn(b"a = 1", (self.path/"read.py").read_bytes())

    def test_rollback(self):
        changes = self.stage()
        from .project import replace
        def reject_second(path, after, expected):
            if path.name == "app.py":
                raise OSError("write failed")
            replace(path, after, expected)
        with patch("studio.project.replace", reject_second), self.assertRaises(ValueError):
            self.project.apply(changes, self.folder/"backup")
        self.assertEqual((self.path/"read.py").read_bytes(), "\ufeffa = 1\r\nb = 2\r\n".encode())
        self.assertEqual(read(self.folder/"backup/manifest.json")["state"], "rolled-back")

    def test_static_checks(self):
        for path, content in (("test.py", "if"), ("data.json", "{"), ("a.toml", "=1"), ("test.mjs", "const 1")):
            with self.subTest(path=path):
                self.assertFalse(check(path, dict(actor="m2", before=None, after=content))["ok"])
        self.assertTrue(check("test.py", dict(actor="m3", before=None, after="raise Exception('never run')"))["ok"])
