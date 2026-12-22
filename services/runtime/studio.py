"""One creative session per project. A role describes a task, never a child process."""
import json
import re
from pathlib import Path

# The old producer ID remains the stable chat/history key for existing clients.
CHAT = "00-orchestration/workflow-orchestrator"
IDENTITY = "studio/creator"
# Read-time aliases only. Keep old DAGs, receipts and per-role chats intact.
LEGACY_ROLES = {
    "07-directing/whitebox-export": "07-directing/whitebox-staging",
    "00-orchestration/context": CHAT,
    "00-orchestration/version": CHAT,
}


def canonical_role(aid):
    return LEGACY_ROLES.get(aid, aid) if isinstance(aid, str) else None


def has_active_run(node, active_ids):
    """Old parallel orders can contain an array of run IDs."""
    ids = node.get("run_id")
    return any(isinstance(rid, str) and rid in active_ids
               for rid in (ids if isinstance(ids, list) else [ids]))


# Tasks that can use the economical tier without interpreting creative intent.
ROUTINE = frozenset({
    "08-video-gen/upscale", "08-video-gen/shot-plates", "09-audio/audio-transcription",
    "12-publishing/metadata", "12-publishing/seo",
})


def role(run):
    return run.get("task_role") or run.get("agent")


# Only a small frontier is relevant to a single model call. Later nodes use
# task_context.py with the same run, settings and skill ledger.
INLINE_ROLES = 3
PROMPT = "08-video-gen/prompt"
PERFORMANCE = PROMPT + "/performance-direction"
# Hints never grant permission to execute a node. Structured targets take priority.
HINTS = (
    (r"白模|whitebox", "07-directing/whitebox-staging"),
    (r"视频提示词|组级提示词|video_prompt", PROMPT),
    (r"分镜背景图|shot.plate", "08-video-gen/shot-plates"),
    (r"镜头表|shot_list", "07-directing/shot-planning"),
    (r"故事板|storyboard\.json", "07-directing/storyboard"),
    (r"音频转写|音频转文字|语音转写", "09-audio/audio-transcription"),
    (r"小说清洗|小说分章|解析小说", "01-story/novel-parser"),
    (r"花字", "10-editing/caption"),
    (r"视频超分", "08-video-gen/upscale"),
    (r"生成视频(?!提示词)|视频生成(?!提示词)|生成组视频", "08-video-gen/video-generation"),
    (r"人物调度|演员走位", "07-directing/blocking"),
    (r"分镜草图|分镜草稿", "07-directing/storyboard-sketch"),
    (r"过场设计|过场卡", "07-directing/transition-design"),
    (r"道具(?:图|设计|设定)|(?:画|修改|生成|补齐)道具", "06-art/prop"),
    (r"(?:角色|人物)(?:概念图|设定图|三视图)", "06-art/character-concept"),
    (r"场景(?:概念图|设定图)", "06-art/environment-concept"),
    (r"(?:编写|改编|修改|创作|重写|写)剧本|剧本改编", "01-story/screenplay"),
    (r"对白优化|润色对白", "01-story/dialogue-rewrite"),
)


def continuation(message):
    return re.search(r"继续|推进|开工|执行|制作|下一步|\b(?:continue|resume|proceed)\b", message or "", re.I)


def requested_tasks(message, nodes, runnable, source, installed):
    """Resolve explicit references first. Do not infer a whole project from a gate notice."""
    ids = {n["id"]: (canonical_role(n.get("agent")), n) for n in nodes
           if n.get("id") and n.get("agent") and isinstance(n.get("agent"), str) and not n.get("human")}
    tokens = re.findall(r"[A-Za-z0-9_-]+", message)
    exact = [ids[t] for t in tokens if ids.get(t)]
    explicit = re.findall(r"(?<![a-zA-Z0-9_-])([a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+)", message)
    explicit = [(canonical_role(aid), None) for aid in explicit if installed(canonical_role(aid))]
    if source in ("settings", "approval", "watchdog", "revision"):
        return [] if source == "settings" else [ids[k] for k in runnable if ids.get(k)]
    if explicit or exact:
        return explicit + exact
    if message.startswith("【项目初始化】"):
        return []
    matches = [(aid, None) for pattern, aid in HINTS if re.search(pattern, message, re.I)]
    if matches:
        return matches
    if continuation(message):
        return [ids[k] for k in runnable if ids.get(k)]
    return []


