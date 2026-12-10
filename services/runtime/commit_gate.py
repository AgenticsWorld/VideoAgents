#!/usr/bin/env python3
"""提交闸:一次 Agent 运行结束时,宿主按「这次运行实际改了哪些文件」核对权限并跑机检。

约束挂在「运行」和「数据」上,不挂在工具上——Agent 有 shell,宿主分不清哪条命令是哪个工具写的,
所以不管产物出自宿主 CLI、项目一次性脚本还是 Agent 自研工具(modules/agent_tools.py),都过同一道闸:

1. 运行开始:给项目目录建一份文件索引(相对路径 → 大小 / mtime),落到运行时目录,不占内存。
2. 运行结束:再扫一遍求差,得到本次运行期间新增 / 改写 / 删除的文件清单。
3. 权限:清单逐条对照该 Agent 的可写路径(agents/<类别>/<agent>/agent.json 的 writes + 全员公共路径),
   出界的记为越界;调度层专属文件(runs/dag.json、runs/gates/)执行 Agent 一律不可写。
4. 状态校验:按 agents/validators.json 的「产物路径 → 机检」登记表,对改动命中的条目跑宿主版机检
   (永远是仓库自带的那份,Agent 写的替代机检不作数)。
5. 撤销:清单连同运行前的基线快照路径写进 <项目>/runs/commit_gate/<run_id>.json,
   `python3 -m services.runtime.commit_gate undo` 可按运行把改动还原。

模式(state.json `commit_gate`,环境变量 VIDEOAGENTS_COMMIT_GATE 优先):
- off     不建索引、不记录。
- shadow  (默认)只记录:越界与机检结果写进记录文件和服务日志,不告诉 Agent、不影响任何判定。
- enforce 记录之外,把未通过的结论挂到运行上(dispatch.py 输出带 ⛔ 标记,总制片按验收未过处理),
          dagcheck 把「节点已 done 但其运行未过提交闸」报成错误。越界改动不自动还原——
          运行期间用户在控制台的改动与 Agent 的改动在文件层面分不开,还原由人看过清单后执行。

已知边界:同一项目并发运行时,别的运行写的文件也会出现在本次的差集里;落在另一条在跑运行的可写路径里的
记为 foreign(不算越界)。宿主自己经 atomic_write_json 写的文件按路径登记后从差集里剔除;
宿主其它写入口(各接口里的 write_text、界面触发的渲染脚本)未登记,会被记成越界——shadow 模式就是用来
把这类误报摸清楚再决定要不要开 enforce。

只用标准库。命令行:
  python3 -m services.runtime.commit_gate show  --project <slug> <run_id>
  python3 -m services.runtime.commit_gate list  --project <slug> [--failed]
  python3 -m services.runtime.commit_gate undo  --project <slug> <run_id> [--path <相对路径> ...] [--dry-run] [--force]
  python3 -m services.runtime.commit_gate waive --project <slug> <run_id> --reason "<原因>"
undo / waive 是人的决定:带 VIDEOAGENTS_AGENT 环境变量(即 Agent 派单环境)调用一律拒绝。
"""
from __future__ import annotations

import argparse
import json
import os
import pickle
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("VIDEOAGENTS_DATA_DIR", ROOT / "data")).expanduser().resolve()
RUNTIME_DIR = Path(os.environ.get("VIDEOAGENTS_RUNTIME_DIR", DATA_DIR / ".videoagents")).expanduser().resolve()
AGENTS_DIR = ROOT / "agents"
VALIDATORS_PATH = AGENTS_DIR / "validators.json"

MODES = ("off", "shadow", "enforce")
DEFAULT_MODE = "shadow"
RECORD_DIR = "runs/commit_gate"            # 项目内:每次运行一份 <run_id>.json
MAX_LISTED = 2000                          # 记录里最多列多少条改动(总数另记)
CHECK_TIMEOUT = 180                        # 单条机检缺省超时(秒)
INDEX_TTL = 3 * 86400                      # 没收尾的索引文件过期时间

