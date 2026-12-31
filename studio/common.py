"""Shared persistence and validation. Only a desktop worker owns a data directory."""
import hashlib
import json
import os
from pathlib import Path
import re
import time
import uuid

from . import paths

HERE = paths.APP_DIR
LIVE = paths.data_dir()
BACKUPS = paths.backups_dir(LIVE)
PYTHON = paths.python_exe()
HERMES = paths.detect_hermes_home()
SECRET = re.compile(
    r"(?i)-----BEGIN [A-Z ]*PRIVATE KEY-----|\b(?:sk-(?:proj-)?[A-Za-z0-9_-]{18,}|"
    r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{24,}|AKIA[A-Z0-9]{16}|xox[baprs]-[\w-]{15,})\b|"
    r"https?://[^/\s:]+:[^/\s]+@|\bbearer\s+[\w.-]{15,}|"
    r"""(?im:^\s*["']?[\w.-]*(?:api.?key|passwo?rd|token|private.?key|secret|access.?key)["']?\s*[:=]\s*["']?[^\s"'\x24{]{8,})"""
)


def now():
    return int(time.time() * 1000)


def uid():
    return uuid.uuid4().hex


def sha(data):
    return hashlib.sha256(data).hexdigest()


def _shared_io(operation, *args, **kwargs):
    # On Windows an external reader or scanner can briefly hold the previous
    # metadata file open across an atomic rename. Never treat an access failure
    # as an empty library, and never repeat a project edit.
    for delay in (.01, .03, .09, None):
        try:
            return operation(*args, **kwargs)
        except PermissionError as exc:
            if (os.name != "nt" or delay is None or
                    getattr(exc, "winerror", None) not in (None, 5, 32, 33)):
                raise
            time.sleep(delay)


def dump_json(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def save_bytes(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + uid() + ".tmp")
    with tmp.open("xb") as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())
    _shared_io(os.replace, tmp, path)


def save(path, value):
    save_bytes(path, dump_json(value).encode("utf-8"))


def read(path, fallback=None):
    try:
        raw = _shared_io(path.read_text, encoding="utf-8")
    except FileNotFoundError:
        return fallback
    return json.loads(raw)


def text(value, name, size=2000, *, empty=False):
    if not isinstance(value, str) or (not empty and not value.strip()) or len(value) > size or "\x00" in value:
        raise ValueError(f"{name}需为{1 if not empty else 0} 到 {size} 字的文本")
    value.encode("utf-8")
    if SECRET.search(value):
        raise ValueError(f"{name}可能含密钥或密码，请移除后重试")
    return value.strip()


def error(exc):
    detail = (str(exc).strip().splitlines() or [""])[0][:320]
    if SECRET.search(detail) or re.search(r"(?i)(?:authorization|access.token|api.key|password|cookie|https?://)", detail):
        detail = "错误含敏感信息，已隐藏。请检查工具登录和配置。"
    return detail or type(exc).__name__


def linked(path):
    try:
        stat = path.lstat()
    except FileNotFoundError:
        return False
    return bool(getattr(stat, "st_file_attributes", 0) & 0x400) or path.is_symlink()


def local_path(raw):
    if not isinstance(raw, str) or "\x00" in raw or not raw.strip():
        raise ValueError("请填写本机绝对路径")
    path = Path(raw.strip().strip('"'))
    if not path.is_absolute() or ".." in path.parts or path.drive.startswith("\\") or str(path).startswith("//"):
        raise ValueError("请用本机绝对路径，不能包含上级路径或网络共享")
    if os.name == "nt":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) not in (2, 3, 6):
            raise ValueError("请选择本机磁盘")
    return path
