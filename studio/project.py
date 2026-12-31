"""Source projection and optimistic, backed-up application of reviewed text edits."""
from collections import deque
import difflib
import fnmatch
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from .common import (BACKUPS, HERMES, LIVE, HERE, SECRET, linked,
                     local_path, now, save, sha, uid)

MAX_FILE = 640 * 1024
MAX_TOTAL = 5 * 1024 * 1024
MAX_CHANGES = 120
MAX_FILES = 40000
HIDDEN = set("""
.git .hg .svn .ssh .idea .vscode .venv .vs .cache .next .nuxt .output .gradle
.agent .agents .codex .claude .gemini .opencode .hermes .github .gitea .husky
node_modules vendor venv __pycache__ target build coverage dist bin obj out
.pytest_cache .mypy_cache .tox .pnpm-store .turbo packages-cache generated
secrets credentials private-keys keystore .aws .kube .npmrc .yarnrc
""".split())
FORBID = set("""
id_rsa id_dsa id_ed25519 id_ecdsa known_hosts authorized_keys .netrc .pypirc
credentials.json auth.json token.json .gitconfig .gitmodules .gitattributes
.gitignore .studioignore .agetorignore .env .envrc .htpasswd desktop.ini thumbs.db
""".split())
TEXT_TYPES = set("""
py pyw pyi ipynb js jsx mjs cjs ts tsx mts cts vue svelte astro md mdx markdown
txt rst csv tsv css scss sass less html htm xml svg json jsonc json5 yaml yml toml
java kotlin kt kts go mod sum rs rb php scala swift dart lua sql gql graphql
c m mm cc cxx cpp h hpp hxx cs csproj sln fs fsx vb gitignore properties
conf cfg ini clj cljs edn ex exs proto sh bash zsh ps1 bat cmd r jl zig gradle
twig erb tpl handlebars example lock tex typ adoc feature resx sol groovy
dockerfile cmake asm v vala pug styl prisma hbs jinja jinja2 ejs wxml wxss axaml xaml
""".split())
NO_EXT = {"license", "readme", "dockerfile", "makefile", "justfile", "gemfile",
          "procfile", "rakefile", "cmakelists.txt", "changelog", "notice", "go.mod"}
SENSITIVE = re.compile(r"(?i)(?:^|[._-])(?:passwords?|credentials?|secrets?|tokens?|api[_-]?keys?|"
                       r"private[_-]?keys?|service[_-]?account|kubeconfig|auth|passwd|cookies?)(?:\.|$)")
RESERVED = re.compile(r"(?i)^(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]|conin\$|conout\$)(?:\.|$)")


def validate_destinations(paths):
    """One proposal may not require the same Windows path as both file and directory."""
    keys = {name.casefold() for name in paths}
    for path in keys:
        parent = path.rpartition("/")[0]
        while parent:
            if parent in keys:
                raise ValueError("文件和目录的目标冲突，请使用不同路径")
            parent = parent.rpartition("/")[0]


def _boundary_sets():
    protected = [Path.home().resolve(), Path.home() / "Desktop",
                 Path.home() / "Documents", Path.home() / "Downloads"]
    private = [LIVE, BACKUPS, HERE,
               Path.home() / "AppData", Path.home() / ".codex", Path.home() / ".ssh"]
    if HERMES is not None:
        private.append(HERMES)
    if os.name == "nt":
        private.extend(Path(os.environ[k]) for k in ("SystemRoot", "ProgramFiles", "ProgramData")
                       if k in os.environ)
    return protected, private


def _boundary_ok(p):
    protected, private = _boundary_sets()
    if not p.name or any(q == p or q.is_relative_to(p) for q in protected):
        return False, "请选择一个具体的项目文件夹"
    if any(p.is_relative_to(q) or q.is_relative_to(p) for q in private):
        return False, "该路径涉及工作台自身、系统或运行数据，请选择独立项目"
    if any(x.casefold() in HIDDEN for x in p.parts[1:]):
        return False, "该路径在保留目录内"
    return True, ""