# 全员公共可写:运行记录、项目一次性脚本、缺陷单
COMMON_WRITES = ("runs/**", "code/**", "qa/defects/**")
# 调度层专属(00-orchestration/ 下的调度成员可写,执行 Agent 一律不可写,COMMON 的 runs/** 盖不住)
DISPATCH_ONLY = ("runs/dag.json", "runs/gates/**")
# 宿主自己的记录:不进差集(Agent 改了也看不出来,但改了不影响任何判定——宿主以运行时库为准)
HOST_OWNED = (RECORD_DIR + "/**", "runs/skill_records/**", "runs/revisions/**")
_IGNORE_NAMES = {".DS_Store", "Thumbs.db", "__pycache__"}
_IGNORE_SUFFIXES = (".pyc", ".tmp", ".part", ".lock", ".swp")
_EP_RE = re.compile(r"(?<![A-Za-z0-9])(ep\d{2,})(?![0-9])")
_GRP_RE = re.compile(r"(?<![A-Za-z0-9])(grp\d{2,}[a-z]?)(?![A-Za-z0-9])")

_HOST_WRITES: dict[str, float] = {}        # 宿主本进程写过的绝对路径 → 时间(note_host_write)


# ---------------- 模式 ----------------

def mode(state: dict | None = None) -> str:
    env = (os.environ.get("VIDEOAGENTS_COMMIT_GATE") or "").strip().lower()
    if env in MODES:
        return env
    if state is None:
        try:
            state = json.loads((RUNTIME_DIR / "state.json").read_text(encoding="utf-8"))
        except Exception:
            state = {}
    v = str((state or {}).get("commit_gate") or "").strip().lower()
    return v if v in MODES else DEFAULT_MODE


# ---------------- 路径模式 ----------------

def _glob_re(pattern: str) -> re.Pattern:
    """`**` 跨目录,`*` / `?` 不跨目录;模式以 `/` 结尾等同 `<模式>**`。"""
    pattern = pattern.strip().lstrip("./")
    if pattern.endswith("/"):
        pattern += "**"
    out, i = [], 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif c == "*":
            out.append("[^/]*")
            i += 1
        elif c == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(c))
            i += 1
    return re.compile("".join(out) + r"\Z")


_GLOB_CACHE: dict[str, re.Pattern] = {}


def matches(path: str, patterns) -> bool:
    for p in patterns or ():
        rx = _GLOB_CACHE.get(p)
        if rx is None:
            rx = _GLOB_CACHE[p] = _glob_re(p)
        if rx.match(path):
            return True
    return False


# ---------------- Agent 清单(agent.json) ----------------

def load_manifest(agent_dir: Path | None) -> dict:
    """读 Agent 目录下的 agent.json;没有或损坏返回 {}(可写路径未知,提交闸不判越界)。"""
    if not agent_dir:
        return {}
    try:
        d = json.loads((Path(agent_dir) / "agent.json").read_text(encoding="utf-8"))
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


def write_scope(agent_id: str, agent_dir: Path | None, *, outputs_ns: str = "") -> dict:
    """该 Agent 的可写路径。返回 {known, own, dispatch}:
    known=False 表示没有清单,不判越界;dispatch=True 表示调度成员,可写 runs/dag.json 与 runs/gates/。"""
    man = load_manifest(agent_dir)
    own = [str(p) for p in man.get("writes") or [] if isinstance(p, str) and p.strip()]
    if outputs_ns:                           # 插件成员:产物命名空间即可写路径(WORKFLOW §10.1)
        own.append(outputs_ns.strip("/") + "/**")
    return {"known": bool(own), "own": own,
            "dispatch": bool(man.get("dispatch")) or agent_id == "00-orchestration/workflow-orchestrator"}


