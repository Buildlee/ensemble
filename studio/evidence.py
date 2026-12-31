"""External, version-bound validation. No process launch, acceptance or run-file writes."""
import base64
from binascii import crc32
import json
from pathlib import Path
import re
import struct

from .activity import _file
from .common import HERE, LIVE, linked, now, save, sha, text, uid
from .project import Project, filename, git

ID = re.compile("[a-f0-9]{32}")
HASH = re.compile("[a-f0-9]{64}")
STEPS = ("unit", "build", "browser")
MAX_PNG = 3 * 1024 * 1024


def _require(ok):
    if not ok:
        raise ValueError("验证记录与本次交付不匹配或不完整")


def _digest(value):
    return sha(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",",":")).encode())


def identity(st):
    if st.get("status") not in ("review","done") or not ID.fullmatch(st.get("reviewKey") or ""):
        return None
    rid, key, gen = st.get("id"), st["reviewKey"], st.get("generation", 1)
    _require(ID.fullmatch(rid) and type(gen) is int and 0 < gen < 1000000)
    return rid, key, gen


def folder(root, st):
    rid, key, gen = identity(st)
    path = root/"validation"/rid/f"{gen}-{key}"
    _require(path.resolve() == path and not any(linked(p) for p in (path, *path.parents)))
    return path


def stamp(root, st):
    if not identity(st):
        return None
    try:
        base = folder(root, st)
        meta = (base/"latest.json").lstat()
        marker = (identity(st), meta.st_mtime_ns, meta.st_size)
        if st["status"] == "done":
            try:
                after = (base/"after.json").lstat()
                marker += (after.st_mtime_ns, after.st_size)
            except FileNotFoundError:
                pass
        return marker
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return (identity(st), "invalid")


def _bound(st):
    return _digest([identity(st), st["project"]["path"],
                    {name:[d.get("actor"), d["before"], d["after"]] for name,d in st["drafts"].items()}])


def _rel(raw):
    # Media may participate in the tested snapshot, but never become readable by agents.
    _require(isinstance(raw,str) and "\\" not in raw)
    if raw.lower().endswith((".png",".jpg",".jpeg",".webp",".gif",".ico",".woff",".woff2",".ttf")):
        filename(raw+".txt")
    else:
        filename(raw)
    return raw


def _source(project, rel):
    _rel(rel)
    path = project.root/rel
    _require(not project.ignored(rel) and path.is_relative_to(project.root))
    return _file(project.root, path, 16*1024*1024)


def _snapshot(st, paths, copy=None):
    _require(isinstance(paths, list) and 0 < len(paths) <= 6000 and set(st["drafts"]) <= set(paths))
    _require(len({p.casefold() for p in paths}) == len(paths))
    project = Project(st["project"]["path"])
    applied = st["status"] == "done"
    index = set(project.files)
    if not applied:
        project.preflight(st["drafts"])
    files, size = {}, 0
    for rel in paths:
        _rel(rel)
        draft = st["drafts"].get(rel)
        if applied and draft is not None:
            # A late result can only certify the exact bytes actually written.
            data = _source(project, rel)
            _require(data == draft["after"].encode() and project.files.get(rel.casefold()) == rel)
            if draft["before"] is None:
                index.remove(rel.casefold())
        else:
            data = draft["after"].encode() if draft is not None else _source(project,rel)
        size += len(data)
        _require(size <= 128*1024*1024)
        digest = files[rel] = sha(data)
        if copy is not None:
            _require(sha(_file(copy,copy/rel,16*1024*1024)) == digest)
    head = ""
    # Stop before leaving the project volume, user home, or Ensemble's own folders.
    stops = {Path.home().resolve(), HERE, LIVE, Path(project.root.anchor)}
    for path in (project.root, *project.root.parents):
        if path in stops:
            break
        if not (path/".git").exists():
            continue
        head = git(project.root, ["rev-parse","--verify","HEAD"]).decode("ascii").strip()
        _require(re.fullmatch("[0-9a-f]{40,64}",head))
        break
    return dict(bound=_bound(st), commit=head, version=_digest(files), count=len(files),
                index=_digest(sorted(index)), paths=sorted(files))


def _num(value, end=86_400_000):
    _require(type(value) is int and 0 <= value <= end)
    return value


def _line(value, limit):
    v = text(value,"验证摘要",limit)
    _require(v.isprintable() and not re.search(r"(?i)https?://|[A-Z]:[\\/]|authorization|cookie[=:]",v))
    return v


def _steps(entries):
    _require(isinstance(entries,dict) and set(entries)==set(STEPS))
    result = {}
    for k in STEPS:
        row = entries[k]
        state = row["status"]
        _require(state in ("pending","running","passed","failed","skipped"))
        result[k] = {"status":state, "summary":_line(row["summary"],240), "ms":_num(row.get("ms",0))}
    return result


