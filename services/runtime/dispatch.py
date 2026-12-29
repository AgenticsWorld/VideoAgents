#!/usr/bin/env python3
"""dispatch.py — 主创的确认与查询工具。外部命令行可按专业规范提交一轮任务。

用法:
  python3 services/runtime/dispatch.py "<agent_id>" "<工作指令>" [--project demo] [--wait]
  python3 services/runtime/dispatch.py --list                # 列出全部 agent_id
  python3 services/runtime/dispatch.py --runs                # 查看运行状态
  python3 services/runtime/dispatch.py --status <run_id>     # 查看单个运行(含结果)
  python3 services/runtime/dispatch.py --wait-all <run_id...> # 等待多个运行全部结束(带进度心跳)
  python3 services/runtime/dispatch.py --confirm "<问题>" [--timeout <秒>] [--options 重跑,跳过] [--default 重跑]
                                                  # 重跑类确认:阻塞至答复或超时后自动落默认,stdout 输出所选项;
                                                  # 不传 --timeout 用用户设置「Agent 高级设置→重跑等待确认」(缺省 60s),
                                                  # 显式传值也会被服务端钳到不超过该设置
  python3 services/runtime/dispatch.py --confirm "<H 门说明>" --sign [--timeout 14400]
                                                  # 签字类确认(H1-H5/H3A 人工签字点专用):弹窗不倒计时、
                                                  # 永不自动确认,保留到用户点「签字」;本命令等待至答复或
                                                  # --timeout(默认 4h),超时 stdout 输出「未签字」——超时不是
                                                  # 通过。按钮文字由界面按用户语言显示,不要用 --options 传译文;
                                                  # stdout 恒为中文原键「签字」/「暂缓」(服务端把各语言按钮归一)
                                                  # 通过,应把任务记为等待人工后正常结束,弹窗仍保留
                                                  # 项目开了「全自动模式」时宿主建卡即代答(签字类「签字」、其余默认项);
                                                  # 代签被签字前置机检拦下则 stdout 输出「自动签字未通过:<原因>」

零依赖(仅标准库)。运行中的主创不可创建子运行。
"""
import argparse
import json
import os
import sys
import time
import re
import urllib.request

PORT = os.environ.get("VIDEOAGENTS_PORT", "8630")
BASE = os.environ.get("VIDEOAGENTS_API_URL", f"http://127.0.0.1:{PORT}").rstrip("/")
API = BASE + "/api/v1"
API_TOKEN = os.environ.get("VIDEOAGENTS_API_TOKEN", "")
PARENT = os.environ.get("VIDEOAGENTS_RUN_ID")          # 由 runtime 注入:标记父运行
DEFAULT_PROJECT = os.environ.get("VIDEOAGENTS_PROJECT", "demo")
WAIT_TIMEOUT_DEFAULT = 7200          # --wait/--wait-all 默认等待上限(秒),与运行超时缺省 2h 对齐
DEFAULT_ENGINE = os.environ.get("VIDEOAGENTS_ENGINE", "claude")   # 继承派单方的引擎



def project_slug(value: str) -> str:
    """Argparse validator: --project accepts a slug, never a path."""
    if not value or len(value) > 80 or not re.fullmatch(r"[\w-]+", value):
        raise argparse.ArgumentTypeError("--project must be a project name, not a directory path")
    return value


# macOS 系统代理(如 wsm)会连 127.0.0.1 一起劫持导致 503;
# 本工具缺省访问本机 API,用空 ProxyHandler 强制直连,无需调用方 export no_proxy。
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def api(path: str, payload: dict | None = None):
    req = urllib.request.Request(API + path)
    if API_TOKEN:
        req.add_header("Authorization", f"Bearer {API_TOKEN}")
    if payload is not None:
        req.data = json.dumps(payload).encode()
        req.add_header("Content-Type", "application/json")
    with _OPENER.open(req, timeout=30) as r:
        return json.loads(r.read().decode())


