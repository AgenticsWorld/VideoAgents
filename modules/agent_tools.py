"""Agent 自研工具目录:Agent 运行中自己写的、项目无关的可复用工具。

放在数据目录(与用户技能 <数据目录>/skills/ 同构),不进安装包、升级不丢、跨项目复用:

    <数据目录>/agent-tools/<类别>/<agent>/<工具名>/
        tool.json        # 清单:用途、用法、入口、声明的读写路径、类型(tool 新工具 / fix 宿主普通工具的改好版本)
        <入口脚本>        # 默认 main.py
        README.md        # 可选
    <数据目录>/agent-tools/.usage.jsonl   # 使用台账:每次经启动器 code/agent_tool.py run 调用一行

可用 VIDEOAGENTS_AGENT_TOOLS_DIR 覆盖。只为某个项目用一次、内嵌该项目创作数据的脚本不放这里,照旧落项目 code/。

可见范围:写它的 Agent 随时可用;用户在客户端启用后(state.json `agent_tools_enabled`)全员可用。

两级工具:
- 内核(KERNEL_PATHS):生成路由与计费、派单与签字、后期版本采纳 / 回滚、台账锁、删除守卫、提交闸等。
  Agent 工具只能调用,不能替代——fix 型工具的 `fixes` 指向内核文件时登记即拒绝,内核问题走纯文字上报。
- 普通工具(code/ 下其余脚本):Agent 可新写,也可以写一份改好的版本(fix 型)。

工具不改变权限:它以调用它的 Agent 的身份运行(VIDEOAGENTS_AGENT 随环境传给子进程),写出的文件算那个
Agent 写的,过同一道提交闸(services/runtime/commit_gate.py);验收机检永远跑仓库自带的那份。

状态(由宿主按台账推导,不写在 tool.json 里,Agent 改不了):
  invalid   清单不合格
  retired   仓库里已经有同名脚本(新工具已并入),或 fix 的目标文件在仓库里变了(多半已修,需重新评估)
  draft     还没有通过的使用记录
  trial     有通过的使用记录
  candidate 当前版本在 CANDIDATE_RUNS 次不同的运行里都通过(退出码 0 且那次运行没被提交闸判未过)
            —— 宿主把它列进用户的「待提交工具」清单,由用户看过源码后决定是否提交给开发者

只用标准库。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANDIDATE_RUNS = 3
MAX_TOOL_BYTES = 400 * 1024          # 单个工具目录的源码总量上限(提交到 issue 的正文放得下)
MAX_FILES = 12
_NAME_RE = re.compile(r"[a-z0-9][a-z0-9_-]{1,47}")
_AGENT_ID_RE = re.compile(r"[A-Za-z0-9_\-]+/[A-Za-z0-9_\-]+")
_ENTRY_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,60}\.(?:py|sh|mjs|js)")
SOURCE_SUFFIXES = (".py", ".sh", ".mjs", ".js", ".json", ".md", ".txt", ".yaml", ".yml")
KINDS = ("tool", "fix")

# 内核:Agent 工具不得替代(fix 不许指向这些;静态检查拦常见的绕过写法)
KERNEL_PATHS = (
    "services/", "apps/", ".claude/",
    "modules/genmedia.py", "modules/file_lock.py", "modules/agent_tools.py", "modules/issue_feedback.py",
    "code/_common.py", "code/post_apply.py", "code/agent_tool.py", "code/submit_tool.py", "code/report_issue.py",
)
KERNEL_BRIEF = (
    ("modules/genmedia.py", "图像 / 视频 / 语音 / 音乐 / 超分等一切生成请求(渠道路由、计费、内容审核路由都在里面)"),
    ("services/runtime/dispatch.py", "派单、等待回执、确认与签字"),
    ("code/post_apply.py", "后期版本的登记 / 采纳 / 弃用 / 回滚"),
    ("code/_common.py", "台账读-改-写(locked_update_json)与原子落盘(atomic_write_json)"),
)

# 静态检查:error 级拦登记,warning 级只提示
_STATIC_RULES = (
    ("error", re.compile(r"genconfig\.json|VIDEOAGENTS_USER_JWT|OPENROUTER_API_KEY|ARK_API_KEY"),
     "读取渠道配置 / 密钥:生成请求只能经 modules/genmedia.py"),
    ("error", re.compile(r"volces\.com|bytepluses\.com|minimax(?:i)?\.(?:chat|io)|fal\.run|queue\.fal|"
                         r"openrouter\.ai|runninghub\.(?:cn|ai)|api\.openai\.com|api\.anthropic\.com", re.I),
     "直连生成渠道:生成请求只能经 modules/genmedia.py"),
    ("error", re.compile(r"runs/dag\.json|runs/gates/|runs/commit_gate"),
     "读写调度层 / 宿主专属记录(runs/dag.json、runs/gates/、runs/commit_gate/)"),
    ("error", re.compile(r"(?:/Users/|/home/)[A-Za-z0-9_.-]+/|[A-Za-z]:\\\\Users\\\\"),
     "硬编码了本机绝对路径:用 --project / 环境变量 VIDEOAGENTS_PROJECT_ROOT 定位"),
    ("warning", re.compile(r"shutil\.rmtree|rm\s+-rf?\b|os\.removedirs"),
     "含整目录删除:确认只删工具自己建的临时目录"),
    ("warning", re.compile(r"subprocess\.[A-Za-z_]+\([^)]*shell\s*=\s*True"),
     "shell=True 拼命令:参数里带空格 / 引号的路径会出错"),
)


def tools_dir() -> Path:
    env = os.environ.get("VIDEOAGENTS_AGENT_TOOLS_DIR")
    if env:
        return Path(env).expanduser().resolve()
    data = Path(os.environ.get("VIDEOAGENTS_DATA_DIR", ROOT / "data")).expanduser().resolve()
    return data / "agent-tools"


def usage_path(base: Path | None = None) -> Path:
    return (base or tools_dir()) / ".usage.jsonl"


def split_id(tool_id: str) -> tuple[str, str] | None:
    """`<类别>/<agent>/<工具名>` → (agent_id, name);不合法返回 None(防路径穿越)。"""
    parts = (tool_id or "").strip().strip("/").split("/")
    if len(parts) != 3:
        return None
    agent_id, name = "/".join(parts[:2]), parts[2]
    if not _AGENT_ID_RE.fullmatch(agent_id) or not _NAME_RE.fullmatch(name):
        return None
    return agent_id, name


def resolve_id(ref: str, agent_id: str = "") -> str:
    """工具引用 → 完整 id:只写工具名时补上当前 Agent。"""
    ref = (ref or "").strip().strip("/")
    if ref.count("/") == 0 and agent_id:
        ref = f"{agent_id}/{ref}"
    return ref if split_id(ref) else ""


def tool_path(tool_id: str, base: Path | None = None) -> Path | None:
    sp = split_id(tool_id)
    return (base or tools_dir()) / sp[0] / sp[1] if sp else None


def is_kernel(rel: str) -> bool:
    rel = (rel or "").strip().lstrip("./")
    return any(rel == k or (k.endswith("/") and rel.startswith(k)) for k in KERNEL_PATHS)


def _sha_file(p: Path) -> str:
    h = hashlib.sha256()
    try:
        h.update(p.read_bytes())
    except OSError:
        return ""
    return h.hexdigest()


def source_files(tdir: Path) -> list[Path]:
    """工具目录里算作源码的文件(不含 tool.json、隐藏文件、缓存),按名字排序。"""
    out = []
    try:
        entries = sorted(tdir.iterdir())
    except OSError:
        return out
    for p in entries:
        if p.name.startswith(".") or p.name in ("tool.json", "__pycache__") or not p.is_file():
            continue
        if p.suffix.lower() in SOURCE_SUFFIXES:
            out.append(p)
    return out


def content_sha(tdir: Path) -> str:
    """工具当前版本的指纹:全部源码文件(名字 + 内容)。改一个字就是新版本,试用次数重新计。"""
    h = hashlib.sha256()
    for p in source_files(tdir):
        h.update(p.name.encode("utf-8") + b"\0")
        try:
            h.update(p.read_bytes())
        except OSError:
            pass
        h.update(b"\0")
    return h.hexdigest()


def static_check(tdir: Path) -> list[dict]:
    """源码静态检查(启发式,不是沙箱):内核绕过、硬编码路径等。"""
    out = []
    for p in source_files(tdir):
        if p.suffix.lower() in (".md", ".txt", ".json", ".yaml", ".yml"):
            continue
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for level, rx, msg in _STATIC_RULES:
            for i, line in enumerate(lines, 1):
                if rx.search(line):
                    out.append({"level": level, "file": p.name, "line": i, "message": msg})
                    break
    return out


def validate(tdir: Path, *, repo_root: Path = ROOT) -> tuple[dict, list[str], list[str]]:
    """读并校验一个工具目录。返回 (清单, errors, warnings)。"""
    errors, warnings = [], []
    try:
        man = json.loads((tdir / "tool.json").read_text(encoding="utf-8"))
        if not isinstance(man, dict):
            raise ValueError("tool.json 顶层必须是对象")
    except Exception as e:  # noqa: BLE001
        return {}, [f"tool.json 读不了:{e}"], []
    if man.get("name") != tdir.name or not _NAME_RE.fullmatch(tdir.name):
        errors.append(f"name 必须等于目录名,且只含小写字母 / 数字 / - / _(2–48 字符):{tdir.name}")
    kind = man.get("kind") or "tool"
    if kind not in KINDS:
        errors.append(f"kind 只能是 {' / '.join(KINDS)}")
    if not str(man.get("summary") or "").strip():
        errors.append("缺 summary(一句话用途)")
    if not str(man.get("usage") or "").strip():
        errors.append("缺 usage(调用示例)")
    entry = str(man.get("entry") or "main.py")
    if not _ENTRY_RE.fullmatch(entry) or not (tdir / entry).is_file():
        errors.append(f"入口脚本不存在或名字不合法:{entry}")
    for key in ("reads", "writes"):
        v = man.get(key)
        if not isinstance(v, list) or any(not isinstance(x, str) for x in v):
            errors.append(f"{key} 必须是项目内相对路径模式的列表(没有就写 [])")
    if kind == "fix":
        target = str(man.get("fixes") or "").strip().lstrip("./")
        if not target:
            errors.append("fix 型工具缺 fixes(改的是仓库里哪个脚本,如 code/xxx.py)")
        elif is_kernel(target):
            errors.append(f"{target} 属内核,不能用自研工具替代:问题走 `python3 code/submit_tool.py report` 纯文字上报")
        elif not (repo_root / target).is_file():
            errors.append(f"fixes 指向的仓库文件不存在:{target}")
    files = source_files(tdir)
    if len(files) > MAX_FILES:
        errors.append(f"源码文件超过 {MAX_FILES} 个:工具保持单一用途,拆开或精简")
    if sum(p.stat().st_size for p in files) > MAX_TOOL_BYTES:
        errors.append(f"源码总量超过 {MAX_TOOL_BYTES // 1024} KB")
    for f in static_check(tdir):
        (errors if f["level"] == "error" else warnings).append(f"{f['file']}:{f['line']} {f['message']}")
    return man, errors, warnings


def stamp(tdir: Path, agent_id: str, *, run_id: str = "", repo_root: Path = ROOT) -> dict:
    """登记:补全宿主管的字段(author / created_at / fixes_sha256),写回 tool.json。"""
    man = json.loads((tdir / "tool.json").read_text(encoding="utf-8"))
    man.setdefault("kind", "tool")
    man.setdefault("entry", "main.py")
    man["author"] = agent_id
    man.setdefault("created_at", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
    if run_id:
        man.setdefault("created_run", run_id)
    if man["kind"] == "fix" and man.get("fixes"):
        target = str(man["fixes"]).strip().lstrip("./")
        man["fixes"] = target
        man.setdefault("fixes_sha256", _sha_file(repo_root / target))
    tmp = tdir / "tool.json.tmp"
    tmp.write_text(json.dumps(man, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, tdir / "tool.json")
    return man


# ---------------- 使用台账 ----------------

def record_use(tool_id: str, sha: str, *, rc: int, seconds: float, run_id: str = "", agent: str = "",
               project: str = "", base: Path | None = None) -> None:
    line = json.dumps({"tool": tool_id, "sha": sha, "rc": rc, "seconds": round(seconds, 2), "run_id": run_id,
                       "agent": agent, "project": project, "at": time.time()}, ensure_ascii=False)
    p = usage_path(base)
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "a", encoding="utf-8") as f:      # 单行追加,POSIX 下并发写不会互相截断
        f.write(line + "\n")


def load_usage(base: Path | None = None) -> list[dict]:
    try:
        text = usage_path(base).read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


def _gate_failed(projects_dir: Path | None, project: str, run_id: str) -> bool:
    """那次运行是否被提交闸判未过(读 <项目>/runs/commit_gate/<run_id>.json;没有记录=没改文件或闸关着,不算未过)。"""
    if not projects_dir or not project or not run_id:
        return False
    try:
        rec = json.loads((projects_dir / project / "runs" / "commit_gate" / f"{run_id}.json")
                         .read_text(encoding="utf-8"))
    except Exception:
        return False
    return not rec.get("ok") and not rec.get("waived")


def usage_stats(tool_id: str, sha: str, usage: list[dict], projects_dir: Path | None = None) -> dict:
    """当前版本(sha)的使用统计:调用次数、通过次数、通过的不同运行数。"""
    calls = ok_calls = 0
    ok_runs: set[str] = set()
    bad_runs: set[str] = set()
    last = 0.0
    for u in usage:
        if u.get("tool") != tool_id:
            continue
        last = max(last, u.get("at") or 0.0)
        if u.get("sha") != sha:
            continue
        calls += 1
        rid = u.get("run_id") or f"manual-{int(u.get('at') or 0)}"
        if u.get("rc") == 0 and not _gate_failed(projects_dir, u.get("project") or "", u.get("run_id") or ""):
            ok_calls += 1
            ok_runs.add(rid)
        else:
            bad_runs.add(rid)
    ok_runs -= bad_runs                      # 同一次运行里既有成功也有失败的调用:不算通过的运行
    return {"calls": calls, "ok_calls": ok_calls, "ok_runs": len(ok_runs), "last_used": last}


# ---------------- 扫描 ----------------

def _status(man: dict, errors: list[str], tdir: Path, stats: dict, repo_root: Path) -> str:
    if errors:
        return "invalid"
    if man.get("kind") == "fix":
        target = repo_root / str(man.get("fixes") or "")
        if man.get("fixes_sha256") and _sha_file(target) != man["fixes_sha256"]:
            return "retired"
    elif (repo_root / "code" / f"{tdir.name.replace('-', '_')}.py").is_file():
        return "retired"                      # 仓库已有同名脚本(已合入):用仓库那份
    if stats["ok_runs"] >= CANDIDATE_RUNS:
        return "candidate"
    return "trial" if stats["ok_runs"] else "draft"


def scan(*, base: Path | None = None, enabled: set[str] | None = None, projects_dir: Path | None = None,
         repo_root: Path = ROOT) -> list[dict]:
    """列出全部自研工具(含不合格的),附状态与使用统计。"""
    base = base or tools_dir()
    enabled = enabled or set()
    usage = load_usage(base)
    out = []
    try:
        cats = sorted(p for p in base.iterdir() if p.is_dir() and not p.name.startswith("."))
    except OSError:
        return out
    for cat in cats:
        for adir in sorted(p for p in cat.iterdir() if p.is_dir() and not p.name.startswith(".")):
            agent_id = f"{cat.name}/{adir.name}"
            if not _AGENT_ID_RE.fullmatch(agent_id):
                continue
            for tdir in sorted(p for p in adir.iterdir() if p.is_dir() and not p.name.startswith(".")):
                if not (tdir / "tool.json").is_file():
                    continue
                tool_id = f"{agent_id}/{tdir.name}"
                man, errors, warnings = validate(tdir, repo_root=repo_root)
                sha = content_sha(tdir)
                stats = usage_stats(tool_id, sha, usage, projects_dir)
                out.append({
                    "id": tool_id, "agent_id": agent_id, "name": tdir.name, "path": str(tdir),
                    "kind": man.get("kind") or "tool", "summary": str(man.get("summary") or "")[:300],
                    "usage": str(man.get("usage") or "")[:500], "entry": str(man.get("entry") or "main.py"),
                    "reads": man.get("reads") if isinstance(man.get("reads"), list) else [],
                    "writes": man.get("writes") if isinstance(man.get("writes"), list) else [],
                    "fixes": str(man.get("fixes") or ""), "created_at": man.get("created_at") or "",
                    "sha256": sha, "status": _status(man, errors, tdir, stats, repo_root),
                    "enabled": tool_id in enabled, "errors": errors, "warnings": warnings, **stats,
                })
    return out


def visible_to(agent_id: str, tools: list[dict]) -> list[dict]:
    """某个 Agent 能用的工具:自己写的(合格、未退役)+ 用户启用给全员的。"""
    return [t for t in tools if t["status"] not in ("invalid", "retired")
            and (t["agent_id"] == agent_id or t["enabled"])]


# ---------------- 提交内容 ----------------

_CJK_LITERAL = re.compile(r"[\"'][^\"'\n]*[一-鿿][^\"'\n]{30,}[\"']")


def privacy_findings(tdir: Path, project_slugs=()) -> list[dict]:
    """提交前检查:工具应当项目无关。项目名、较长的中文字符串字面量(多半是内嵌的创作数据)列出来给用户看。
    返回 [{type: project_name | cjk_literal, file, name | count}],界面按用户语言拼句子。"""
    out = []
    slugs = [s for s in project_slugs if len(s) >= 4]
    for p in source_files(tdir):
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for s in slugs:
            if re.search(r"(?<![A-Za-z0-9_-])" + re.escape(s) + r"(?![A-Za-z0-9_-])", text):
                out.append({"type": "project_name", "file": p.name, "name": s})
        if p.suffix.lower() in (".py", ".sh", ".mjs", ".js"):
            n = len(_CJK_LITERAL.findall(text))
            if n:
                out.append({"type": "cjk_literal", "file": p.name, "count": n})
    return out


def format_finding(f: dict) -> str:
    if f.get("type") == "project_name":
        return f"{f.get('file')}:出现项目名 {f.get('name')}"
    return f"{f.get('file')}:{f.get('count')} 处较长的中文字符串字面量,确认不是剧情、台词或提示词"


def render_source(tdir: Path) -> str:
    """把工具源码拼成 issue 正文里的代码块(tool.json 在前)。"""
    parts = []
    for p in [tdir / "tool.json", *source_files(tdir)]:
        try:
            text = p.read_text(encoding="utf-8", errors="replace").rstrip()
        except OSError:
            continue
        lang = {".py": "python", ".sh": "bash", ".mjs": "javascript", ".js": "javascript", ".json": "json",
                ".md": "markdown", ".yaml": "yaml", ".yml": "yaml"}.get(p.suffix.lower(), "")
        fence = "````" if "```" in text else "```"
        parts.append(f"**`{p.name}`**\n\n{fence}{lang}\n{text}\n{fence}")
    return "\n\n".join(parts)


SCAFFOLD_MAIN = '''#!/usr/bin/env python3
"""{summary}