def root_path(raw):
    p = local_path(raw)
    for base in [*reversed(p.parents), p]:
        if linked(base):
            raise ValueError("项目路径包含链接或目录联接，请选择实际目录")
    p = p.resolve(strict=True)
    ok, reason = _boundary_ok(p)
    if not p.is_dir() or not ok:
        raise ValueError(reason or "请选择一个具体的项目文件夹")
    return p


def create_playground(data_root=None):
    """Create a safe sample project outside protected/private directories."""
    candidates = []
    if data_root is not None:
        try:
            parent = Path(data_root).resolve().parent
            candidates.append(parent / "Ensemble-Playground")
            grandparent = parent.parent
            if grandparent != parent:
                candidates.append(grandparent / "Ensemble-Playground")
        except OSError:
            pass
    candidates.append(Path.home().resolve() / "Ensemble-Playground")
    target = None
    for cand in candidates:
        if any(linked(base) for base in [*reversed(cand.parents), cand] if base.exists()):
            continue
        ok, _ = _boundary_ok(cand.resolve(strict=False))
        if not ok:
            continue
        try:
            cand.mkdir(parents=True, exist_ok=True)
            target = root_path(str(cand))
            break
        except (ValueError, OSError):
            continue
    if target is None:
        raise ValueError("无法自动创建示例练习目录，请手动选择一个独立文件夹")
    readme = target / "README.md"
    if not readme.exists():
        readme.write_text(
            "# Ensemble 示例练习项目\n\n"
            "这是 Ensemble 自动创建的独立练习目录，你可以放心让多 Agent 团队在这里编写草稿、预览网页并验收写入。\n\n"
            "## 推荐尝试的需求\n"
            "- 创建一个可离线打开的单文件待办清单网页（`todo.html`），支持新增、勾选完成、筛选和本地保存，并由审查成员检查边界情况。\n"
            "- 帮我设计一个带深浅主题切换的番茄钟计时器单页应用。\n",
            encoding="utf-8",
        )
    return target


def filename(raw):
    if not isinstance(raw, str) or len(raw) > 360 or raw != raw.strip():
        raise ValueError("路径必须是项目内的相对文件名")
    rel = raw.replace("\\", "/")
    parts = rel.split("/")
    if len(parts) > 40:
        raise ValueError("文件层级过深")
    for part in parts:
        if (not part or len(part) > 170 or part.startswith(".") or part.endswith((".", " "))
                or part.casefold() in HIDDEN | FORBID or RESERVED.match(part)
                or re.search(r'[<>:"|?*\x00-\x1f\u202a-\u202e\u2066-\u2069]', part)):
            raise ValueError("不支持隐藏路径、系统路径或非法文件名")
    base = parts[-1].casefold()
    sensitive_data = SENSITIVE.search(base) and not base.endswith((".py", ".ts", ".tsx", ".java", ".go", ".cs", ".rs", ".js"))
    if sensitive_data or (base not in NO_EXT and ("." not in base or base.rsplit(".", 1)[1] not in TEXT_TYPES)):
        raise ValueError("此类文件不参与开发，请选择常用源码或文本文件")
    return rel


def inspect_file(path):
    if linked(path):
        raise ValueError("拒绝读取链接")
    st = path.stat()
    if not path.is_file() or st.st_nlink != 1 or st.st_size > MAX_FILE:
        raise ValueError("仅支持不超过 640 KiB 的普通文本文件，跳过硬链接")
    data = path.read_bytes()
    if b"\0" in data or len(data) > MAX_FILE:
        raise ValueError("文件过大或属于二进制")
    try:
        original = data.decode("utf-8")
    except UnicodeError:
        raise ValueError("暂只支持 UTF-8 文件") from None
    if SECRET.search(original):
        raise ValueError("文件疑似含凭据，已阻止读取")
    return original