def _png(data):
    _require(data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR")
    width, height = struct.unpack(">II",data[16:24])
    _require(1 <= width <= 8192 and 1 <= height <= 8192 and width*height <= 24_000_000)
    offset, pixels, ended = 8, False, False
    while offset+12 <= len(data):
        size = int.from_bytes(data[offset:offset+4],"big")
        end = offset + size + 12
        _require(end <= len(data) and not ended)
        _require(crc32(data[offset+4:end-4]) == int.from_bytes(data[end-4:end],"big"))
        tag = data[offset+4:offset+8]
        pixels |= tag == b"IDAT"
        ended = tag == b"IEND"
        offset = end
    _require(ended and pixels and offset == len(data))
    return {"width":width, "height":height, "sha":sha(data)}


def _thumbs(packets, base):
    _require(isinstance(packets,list) and len(packets) <= 10)
    result, total = [], 0
    for card in packets:
        file = card["file"]
        _require(re.fullmatch(r"[\w-]{1,100}\.png",file))
        blob = _file(base,base/file,MAX_PNG)
        total += len(blob)
        _require(total <= 16*1024*1024)
        result.append((dict(title=_line(card["title"],56), **_png(blob)),blob))
    return result


def _publish(root, st, snapshot, report, image_base, accepted=None):
    target = folder(root, st)
    _require(st["status"] == ("done" if accepted else "review"))
    entries = _steps(report["steps"])
    note = _line(report["note"], 320)
    images = _thumbs(report.get("images",[]), image_base)
    report_id = uid()
    dest = target/report_id
    dest.mkdir(parents=True, exist_ok=False)
    for i, (_,payload) in enumerate(images):
        with (dest/f"{i}.png").open("xb") as f:
            f.write(payload)
    body = dict(schema=1, id=report_id, snapshot=snapshot, steps=entries, note=note,
                images=[i[0] for i in images], checkedAt=now())
    if accepted:
        body["acceptedReport"] = _digest(accepted)
    save(dest/"report.json", body)
    # Keep the report presented for approval (and its pointer) immutable.
    pointer = "after.json" if accepted else "latest.json"
    save(target/pointer,dict(id=report_id,hash=_digest(body)))
    return report_id


def prepare(root, st, copy, paths):
    _require(st["status"] == "review" and identity(st))
    snapshot = _snapshot(st,paths,copy)
    _publish(root, st, snapshot, {"steps":{k:{"status":"pending","summary":"等待验证"} for k in STEPS},
                                 "note":"已核对独立副本与待验收草稿。"}, copy)
    return snapshot


def publish(root, st, copy, snapshot, report, image_base):
    # A mismatched copy, current file, branch tip or review key invalidates publication.
    _require(identity(st))
    _require(snapshot == _snapshot(st, snapshot["paths"],copy))
    accepted = None
    if st["status"] == "done":
        previous, original = _reports(root, st)
        accepted = original or previous
        _require(accepted["checkedAt"] <= st["finished"] and accepted["snapshot"] == snapshot)
        _require(any(e["kind"] == "accepted" and e.get("from") == "you" and
                     e["at"] >= st["finished"] for e in st.get("feed", [])))
        # Finish a test that was in progress. Never replace a settled outcome.
        old, new = _steps(previous["steps"]), _steps(report["steps"])
        _require(any(step["status"] in ("running","pending") for step in old.values()))
        for name, step in old.items():
            if step["status"] not in ("running", "pending"):
                _require(step == new[name])
            if step["status"] == "running":
                _require(new[name]["status"] != "pending")
    return _publish(root,st,snapshot,report,image_base,accepted)


def _read_report(root, st, name):
    base = folder(root,st)
    pointer = json.loads(_file(base,base/name,512))
    item = pointer["id"]
    _require(ID.fullmatch(item))
    target = base/item
    body = json.loads(_file(base,target/"report.json",2_000_000))
    _require(pointer["hash"] == _digest(body) and body["schema"] == 1 and body["id"] == item)
    snap = body["snapshot"]
    _require(snap["bound"] == _bound(st))
    _require(HASH.fullmatch(snap["version"]) and (not snap["commit"] or re.fullmatch("[a-f0-9]{40,64}",snap["commit"])))
    _require(0 < _num(snap["count"],6000) == len(snap["paths"]))
    _require(0 < _num(body["checkedAt"],now()+5000))
    _require(isinstance(body["images"],list) and len(body["images"]) <= 10)
    for i, card in enumerate(body["images"]):
        payload = _file(base,target/f"{i}.png",MAX_PNG)
        _require(card == dict(title=_line(card["title"],56),**_png(payload)))
    return body


def _reports(root, st):
    original = _read_report(root, st, "latest.json")
    _require("acceptedReport" not in original)
    if st["status"] != "done":
        return original, None
    try:
        (folder(root, st)/"after.json").lstat()
    except FileNotFoundError:
        return original, None
    later = _read_report(root, st, "after.json")
    _require(later["acceptedReport"] == _digest(original))
    _require(later["snapshot"] == original["snapshot"])
    _require(original["checkedAt"] <= st["finished"] <= later["checkedAt"])
    return later, original


def details(root, st):
    if not stamp(root,st):
        return None
    try:
        body, original = _reports(root,st)
        snap = body["snapshot"]
        entries = _steps(body["steps"])
        status = {v["status"] for v in entries.values()}
        overall = ("failed" if "failed" in status else "passed" if status == {"passed"} else
                   "pending" if status == {"pending"} else "running" if "running" in status else "partial")
        historical = st["status"] == "done"
        if not historical:
            try:
                if snap != _snapshot(st,snap["paths"]):
                    overall = "stale"
            except Exception:
                overall = "stale"
        prior = None
        if original:
            prior = dict(at=st["finished"], steps=_steps(original["steps"]))
        return dict(id=body["id"], version=snap["version"], commit=snap["commit"], atAcceptance=prior,
                    count=snap["count"], checkedAt=body["checkedAt"], status=overall, historical=historical,
                    steps=entries, images=body["images"], note=_line(body["note"],320))
    except Exception:
        return {"id":"invalid","status":"invalid"}


def image(root, st, current, index):
    body, _ = _reports(root, st)
    _require(body["id"] == current and type(index) is int and 0 <= index < len(body["images"]))
    base = folder(root,st)
    data = _file(base,base/current/f"{index}.png",MAX_PNG)
    _require(sha(data) == body["images"][index]["sha"])
    return {"data":"data:image/png;base64,"+base64.b64encode(data).decode("ascii")}
