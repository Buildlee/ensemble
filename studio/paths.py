"""Unified path resolution for portable and custom-directory installations.

Priority (shared with desktop/Program.cs):
1. Isolation CLI flags (--profile / --verify / --measure) handled by caller.
2. ENSEMBLE_DATA_DIR environment variable.
3. paths.json next to the executable ({"mode": "custom"|"portable", "dataDir": "..."}).
4. <AppDir>/data if AppDir is writable; otherwise %LOCALAPPDATA%/Ensemble.
"""
import json
import os
from pathlib import Path
import shutil
import uuid

APP_DIR = Path(__file__).resolve().parents[1]
PATHS_FILE = APP_DIR / "paths.json"


def _is_reparse(path):
    try:
        stat = path.lstat()
    except OSError:
        return False
    return bool(getattr(stat, "st_file_attributes", 0) & 0x400) or path.is_symlink()


def _valid_local_dir(raw, base=None):
    if not isinstance(raw, str) or not raw.strip() or "\x00" in raw:
        return None
    cleaned = raw.strip().strip('"')
    if ".." in cleaned.replace("\\", "/").split("/"):
        return None
    p = Path(cleaned)
    if not p.is_absolute():
        if base is None:
            return None
        p = base / p
    p = Path(os.path.normpath(str(p)))
    if not p.is_absolute() or p.drive.startswith("\\") or str(p).startswith("//"):
        return None
    if os.name == "nt":
        import ctypes
        if ctypes.windll.kernel32.GetDriveTypeW(str(p.anchor)) not in (2, 3, 6):
            return None
    if p == Path(p.anchor):
        return None
    for part in (p, *p.parents):
        if part.exists() and _is_reparse(part):
            return None
    return p


def _dir_writable(path):
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / (".write-check-" + uuid.uuid4().hex)
        probe.write_bytes(b"ok")
        probe.unlink(missing_ok=True)
        return True
    except OSError:
        return False


def _read_paths_config():
    try:
        if not PATHS_FILE.is_file() or _is_reparse(PATHS_FILE):
            return {}
        data = json.loads(PATHS_FILE.read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def paths_mode():
    env_dir = os.environ.get("ENSEMBLE_DATA_DIR", "").strip()
    if env_dir and _valid_local_dir(env_dir) is not None:
        return "custom"
    cfg = _read_paths_config()
    mode = cfg.get("mode")
    if mode in ("custom", "portable"):
        return mode
    return "portable" if _dir_writable(APP_DIR / "data") else "localappdata"


def data_dir():
    env_dir = os.environ.get("ENSEMBLE_DATA_DIR", "").strip()
    if env_dir:
        candidate = _valid_local_dir(env_dir)
        if candidate is None:
            raise ValueError("ENSEMBLE_DATA_DIR 必须是有效的本机目录且不能为磁盘根目录")
        return candidate
    cfg = _read_paths_config()
    configured = cfg.get("dataDir")
    if configured:
        candidate = _valid_local_dir(configured, base=APP_DIR)
        if candidate is not None:
            return candidate
    portable = APP_DIR / "data"
    if _dir_writable(portable):
        return portable
    local = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local")) / "Ensemble"
    return local


def backups_dir(base=None):
    return (base or data_dir()) / "backups"


def checks_dir(base=None):
    return (base or data_dir()) / "checks"


def tmp_dir(base=None):
    return (base or data_dir()) / "tmp"


def preview_webview_dir(base=None):
    return (base or data_dir()) / "preview-webview"


def python_exe():
    embedded = APP_DIR / "runtime" / "python" / "python.exe"
    if embedded.is_file():
        return embedded
    venv = APP_DIR / "runtime" / "bridge" / "Scripts" / "python.exe"
    if venv.is_file():
        return venv
    found = shutil.which("python")
    return Path(found) if found else embedded


def ensure_runtime_dirs(base=None):
    root = base or data_dir()
    for folder in (root, backups_dir(root), tmp_dir(root)):
        folder.mkdir(parents=True, exist_ok=True)
    return root


def detect_hermes_home():
    candidates = []
    env_home = os.environ.get("HERMES_HOME", "").strip()
    if env_home:
        candidates.append(Path(env_home))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        candidates.append(Path(local) / "HermesData")
    candidates.append(Path.home() / ".hermes")
    try:
        candidates.append(APP_DIR.parents[1] / "HermesData")
    except IndexError:
        pass
    for item in candidates:
        try:
            if (item / "bin" / "hermes.exe").is_file() or (item / "config.yaml").is_file():
                return item
        except OSError:
            continue
    return None


def detect_ekko_install():
    candidates = []
    env_home = os.environ.get("EKKO_STUDIO_HOME", "").strip()
    if env_home:
        candidates.append(Path(env_home))
    try:
        candidates.append(APP_DIR.parents[1] / "Hermes" / "Hermes Studio" / "Ekko Studio")
    except IndexError:
        pass
    for item in candidates:
        try:
            script = item / "resources" / "webui" / "bin" / "ekko-studio-mcp.mjs"
            if script.is_file():
                return item
        except OSError:
            continue
    return None


def paths_summary(base=None):
    root = base or data_dir()
    return {
        "appDir": str(APP_DIR),
        "dataDir": str(root),
        "backupsDir": str(backups_dir(root)),
        "mode": paths_mode(),
        "hasPathsFile": PATHS_FILE.is_file(),
    }
