#!/usr/bin/env python3
"""把自研工具 / 宿主问题登记进用户的「待提交工具」清单(modules/issue_feedback.py),由用户确认后提交到 GitHub。

  # 宿主普通工具的改好版本(自研工具目录里的 fix 型工具,先 `code/agent_tool.py check` 通过):
  python3 code/submit_tool.py fix <工具名|完整 id> --body-file <复现与改动说明.md>

  # 自研的新工具:达到门槛(当前版本 3 次不同的运行通过)后宿主会自动登记;这条命令只是查进度 / 提前触发登记
  python3 code/submit_tool.py tool <工具名|完整 id>

  # 纯文字上报——只用于自研工具解决不了的宿主问题(内核、modules/ 共享库、SOUL / WORKFLOW 规约自相矛盾):
  python3 code/submit_tool.py report --type bug|feature --title "<一句话标题>" \\
      --component <仓库相对路径> --body-file <正文.md>

正文只写机制,不写项目内容:禁止出现剧情、人物名、台词、提示词原文、项目名、绝对路径、API Key
(宿主会再脱敏一层)。退出码恒为 0:登记失败不影响工单,原因打印在 stdout。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
from modules import agent_tools as at  # noqa: E402
from modules import issue_feedback as fb  # noqa: E402

DATA_DIR = Path(os.environ.get("VIDEOAGENTS_DATA_DIR", REPO_ROOT / "data")).expanduser().resolve()
AGENT = os.environ.get("VIDEOAGENTS_AGENT", "")
ENGINE = os.environ.get("VIDEOAGENTS_ENGINE", "")


def _body(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as e:
        print(f"[submit] 读不了正文文件:{e}")
        return ""


def _tool(ref: str) -> dict | None:
    tid = at.resolve_id(ref, AGENT)
    if not tid:
        print(f"[submit] 工具引用不合法:{ref}")
        return None
    try:
        enabled = {str(x) for x in json.loads((fb.STATE_PATH).read_text(encoding="utf-8"))
                   .get("agent_tools_enabled") or []}
    except Exception:
        enabled = set()
    for t in at.scan(enabled=enabled, projects_dir=DATA_DIR / "projects"):
        if t["id"] == tid:
            return t
    print(f"[submit] 没有这个工具:{tid}")
    return None


def _slugs() -> list[str]:
    try:
        return [p.name for p in (DATA_DIR / "projects").iterdir() if p.is_dir()]
    except OSError:
        return []


def _done(rec: dict) -> None:
    if rec.get("duplicate_of_local"):
        print(f"[submit] 这个版本已登记过(id {rec['id']},状态 {rec.get('state')}),不重复登记。")
    else:
        print(f"[submit] 已登记(id {rec['id']}):列在 Web 客户端左下角「待提交工具」,由用户看过后决定是否提交。")
    for w in rec.get("privacy") or []:
        print(f"[submit]   提交前请留意:{at.format_finding(w)}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("fix")
    sp.add_argument("tool")
    sp.add_argument("--body-file", required=True, help="复现命令、原脚本的问题、你改了什么")
    sp = sub.add_parser("tool")
    sp.add_argument("tool")
    sp = sub.add_parser("report")
    sp.add_argument("--type", required=True, choices=("bug", "feature"))
    sp.add_argument("--title", required=True)
    sp.add_argument("--component", default="")
    sp.add_argument("--body-file", default="")
    sp.add_argument("--body", default="", help="正文(与 --body-file 二选一)")
    sp.add_argument("--agent", default=AGENT)
    sp.add_argument("--engine", default=ENGINE)
    args = ap.parse_args()
    if not fb.enabled():
        print("[submit] 提交功能已关闭,未登记。")
        return 0
    try:
        if args.cmd == "report":
            body = _body(args.body_file) if args.body_file else args.body
            if body:
                rec = fb.file_issue(args.type, args.title, body, component=args.component,
                                    agent=args.agent, engine=args.engine)
                if not rec.get("duplicate_of_local"):
                    rec = fb.publish(rec)        # 设了 VIDEOAGENTS_GITHUB_TOKEN 才直发,否则仍是 pending
                _done(rec)
            else:
                print("[submit] 正文为空,未登记。")
            return 0
        t = _tool(args.tool)
        if not t:
            return 0
        if t["status"] in ("invalid", "retired"):
            print(f"[submit] {t['id']} 状态为 {t['status']},不能提交:"
                  + (";".join(t["errors"]) if t["errors"] else "仓库里已有同名脚本,或 fix 的目标文件已变"))
            return 0
        if args.cmd == "fix":
            if t["kind"] != "fix":
                print(f"[submit] {t['id']} 不是 fix 型工具(tool.json kind=fix 且 fixes 指向仓库脚本)。新工具不用手动提交。")
                return 0
            notes = _body(args.body_file)
            if notes:
                _done(fb.file_tool(t, Path(t["path"]), notes=notes, agent=AGENT, engine=ENGINE,
                                   project_slugs=_slugs()))
            return 0
        if t["kind"] == "fix":
            print(f"[submit] {t['id']} 是 fix 型:用 `python3 code/submit_tool.py fix {t['id']} --body-file …`。")
        elif t["status"] != "candidate":
            print(f"[submit] {t['id']} 当前版本已在 {t['ok_runs']} 次运行里通过,满 {at.CANDIDATE_RUNS} 次后宿主自动登记,"
                  "无需再调本命令;不要为凑次数空跑工具。")
        else:
            _done(fb.file_tool(t, Path(t["path"]), agent=AGENT, engine=ENGINE, project_slugs=_slugs()))
    except Exception as e:  # noqa: BLE001  旁路:任何故障都不影响工单
        print(f"[submit] 登记失败(不影响工单):{e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