def hidden_process():
    return {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0),
            "env": {k: v for k, v in os.environ.items()
                    if not k.upper().startswith(("GIT_", "NODE_OPTIONS", "NODE_PATH"))}}


def git(root, args, payload=None):
    executable = shutil.which("git")
    if not executable:
        raise ValueError("Git 项目需要本机 Git 来过滤忽略文件")
    # Under Ekko, stdin is the live Node RPC pipe. Git must never inherit it.
    # A real input (check-ignore -z --stdin) gets a dedicated pipe from run().
    result = subprocess.run([executable, "-c", "core.fsmonitor=false", "-c", "core.hooksPath=NUL",
                             "-C", str(root), *args], input=payload, capture_output=True,
                            stdin=subprocess.DEVNULL if payload is None else None,
                            timeout=18, **hidden_process())
    if result.returncode not in (0, 1) or (result.returncode and args[0] != "check-ignore"):
        raise ValueError("无法核对 Git 文件清单，请检查项目权限")
    return result.stdout


def normalized(s):
    return s.replace("\r\n", "\n").removeprefix("\ufeff")


def encode_like(template, content):
    if template and template.count("\r\n") == template.count("\n") and "\n" in template:
        content = content.replace("\n", "\r\n")
    return ("\ufeff" if template and template.startswith("\ufeff") else "") + content