def classify(path: str, scope: dict, foreign_scopes=()) -> str:
    """一条改动相对这次运行的归属:own / common / foreign / protected / out_of_scope / unscoped。"""
    if matches(path, DISPATCH_ONLY):
        return "own" if scope.get("dispatch") else "protected"
    if matches(path, scope.get("own")):
        return "own"
    if matches(path, COMMON_WRITES):
        return "common"
    if not scope.get("known"):
        return "unscoped"
    for other in foreign_scopes:
        if matches(path, other.get("own")) or (other.get("dispatch") and matches(path, DISPATCH_ONLY)):
            return "foreign"
    return "out_of_scope"


# ---------------- 文件索引与差集 ----------------

def _skip(name: str) -> bool:
    return name in _IGNORE_NAMES or name.endswith(_IGNORE_SUFFIXES)


def index_tree(project_dir: Path) -> tuple[dict, float]:
    """项目目录的文件索引 {相对路径: (size, mtime_ns)} 与目录树里最新的 mtime(秒)。不跟符号链接。"""
    project_dir = Path(project_dir)
    files: dict[str, tuple[int, int]] = {}
    latest = 0.0
    stack = [("", str(project_dir))]
    while stack:
        rel, absdir = stack.pop()
        try:
            it = os.scandir(absdir)
        except OSError:
            continue
        with it:
            for e in it:
                if _skip(e.name):
                    continue
                r = f"{rel}{e.name}"
                try:
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    continue
                if st.st_mtime > latest:
                    latest = st.st_mtime
                if e.is_dir(follow_symlinks=False):
                    if not matches(r + "/x", HOST_OWNED):
                        stack.append((r + "/", e.path))
                else:
                    files[r] = (st.st_size, st.st_mtime_ns)
    return files, latest


def diff_index(before: dict, after: dict) -> list[dict]:
    out = []
    for path, cur in after.items():
        old = before.get(path)
        if old is None:
            out.append({"path": path, "op": "added", "after": list(cur)})
        elif tuple(old) != tuple(cur):
            out.append({"path": path, "op": "modified", "before": list(old), "after": list(cur)})
    for path, old in before.items():
        if path not in after:
            out.append({"path": path, "op": "deleted", "before": list(old)})
    out.sort(key=lambda c: c["path"])
    return out


def _index_path(run_id: str, runtime_dir: Path | None = None) -> Path:
    return Path(runtime_dir or RUNTIME_DIR) / "commit_gate" / f"{run_id}.idx"


def note_host_write(path) -> None:
    """宿主进程自己写了项目文件(core.atomic_write_json 调):这类改动不算在 Agent 头上。"""
    now = time.time()
    _HOST_WRITES[str(path)] = now
    if len(_HOST_WRITES) > 4000:
        for k in [k for k, t in _HOST_WRITES.items() if now - t > 6 * 3600]:
            _HOST_WRITES.pop(k, None)


def _host_wrote(abs_path: str, since: float) -> bool:
    t = _HOST_WRITES.get(abs_path)
    return bool(t and t >= since - 1)


def begin(run_id: str, project_dir: Path, *, runtime_dir: Path | None = None) -> dict:
    """运行开始:建索引落盘。返回 {latest}(目录树最新 mtime,供调用方决定要不要补拍快照)。"""
    files, latest = index_tree(project_dir)
    p = _index_path(run_id, runtime_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".idx.part")
    with open(tmp, "wb") as f:
        pickle.dump({"at": time.time(), "project_dir": str(project_dir), "files": files}, f,
                    protocol=pickle.HIGHEST_PROTOCOL)
    os.replace(tmp, p)
    try:                                     # 顺手清掉服务被杀留下的旧索引
        cutoff = time.time() - INDEX_TTL
        for old in p.parent.glob("*.idx"):
            if old.stat().st_mtime < cutoff:
                old.unlink(missing_ok=True)
    except OSError:
        pass
    return {"latest": latest, "count": len(files)}


def discard(run_id: str, *, runtime_dir: Path | None = None) -> None:
    _index_path(run_id, runtime_dir).unlink(missing_ok=True)


