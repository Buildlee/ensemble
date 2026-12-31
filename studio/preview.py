"""Send one immutable draft snapshot to the isolated local WebView2 viewer."""
import asyncio
import os
from pathlib import Path
import struct
import subprocess

from .common import HERE, LIVE, SECRET, linked
from .paths import preview_webview_dir
from .project import filename, MAX_FILE, MAX_TOTAL, MAX_CHANGES

VIEWER = HERE / "runtime" / "desktop" / "Ensemble.Preview.exe"
PAGES = {".htm", ".html"}
ASSETS = PAGES | {".js", ".mjs", ".css", ".svg", ".json", ".txt"}


def snapshot(st, cmd):
    drafts = st.get("drafts") or {}
    if (st.get("status") not in ("review", "done") or not st.get("reviewKey")
            or cmd.get("key") != st["reviewKey"] or cmd.get("id") != st["id"]):
        raise ValueError("交付版本已变化，请重新查看")
    page = filename(cmd.get("path"))
    if page not in drafts or Path(page).suffix.lower() not in PAGES:
        raise ValueError("请选择本次交付中的 HTML 文件")
    if len(drafts) > MAX_CHANGES:
        raise ValueError("预览文件数量过多")
    files = []
    total = 0
    # The viewer has no project path and cannot request additional local files.
    for rel, change in drafts.items():
        if filename(rel) != rel:
            raise ValueError("预览文件路径无效")
        ext = Path(rel).suffix.lower()
        if ext not in ASSETS or (ext in PAGES and rel != page):
            continue
        source = change["after"]
        if SECRET.search(source):
            raise ValueError("草稿包含疑似敏感内容，无法预览网页")
        data = source.encode("utf-8")
        total += len(data)
        if len(data) > MAX_FILE or total > MAX_TOTAL:
            raise ValueError("预览内容过大")
        files.append((rel.encode("utf-8"), data))
    def packet(data):
        return struct.pack("<I", len(data)) + data
    return (b"EVP1" + packet(page.encode("utf-8")) + struct.pack("<I", len(files))
            + b"".join(packet(name) + packet(data) for name, data in files))


async def open_page(st, cmd):
    data = snapshot(st, cmd)
    if not VIEWER.is_file() or linked(VIEWER) or VIEWER.resolve() != VIEWER:
        raise ValueError("预览组件不可用，请先查看文件原文")
    env = {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "COMSPEC", "TEMP", "TMP", "LOCALAPPDATA") if k in os.environ}
    profile_dir = preview_webview_dir(LIVE)
    profile_dir.mkdir(parents=True, exist_ok=True)
    env["ENSEMBLE_PREVIEW_PROFILE"] = str(profile_dir)
    proc = await asyncio.create_subprocess_exec(
        str(VIEWER), cwd=str(VIEWER.parent), env=env, stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW)
    async def ready():
        proc.stdin.write(data)
        await proc.stdin.drain()
        proc.stdin.close()
        return await proc.stdout.readline()
    try:
        if await asyncio.wait_for(ready(), 14) != b"READY\n":
            raise ValueError("预览窗口启动失败，请检查 WebView2")
    except BaseException:
        if proc.returncode is None:
            proc.kill()
        await proc.wait()
        raise
    return {"path":cmd["path"], "key":cmd["key"]}
