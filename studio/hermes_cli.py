"""Hermes JSONL transport, scoped to the private session folders."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


# Some Hermes text-only responses end with three inert closing tags.
# Recognize only the observed envelope. Never extract a prefix from arbitrary output.
_DSML_CLOSE = "</｜DSML｜ parameter>\n</｜DSML｜ invoke>\n</｜DSML｜ calls>"


def normalize_reply(raw):
    body = raw.replace("\r\n", "\n")
    if not body.endswith(_DSML_CLOSE):
        return raw
    candidate = body[:-len(_DSML_CLOSE)].rstrip()
    if "｜DSML｜" in candidate or not candidate.startswith("{"):
        return raw
    try:
        pairs = json.loads(candidate, object_pairs_hook=list)
    except (ValueError, RecursionError):
        return raw
    # Retain the original JSON, including strings and escapes. The protocol
    # still checks membership, availability, scope and the per-assignment limit.
    if not all(isinstance(v, str) and v.strip() for _, v in pairs):
        return raw
    values = dict(pairs)
    action = values.get("action")
    if action == "resource":
        fields = {"action", "ref", "message"}
    elif action in ("complete", "finish"):
        fields = {"action", "message"}
    else:
        return raw
    if len(pairs) != len(fields) or set(values) != fields:
        return raw
    return candidate


def run():
    parser = argparse.ArgumentParser()
    parser.add_argument("--resume")
    parser.add_argument("--model", required=True)
    opts = parser.parse_args()
    provider, model = opts.model.split("/", 1)
    cwd = Path.cwd().resolve()
    if (cwd.parent != Path(os.environ["STUDIO_WORK"]).resolve()
            or not re.fullmatch("[a-f0-9]{32}", cwd.name)
            or not re.fullmatch(r"[A-Za-z0-9_][\w.-]*", provider)
            or not re.fullmatch(r"[A-Za-z0-9_][\w.@:/-]*", model)):
        raise RuntimeError("Hermes 工作目录或模型 ID 无效")
    prompt = sys.stdin.buffer.read().decode("utf-8")
    if not prompt.strip() or len(prompt.encode("utf-16-le")) > 55000:
        raise RuntimeError("Hermes 输入超出 Windows 参数限制")
    with tempfile.TemporaryDirectory(prefix="studio-usage-") as tmp:
        report = Path(tmp) / "usage.json"
        cmd = [str(Path(os.environ["HERMES_HOME"]) / "bin/hermes.exe"),
               "--provider", provider, "--model", model, "--usage-file", str(report),
               "--toolsets", "no_mcp", "--in", str(cwd)]
        if opts.resume:
            cmd.extend(["--resume", opts.resume])
        cmd.extend(["-z", prompt])
        if len(subprocess.list2cmdline(cmd).encode("utf-16-le")) > 65000:
            raise RuntimeError("Hermes 输入转义后过长，请缩小单次读取范围")
        process = subprocess.run(cmd, capture_output=True, stdin=subprocess.DEVNULL, timeout=420,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        meta = json.loads(report.read_text("utf-8")) if report.exists() else {}
        result = process.stdout.decode("utf-8", "replace").strip()
        if process.returncode or not result or meta.get("failed") or not meta.get("session_id"):
            raise RuntimeError("Hermes 无完整回执，检查提供方、模型 ID 和登录状态 (exit=%d)" % process.returncode)
        if opts.resume and meta["session_id"] != opts.resume:
            raise RuntimeError("Hermes 未恢复原会话")
        if meta.get("model") not in (model, opts.model) or meta.get("provider") != provider:
            raise RuntimeError("Hermes 返回的提供方或模型与选择不一致")
        return {"type": "result", "model": opts.model, "session_id": meta["session_id"],
                "result": normalize_reply(result),
                "usage": {k: meta.get(k, 0) for k in ("input_tokens", "output_tokens")}}


if __name__ == "__main__":
    try:
        print(json.dumps(run()), flush=True)
    except Exception as exc:
        print(json.dumps({"type": "error", "error": str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__}))
        sys.exit(1)