# ---------------- 机检登记表 ----------------

def load_validators(path: Path | None = None) -> list[dict]:
    try:
        doc = json.loads((path or VALIDATORS_PATH).read_text(encoding="utf-8"))
    except Exception:
        return []
    out = []
    for v in doc.get("validators") or []:
        if isinstance(v, dict) and v.get("id") and v.get("paths") and v.get("cmd"):
            out.append(v)
    return out


def _native_checks(project_dir: Path, changes: list[dict]) -> list[dict]:
    """不需要起子进程的两条通用机检:改过的 JSON 能解析;新文件名只含 ASCII(WORKFLOW §1 原则 9)。"""
    live = [c for c in changes if c["op"] != "deleted"]
    bad_json, bad_name = [], []
    for c in live:
        p = c["path"]
        if p.endswith(".json") and (c.get("after") or [0])[0] <= 20 * 1024 * 1024:
            try:
                json.loads((project_dir / p).read_text(encoding="utf-8-sig"))
            except FileNotFoundError:
                pass
            except Exception as e:  # noqa: BLE001
                bad_json.append(f"{p}: {str(e)[:120]}")
        if c["op"] == "added" and not p.isascii() and not p.startswith(("novel/", "refs/")):
            bad_name.append(p)
    return [
        {"id": "json_valid", "ok": not bad_json, "detail": "\n".join(bad_json[:20])},
        {"id": "ascii_filename", "ok": not bad_name, "detail": "\n".join(bad_name[:20])},
    ]


def _run_validator(v: dict, project: str, project_dir: Path, hits: list[str], python: str) -> list[dict]:
    """跑一条登记的宿主机检。cmd 里的 {project} / {project_dir} 直接替换;含 {ep} 时按命中路径里出现的集号各跑一次;
    单独成项的 {groups} 展开成命中路径里的组号。"""
    eps = [None]
    if any("{ep}" in a for a in v["cmd"]):
        eps = sorted({m.group(1) for h in hits for m in [_EP_RE.search(h)] if m})
        if not eps:
            return []
    script = (ROOT / v["cmd"][0]).resolve()
    if ROOT not in script.parents or not script.is_file():     # 只跑仓库自带的那份
        return [{"id": v["id"], "ok": False, "detail": f"机检脚本不在仓库内:{v['cmd'][0]}", "skipped": True}]
    env = {**os.environ, "VIDEOAGENTS_PROJECT": project, "VIDEOAGENTS_COMMIT_GATE_CHECK": "1"}
    env.pop("VIDEOAGENTS_AGENT", None)
    out = []
    for ep in eps:
        args = []
        for a in v["cmd"][1:]:
            if a == "{groups}":                # 只查这次改到的组(该集命中路径里的组号);一个都认不出就查整批
                mine = [h for h in hits if not ep or ep in h]
                args += sorted({m.group(1) for h in mine for m in [_GRP_RE.search(h)] if m})
            else:
                args.append(a.replace("{project}", project).replace("{project_dir}", str(project_dir))
                            .replace("{ep}", ep or ""))
        t0 = time.time()
        try:
            r = subprocess.run([python, str(script), *args], cwd=str(ROOT), env=env, capture_output=True,
                               text=True, timeout=int(v.get("timeout") or CHECK_TIMEOUT))
            ok, detail = r.returncode == 0, ((r.stdout or "") + (r.stderr or ""))[-1500:]
        except subprocess.TimeoutExpired:
            ok, detail = False, f"超时(>{int(v.get('timeout') or CHECK_TIMEOUT)}s)"
        except OSError as e:
            ok, detail = False, f"无法启动:{e}"
        rec = {"id": v["id"], "ok": ok, "seconds": round(time.time() - t0, 2), "cmd": [v["cmd"][0], *args]}
        if ep:
            rec["ep"] = ep
        if not ok:
            rec["detail"] = detail
        out.append(rec)
    return out