def fmt_run(r: dict) -> str:
    dur = ""
    if r.get("started"):
        dur = f" {int((r.get('ended') or time.time()) - r['started'])}s"
    par = f" ←{r['parent']}" if r.get("parent") else ""
    # 用户在运行面板手动停止的任务:status 仍是 error,但标签直接标出,免得被当成程序错误去追查
    tag = ""
    if r.get("stopped") == "user":
        tag = " ⏹已被用户手动停止(非错误,无需追查原因)"
    elif r.get("stopped"):
        tag = " ⏹服务关闭/重启时被中断(非错误,无需追查原因)"
    elif r.get("net_error"):
        tag = " 🔌网络中断快速失败(API 连接被重置,非程序错误,不计 attempt;修好网络后重派)"
    elif r.get("orphaned_children"):
        tag = (f" ⚠️成员提前结单(回复时子进程仍在跑,宿主已代等 {r.get('orphan_wait', 0)}s;"
               "自述早于完成,验收只认机检)")
    if r.get("gate") and not r["gate"].get("ok"):
        tag += " ⛔提交闸未过(越界写入或宿主机检未过,验收按未通过处理)"
    if r.get("nsfw_suspect"):
        tag += " 🔞疑似被主语言模型审核拒绝(NSFW 模式:同 task_id 重派自动改备用语言模型,重派工单加 nsfw: true/--nsfw)"
    elif r.get("nsfw_route"):
        nr = r["nsfw_route"]
        tag += (f" 🔞NSFW 路由({nr.get('reason')}:"
                + (f"{nr['engine']}/{nr.get('model') or '默认'}" if nr.get("engine") else "仅图像/视频备用渠道") + ")")
    return (f"[{r['status']:>7}] {r['id']} {r['agent']}{par}{dur} "
            f"| {r.get('message', '')[:60]}{tag}")


def heartbeat(note: str):
    """把等待进度上报到父运行,UI 上实时可见。无父运行或旧版 server 时静默。"""
    if not PARENT:
        return
    try:
        api(f"/runs/{PARENT}/progress", {"note": note})
    except Exception:
        pass


def confirm(question: str, timeout: int | None, options: list[str], default: str,
            sign: bool = False, project: str = DEFAULT_PROJECT):
    """发起用户确认;阻塞至答复或超时。stdout 只输出最终选项(供调用方脚本读取)。
    选项与答复由服务端归一成中文原键(界面各语言的 Sign off/Hold、Rerun/Skip 等译文 → 签字/暂缓、重跑/跳过),
    调用方只需比对中文原键。sign=True 为签字类:弹窗永不自动确认;本函数超时输出「未签字」,不得视为通过。
    重跑类 timeout=None 表示用服务端「Agent 高级设置→重跑等待确认」设置;等待截止
    时间一律对齐服务端返回的实际生效时长(显式传值也可能被钳短)。"""
    resp = api("/approvals", {"question": question, "timeout": timeout,
                                "options": options, "default": default,
                                "kind": "sign" if sign else "confirm",
                                "parent": PARENT, "project": project})
    cid = resp["confirm_id"]
    if not sign:
        timeout = resp.get("timeout") or timeout or 60
        default = resp.get("default") or default   # 服务端可能改默认项(重跑次数=0 → 「跳过」)
    deadline = time.time() + timeout
    c = resp
    while True:
        if c.get("answer"):
            heartbeat((f"🤖 全自动模式代选「{c['answer']}」" if c.get("auto") else f"✅ 用户选择「{c['answer']}」")
                      + f":{question[:100]}")
            print(c["answer"])
            return
        if c.get("auto_blocked"):
            # 全自动模式代签被宿主签字前置机检拦下:原因交给调用方自行处理后重新发起(签字卡保留)
            heartbeat(f"🤖 全自动模式代签未通过:{c['auto_blocked'][:160]}")
            print(f"自动签字未通过:{c['auto_blocked']}")
            return
        if time.time() >= deadline:
            break
        if c:
            heartbeat(("✍️ 等待用户签字" if sign else "❓ 等待用户确认")
                      + f"(剩 {int(deadline - time.time())}s):{question[:120]}")
        time.sleep(2)
        try:
            c = api(f"/approvals/{cid}")
        except Exception:
            c = {}
    if sign:
        heartbeat(f"⏱ 等待签字超时,弹窗保留,任务转入等待人工:{question[:100]}")
        print("未签字")
        return
    heartbeat(f"⏱ 确认超时,采用默认「{default}」:{question[:100]}")
    print(default)


