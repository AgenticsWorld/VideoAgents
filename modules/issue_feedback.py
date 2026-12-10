"""待提交清单:Agent 自研工具与宿主问题上报,整理成 issue 由用户确认后提交到 GitHub
(https://github.com/AgenticsWorld/VideoAgents/issues)。

三类条目(2026-12-10 起以「带代码的工具提交」取代原来的纯文字 issue 上报):
- tool      Agent 自研的新工具(modules/agent_tools.py):当前版本在 3 次不同的运行里都通过后,
            宿主在运行收尾处自动登记(sync_tool_candidates),正文带用途、用法、读写路径、试用证据与源码。
- tool-fix  宿主普通工具的改好版本:Agent 经 `code/submit_tool.py fix` 登记,正文带复现说明与改后源码。
- bug / feature  纯文字上报,只用于自研工具解决不了的宿主问题(内核、共享库、规约自相矛盾):
            `code/submit_tool.py report`(旧入口 code/report_issue.py 保留为兼容垫片)。

链路:登记 → 脱敏 + 签名去重后落盘 data/.videoagents/issues/<id>.json(state=pending)。默认由用户在
左下角「待提交工具」点「提交」(GitHub 不支持匿名建 issue):纯文字条目的链接预填标题与正文;工具条目正文带源码、
超出链接长度上限,链接只预填标题,正文由客户端复制到剪贴板,用户粘贴 → mark_submitted()。
显式设了环境变量 VIDEOAGENTS_GITHUB_TOKEN 时宿主直接经 API 发布(publish / run 收敛处 publish_pending 补发)。
旁路故障一律静默,绝不影响主链路。

开关:state.json `issue_feedback`(默认开;2026-09-25 起无 UI 开关,是否提交由用户在「待提交工具」逐条决定)。

正文尾部元信息含服务版本(services.api.__version__)与客户端版本(桌面端经
VIDEOAGENTS_CLIENT_VERSION 传入,否则记 web)。

隐私:issue 公开可见范围 = 仓库可见范围。正文由 Agent 按「只写机制、不写项目内容」
的规约撰写,宿主侧 scrub() 再兜一层:家目录/仓库根/项目目录置占位符,疑似密钥打码。
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("VIDEOAGENTS_DATA_DIR", ROOT / "data")).expanduser().resolve()
RUNTIME_DIR = Path(os.environ.get(
    "VIDEOAGENTS_RUNTIME_DIR", DATA_DIR / ".videoagents"
)).expanduser().resolve()
ISSUES_DIR = RUNTIME_DIR / "issues"
STATE_PATH = RUNTIME_DIR / "state.json"

REPO = "AgenticsWorld/VideoAgents"
ISSUES_URL = f"https://github.com/{REPO}/issues"
API = "https://api.github.com"
KINDS = {"bug": "bug", "feature": "enhancement",   # kind → GitHub 标签
         "tool": "agent-tool", "tool-fix": "agent-tool-fix"}
TOOL_KINDS = ("tool", "tool-fix")
KIND_NAMES = {"bug": "宿主缺陷", "feature": "功能需求", "tool": "自研工具", "tool-fix": "工具修复"}
BASE_LABEL = "agent-report"
MAX_TITLE_CHARS = 120
MAX_BODY_CHARS = 8000
MAX_TOOL_BODY_CHARS = 60000  # 工具条目正文含源码;GitHub issue 正文上限 65536
MAX_RECORDS = 200            # 本地台账上限,滚动删最旧的已发布/重复记录
HTTP_TIMEOUT = 20
MAX_ATTEMPTS = 5             # 单条自动补发次数上限(权限不足等永久性失败不无限重试)


def _state() -> dict:
    try:
        return json.loads(STATE_PATH.read_text())
    except Exception:
        return {}


def enabled() -> bool:
    return bool(_state().get("issue_feedback", True))


def _app_version() -> str:
    try:
        from services.api import __version__
        return __version__
    except Exception:
        return ""


def _client_version() -> str:
    """用户客户端版本。桌面端(apps/desktop)拉起本服务时经 VIDEOAGENTS_CLIENT_VERSION /
    VIDEOAGENTS_CLIENT_BUILD(channel/buildHash)传入 → "desktop 1.0.36 (release/abc123)";
    没有该变量 = 浏览器直连本服务 → "web"。远程后端模式桌面端不拉起服务,取不到,同 web。"""
    v = os.environ.get("VIDEOAGENTS_CLIENT_VERSION", "").strip()
    if not v:
        return "web"
    build = os.environ.get("VIDEOAGENTS_CLIENT_BUILD", "").strip()
    return f"desktop {v}" + (f" ({build})" if build else "")


# ---------------- 凭据 ----------------

def _token() -> tuple[str, str]:
    """(token, 来源)。默认无凭据=走「待提交工具」页「提交」到浏览器;只有显式设置环境变量
    VIDEOAGENTS_GITHUB_TOKEN(classic PAT,public_repo)才由宿主直接发布——不读通用的
    GITHUB_TOKEN / gh 登录,免得在用户不知情时以其账号发帖。"""
    v = os.environ.get("VIDEOAGENTS_GITHUB_TOKEN", "").strip()
    return (v, "env") if v else ("", "")


def auth_source() -> str:
    return _token()[1]


# ---------------- 脱敏 ----------------

_RE_SECRET = re.compile(
    r"\b(?:sk|pk|rk|ghp|gho|ghs|github_pat|xox[abp]|AKIA|AIza)[-_A-Za-z0-9]{12,}\b"
    r"|\bBearer\s+[-._~+/A-Za-z0-9]{16,}=*"
    r"|(?i:(?:api[-_ ]?key|token|secret|password)\s*[=:]\s*)[\"']?[-._~+/A-Za-z0-9]{12,}")
_RE_PROJECT = re.compile(r"(data[\\/]projects[\\/])[^\\/\s\"'`)]+")


def scrub(text: str) -> str:
    """路径占位 + 密钥打码。项目 slug 常是作品名,一并置 <project>。"""
    s = str(text or "")
    for real, tag in ((str(DATA_DIR), "<data>"), (str(ROOT), "<repo>"),
                      (str(Path.home()), "~")):
        if real and real != "/":
            s = s.replace(real, tag)
    s = _RE_PROJECT.sub(r"\1<project>", s)
    s = re.sub(r"(<data>[\\/]projects[\\/])[^\\/\s\"'`)]+", r"\1<project>", s)
    return _RE_SECRET.sub("<redacted>", s)


def signature(kind: str, title: str) -> str:
    """去重签名:类型 + 归一化标题(去空白/标点/大小写;数字保留,行号之类差异算新 issue)。"""
    norm = re.sub(r"[\W_]+", "", title.lower())
    return hashlib.sha1(f"{kind}:{norm}".encode()).hexdigest()[:16]


# ---------------- 本地台账 ----------------

def _load(path: Path) -> dict | None:
    try:
        d = json.loads(path.read_text())
        return d if isinstance(d, dict) and d.get("id") else None
    except Exception:
        return None


def _save(rec: dict) -> None:
    ISSUES_DIR.mkdir(parents=True, exist_ok=True)
    p = ISSUES_DIR / f"{rec['id']}.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(p)


def list_issues(limit: int = 50) -> list[dict]:
    """新→旧。"""
    recs = [r for r in (_load(p) for p in ISSUES_DIR.glob("*.json")) if r] \
        if ISSUES_DIR.is_dir() else []
    recs.sort(key=lambda r: r.get("created_at", ""), reverse=True)
    return recs[:limit]


def _rotate() -> None:
    recs = list_issues(limit=10 ** 6)
    for r in recs[MAX_RECORDS:]:
        if r.get("state") in ("published", "duplicate", "submitted"):
            try:
                (ISSUES_DIR / f"{r['id']}.json").unlink()
            except OSError:
                pass


def file_issue(kind: str, title: str, body: str, *, component: str = "",
               agent: str = "", engine: str = "") -> dict:
    """登记一条纯文字 issue(不发布)。同签名已登记过 → 返回旧记录并带 duplicate_of_local=True。"""
    if kind not in ("bug", "feature"):
        raise ValueError("kind must be bug or feature")
    title = scrub(" ".join(str(title or "").split()))[:MAX_TITLE_CHARS]
    body = scrub(str(body or "").strip())[:MAX_BODY_CHARS]
    if not title or not body:
        raise ValueError("title and body are required")
    sig = signature(kind, title)
    for r in list_issues(limit=10 ** 6):
        if r.get("signature") == sig:
            return {**r, "duplicate_of_local": True}
    rec = {
        "id": time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6],
        "kind": kind, "title": title, "body": body,
        "component": scrub(component)[:200], "agent": agent[:80], "engine": engine[:40],
        "signature": sig, "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "app_version": _app_version(),
        "client_version": _client_version(),
        "platform": f"{platform.system()} {platform.release()} {platform.machine()}",
        "state": "pending", "url": "", "error": "",
    }
    _save(rec)
    _rotate()
    return rec


def file_tool(tool: dict, tool_dir: Path, *, notes: str = "", agent: str = "", engine: str = "",
              project_slugs=()) -> dict:
    """登记一条工具提交(不发布)。tool 是 agent_tools.scan() 的条目;kind=fix 的记为 tool-fix,notes 为复现与改动说明。
    同一工具同一版本(sha)只登记一次;同一工具有尚未提交的旧版本记录时就地换成新版本,不堆多条。"""
    from modules import agent_tools as at
    kind = "tool-fix" if tool.get("kind") == "fix" else "tool"
    sig = signature(kind, f"{tool['id']}:{tool['sha256']}")
    recs = list_issues(limit=10 ** 6)
    for r in recs:
        if r.get("signature") == sig:
            return {**r, "duplicate_of_local": True}
    subject = tool.get("fixes") if kind == "tool-fix" else tool["name"]
    title = scrub(f"[{KINDS[kind]}] {subject}: {' '.join(str(tool.get('summary') or '').split())}")[:MAX_TITLE_CHARS]
    parts = []
    if kind == "tool-fix":
        parts += [f"## 修复对象\n\n`{tool.get('fixes')}`", "## 复现与改动说明\n\n" + (notes.strip() or "(未填写)")]
    parts += [f"## 用途\n\n{tool.get('summary')}", f"## 用法\n\n```\n{tool.get('usage')}\n```",
              "## 声明的读写路径\n\n- 读:" + ("、".join(f"`{x}`" for x in tool.get("reads") or []) or "(无)")
              + "\n- 写:" + ("、".join(f"`{x}`" for x in tool.get("writes") or []) or "(无)"),
              f"## 试用证据\n\n当前版本经启动器调用 {tool.get('calls', 0)} 次,通过 {tool.get('ok_calls', 0)} 次,"
              f"其中 {tool.get('ok_runs', 0)} 次不同的 Agent 运行全部通过"
              "(退出码 0,且那次运行未被提交闸判越界或机检未过)。",
              "## 源码\n\n" + at.render_source(tool_dir),
              f"工具 id:`{tool['id']}`  版本 sha256:`{tool['sha256']}`"]
    body = scrub("\n\n".join(parts))
    if len(body) > MAX_TOOL_BODY_CHARS:
        raise ValueError(f"工具源码过长(正文 {len(body)} 字符,上限 {MAX_TOOL_BODY_CHARS}):精简后再提交")
    rec = {
        "id": time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6],
        "kind": kind, "title": title, "body": body,
        "component": scrub(tool.get("fixes") or f"agent-tools/{tool['id']}")[:200],
        "agent": (agent or tool.get("agent_id") or "")[:80], "engine": engine[:40],
        "tool_id": tool["id"], "tool_sha": tool["sha256"],
        "privacy": at.privacy_findings(tool_dir, project_slugs)[:20],   # 给用户看的提醒(项目名本就在用户机器上,不进正文)
        "signature": sig, "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "app_version": _app_version(),
        "client_version": _client_version(),
        "platform": f"{platform.system()} {platform.release()} {platform.machine()}",
        "state": "pending", "url": "", "error": "",
    }
    for r in recs:                               # 同一工具还没提交出去的旧版本:换掉
        if r.get("tool_id") == tool["id"] and r.get("kind") == kind and r.get("state") in ("pending", "failed"):
            try:
                (ISSUES_DIR / f"{r['id']}.json").unlink()
            except OSError:
                pass
    _save(rec)
    _rotate()
    return rec


def sync_tool_candidates(tools: list[dict], *, project_slugs=()) -> list[dict]:
    """把达到候选门槛的新工具登记进待提交清单(run 收敛处调;已登记过的版本跳过)。fix 型由 Agent 自己提交,不在此列。"""
    if not enabled():
        return []
    out = []
    for t in tools:
        if t.get("status") != "candidate" or t.get("kind") != "tool":
            continue
        try:
            rec = file_tool(t, Path(t["path"]), project_slugs=project_slugs)
        except (ValueError, OSError):
            continue
        if not rec.get("duplicate_of_local"):
            out.append(rec)
    return out


# ---------------- GitHub ----------------

def _gh_api(method: str, path: str, token: str, payload: dict | None = None) -> dict:
    req = urllib.request.Request(
        API + path, method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Authorization": f"Bearer {token}",
                 "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28",
                 "User-Agent": "VideoAgents-issue-feedback",
                 "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("message", "")
        except Exception:
            msg = ""
        raise RuntimeError(f"GitHub HTTP {e.code} {msg}".strip()) from None
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        raise RuntimeError(f"GitHub 不可达: {getattr(e, 'reason', e)}") from None


def _render_body(rec: dict) -> str:
    meta = [("类型", KIND_NAMES.get(rec["kind"], rec["kind"])),
            ("涉及代码", rec.get("component")), ("上报 Agent", rec.get("agent")),
            ("引擎", rec.get("engine")), ("版本", rec.get("app_version")),
            ("客户端", rec.get("client_version")), ("平台", rec.get("platform"))]
    lines = [rec["body"], "", "---",
             "_由 VideoAgents 自动整理(Agent 运行中产生,已脱敏),经用户确认后提交_", ""]
    lines += [f"- {k}:{v}" for k, v in meta if v]
    lines.append(f"\n<!-- va-sig:{rec['signature']} -->")
    return "\n".join(lines)


def full_body(rec: dict) -> str:
    """提交到 issue 的完整正文(客户端预览 / 复制到剪贴板用)。"""
    return _render_body(rec)


def body_via_clipboard(rec: dict) -> bool:
    """这条的正文放不进预填链接(工具条目带源码):链接只预填标题,正文走剪贴板。"""
    return rec.get("kind") in TOOL_KINDS


def manual_url(rec: dict, max_len: int = 7000) -> str:
    """无凭据时的兜底:预填标题/正文的 issues/new 链接,用户在浏览器里点提交。
    URL 过长 GitHub 会拒,正文按编码后长度截断(签名注释保留,去重照常)。
    工具条目(正文带源码,远超上限)只预填标题与标签,正文由客户端复制到剪贴板后粘贴。"""
    if body_via_clipboard(rec):
        labels = urllib.parse.quote(",".join([BASE_LABEL, KINDS[rec["kind"]]]))
        return f"{ISSUES_URL}/new?title={urllib.parse.quote(rec['title'])}&labels={labels}"
    base = f"{ISSUES_URL}/new?title={urllib.parse.quote(rec['title'])}&body="
    full = _render_body(rec)
    tail = f"\n\n<!-- va-sig:{rec['signature']} -->"
    head = full[:-len(tail)] if full.endswith(tail) else full
    while head and len(base) + len(urllib.parse.quote(head + "\n…" + tail)) > max_len:
        head = head[:int(len(head) * 0.8)]
    body = full if len(base) + len(urllib.parse.quote(full)) <= max_len else head + "\n…" + tail
    return base + urllib.parse.quote(body)


def mark_submitted(issue_id: str) -> dict | None:
    """用户点了「提交」(浏览器预填页):记为 submitted(是否真的提交无从得知,链接仍保留可再点)。"""
    if not re.fullmatch(r"[\w-]{1,64}", issue_id or ""):
        return None
    rec = _load(ISSUES_DIR / f"{issue_id}.json")
    if rec and rec.get("state") in ("pending", "failed"):
        rec.update(state="submitted", error="", published_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        _save(rec)
    return rec


def pending_count() -> int:
    return sum(1 for r in list_issues(limit=10 ** 6) if r.get("state") in ("pending", "failed"))


def publish(rec: dict) -> dict:
    """发布一条 pending/failed 记录;结果写回台账并返回。远端已有同签名 issue → duplicate。"""
    if rec.get("state") in ("published", "duplicate", "submitted"):
        return rec
    token, _src = _token()
    rec["attempts"] = int(rec.get("attempts") or 0) + (1 if token else 0)
    if not token:
        rec.update(state="pending", error="")
        _save(rec)
        return rec
    try:
        q = urllib.parse.quote(f'repo:{REPO} is:issue in:body "va-sig:{rec["signature"]}"')
        hits = _gh_api("GET", f"/search/issues?q={q}&per_page=1", token).get("items") or []
        if hits:
            rec.update(state="duplicate", url=hits[0].get("html_url", ""), error="")
        else:
            r = _gh_api("POST", f"/repos/{REPO}/issues", token, {
                "title": rec["title"], "body": _render_body(rec),
                "labels": [BASE_LABEL, KINDS[rec["kind"]]]})
            rec.update(state="published", url=r.get("html_url", ""),
                       number=r.get("number"), error="")
    except RuntimeError as e:
        rec.update(state="failed", error=str(e)[:300])
    rec["published_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    _save(rec)
    return rec


def publish_pending(force: bool = False) -> list[dict]:
    """补发全部 pending/failed(宿主 run 收敛处自动调;设置页「重新发布」force=True 不受
    MAX_ATTEMPTS 限制)。开关关闭时不发。"""
    if not enabled():
        return []
    out = []
    for r in reversed(list_issues(limit=10 ** 6)):
        if r.get("state") in ("pending", "failed") \
                and (force or int(r.get("attempts") or 0) < MAX_ATTEMPTS):
            out.append(publish(r))
    return out