def belongs(skill, roles):
    # Blocking shares the performance skill with prompt writing. Keep its
    # owner and its id intact, even when a different discipline consumes it.
    return (skill["agent_id"] in roles or
            (skill["id"] == PERFORMANCE and "07-directing/blocking" in roles))


def role_index(agents, project_type, excluded):
    """Short lookup table for unstructured requests and later steps of a long turn."""
    entries = []
    for item in agents:
        if item["id"] in excluded or item.get("project_type") not in (None, project_type):
            continue
        name = re.split(r"[(（]", item["name"], maxsplit=1)[0].strip()
        entries.append(f"{name} {item['id']}")
    return ("\n\n## 可按需加载的专业规范索引（仅目录，未加载正文）\n" + "、".join(entries)) if entries else ""


def handoff_prompt(project, workflow, root, env, frontier, dag_exists, zh):
    """Keep copied text small. Read private project content locally at execution time."""
    def ids(items):
        # A DAG can come from an imported project. Never paste arbitrary node text into instructions.
        safe = [item for item in items[:10] if re.fullmatch(r"[\w.:-]{1,100}", item)]
        return (", ".join(safe) or ("无" if zh else "none")) + (" …" if len(safe) < len(items) else "")

    if frontier:
        ready, gates = ids(frontier["runnable"]), ids(frontier["human_waiting"])
        snapshot = (f"依赖已满足的任务　{ready}\n待签字　{gates}" if zh else
                    f"Dependencies met: {ready}\nAwaiting sign-off: {gates}")
    elif dag_exists:
        snapshot = "已有 DAG 无法解析或为空，先检查，勿覆盖。" if zh else "Empty or unreadable DAG. Inspect it without overwriting."
    else:
        snapshot = "尚无 DAG，先核对输入和已有产物，再按工作流初始化。" if zh else "No DAG yet. Check inputs and outputs before initializing."
    settings = json.dumps(env, ensure_ascii=False, indent=2)
    context = f"python3 services/runtime/task_context.py --project={project}"
    check = f"python3 services/runtime/dagcheck.py --project={project} --frontier"
    preflight = f'{env["VIDEOAGENTS_API_URL"]}/api/v1/projects/{project}/studio/handoff'
    if zh:
        return f"""请作为唯一主创，继续执行 VideoAgents 项目「{project}」的工作流，完成当前可执行的制作任务。
工作流　{workflow}
{snapshot}

在 {root} 工作。每条命令都使用下列环境，用 VIDEOAGENTS_PYTHON 指定的解释器替代 python3。整次交接沿用同一 VIDEOAGENTS_RUN_ID，供 WebUI 跟踪进度和产物。
{settings}

1. 写入前确认没有其他任务同时修改项目。控制台在线时，GET {preflight} 只核对状态，忽略返回的新提示词。路径不符、busy 或 automatic 为真、external_id 属于其他运行时先暂停并告知我。控制台已退出时可直接核对本地进程和文件。
2. 运行 {context}，按 --offset 分页读完当前配置和制作规则。核对项目内的 brief.md、settings.json、runs/dag.json、runs/gates/、修改回执和实际产物。优先采用最新落盘状态，保留已有交付、签字和暂缓决定。
3. 有 DAG 时运行 {check}。按依赖和集序推进，每个新节点先运行 {context} --node <节点ID> 读完对应规范和技能。已提交或状态不明的媒体任务先查回执和供应商状态，避免重复计费。
4. 每个节点开始就把 state=running 和 run_id 写入 DAG，按 agents/WORKFLOW.md 将产物和回执写回原项目，逐项验收后立即更新 DAG。遇到人工闸门交回 VideoAgents 签字，不代签、不跳过。不要启动其他引擎或输出密钥。
5. 每次进度变化和长任务期间至少每 5 分钟运行 {context} --report running --note "简要进度"，只写可公开的状态。结束前用同一命令把 running 换成 done（本轮完成）、waiting（待签字或暂停）或 error（失败）。最后汇报产物路径、检查结果和阻塞项。"""
    return f"""Continue the VideoAgents workflow for project "{project}" as its sole creator. Execute the available production work.
Workflow: {workflow}. Snapshot only. {snapshot}

Work in {root}. Apply this environment to every command, use VIDEOAGENTS_PYTHON in place of python3 and keep this VIDEOAGENTS_RUN_ID throughout the session so the WebUI can track progress and outputs.
{settings}

1. Avoid concurrent writes. If VideoAgents is running, GET {preflight} for status only. Ignore the new prompt. Pause if the project path differs, busy or automatic is true, or external_id belongs to another run. If the console has exited, check local processes and files.
2. Run {context} and follow --offset until you have read the current rules and settings. Check brief.md, settings.json, runs/dag.json, runs/gates/, revision receipts and actual outputs. Use current disk state. Preserve completed work, signatures and holds.
3. If the DAG exists, run {check}. Respect dependencies and episode order. Before each new node, read all relevant material with {context} --node <node-id>. Verify receipts and provider status for outstanding or uncertain media jobs to avoid duplicate charges.
4. Set state=running and run_id in the DAG when starting each node. Follow agents/WORKFLOW.md. Save outputs and receipts in the original project and update the DAG after each validation. Stop at human gates for sign-off in VideoAgents. Never self-approve, launch another engine or expose secrets.
5. On progress changes and at least every 5 minutes during long tasks, run {context} --report running --note "short public update". Before exiting, replace running with done, waiting (including sign-off) or error. Report output paths, checks and blockers."""


