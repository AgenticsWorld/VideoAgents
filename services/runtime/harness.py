"""Local activity from an external creator. Only the creator writes the DAG and receipts."""
import json
import math
import os
import re
import time
from functools import lru_cache
from pathlib import Path

from modules import file_lock
from services.runtime import commit_gate

STATUSES = ("running", "waiting", "done", "error")
SILENCE = 15 * 60
_ARTIFACTS = {".json", ".txt", ".md", ".yaml", ".srt", ".vtt", ".csv", ".png", ".jpg", ".jpeg",
              ".webp", ".gif", ".mp4", ".mov", ".webm", ".wav", ".mp3", ".m4a", ".ogg", ".glb"}


def current(runtime: Path, base: Path):
    """Ignore stale records left by a deleted project or a different data directory."""
    try:
        row = json.loads((runtime / "external" / base.name / "current.json").read_text(encoding="utf-8"))
        if (not isinstance(row, dict) or row.get("project") != str(base.resolve())
                or row.get("inode") != base.stat().st_ino or row.get("status") not in STATUSES
                or not all(isinstance(row[k], str) for k in ("node", "note"))
                or not all(math.isfinite(row[k]) for k in ("started", "updated"))
                or not re.fullmatch(r"[0-9a-f]{12}", row["id"])):
            return None
        if row["status"] == "running":
            # Host media tools atomically replace their own task records, even during blocking calls.
            try:
                row["updated"] = max(row["updated"], (runtime / "external" / base.name / row["id"]).stat().st_mtime)
            except OSError:
                pass
            if time.time() - row["updated"] > SILENCE:
                row["status"] = "stale"
        return row
    except (OSError, KeyError, ValueError, TypeError, OverflowError):
        return None


def report(runtime: Path, base: Path, status: str, node="", note=""):
    """One local session per project. Concurrent CLI calls must not tear the status file."""
    rid = os.getenv("VIDEOAGENTS_RUN_ID", "")
    if not re.fullmatch(r"[0-9a-f]{12}", rid) or os.getenv("VIDEOAGENTS_PROJECT") != base.name:
        raise ValueError("请使用「other」提示词中当前项目的环境变量")
    path = runtime / "external" / base.name / "current.json"
    with file_lock.locked(path.with_suffix(".lock")):
        prev = current(runtime, base)
        now = time.time()
        if not prev or prev["id"] != rid:
            if prev and prev["status"] == "running":
                raise ValueError("已有其他外部会话正在执行，请先核对进度")
            if status != "running":
                raise ValueError("外部会话已变更，请先核对进度")
            prev = dict(id=rid, project=str(base.resolve()), inode=base.stat().st_ino, started=now)
        row = dict(prev, status=status, updated=now, node=node or prev.get("node", ""), note=note[:240])
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(row, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)


@lru_cache(maxsize=16)
def _outputs(base, started, ended, tick):
    """Share a bounded result across tabs. Only scan viewed, active sessions repeatedly."""
    files, _ = commit_gate.index_tree(base)
    recent = []
    for rel, (size, stamp) in files.items():
        if not size or stamp < started * 1e9 or (ended and stamp > ended * 1e9):
            continue
        path = base / rel
        if ((rel.startswith("runs/") and not rel.endswith("/result.json"))
                or rel.startswith("code/") or rel in ("settings.json", "brief.md")
                or any(part.startswith(".") for part in Path(rel).parts)
                or path.suffix.lower() not in _ARTIFACTS or path.is_symlink() or not path.is_file()):
            continue
        recent.append({"path": rel, "version": str(stamp), "size": size})
    recent.sort(key=lambda f: int(f["version"]), reverse=True)
    return recent[:30]


def snapshot(runtime: Path, base: Path):
    try:
        dag = (base / "runs/dag.json").stat()
        version = f"{dag.st_ino}-{dag.st_mtime_ns}-{dag.st_size}"
    except OSError:
        version = ""
    session = current(runtime, base)
    if not session:
        return {"dag": version, "session": None, "files": []}
    running = session["status"] == "running"
    ended = session["updated"] + (SILENCE if session["status"] == "stale" else 0)
    files = _outputs(base, session["started"], None if running else ended,
                     int(time.monotonic() / 2) if running else 0)
    return {"dag": version, "session": {k: session[k] for k in ("id", "status", "started", "updated", "node", "note")},
            "files": files}