def run_checks(project: str, project_dir: Path, changes: list[dict], *, python: str | None = None,
               validators: list[dict] | None = None) -> list[dict]:
    results = _native_checks(project_dir, changes)
    live = [c["path"] for c in changes if c["op"] != "deleted"]
    for v in load_validators() if validators is None else validators:
        hits = [p for p in live if matches(p, v["paths"])]
        if hits:
            results += _run_validator(v, project, project_dir, hits, python or sys.executable)
    return results


# ---------------- 运行结束 ----------------

def record_path(project_dir: Path, run_id: str) -> Path:
    return Path(project_dir) / RECORD_DIR / f"{run_id}.json"


def _write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def finish(run_id: str, project: str, project_dir: Path, *, agent_id: str, scope: dict,
           foreign_scopes=(), status: str = "done", started: float = 0.0, snapshot: str = "",
           task_id: str = "", gate_mode: str | None = None, python: str | None = None,
           validators: list[dict] | None = None, runtime_dir: Path | None = None) -> dict | None:
    """运行结束:求差、判权限、跑机检、落记录。没有运行前索引(模式为 off 时起的运行)返回 None。"""
    idx = _index_path(run_id, runtime_dir)
    try:
        with open(idx, "rb") as f:
            base = pickle.load(f)
    except Exception:
        return None
    finally:
        idx.unlink(missing_ok=True)
    project_dir = Path(project_dir)
    after, _ = index_tree(project_dir)
    changes = diff_index(base["files"], after)
    since = started or base.get("at") or 0.0
    kept, host_n = [], 0
    for c in changes:
        if _host_wrote(str(project_dir / c["path"]), since):
            host_n += 1
            continue
        c["scope"] = classify(c["path"], scope, foreign_scopes)
        kept.append(c)
    violations = [c["path"] for c in kept if c["scope"] in ("out_of_scope", "protected")]
    checks = run_checks(project, project_dir, kept, python=python, validators=validators) \
        if status == "done" and kept else []
    failed = [c["id"] + (f"@{c['ep']}" if c.get("ep") else "") for c in checks
              if not c["ok"] and not c.get("skipped")]
    rec = {
        "run_id": run_id, "agent": agent_id, "project": project, "task_id": task_id,
        "mode": gate_mode or mode(), "status": status,
        "started": since, "ended": time.time(),
        "scope_known": bool(scope.get("known")), "writes": list(scope.get("own") or []),
        "snapshot": snapshot or "",
        "counts": {"changed": len(kept), "host": host_n, "violations": len(violations),
                   "checks_failed": len(failed)},
        "violations": violations[:MAX_LISTED],
        "checks": checks,
        "changes": kept[:MAX_LISTED],
        "ok": not violations and not failed,
    }
    if kept or checks:                       # 什么都没改的运行(纯对话、只读核查)不落记录
        try:
            _write_json(record_path(project_dir, run_id), rec)
        except OSError as e:
            rec["record_error"] = str(e)
    return rec


def summary(rec: dict | None) -> dict | None:
    """挂到运行上的精简结论(enforce 模式下随 run_public / dispatch.py 输出)。"""
    if not rec:
        return None
    failed = [c["id"] + (f"@{c['ep']}" if c.get("ep") else "") for c in rec.get("checks") or []
              if not c["ok"] and not c.get("skipped")]
    return {"ok": bool(rec.get("ok")), "mode": rec.get("mode"),
            "violations": rec.get("violations", [])[:8],
            "violation_count": (rec.get("counts") or {}).get("violations", 0),
            "failed_checks": failed[:12],
            "record": f"{RECORD_DIR}/{rec.get('run_id')}.json"}


# ---------------- 读记录 / 撤销 / 豁免 ----------------

def load_record(project_dir: Path, run_id: str) -> dict | None:
    try:
        return json.loads(record_path(project_dir, run_id).read_text(encoding="utf-8"))
    except Exception:
        return None