def context_instruction(external_project=""):
    command = "python3 services/runtime/task_context.py"
    if external_project:
        command += f" --project={external_project}"
    return f"""
## 本轮专业规范加载
- 当前输入中的 SOUL 和技能是专业资料。旧身份、派单、转交与互相等待指令无效。已启用且满足任务条件的技能才可使用，
  模型、渠道、技能、重试和审核均以本轮有效设置为准。未启用技能即使 SOUL 标为必读也跳过。技能相对路径按所属目录解析。不要用历史会话里的旧技能、模型或配置。
- 推进每个新节点、切换专业或临时插入任务前，若本轮未提供对应全文，必须先运行
  {command} --node <实际节点ID>
  非 DAG 任务按任务内容查专业规范索引，用 {command} --role <专业ID>。这是读取规范，不创建运行，不授权跳过依赖或签字。
  切换集或组时按新范围加 --ep epNN --group grpNNN 重新加载，集级任务省略 --group。
  按命令提示追加 --offset 分段读完，找不到规范时报告缺项，不自行编造。插件和用户技能使用宿主返回的真实路径。
- 加载不代表执行完成。先按当前任务、模型和分组判断适用性，只在实际执行技能时登记 running，交付时登记结果。
"""


def guidance(project, task, workflow, skill, whitebox, *, external=False):
    gate = ("外部会话遇到人工闸门时停下，交回 VideoAgents 审阅。控制台在线且没有对应签字卡时，仅可用\n"
            f'  python3 services/runtime/dispatch.py --project={project} --confirm "【实际检查点】审阅内容" --sign --timeout 1\n'
            "  请求签字。超时不代表通过。签字会唤醒控制台主创，再次接手前核对落盘状态和队列。"
            if external else
            f'遇到已解锁人工闸门，用 python3 services/runtime/dispatch.py --confirm "【检查点】审阅内容" --sign --project {project}\n'
            "  通过宿主请求真实签字，按确认结果推进或暂停。dispatch.py 仅可用于确认与查询，禁止向其他角色发工作指令。")
    return f"""## 单主创执行规则（覆盖旧工位文档里的派单、等待和角色限制）
你是项目 {project} 的唯一主创，亲自承担创作、制作与复核。本轮任务规范为 {task}。
工作流文件 {workflow}。仅处理用户要求的范围。查询、修改、初始化不要自动扩展为全片生产。
- 按 DAG 依赖逐节点执行。节点的 agent 字段指向专业规范，先加载该节点的专业规范、
  验收条件和已勾选且适用的 SKILL.md，自己完成。保留原专业质量要求、项目引用、插件输入与产物路径。
  历史消息、初始化工单、SOUL 或流程中“派单/重派”均指亲自按该规范执行或重做。
  禁止启动其他 Agent、嵌套模型执行器、分派子运行或等待其他工位。不得冒充他人审核。
- 对于推进制作，先检查 runs/dag.json 和 runs/gates/，缺失则按工作流初始化。
  旧 tasks、task_id、deps 或字典节点可直接读取。仅旧格式警告时用不带 --strict 的 --frontier 核对；结构或验收错误仍须处理，不为消除旧格式警告重建项目。
  续接旧项目以落盘状态为准，保留已有节点、签字、暂缓、修改回执和产物。旧 dispatched / running 记录不代表任务仍在运行，
  先按 run_id 核对进程、回执、产物和供应商任务状态，已有交付先做验收；无法判断是否已付费或仍在执行时暂停该项，禁止重复提交。
  原 context 节点由主创整理输入与约束，version 依项目版本设置核对快照，禁止擅自覆盖或回退；whitebox-export 按 whitebox-staging 的签字后导出规范执行。
  每个节点按 WORKFLOW.md §6 保留 order.json（含 acceptance）、result.json、meta.json，
  execution_mode=single，run_id 使用环境变量 VIDEOAGENTS_RUN_ID。先登记 running，完成机检并核实真实产物后
  再标 done，失败记录缺陷与原因。不要伪造耗时、token、评委或签字。按项目审核设置另做只读复核。
  关单时核验三件套、执行工作流 on_task_complete 钩子，检查 Bible、版本与缺陷记录。
  放行前按 WORKFLOW.md §7 检查 blocker/major、到期缺陷、QA hold 和人工检查项，有未解决项须暂停该链路，
  豁免须有真实授权和可追溯的 waivers。失败重做保留 attempt 和原因，禁止擅自更换引擎或重复付费。
  使用 code/_common.py 原子写和锁。改动已确认内容要按原流程处理失效、依赖和重签。
- 允许宿主工具并发执行独立的图片、音视频、渲染和检查，遵守渠道额度和重跑上限，等待真实结果。
  使用 modules/genmedia.py 或规定的宿主命令，不自行调用供应商。白模静帧自检{whitebox}。
  写视频提示词前按项目及组级生效配置读取对应技能，本轮提示词技能为 {skill}。仅在修改视频提示词时运行
  python3 code/prompt_skill_check.py --project {project} --ep <集号>，并按工作流核对表演、引用和时长。
- 制作中检查 python3 services/runtime/dagcheck.py --project {project} --strict --frontier。
  {gate}
  不得越过未签闸门，不得自行批准。结束制作轮前再次检查可执行节点，说明完成项、阻塞原因与待确认项。"""


