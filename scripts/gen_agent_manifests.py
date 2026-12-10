#!/usr/bin/env python3
"""生成 / 校准 Agent 清单 agents/<类别>/<agent>/agent.json 的可写路径(提交闸用,services/runtime/commit_gate.py)。

来源两处:
1. SOUL.md「输出」表第二列的产物路径(占位符 epNN / grpNNN / <id> 等换成 *);
2. 运行历史(运行时库 runs 表里每次运行经写文件工具落过的路径):同一 Agent 在 ≥ --min-runs 次运行里写过、
   且与「输出」表声明的某个产物同目录的文件,算作随产物一起落的附属文件补进来。

历史里出现、但不在声明目录下的路径不自动放行(那可能正是越界),只在 --report 里按 Agent 列出,人看过再手加。

用法:
  python3 scripts/gen_agent_manifests.py --report           # 只看:每个 Agent 的可写路径与历史覆盖率
  python3 scripts/gen_agent_manifests.py --write            # 写 agent.json(带 _generated 标记的才覆盖,手改过的不动)
手改某个 agent.json 后把 `_generated` 键删掉,之后生成器不再碰它。只用标准库。
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from services.runtime import commit_gate  # noqa: E402

DATA_DIR = Path(os.environ.get("VIDEOAGENTS_DATA_DIR", ROOT / "data")).expanduser().resolve()
GENERATED_NOTE = ("由 scripts/gen_agent_manifests.py 按 SOUL「输出」表与运行历史生成;"
                  "手改后删掉本键,生成器不再覆盖")
TOP_DIRS = {"novel", "refs", "story", "bible", "directing", "assets", "edit", "qa", "publish", "av",
            "mashup", "footage", "digitalhuman", "dh", "codevideo", "derivative", "brief.md"}
# 媒体产物目录:生成脚本会在声明产物旁落归档、备份、中间文件(历史记录只看得到写文件工具,看不到这些),
# 声明了 assets/clips/… 就放行整个 assets/clips/;跨目录树的边界(如视频工位去写 bible/)照样拦
MEDIA_TOPS = {"assets", "publish", "av", "mashup", "codevideo", "footage", "digitalhuman"}
# 调度层手写:职责本身就是跨目录的
FIXED = {
    "00-orchestration/workflow-orchestrator": {"writes": ["runs/**", "brief.md"], "dispatch": True},
    "00-orchestration/memory-bible": {"writes": ["bible/**"]},
    "00-orchestration/evaluation": {"writes": ["runs/**"]},
    "00-orchestration/reviser": {"writes": ["**"]},
}
_PLACEHOLDER = re.compile(
    r"<[^<>/]+>|\{[^{}/]+\}|(?<![A-Za-z])(?:ep|grp|sh|ch|b|S)N+(?![A-Za-z])|N{2,}|X{2,}|\*+")
_ID_TOKEN = re.compile(
    r"(?<![A-Za-z])(?:ep|grp|sh|ch|sc|b)\d+[a-z]?(?![A-Za-z])"       # ep01 / grp0010 / sh014
    r"|[A-Z]{2,6}-\d+(?:-[A-Za-z0-9]+)*"                            # CHAR-0001 / SCN-0031-v1 / DEF-ep01-0003
    r"|\d{3,}")


def _clean(raw: str) -> str | None:
    p = raw.strip().strip("`").strip()
    p = re.sub(r"^(?:<项目目录>|<项目>|data/projects/[^/]+|\$?\{?PROJECT\}?)/", "", p)
    p = _PLACEHOLDER.sub("*", p)               # 先换占位符:<段落 id> 这类带空格的不被下面按空格截断
    p = p.split(" ")[0].split("#")[0].split("(")[0].rstrip(",;。,")
    if not p or p.startswith(("/", "~", "http", "runs/", "code/", "agents/", "modules/", "services/")):
        return None
    if "/" not in p and p not in TOP_DIRS:
        return None
    if p.split("/")[0] not in TOP_DIRS:
        return None
    return p


def declared_pattern(raw: str) -> str | None:
    p = _clean(raw)
    if not p:
        return None
    p = _PLACEHOLDER.sub("*", p)
    p = re.sub(r"\*+", "*", p)
    if p.endswith("/"):
        p += "**"
    return p


def history_pattern(rel: str) -> str:
    p = _ID_TOKEN.sub("*", rel)
    return re.sub(r"\*+", "*", p)


def soul_outputs(soul: Path) -> list[str]:
    text = soul.read_text(encoding="utf-8")
    m = re.search(r"^## 输出.*?(?=^## )", text, re.S | re.M)
    if not m:
        return []
    out = []
    for line in m.group(0).splitlines():
        if not line.startswith("|") or "---" in line:
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 2:
            continue
        for raw in re.findall(r"`([^`]+)`", cells[1]):
            pat = declared_pattern(raw)
            if pat and pat not in out:
                out.append(pat)
    return out


def load_history(db: Path) -> dict[str, list[list[str]]]:
    """agent → 每次运行写过的项目内相对路径列表。"""
    out: dict[str, list[list[str]]] = collections.defaultdict(list)
    if not db.is_file():
        return out
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    try:
        rows = con.execute("select payload from runs").fetchall()
    finally:
        con.close()
    for (payload,) in rows:
        try:
            r = json.loads(payload)
        except Exception:
            continue
        files, proj = r.get("files") or [], r.get("project") or ""
        if not files or not proj or r.get("status") != "done":
            continue
        rels = []
        for f in files:
            m = re.search(r"(?:^|/)projects/" + re.escape(proj) + r"/(.+)$", str(f))
            if m:
                rels.append(m.group(1))
        if rels:
            out[r.get("agent") or ""].append(rels)
    return out


def agent_dirs() -> dict[str, Path]:
    out = {}
    for soul in sorted(ROOT.glob("agents/*/*/SOUL.md")):
        out["/".join(soul.parts[-3:-1])] = soul.parent
    return out


def build(agent_id: str, adir: Path, runs: list[list[str]], min_runs: int) -> tuple[dict, dict]:
    if agent_id in FIXED:
        man = dict(FIXED[agent_id])
        declared = list(man["writes"])
    else:
        declared = soul_outputs(adir / "SOUL.md")
        for pat in list(declared):
            seg = pat.split("/")
            if seg[0] in MEDIA_TOPS and len(seg) > 2 and "*" not in seg[1]:
                wide = f"{seg[0]}/{seg[1]}/**"
                if wide not in declared:
                    declared.append(wide)
        declared = [p for p in declared
                    if not any(q != p and q.endswith("/**") and commit_gate.matches(p.replace("*", "x"), [q])
                               for q in declared)]
        man = {"writes": list(declared)}
    seen = collections.Counter()               # 历史路径模式 → 出现在多少次运行里
    for rels in runs:
        for pat in {history_pattern(r) for r in rels}:
            seen[pat] += 1
    decl_dirs = {os.path.dirname(p) for p in declared if "/" in p}
    extra, stray = [], []
    for pat, n in seen.most_common():
        if commit_gate.matches(pat.replace("*", "x"), man["writes"]) or \
                commit_gate.matches(pat.replace("*", "x"), commit_gate.COMMON_WRITES + commit_gate.DISPATCH_ONLY):
            continue
        top = pat.split("/")[0]
        # 有「输出」表的:只补与声明产物同目录的附属文件;没有的(SOUL 没写输出表):以反复出现的历史落点为准
        if n >= min_runs and top in TOP_DIRS and (os.path.dirname(pat) in decl_dirs or not declared):
            extra.append(pat)
        else:
            stray.append((pat, n))
    by_dir = collections.defaultdict(list)     # 同目录补了 3 个以上具体文件名:收成 目录/*
    for pat in extra:
        by_dir[os.path.dirname(pat)].append(pat)
    for d, pats in by_dir.items():
        if d and len(pats) >= 3:
            extra = [p for p in extra if p not in pats] + [d + "/*"]
    if not declared and extra:
        man["source"] = "history"
    man["writes"] = sorted(dict.fromkeys(declared + extra))
    scope = {"known": bool(man["writes"]), "own": man["writes"], "dispatch": bool(man.get("dispatch"))}
    total = covered = 0
    for rels in runs:
        for r in rels:
            total += 1
            covered += commit_gate.classify(r, scope) in ("own", "common")
    return man, {"runs": len(runs), "files": total, "covered": covered, "stray": stray, "extra": extra}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--write", action="store_true", help="写 agent.json")
    ap.add_argument("--report", action="store_true", help="打印每个 Agent 的覆盖情况")
    ap.add_argument("--min-runs", type=int, default=3, help="附属文件至少在多少次运行里出现才补进来(缺省 3)")
    ap.add_argument("--db", default=str(DATA_DIR / ".videoagents" / "runtime.sqlite3"))
    ap.add_argument("--no-history", action="store_true", help="只按 SOUL「输出」表生成")
    args = ap.parse_args()
    history = {} if args.no_history else load_history(Path(args.db))
    wrote = kept = empty = 0
    tot_f = tot_c = 0
    for agent_id, adir in agent_dirs().items():
        man, st = build(agent_id, adir, history.get(agent_id, []), args.min_runs)
        tot_f += st["files"]
        tot_c += st["covered"]
        if args.report:
            pct = f"{100 * st['covered'] / st['files']:.0f}%" if st["files"] else "—"
            print(f"{agent_id}  可写 {len(man['writes'])} 条  历史 {st['runs']} 次运行 / {st['files']} 个文件  覆盖 {pct}")
            for p in man["writes"]:
                print(f"    {'+' if p in st['extra'] else ' '} {p}")
            for pat, n in st["stray"][:6]:
                print(f"    ? {pat}  ({n} 次运行,未放行)")
        if not man["writes"]:
            empty += 1
            continue
        if args.write:
            target = adir / "agent.json"
            if target.is_file():
                try:
                    if "_generated" not in json.loads(target.read_text(encoding="utf-8")):
                        kept += 1
                        continue
                except Exception:
                    pass
            doc = {"_generated": GENERATED_NOTE, **man}
            target.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            wrote += 1
    pct = f"{100 * tot_c / tot_f:.1f}%" if tot_f else "—"
    print(f"\n合计:历史文件 {tot_f} 个,落在可写路径内 {tot_c} 个({pct});无可写路径的 Agent {empty} 个"
          + (f";写了 {wrote} 份,保留手改的 {kept} 份" if args.write else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
