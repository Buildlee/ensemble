"""Attachment transport, queue isolation and validation. No network access."""
import base64
from pathlib import Path
import struct
import tempfile
import unittest
import zlib

from . import materials
from .app import App
from .common import HERE; ROOT = HERE.parent / ".ensemble-test-sandbox"; from .common import uid
from .project import Project
from .protocol import initial, job, prepare, apply_action, say
from .runner import Runner


def png_bytes(w=1, payload=None):
    def chunk(name, data):
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))
    header = struct.pack(">IIBBBBB", w, 1, 8, 6, 0, 0, 0)
    return (materials.PNG + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(payload or b"\0\0\0\0\xff")) +
            chunk(b"IEND", b""))


def image(name="测试.png"):
    return {"name": name, "kind": "image", "data": base64.b64encode(png_bytes()).decode("ascii")}


class AttachmentTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=ROOT/"work", prefix="materials-test-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        project = self.root/"project"
        project.mkdir()
        self.project = Project(str(project))
        self.engines = {engine: {"kind": kind, "ready": True} for engine, kind in
                        [("codex","codex"), ("antigravity","acp"), ("hermes","cli")]}
        members = [dict(id=engine, engine=engine, skill=engine, model="", effort="", name=engine, readonly=True)
                   for engine in self.engines]
        self.st = initial(self.project, dict(members=members, lead="hermes", budget=25, rounds=2), "检查样例")
        self.cmd = {"reader": "codex", "attachments": [image(), {"kind":"code","name":"代码片段","data":"  abc\n"}]}

    def attach(self, defer=False):
        batch = materials.collect(self.root, self.st, self.cmd, self.engines)
        materials.record(self.st, batch, job, defer=defer)
        return batch[1][0]

    def test_no_paths_or_extra_keys(self):
        for name in ["../bad.png", ".env", "auth.json", "C:\\a", "id_rsa", "secret.log", "a\u202eb.png", "con.txt"]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                materials.collect(self.root,self.st,dict(reader="codex",attachments=[image(name)]),self.engines)
        for item in [dict(image(),path="../x"), dict(kind="text",name="user.txt",data="password=not-a-real-credential"),
                     dict(kind="text",name="run.exe",data="abc"),dict(kind="text",name="a.txt",data="a"*8001),
                     dict(kind="image",name="a",data="file:///name"),dict(kind="unknown",name="a",data="x")]:
            with self.assertRaises(ValueError):
                materials.collect(self.root,self.st,dict(attachments=[item]),self.engines)
        self.assertFalse((self.root/"materials").exists())

    def test_strict_png_validation(self):
        raw=png_bytes()
        self.assertEqual(materials.check_png(raw),(1,1))
        for invalid in [b"",raw[:-1],raw+b"trailing",raw[:32]+b"err"+raw[35:],png_bytes(2600),
                        png_bytes(payload=b"\0"*100000),png_bytes(payload=b"\x05\0\0\0\0")]:
            with self.assertRaises(ValueError):
                materials.check_png(invalid)

    def test_reader_and_limits(self):
        self.engines["antigravity"]["image"]=False
        for cmd in [dict(self.cmd, reader=k) for k in ["", "hermes","external","antigravity"]]+[
                    dict(self.cmd,attachments=[image()]*3), dict(self.cmd,attachments=[image()]*5),
                    dict(attachments=[dict(name="a.md",kind="text",data="a"*4500)]*2)]:
            with self.assertRaises(ValueError):
                materials.collect(self.root,self.st,cmd,self.engines)
        self.assertFalse((self.root/"materials").exists())

    def test_attachment_scope_and_hash(self):
        key = self.attach()
        part = materials.preview(self.root,self.st,key)
        self.assertEqual(part["data"],image()["data"])
        for other in ["../anything",uid(),None]:
            with self.assertRaises(ValueError):
                materials.preview(self.root,self.st,other)
        path = materials.picture_path(self.root,self.st["id"],key)
        self.assertFalse(path.is_relative_to(self.project.root))
        path.write_bytes(b"tamper")
        with self.assertRaises(ValueError):
            materials.picture(self.root,self.st,key)

    def test_reference_only_after_description(self):
        key=self.attach()
        st=self.st
        visual,plan=st["queue"]
        self.assertEqual(visual["kind"],"visual")
        self.assertNotIn("abc",prepare(st,self.project,visual))
        for wrong in ("dispatch","read","list","attachment","complete","ask","finish"):
            with self.assertRaises(ValueError):
                apply_action(st,self.project,visual,{"action":wrong,"message":"拒绝"},dict(request=uid()))
        with self.assertRaises(RuntimeError):
            apply_action(st,self.project,visual,{"action":"unavailable","message":"未读到"},dict(request=uid()))
        self.assertEqual(len(st["queue"]),2)
        apply_action(st,self.project,visual,dict(action="describe",message="测试标签图"),dict(request=uid()))
        self.assertEqual(st["queue"],[plan])
        prompt=prepare(st,self.project,plan)
        self.assertIn("测试标签图",prompt)
        self.assertIn(r"  abc\n",prompt)
        self.assertNotIn(image()["data"],prompt)
        self.assertNotIn(str(self.root),prompt)
        self.assertNotIn("data",st["feed"][0]["attachments"][0])
        st["generation"]=2
        self.assertEqual(materials.references(st),[])
        self.assertEqual(materials.preview(self.root,st,key)["name"],"测试.png")

    def test_large_text_paging(self):
        data='a"b\\c'*1599
        self.cmd=dict(attachments=[dict(name="source.js",kind="text",data=data)])
        batch=materials.collect(self.root,self.st,self.cmd,self.engines)
        materials.record(self.st,batch,job)
        key=next(iter(batch[0]))
        content=prepare(self.st,self.project,self.st["queue"][0])
        self.assertLessEqual(len(content),20800)
        joined=""
        while len(joined)<len(data):
            joined += materials.reference_page(self.st,key,len(joined))["text"]
        self.assertEqual(joined,data)
        for offset in [-1,True,len(data)]:
            with self.assertRaises(ValueError):
                materials.reference_page(self.st,key,offset)

    async def test_in_flight_supplement_runs_before_final_delivery(self):
        st=self.st
        now=st["queue"][0]
        say(st,"you","hermes","补图","note")
        self.attach(defer=True)
        st["redirect"]=True
        apply_action(st,self.project,now,dict(action="finish",message="旧结论"),dict(request=uid()))
        self.assertEqual(st["status"],"running")
        self.assertEqual(st["queue"][0]["kind"],"amend")
        self.assertEqual(st["feed"][-1]["kind"],"interim")
        calls=[]
        class TestRunner(Runner):
            async def turn(self, current, row=None):
                calls.append(current["kind"])
                action="describe" if current["kind"]=="visual" else "finish"
                apply_action(st,self.project,current,dict(action=action,message="核对完成"),dict(request=uid()))
                st.pop("redirect",None)
        await TestRunner(None,self.root,st,self.project,lambda:None,{}).run()
        self.assertEqual(calls,["visual","amend"])
        self.assertEqual(st["status"], "review")

    async def test_invalid_gate_cannot_stage_files_or_release_waiting(self):
        st=self.st
        st.update(status="waiting",gate=dict(id="pending",kind="clarify",message="确认",context=st["queue"].pop()))
        app=App(self.root,None,lambda x: None)
        app.st=st
        app.engines=self.engines
        cmd=dict(self.cmd,action="decide",id=st["id"],gate="stale",message="回复")
        with self.assertRaises(ValueError):
            await app.command(cmd)
        with self.assertRaises(ValueError):
            await app.command(dict(cmd,gate="pending",message=""))
        self.assertFalse((self.root/"materials").exists())
        self.assertEqual(st["status"],"waiting")
        self.assertFalse(st["verdicts"])
        app.run=lambda: None
        await app.command(dict(cmd,gate="pending"))
        self.assertEqual([j["kind"] for j in st["queue"]],["visual","answer"])
        self.assertEqual(st["verdicts"][0]["choice"],"回复")
        self.assertIsNone(st["gate"])

    async def test_reroute_only_matching_visual(self):
        self.attach()
        st=self.st
        st.update(status="error")
        app=App(self.root,None,lambda x: None)
        app.st,app.engines=st,self.engines
        app.run=lambda: None
        cmd=dict(action="retry",id=st["id"],reader="antigravity",job=st["queue"][0]["id"])
        with self.assertRaises(ValueError):
            await app.command(dict(cmd,job="other"))
        self.assertEqual(st["queue"][0]["role"],"codex")
        await app.command(cmd)
        self.assertEqual(st["queue"][0]["role"],"antigravity")
        self.assertEqual(st["queue"][1]["role"],"hermes")


if __name__=="__main__":
    unittest.main()