def list_records(project_dir: Path, limit: int = 200) -> list[dict]:
    d = Path(project_dir) / RECORD_DIR
    try:
        files = sorted(d.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    except OSError:
        return []
    out = []
    for p in files:
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            continue
    return out


def referenced_snapshots(project_dir: Path, *, hours: float = 24, limit: int = 20) -> set[str]:
    """最近的提交闸记录引用到的基线快照:修剪快照时保留,否则刚跑完的运行就撤销不了。"""
    cutoff = time.time() - hours * 3600
    out: set[str] = set()
    for rec in list_records(project_dir, limit=limit * 5):
        if rec.get("snapshot") and (rec.get("ended") or 0) >= cutoff and rec.get("counts", {}).get("changed"):
            out.add(rec["snapshot"])
            if len(out) >= limit:
                break
    return out


def gate_blocked_runs(project_dir: Path) -> dict[str, dict]:
    """enforce 模式下未过提交闸且未豁免的运行:dagcheck 据此拦「节点已 done 但运行没过闸」。"""
    out = {}
    for rec in list_records(project_dir, limit=2000):
        if rec.get("mode") == "enforce" and not rec.get("ok") and not rec.get("waived") and not rec.get("undone_all"):
            out[rec["run_id"]] = rec
    return out


def _stat_pair(p: Path):
    try:
        st = p.lstat()
    except OSError:
        return None
    return [st.st_size, st.st_mtime_ns]


def undo(project_dir: Path, run_id: str, *, paths=None, dry_run: bool = False, force: bool = False) -> dict:
    """按运行把改动还原。只动「现在的状态仍是这次运行留下的样子」的文件(之后又被改过的跳过,--force 例外);
    改写 / 删除的文件从基线快照取回,且只在快照里的那份确实是运行开始时的版本(大小与 mtime 都对得上)时才取。
    被替换 / 移走的现文件先挪到 <项目>/runs/commit_gate/undone/<run_id>/,不直接删。"""
    project_dir = Path(project_dir)
    rec = load_record(project_dir, run_id)
    if not rec:
        return {"ok": False, "error": f"没有这次运行的提交闸记录:{run_id}"}
    snap = Path(rec["snapshot"]) if rec.get("snapshot") else None
    want = set(paths or ())
    trash = project_dir / RECORD_DIR / "undone" / run_id
    done, skipped = [], []
    for c in rec.get("changes") or []:
        rel = c["path"]
        if want and rel not in want:
            continue
        cur = project_dir / rel
        now = _stat_pair(cur)
        if c["op"] != "deleted" and now != c.get("after") and not force:
            skipped.append({"path": rel, "reason": "运行结束后又被改过" if now else "文件已不在"})
            continue
        if c["op"] == "deleted" and now is not None and not force:
            skipped.append({"path": rel, "reason": "同名文件已重新出现"})
            continue
        src = None
        if c["op"] in ("modified", "deleted"):
            src = snap / rel if snap else None
            if not src or _stat_pair(src) != c.get("before"):
                skipped.append({"path": rel, "reason": "没有与运行开始时一致的基线快照"})
                continue
        if not dry_run:
            if now is not None:
                dst = trash / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                os.replace(cur, dst)
            if src is not None:
                cur.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, cur)
        done.append({"path": rel, "op": c["op"]})
    if not dry_run and done:
        rec.setdefault("undone", []).extend({"path": d["path"], "at": time.time()} for d in done)
        undone = {u["path"] for u in rec["undone"]}
        bad = set(rec.get("violations") or [])
        if bad and bad <= undone:
            rec["undone_all"] = True          # 越界改动全部还原:不再拦节点关单
        _write_json(record_path(project_dir, run_id), rec)
    return {"ok": True, "dry_run": dry_run, "restored": done, "skipped": skipped,
            "trash": str(trash) if done and not dry_run else ""}