class Project:
    def __init__(self, raw):
        self.root = root_path(raw)
        self.git = (self.root / ".git").exists()
        self.has_git = bool(shutil.which("git")) if self.git else False
        self.git_fallback = self.git and not self.has_git
        self.patterns = self._patterns()
        self.files = {}
        self.skipped = 0
        self._scan()
        self.branch = ""
        if self.git and self.has_git:
            try:
                self.branch = git(self.root, ["symbolic-ref", "--short", "-q", "HEAD"]).decode("utf-8", "replace").strip()
            except (ValueError, OSError, subprocess.TimeoutExpired):
                # A detached HEAD is still a usable project.
                pass

    def _patterns(self):
        result = []
        use_gitignore = (not self.git) or self.git_fallback
        for name in (".studioignore", ".agetorignore", ".gitignore") if use_gitignore else (".studioignore", ".agetorignore"):
            rules = self.root / name
            if not rules.exists():
                continue
            for line in inspect_file(rules).splitlines():
                line = line.strip().strip("/")
                if line and not line.startswith(("#", "!")):
                    result.append(line.casefold())
        return result

    def ignored(self, rel):
        name = rel.casefold()
        return any(fnmatch.fnmatchcase(name, p) or fnmatch.fnmatchcase(name, p + "/*")
                   or ("/" not in p and any(fnmatch.fnmatchcase(seg, p) for seg in name.split("/")))
                   for p in self.patterns)

    def _scan(self):
        tracked = None
        if self.git and self.has_git:
            tracked = {s.decode("utf-8", "replace") for s in
                       git(self.root, ["ls-files", "--cached", "--others", "--exclude-standard", "-z"]).split(b"\x00")}
        queue = deque([(self.root, "")])
        seen = 0
        while queue:
            folder, prefix = queue.popleft()
            if linked(folder):
                continue
            for item in sorted(folder.iterdir(), key=lambda p: p.name.casefold()):
                seen += 1
                if seen > 130000 or len(self.files) > MAX_FILES:
                    raise ValueError("项目过大，请选具体子项目或添加 .studioignore 缩小范围")
                rel = prefix + item.name
                if (item.name.startswith(".") or item.name.casefold() in HIDDEN
                        or self.ignored(rel) or linked(item)):
                    self.skipped += 1
                    continue
                try:
                    if item.is_dir():
                        if not (item / ".git").exists():
                            queue.append((item, rel + "/"))
                        continue
                    rel = filename(rel)
                    st = item.stat()
                    if (tracked is not None and rel not in tracked) or st.st_size > MAX_FILE or st.st_nlink != 1:
                        raise ValueError
                    self.files[rel.casefold()] = rel
                except (ValueError, OSError):
                    self.skipped += 1

    def meta(self):
        return {"path": str(self.root), "name": self.root.name, "git": self.git,
                "gitFallback": self.git_fallback, "branch": self.branch,
                "count": len(self.files), "skipped": self.skipped,
                "sample": list(self.files.values())[:10]}

    def path(self, rel, *, new=False):
        rel = filename(rel)
        if root_path(str(self.root)) != self.root or self.ignored(rel):
            raise ValueError("项目边界或排除规则冲突")
        pos = self.root
        for i, seg in enumerate(rel.split("/")):
            pos = pos / seg
            if linked(pos) or (pos != self.root / rel and (pos / ".git").exists()):
                raise ValueError("路径经过链接或嵌套项目，已阻止")
            if pos.exists() and i < rel.count("/") and not pos.is_dir():
                raise ValueError("父路径不是目录")
        if pos.resolve().parent != pos.parent or not pos.resolve().is_relative_to(self.root):
            raise ValueError("路径超出项目")
        if new:
            if pos.exists() or rel.casefold() in self.files:
                raise ValueError(f"{rel} 已存在，不能按新增覆盖")
            if self.git and self.has_git and git(self.root, ["check-ignore", "--stdin", "-z"], rel.encode() + b"\0"):
                raise ValueError("Git 已忽略该路径")
        elif self.files.get(rel.casefold()) != rel:
            raise ValueError(f"{rel} 未列入可读清单，请核对路径与大小写")
        return pos

    def source(self, rel, drafts):
        rel = filename(rel)
        if rel in drafts:
            return normalized(drafts[rel]["after"])
        return normalized(inspect_file(self.path(rel)))

    def listing(self, drafts, query="", start=0, size=220):
        paths = list(dict.fromkeys([*self.files.values(), *drafts]))
        if query:
            paths = [p for p in paths if query.casefold() in p.casefold()]
        result = paths[start:start + size]
        return {"total": len(paths), "paths": result, "next": start + len(result)}

    def context(self, want, drafts, limit):
        """Read selected UTF-8 windows only. Track exact text revisions disclosed to a member."""
        snippets, versions = [], {}
        for spec in want[:10]:
            if isinstance(spec, str):
                spec = {"path": spec}
            if not isinstance(spec, dict):
                raise ValueError("读取文件时应指定路径")
            rel = filename(spec.get("path"))
            line = spec.get("line", 1)
            if type(line) is not int or line < 1:
                raise ValueError("起始行必须是正整数")
            try:
                body = self.source(rel, drafts)
            except (ValueError, OSError):
                snippets.append({"path": rel, "notice": "文件不可读，已过滤或不存在"})
                continue
            lines = body.splitlines(keepends=True)
            data = "".join(lines[line-1:])[:limit]
            versions[rel] = sha(body.encode())
            snippets.append({"path": rel, "line": line, "lines": len(lines), "text": data,
                             "more": len(data) < len(body) and line - 1 + len(data.splitlines()) < len(lines)})
            limit -= len(data)
            if limit < 100:
                break
        return snippets, versions

    def search(self, query, drafts, start=0):
        """Literal, bounded search. Avoid echoing matching secrets or entire files."""
        paths = list(dict.fromkeys([*drafts, *self.files.values()]))
        found, scanned, size = [], 0, 0
        needle = query.casefold()
        for rel in paths[start:start+800]:
            scanned += 1
            try:
                body = self.source(rel, drafts)
            except (ValueError, OSError):
                continue
            size += len(body)
            for number, line in enumerate(body.splitlines(), 1):
                if needle in line.casefold():
                    found.append({"path": rel, "line": number, "match": line[:220]})
                    if len(found) == 20:
                        break
            if len(found) == 20 or size > 10_000_000:
                break
        return {"hits": found, "next": start+scanned, "total": len(paths)}

    def stage(self, drafts, edits, actor, seen):
        if not isinstance(edits, list) or len(edits) > 40:
            raise ValueError("每次最多提交 40 处编辑")
        proposed, touched = dict(drafts), set()
        paths = {p.casefold(): p for p in drafts}
        for edit in edits:
            if not isinstance(edit, dict) or set(edit) != {"path", "before", "after"}:
                raise ValueError("每处编辑只用 path、before、after")
            rel = filename(edit["path"])
            if paths.setdefault(rel.casefold(), rel) != rel:
                raise ValueError("路径大小写与前文不一致")
            before, after = edit["before"], edit["after"]
            if not isinstance(after, str) or "\x00" in after or len(after) > MAX_FILE or SECRET.search(after):
                raise ValueError("新代码无效、过长或疑似包含密钥")
            if rel in proposed:
                original, current = proposed[rel]["before"], proposed[rel]["after"]
            elif before is None:
                self.path(rel, new=True)
                original, current = None, ""
            else:
                original = current = inspect_file(self.path(rel))
            body = normalized(current)
            if before is None:
                if rel in proposed or not after.strip():
                    raise ValueError(f"{rel} 已有草稿或新建内容为空")
                result = normalized(after)
            else:
                if rel not in touched and seen.get(rel) != sha(body.encode()):
                    raise ValueError(f"{rel} 尚未读过或版本改变，请先用 read 读取最新内容")
                if not isinstance(before, str) or (not before and body) or body.count(normalized(before)) != 1:
                    raise ValueError(f"{rel} 的 before 未唯一命中，请先 read 再提供精确上下文")
                result = body.replace(normalized(before), normalized(after), 1)
            if not result.strip() or len(result.encode()) > MAX_FILE or SECRET.search(result):
                raise ValueError(f"{rel} 结果为空、过大或疑似含凭据")
            content = encode_like(original, result)
            if content == original:
                proposed.pop(rel, None)
            else:
                proposed[rel] = {"before": original, "after": content, "actor": actor}
            touched.add(rel)
        validate_destinations(proposed)
        if len(proposed) > MAX_CHANGES or sum(len(r["after"].encode()) for r in proposed.values()) > MAX_TOTAL:
            raise ValueError("本轮草稿上限为 120 个文件、共 5 MiB，请拆分需求")
        return proposed, sorted(touched)

    def preflight(self, drafts):
        validate_destinations(drafts)
        if self._patterns() != self.patterns:
            raise ValueError("排除规则已变化，请重新检查")
        paths = {}
        for rel, entry in drafts.items():
            try:
                path = self.path(rel, new=entry["before"] is None)
                if entry["before"] is not None and inspect_file(path) != entry["before"]:
                    raise ValueError("内容已发生变化")
            except (ValueError, OSError) as exc:
                raise ValueError(f"{rel} 有外部改动或无法访问，未覆盖。{exc}") from None
            paths[rel] = path
        return paths

    def apply(self, drafts, backup):
        """Validate every baseline first. Never let a proposal select the backup destination."""
        paths = self.preflight(drafts)
        if not paths:
            return ""
        backup.mkdir(parents=True, exist_ok=False)
        manifest = {"project": str(self.root), "time": now(), "state": "prepared", "files": []}
        for rel, change in drafts.items():
            original = change["before"]
            if original is not None:
                copy = backup / "original" / rel
                copy.parent.mkdir(parents=True, exist_ok=True)
                copy.write_bytes(original.encode())
                if copy.read_bytes() != original.encode():
                    raise OSError("备份校验失败")
            manifest["files"].append({"path": rel, "new": original is None, "sha256": sha(change["after"].encode())})
        save(backup / "manifest.json", manifest)
        committed = []
        try:
            for rel, path in paths.items():
                entry = drafts[rel]
                path.parent.mkdir(parents=True, exist_ok=True)
                self.preflight({rel: entry})
                replace(path, entry["after"], entry["before"])
                committed.append(rel)
                if inspect_file(path) != entry["after"]:
                    raise OSError("写入后核验失败")
            manifest["state"] = "applied"
            save(backup / "manifest.json", manifest)
        except BaseException as exc:
            restore_errors = []
            for rel in reversed(committed):
                try:
                    path, entry = paths[rel], drafts[rel]
                    if linked(path) or path.resolve() != path or inspect_file(path) != entry["after"]:
                        raise ValueError("写入后又有变化")
                    if entry["before"] is None:
                        path.unlink()  # Only our own just-created, byte-for-byte verified file.
                    else:
                        replace(path, entry["before"], entry["after"])
                except Exception:
                    restore_errors.append(rel)
            manifest.update(state="check" if restore_errors else "rolled-back", conflicts=restore_errors)
            save(backup / "manifest.json", manifest)
            raise ValueError(f"写入中断，{'需人工核对 ' + str(restore_errors) if restore_errors else '已回退所写文件'}。备份 {backup}") from exc
        return str(backup)