def wait_all(ids: list[str], timeout: int, interval: int = 5):
    """轮询等待多个 run 全部结束;每轮向父运行发心跳。"""
    if PARENT and PARENT in ids:
        msg = (
            f"拒绝自等待:当前运行 {PARENT} 不能作为自己的子任务。"
            "--wait-all 只接受派单命令返回的子任务 run_id;"
            "如果尚未派出子任务,不要调用 --wait-all。"
        )
        print(msg, file=sys.stderr)
        raise SystemExit(64)

    deadline = time.time() + timeout
    while True:
        runs = {}
        for rid in ids:
            try:
                runs[rid] = api(f"/runs/{rid}")
            except Exception as e:  # noqa: BLE001
                runs[rid] = {"id": rid, "agent": "?", "status": "unknown",
                             "error": str(e)[:120]}
        pending = [r for r in runs.values()
                   if r.get("status") not in ("done", "error")]
        done_n = len(ids) - len(pending)
        if not pending:
            heartbeat(f"✅ {done_n}/{len(ids)} 子任务全部完成,正在验收")
            failed = False
            for rid in ids:
                r = runs[rid]
                print(fmt_run(r))
                if r.get("files"):
                    print("  产物:", *r["files"], sep="\n    ")
                if r.get("result"):
                    print("  --- 结果 ---")
                    print("  " + (r["result"][:2000]).replace("\n", "\n  "))
                if r.get("orphaned_children"):
                    print(f"  ⚠️ 成员提前结单:回复时其派生子进程仍在运行,宿主已代等 "
                          f"{r.get('orphan_wait', 0)}s 至其退出;上面的回执写于完成之前,验收只认宿主机检")
                gate = r.get("gate") or {}
                if gate and not gate.get("ok"):
                    failed = True
                    print("  ⛔ 提交闸未过:"
                          + (f"写了可写路径之外的 {gate.get('violation_count')} 个文件"
                             f"({'、'.join(gate.get('violations') or [])})" if gate.get("violation_count") else "")
                          + (";" if gate.get("violation_count") and gate.get("failed_checks") else "")
                          + ("宿主机检未过 " + ", ".join(gate["failed_checks"]) if gate.get("failed_checks") else "")
                          + f";明细见项目内 {gate.get('record')}。本单按验收未通过处理,节点不得置 done / passed;"
                            "越界改动是否还原、是否豁免由用户决定,不要自行处理")
                if r.get("status") != "done":
                    failed = True
                    if r.get("stopped"):
                        print("  ⏹ 该任务" + ("被用户在运行面板手动停止" if r["stopped"] == "user"
                                            else "因服务关闭/重启被中断")
                              + ",非程序错误,无需追查失败原因;是否重派由用户决定")
                    elif r.get("net_error"):
                        print("  " + r.get("error", "🔌 网络中断快速失败")
                              + ";该任务未计 attempt,可原指令直接重派一次,再失败则升级用户")
                    elif r.get("error"):
                        print("  错误:", r["error"])
            sys.exit(1 if failed else 0)

        def brief(r):
            name = (r.get("agent") or "?").split("/")[-1]
            dur = f" {int(time.time() - r['started'])}s" if r.get("started") else ""
            return f"{name}({r.get('status')}{dur})"

        note = (f"⏳ 等待子任务 {done_n}/{len(ids)}:"
                + ", ".join(brief(r) for r in pending))
        heartbeat(note[:280])
        if time.time() > deadline:
            print(f"等待超时({timeout}s),仍未完成:",
                  ", ".join(r["id"] for r in pending))
            sys.exit(2)
        time.sleep(interval)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("agent", nargs="?")
    ap.add_argument("instruction", nargs="?")
    ap.add_argument("--project", default=DEFAULT_PROJECT, type=project_slug)
    ap.add_argument("--model", default=None)
    # 默认 None:未显式指定时走「Agent 级模型配置 > 继承派单方引擎」;
    # 显式传 --engine/--model 则强制覆盖该成员的 Agent 级配置(force)
    ap.add_argument("--engine", default=None,
                    type=lambda value: "videoagents" if value in ("deepagents", "agentics") else value,
                    choices=["claude", "codex", "kimi", "pi", "opencode", "grok", "antigravity",
                             "videoagents"])
    ap.add_argument("--wait", action="store_true")
    # 等待类默认 7200s(与运行超时缺省 2h 对齐);--confirm 未显式指定时按类别取默认(见下)
    ap.add_argument("--timeout", type=int, default=None)
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--runs", action="store_true")
    ap.add_argument("--status", metavar="RUN_ID")
    ap.add_argument("--wait-all", nargs="+", metavar="RUN_ID", dest="wait_all")
    ap.add_argument("--confirm", metavar="QUESTION")
    ap.add_argument("--sign", action="store_true",
                    help="签字类确认:弹窗不自动确认,等用户点「签字」")
    ap.add_argument("--options", default=None,
                    help="逗号分隔的按钮选项(默认 签字,暂缓 / 重跑,跳过);按钮文字由界面按用户语言显示,"
                         "不要为了界面语言传译文,各语言译文会被归一回中文原键")
    ap.add_argument("--default", default=None, dest="default_opt")
    ap.add_argument("--nsfw", action="store_true",
                    help="NSFW 模式(设置→高级→NSFW 模式 开启时有效):本工单走备用语言/图像/视频模型;"
                         "工单正文写 `nsfw: true` 效果相同")
    args = ap.parse_args()

    if args.list:
        for a in api("/agents"):
            mark = " [调度]" if a.get("dispatcher") else ""
            print(f"{a['id']:<45} {a['name']}{mark}")
        return

    if args.runs:
        for r in api("/runs"):
            print(fmt_run(r))
        return

    if args.confirm:
        raw = args.options or ("签字,暂缓" if args.sign else "重跑,跳过")
        opts = [o.strip() for o in raw.split(",") if o.strip()]
        # 默认等待:重跑类 None=服务端「重跑等待确认」设置(弹窗同步倒计时);
        # 签字类 4h(弹窗不倒计时,超时弹窗仍保留)
        timeout = args.timeout if args.timeout is not None else (14400 if args.sign else None)
        confirm(args.confirm, timeout, opts, args.default_opt or opts[0],
                sign=args.sign, project=args.project)
        return

    if args.wait_all:
        wait_all(args.wait_all, args.timeout or WAIT_TIMEOUT_DEFAULT)
        return

    if args.status:
        r = api(f"/runs/{args.status}")
        print(fmt_run(r))
        if r.get("files"):
            print("产物:", *r["files"], sep="\n  ")
        if r.get("result"):
            print("--- 结果 ---")
            print(r["result"][:4000])
        if r.get("status") == "error" and r.get("error"):
            print("错误:", r["error"])
        return

    if not args.agent or not args.instruction:
        ap.error("需要 <agent_id> 和 <工作指令>,或使用 --list/--runs/--status")

    if PARENT:
        ap.error("单主创模式禁止派发子 Agent。请读取任务对应的 SOUL.md 并直接执行。")
    resp = api("/runs", {
        "agent": args.agent, "message": args.instruction,
        "project": args.project, "model": args.model,
        "engine": args.engine or DEFAULT_ENGINE,
        "force": bool(args.engine or args.model),
        "source": "director" if PARENT else "cli", "parent": PARENT,
        "nsfw": bool(args.nsfw),
    })
    run_id = resp["run_id"]
    print(f"已派单 run_id={run_id} → {args.agent}")
    if args.nsfw:
        r0 = api(f"/runs/{run_id}")
        nr = r0.get("nsfw_route") or {}
        if nr.get("engine"):
            print(f"🔞 NSFW 路由:备用语言模型 {nr['engine']}/{nr.get('model') or '(引擎默认)'};图像/视频走备用渠道")
        elif nr:
            print("🔞 NSFW 路由:未配置备用语言模型(语言模型照常),图像/视频走备用渠道")
        else:
            print("⚠️ --nsfw 未生效:NSFW 模式未开启(设置→高级→NSFW 模式),本工单按主模型执行")

    if args.wait:
        wait_timeout = args.timeout or WAIT_TIMEOUT_DEFAULT
        deadline = time.time() + wait_timeout
        while time.time() < deadline:
            time.sleep(5)
            r = api(f"/runs/{run_id}")
            dur = f" {int(time.time() - r['started'])}s" if r.get("started") else ""
            heartbeat(f"⏳ 等待 {args.agent}({run_id} {r['status']}{dur})")
            if r["status"] in ("done", "error"):
                print(fmt_run(r))
                if r.get("files"):
                    print("产物:", *r["files"], sep="\n  ")
                print("--- 结果 ---")
                print((r.get("result") or r.get("error") or "")[:4000])
                if r.get("stopped"):
                    print("⏹ 该任务" + ("被用户在运行面板手动停止" if r["stopped"] == "user"
                                      else "因服务关闭/重启被中断")
                          + ",非程序错误,无需追查失败原因;是否重派由用户决定")
                elif r.get("net_error"):
                    print("🔌 该任务未计 attempt,可原指令直接重派一次,再失败则升级用户修网络/代理")
                elif r["status"] == "error" and r.get("error") and r.get("result"):
                    print("错误:", r["error"])
                gate_failed = bool(r.get("gate")) and not r["gate"].get("ok")
                if gate_failed:
                    print(f"⛔ 提交闸未过,明细见项目内 {r['gate'].get('record')};本单按验收未通过处理,"
                          "越界改动是否还原、是否豁免由用户决定")
                sys.exit(0 if r["status"] == "done" and not gate_failed else 1)
        print(f"等待超时({wait_timeout}s),任务仍在后台运行,稍后用 --status {run_id} 查询")
        sys.exit(2)


if __name__ == "__main__":
    main()
