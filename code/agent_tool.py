#!/usr/bin/env python3
"""Agent 自研工具的入口:建骨架、校验登记、列出、调用(modules/agent_tools.py)。

  python3 code/agent_tool.py new <名字> --summary "<一句话用途>" [--fixes code/<宿主脚本>.py]
  python3 code/agent_tool.py check <名字|完整 id>          # 校验 tool.json 与源码,通过即登记
  python3 code/agent_tool.py list [--all]                  # 本工位能用的工具(--all:全部,含别人未启用的)
  python3 code/agent_tool.py run <名字|完整 id> -- <参数…>  # 调用并记入使用台账
  python3 code/agent_tool.py path <名字|完整 id>           # 打印工具目录

完整 id = <类别>/<agent>/<工具名>;只写工具名时按当前工位(环境变量 VIDEOAGENTS_AGENT,派单时宿主注入)补全。
工具放在 <数据目录>/agent-tools/ 下,跨项目复用;只为某个项目用一次的脚本照旧落项目 code/,不走这里。

调用必须经 run:宿主据此记使用次数,当前版本在 3 次不同的运行里都通过后,自动列入用户的「待提交工具」清单。
工具以调用它的工位身份运行,写出的文件算该工位写的,过同一道提交闸。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
for _p in (REPO_ROOT / "modules", REPO_ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
import agent_tools as at  # noqa: E402

DATA_DIR = Path(os.environ.get("VIDEOAGENTS_DATA_DIR", REPO_ROOT / "data")).expanduser().resolve()
RUNTIME_DIR = Path(os.environ.get("VIDEOAGENTS_RUNTIME_DIR", DATA_DIR / ".videoagents")).expanduser().resolve()
AGENT = os.environ.get("VIDEOAGENTS_AGENT", "")


def _enabled() -> set[str]:
    try:
        st = json.loads((RUNTIME_DIR / "state.json").read_text(encoding="utf-8"))
    except Exception:
        return set()
    return {str(x) for x in st.get("agent_tools_enabled") or []}


def _scan() -> list[dict]:
    return at.scan(enabled=_enabled(), projects_dir=DATA_DIR / "projects")


def _resolve(ref: str) -> str:
    tid = at.resolve_id(ref, AGENT)
    if not tid:
        sys.exit(f"工具引用不合法:{ref}(写工具名,或完整 id <类别>/<agent>/<工具名>;"
                 "只写工具名时需要派单环境里的 VIDEOAGENTS_AGENT)")
    return tid


def _find(tid: str) -> dict:
    for t in _scan():
        if t["id"] == tid:
            return t
    sys.exit(f"没有这个工具:{tid}(先 `python3 code/agent_tool.py new …`)")


def _print_problems(t: dict) -> None:
    for e in t["errors"]:
        print(f"  ✗ {e}")
    for w in t["warnings"]:
        print(f"  ! {w}")


def cmd_new(args) -> int:
    if not AGENT:
        sys.exit("new 需要派单环境(VIDEOAGENTS_AGENT):工具归写它的工位所有")
    try:
        tdir = at.scaffold(AGENT, args.name, args.summary, fixes=args.fixes or "")
    except (ValueError, FileExistsError, FileNotFoundError) as e:
        sys.exit(str(e))
    print(f"已建骨架:{tdir}")
    if args.fixes:
        print(f"入口是 {args.fixes} 的副本。它原先按 __file__ 定位仓库根 / import 同目录模块的写法,在这里要改成读"
              "环境变量 VIDEOAGENTS_WORKSPACE_ROOT(启动器已把仓库的 code/ 与 modules/ 放进 PYTHONPATH,"
              "`from _common import …` 可直接用)。保留原脚本内置的机检,不要删。")
    print("下一步:写完后填好 tool.json 的 usage / reads / writes,再 "
          f"`python3 code/agent_tool.py check {args.name}`。")
    return 0


def cmd_check(args) -> int:
    tid = _resolve(args.tool)
    tdir = at.tool_path(tid)
    if not tdir or not (tdir / "tool.json").is_file():
        sys.exit(f"没有这个工具:{tid}")
    owner = at.split_id(tid)[0]
    if AGENT and AGENT != owner:
        sys.exit(f"{tid} 是 {owner} 的工具,只有它自己能登记;你可以另写一个,或在回执里向它提改进建议")
    man, errors, warnings = at.validate(tdir)
    if errors:
        print(f"未通过:{tid}")
        for e in errors:
            print(f"  ✗ {e}")
        for w in warnings:
            print(f"  ! {w}")
        return 1
    at.stamp(tdir, owner, run_id=os.environ.get("VIDEOAGENTS_RUN_ID", ""))
    t = _find(tid)
    print(f"通过:{tid}  状态 {t['status']}  版本 {t['sha256'][:12]}")
    for w in warnings:
        print(f"  ! {w}")
    if t["status"] == "retired":
        print("  注意:仓库里已有同名脚本(或 fix 的目标文件已变),该工具按已退役处理,不会被列出;优先用仓库自带的那份。")
    print(f"调用:python3 code/agent_tool.py run {tid} -- <参数>")
    return 0


def cmd_list(args) -> int:
    tools = _scan()
    shown = tools if args.all or not AGENT else at.visible_to(AGENT, tools)
    if args.json:
        print(json.dumps(shown, ensure_ascii=False, indent=1))
        return 0
    if not shown:
        print("(没有可用的自研工具)")
    for t in shown:
        flag = "全员" if t["enabled"] else "仅作者"
        print(f"{t['id']}  [{t['kind']}/{t['status']}/{flag}]  通过 {t['ok_runs']} 次运行  {t['summary']}")
        print(f"    用法:{t['usage']}")
        if t["status"] == "invalid":
            _print_problems(t)
    return 0


def cmd_path(args) -> int:
    tdir = at.tool_path(_resolve(args.tool))
    print(tdir)
    return 0 if tdir and tdir.is_dir() else 1


def cmd_run(args) -> int:
    tid = _resolve(args.tool)
    t = _find(tid)
    if t["status"] == "invalid":
        print(f"工具清单不合格,先修好再 check:{tid}")
        _print_problems(t)
        return 2
    if t["status"] == "retired":
        print(f"{tid} 已退役(仓库里已有同名脚本,或 fix 的目标文件已变):用仓库自带的那份"
              + (f" {t['fixes']}" if t["fixes"] else ""))
        return 2
    if AGENT and AGENT != t["agent_id"] and not t["enabled"]:
        print(f"{tid} 是 {t['agent_id']} 的工具,用户尚未启用给全员,本工位不能用。")
        return 2
    tdir = Path(t["path"])
    entry = tdir / t["entry"]
    suffix = entry.suffix.lower()
    python = os.environ.get("VIDEOAGENTS_PYTHON") or sys.executable
    argv = {".py": [python, str(entry)], ".sh": ["bash", str(entry)]}.get(suffix, ["node", str(entry)])
    env = dict(os.environ)
    env["VIDEOAGENTS_WORKSPACE_ROOT"] = env.get("VIDEOAGENTS_WORKSPACE_ROOT") or str(REPO_ROOT)
    env["VIDEOAGENTS_TOOL"] = tid
    extra = os.pathsep.join([str(REPO_ROOT / "code"), str(REPO_ROOT / "modules"), str(REPO_ROOT)])
    env["PYTHONPATH"] = extra + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    rest = args.args[1:] if args.args[:1] == ["--"] else args.args
    t0 = time.time()
    try:
        rc = subprocess.run([*argv, *rest], env=env, cwd=str(REPO_ROOT)).returncode
    except KeyboardInterrupt:
        rc = 130
    except OSError as e:
        print(f"无法启动 {entry.name}:{e}", file=sys.stderr)
        rc = 127
    try:
        at.record_use(tid, t["sha256"], rc=rc, seconds=time.time() - t0,
                      run_id=os.environ.get("VIDEOAGENTS_RUN_ID", ""), agent=AGENT,
                      project=os.environ.get("VIDEOAGENTS_PROJECT", ""))
    except OSError:
        pass                                   # 台账写不了不影响工具本身的结果
    return rc


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    sp = sub.add_parser("new")
    sp.add_argument("name")
    sp.add_argument("--summary", required=True, help="一句话用途")
    sp.add_argument("--fixes", default="", help="改的是仓库里哪个普通工具(如 code/xxx.py);内核文件不可")
    sp.set_defaults(fn=cmd_new)
    for name, fn in (("check", cmd_check), ("path", cmd_path)):
        sp = sub.add_parser(name)
        sp.add_argument("tool")
        sp.set_defaults(fn=fn)
    sp = sub.add_parser("list")
    sp.add_argument("--all", action="store_true")
    sp.add_argument("--json", action="store_true")
    sp.set_defaults(fn=cmd_list)
    sp = sub.add_parser("run")
    sp.add_argument("tool")
    sp.add_argument("args", nargs=argparse.REMAINDER)
    sp.set_defaults(fn=cmd_run)
    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