def replace(path, after, expected):
    temp = path.with_name(".studio-" + uid() + ".tmp")
    with temp.open("xb") as out:
        out.write(after.encode())
        out.flush()
        os.fsync(out.fileno())
    try:
        if path.resolve() != path or linked(path) or linked(temp):
            raise ValueError("路径已改变")
        if expected is None:
            if os.name == "nt":
                temp.rename(path)  # Windows refuses an existing target.
            else:
                os.link(temp, path)
        else:
            if inspect_file(path) != expected:
                raise ValueError("外部文件已改变")
            shutil.copymode(path, temp)
            os.replace(temp, path)
    finally:
        if temp.exists() and not linked(temp):
            temp.unlink()


def diff(rel, entry):
    old = normalized(entry["before"] or "").splitlines()
    new = normalized(entry["after"]).splitlines()
    return list(difflib.unified_diff(old, new, "a/" + rel if entry["before"] is not None else "/dev/null",
                                     "b/" + rel, lineterm="", n=4))


def check(rel, entry):
    """No model-supplied commands. These parsers never run project code."""
    src = normalized(entry["after"])
    ext = Path(rel).suffix.lower()
    result = {"path": rel, "added": 0, "removed": 0, "new": entry["before"] is None,
              "actor": entry["actor"], "check": "文本检查", "ok": True}
    sample = []
    for line in diff(rel, entry)[2:]:
        if len(sample) < 3 and line[:1] in ("+", "-") and not SECRET.search(line[1:]):
            sample.append(line[:160])
        if line.startswith("+"):
            result["added"] += 1
        if line.startswith("-"):
            result["removed"] += 1
    result["excerpt"] = sample
    try:
        if ext in (".py", ".pyw", ".pyi"):
            result["check"] = "Python 语法"
            compile(src, rel, "exec", dont_inherit=True)
        elif ext == ".json":
            result["check"] = "JSON 解析"
            json.loads(src)
        elif ext == ".toml":
            import tomllib
            result["check"] = "TOML 解析"
            tomllib.loads(src)
        elif ext in (".js", ".mjs", ".cjs") and shutil.which("node"):
            result["check"] = "Node 语法"
            opts = ["--input-type=commonjs"] if ext == ".cjs" else ["--input-type=module"]
            proc = subprocess.run([shutil.which("node"), "--check", *opts, "-"], input=src.encode(),
                                  cwd=HERE, capture_output=True, timeout=8, **hidden_process())
            if proc.returncode:
                msg = proc.stderr.decode("utf-8", "replace").splitlines()
                raise ValueError(" ".join([s for s in msg if s.startswith(("[stdin]", "SyntaxError"))])[:250]
                                 or "语法不通过")
    except (SyntaxError, ValueError, RecursionError, OSError, subprocess.TimeoutExpired) as exc:
        result.update(ok=False, problem=str(exc).splitlines()[0][:250])
    return result