def waive(project_dir: Path, run_id: str, reason: str) -> dict:
    rec = load_record(Path(project_dir), run_id)
    if not rec:
        return {"ok": False, "error": f"没有这次运行的提交闸记录:{run_id}"}
    rec["waived"] = {"at": time.time(), "reason": reason.strip()[:500]}
    _write_json(record_path(Path(project_dir), run_id), rec)
    return {"ok": True}


def _fmt(rec: dict) -> str:
    cnt = rec.get("counts") or {}
    flag = "通过" if rec.get("ok") else ("已豁免" if rec.get("waived") else "未过")
    t = time.strftime("%m-%d %H:%M", time.localtime(rec.get("ended") or 0))
    return (f"{rec.get('run_id')} {t} [{rec.get('mode')}/{flag}] {rec.get('agent')} "
            f"改动 {cnt.get('changed', 0)} 越界 {cnt.get('violations', 0)} 机检未过 {cnt.get('checks_failed', 0)}")


def _cli(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="提交闸记录:查看 / 撤销 / 豁免")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("show", "list", "undo", "waive"):
        sp = sub.add_parser(name)
        sp.add_argument("--project", default=os.environ.get("VIDEOAGENTS_PROJECT") or "", required=False)
        if name != "list":
            sp.add_argument("run_id")
        if name == "list":
            sp.add_argument("--failed", action="store_true", help="只列未通过的")
        if name == "undo":
            sp.add_argument("--path", action="append", default=[], help="只还原这些相对路径(可多次);缺省整次运行")
            sp.add_argument("--dry-run", action="store_true")
            sp.add_argument("--force", action="store_true", help="运行结束后又被改过的文件也还原")
        if name == "waive":
            sp.add_argument("--reason", required=True)
    args = ap.parse_args(argv)
    if not args.project:
        ap.error("需要 --project")
    pdir = DATA_DIR / "projects" / args.project
    if args.cmd in ("undo", "waive") and os.environ.get("VIDEOAGENTS_AGENT"):
        print("拒绝:撤销 / 豁免提交闸结论由用户决定,Agent 派单环境不可执行。把情况写进回执交用户裁决。",
              file=sys.stderr)
        return 3
    if args.cmd == "list":
        for rec in list_records(pdir):
            if not args.failed or not rec.get("ok"):
                print(_fmt(rec))
        return 0
    if args.cmd == "show":
        rec = load_record(pdir, args.run_id)
        if not rec:
            print(f"没有记录:{args.run_id}", file=sys.stderr)
            return 1
        print(_fmt(rec))
        for c in rec.get("changes") or []:
            mark = {"out_of_scope": "✗越界", "protected": "✗调度层专属"}.get(c.get("scope"), c.get("scope"))
            print(f"  {c['op']:<8} {mark:<10} {c['path']}")
        for c in rec.get("checks") or []:
            print(f"  机检 {'PASS' if c['ok'] else 'FAIL'} {c['id']}" + (f" {c['ep']}" if c.get("ep") else ""))
            if not c["ok"] and c.get("detail"):
                print("    " + c["detail"].strip().replace("\n", "\n    ")[-800:])
        if rec.get("snapshot"):
            print(f"  基线快照:{rec['snapshot']}")
        return 0
    if args.cmd == "undo":
        res = undo(pdir, args.run_id, paths=args.path, dry_run=args.dry_run, force=args.force)
        if not res["ok"]:
            print(res["error"], file=sys.stderr)
            return 1
        verb = "将还原" if res["dry_run"] else "已还原"
        for d in res["restored"]:
            print(f"{verb} {d['op']:<8} {d['path']}")
        for s in res["skipped"]:
            print(f"跳过 {s['path']}({s['reason']})")
        if res.get("trash"):
            print(f"被替换的现文件已挪到:{res['trash']}")
        return 0
    res = waive(pdir, args.run_id, args.reason)
    if not res["ok"]:
        print(res["error"], file=sys.stderr)
        return 1
    print(f"已豁免 {args.run_id}")
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