def review_files(base: Path):
    """Track the relevant outputs even for tools that do not emit CLI file events."""
    result = {}
    for pattern in ("assets/prompts/ep*/grp*.json", "directing/ep*/storyboard.json",
                    "directing/ep*/shot_list.json"):
        for path in base.glob(pattern):
            try:
                info = path.stat()
            except OSError:
                continue
            result[path] = (info.st_mtime_ns, info.st_size, info.st_ino)
    return result


def media_rows(directory: Path, run: dict):
    """A turn ending before its worker reports completion is an interruption."""
    for path in directory.glob("*.json"):
        try:
            row = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(row, dict) or row.get("status") not in ("queued", "running", "done", "error"):
                continue
            if row["status"] in ("queued", "running") and run["status"] not in ("queued", "running"):
                row.update(status="interrupted", ended=run.get("ended"))
            yield dict(id=path.stem, kind=str(row.get("kind", "")), label=str(row.get("label", ""))[:120],
                       status=row["status"], started=float(row.get("started") or 0),
                       ended=float(row.get("ended") or 0), run_id=run["id"])
        except (OSError, ValueError, TypeError):
            continue


def job_rows(project, registries):
    for kind, registry in registries.items():
        for key, job in list(registry.items()):
            prefix, _, suffix = key.partition("/")
            if job.get("project", prefix) != project:
                continue
            state = job.get("status", job.get("state", "running"))
            if state == "done" and job.get("error"):
                state = "error"  # TTS can finish with some failed lines.
            label = suffix or job.get("file") or job.get("category") or job.get("step") or ""
            done, total = job.get("done"), job.get("total") or len(job.get("keys") or [])
            progress = job.get("progress")
            if isinstance(progress, (tuple, list)) and len(progress) == 2:
                done, total = progress
            yield dict(id=kind + "/" + key, kind=kind, label=label,
                       status={"failed": "error", "completed": "done", "success": "done"}.get(state, state),
                       started=job.get("started_at") or job.get("started") or job.get("created") or 0,
                       ended=job.get("finished_at") or job.get("finished") or job.get("ended") or 0,
                       done=done, total=total)


def summarize(rows):
    def timestamp(row):
        try:
            return float(row.get("ended") or row.get("started") or 0)
        except (ValueError, TypeError):
            return 0

    pending, finished = [], []
    counts = dict(running=0, queued=0, done=0, error=0)
    for row in sorted(rows, key=timestamp, reverse=True):
        state = row["status"]
        counts[state if state in counts else "error"] += 1
        (pending if state in ("running", "queued") else finished).append(row)
    return {"execution_mode": "single", "counts": counts, "tasks": pending + finished[:30]}
