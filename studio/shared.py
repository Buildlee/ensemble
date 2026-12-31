"""Single writer for Ensemble's local WebView and the Ekko Studio plugin.

Only the first worker opens the library. Other front ends use the same
newline-delimited JSON protocol over a Windows pipe. No HTTP port, pickle
payloads or browser-visible credentials. A test profile never joins LIVE.
"""
import asyncio
import contextlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
import threading
import time
from multiprocessing.connection import Client, Listener
from queue import Full, Queue

from .common import error, linked, read, save, uid

LIMIT = 4_000_000
PREFIX = b"AGFLOW "


def _resident(directory):
    """An OS file lock outlives a view but cannot survive an owning process crash."""
    import msvcrt
    path = directory / "owner.lock"
    if linked(path):
        raise ValueError("调度锁不能是链接")
    file = path.open("a+b")
    file.seek(0)
    try:
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError as exc:
        file.close()
        if exc.errno not in (11, 13, 36):
            raise
        return None
    return file


def _join(path):
    import win32crypt
    record = read(path, {})
    # Only the same Windows account can decrypt the random, per-instance
    # challenge key. The name is reconstructed here, never supplied by a view.
    raw = win32crypt.CryptUnprotectData(bytes.fromhex(record["ticket"]), None, None, None, 1)[1]
    name, key = raw[:32].decode("ascii"), raw[32:]
    if len(key) != 32 or not re.fullmatch(r"[0-9a-f]{32}", name):
        raise ValueError("调度连接信息无效")
    return Client(r"\\.\pipe\ensemble." + name, family="AF_PIPE", authkey=key)


def _listen(path):
    import win32crypt
    key, name = secrets.token_bytes(32), uid()
    pipe = Listener(r"\\.\pipe\ensemble." + name, family="AF_PIPE", authkey=key)
    try:
        ticket = win32crypt.CryptProtectData(name.encode("ascii") + key, "Ensemble", None, None, None, 1)
        save(path, {"ticket":ticket.hex()})
    except BaseException:
        pipe.close()
        raise
    return pipe


def _thread(target, *args):
    threading.Thread(target=target, args=args, daemon=True).start()


def _stdout(buf):
    sys.stdout.buffer.write(PREFIX + buf + b"\n")
    sys.stdout.buffer.flush()


def _proxy(pipe):
    """Do not unpickle data from either end, even on authenticated local IPC."""
    def relay():
        try:
            while True:
                _stdout(pipe.recv_bytes(64 * 1024 * 1024))
        except (OSError, EOFError, ValueError):
            with contextlib.suppress(OSError, ValueError):
                _stdout('{"fatal":"调度进程已断开，请重新打开工作区"}'.encode())
    _thread(relay)
    try:
        while line := sys.stdin.buffer.readline(LIMIT + 1):
            if len(line) > LIMIT:
                raise ValueError("消息过长")
            pipe.send_bytes(line)
    finally:
        pipe.close()


class Peer:
    """Bounded writer per client. A suspended view cannot block the scheduler."""
    def __init__(self, connection):
        self.pipe = connection
        self.outgoing = Queue(32)
        self.closed = False

    def recv(self):
        return self.pipe.recv_bytes(LIMIT) if self.pipe else sys.stdin.buffer.readline(LIMIT + 1)

    def writer(self, loop, detach):
        try:
            while (data := self.outgoing.get()) is not None:
                if self.pipe:
                    self.pipe.send_bytes(data)
                else:
                    _stdout(data)
        except (EOFError, ValueError, OSError):
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(detach, self)

    def close(self):
        self.closed = True
        with contextlib.suppress(Full):
            self.outgoing.put_nowait(None)
        if self.pipe:
            with contextlib.suppress(OSError):
                self.pipe.close()


async def serve(root, listener):
    from .app import App, validate_request
    loop = asyncio.get_running_loop()
    peers = set()
    inactive = asyncio.Event()
    serial = asyncio.Lock()
    closing = False

    def detach(peer):
        if peer in peers:
            peers.remove(peer)
            peer.close()
            if not peers:
                inactive.set()

    def publish(message, target=None):
        raw = json.dumps(message, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
        for peer in ([target] if target else tuple(peers)):
            if not peer.closed:
                try:
                    peer.outgoing.put_nowait(raw)
                except Full:
                    detach(peer)

    app = App(root, None, notify=publish)
    app.seq += 1

    async def command(peer, data):
        if peer.closed:
            return
        async with serial:
            msg = {}
            try:
                if len(data) > LIMIT:
                    raise ValueError("消息过长")
                msg = json.loads(data)
                validate_request(msg, len(data))
                if msg.get("action") == "snapshot":
                    publish({"state":app.view()}, peer)
                    value = {}
                else:
                    value = await app.command(msg)
                publish({"ack": msg["seq"], "ok":True, "value":value}, peer)
            except Exception as exc:
                seq = msg.get("seq") if isinstance(msg, dict) else None
                publish({"ack":seq, "ok":False, "error":error(exc)}, peer)

    def reader(peer):
        try:
            while not peer.closed and (data := peer.recv()):
                asyncio.run_coroutine_threadsafe(command(peer, data), loop).result()
        except (OSError, ValueError, EOFError, RuntimeError):
            pass
        finally:
            with contextlib.suppress(RuntimeError):
                loop.call_soon_threadsafe(detach, peer)

    def attach(pipe):
        if closing:
            if pipe:
                pipe.close()
            return
        peer = Peer(pipe)
        peers.add(peer)
        inactive.clear()
        _thread(peer.writer, loop, detach)
        publish({"state":app.view()}, peer)
        _thread(reader, peer)

    def accept():
        from multiprocessing import AuthenticationError
        while not closing:
            try:
                connection = listener.accept()
                loop.call_soon_threadsafe(attach, connection)
            except (AuthenticationError, OSError, EOFError):
                if not closing:
                    time.sleep(.08)
            except RuntimeError:
                return

    attach(None)
    _thread(accept)
    watcher = asyncio.create_task(app.watch_validation())
    try:
        while peers:
            await inactive.wait()
            await asyncio.sleep(.35)
    finally:
        watcher.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await watcher
        closing = True
        listener.close()
        for peer in tuple(peers):
            detach(peer)
        try:
            await app.pause()
        finally:
            if app.reg is not None:
                await app.reg.stop()


def connect(root):
    """Elect one owner. An unavailable/busy owner is never a reason to load twice."""
    folder = Path(root) / "transport"
    if linked(folder) or folder.resolve() != folder:
        raise ValueError("调度目录不能是链接")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "session.json"
    if linked(path):
        raise ValueError("调度连接文件不能是链接")
    deadline = time.monotonic() + 12
    while True:
        lease = _resident(folder)
        if lease:
            with lease:
                listener = _listen(path)
                try:
                    asyncio.run(serve(root, listener))
                finally:
                    listener.close()
            return
        try:
            pipe = _join(path)
        except Exception:
            if time.monotonic() >= deadline:
                raise RuntimeError("已有调度进程占用记录库，连接失败。请检查已打开的 Ensemble。") from None
            time.sleep(.12)
            continue
        _proxy(pipe)
        return