用法见 tool.json 的 usage。经启动器调用:python3 code/agent_tool.py run {name} -- <参数>
"""
import os
import sys
from pathlib import Path

# 定位仓库:派单环境注入 VIDEOAGENTS_WORKSPACE_ROOT;之后可 import 宿主共享库(code/_common.py、modules/)
ROOT = Path(os.environ.get("VIDEOAGENTS_WORKSPACE_ROOT") or ".").resolve()
sys.path.insert(0, str(ROOT / "code"))
from _common import parse_args, atomic_write_json, locked_update_json  # noqa: E402,F401


def main() -> int:
    args, proj_root = parse_args("{summary}")     # --project / --ep / --out-root
    # TODO: 读 proj_root 下的输入,算出结果;JSON 落盘用 atomic_write_json,多方共写的台账用 locked_update_json
    print(f"project={{args.project}} root={{proj_root}}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
'''


def scaffold(agent_id: str, name: str, summary: str, *, fixes: str = "", base: Path | None = None,
             repo_root: Path = ROOT) -> Path:
    """建一个工具骨架目录;fix 型把仓库里的原脚本复制过来作底。已存在则报错。"""
    if not _AGENT_ID_RE.fullmatch(agent_id or "") or not _NAME_RE.fullmatch(name or ""):
        raise ValueError("工具名只含小写字母 / 数字 / - / _(2–48 字符)")
    tdir = (base or tools_dir()) / agent_id / name
    if tdir.exists():
        raise FileExistsError(f"已存在:{tdir}")
    man = {"name": name, "kind": "tool", "summary": summary.strip(), "entry": "main.py",
           "usage": f"python3 code/agent_tool.py run {agent_id}/{name} -- --project <slug>",
           "reads": [], "writes": []}
    body = SCAFFOLD_MAIN.format(summary=summary.strip().replace('"""', "'''"), name=name)
    if fixes:
        target = fixes.strip().lstrip("./")
        if is_kernel(target):
            raise ValueError(f"{target} 属内核,不能用自研工具替代:问题走 `python3 code/submit_tool.py report` 纯文字上报")
        src = repo_root / target
        if not src.is_file():
            raise FileNotFoundError(f"仓库里没有 {target}")
        man.update(kind="fix", fixes=target, entry=src.name,
                   usage=f"python3 code/agent_tool.py run {agent_id}/{name} -- <与 {target} 相同的参数>")
        body = src.read_text(encoding="utf-8")
    tdir.mkdir(parents=True)
    (tdir / man["entry"]).write_text(body, encoding="utf-8")
    (tdir / "tool.json").write_text(json.dumps(man, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return tdir
