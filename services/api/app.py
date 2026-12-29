from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from services.runtime import codevideo_api, core, feishu, harness, media_push, netcheck, wechat, whatsapp

from . import __version__
from .runtime_bridge import install_runtime_store
from .schemas import (
    ApprovalAnswer,
    CapabilityResponse,
    HealthResponse,
    ProviderProbe,
)
from .state import RuntimeStore
from .whitebox import router as whitebox_router
from .director import router as director_router


ROOT = Path(__file__).resolve().parents[2]
STORE = RuntimeStore(core.RUNTIME_DIR / "runtime.sqlite3")
_bridge_installed = False
_shutdown_event: asyncio.Event | None = None


def request_shutdown() -> None:
    """Wake long-lived responses before Uvicorn starts draining connections."""
    if _shutdown_event is not None:
        _shutdown_event.set()


def _body(model: Any, **extra: Any) -> dict[str, Any]:
    return {**model.model_dump(exclude_none=True), **extra}


def _artifact_urls(value: Any, project: str) -> Any:
    slug = core.safe_slug(project)
    old, new = f"/projects/{slug}/", f"/api/v1/projects/{slug}/artifacts/"
    cut = len(old)

    # 前缀只算一次:预览接口一次返回几 MB、几十万个节点,逐节点重算 slug 在人物预览上要多花 0.2 秒
    def walk(item: Any) -> Any:
        if isinstance(item, str):
            return new + item[cut:] if item.startswith(old) else item
        if isinstance(item, dict):
            return {key: walk(sub) for key, sub in item.items()}
        if isinstance(item, list):
            return [walk(sub) for sub in item]
        return item

    return walk(value)


@asynccontextmanager
async def lifespan(_: FastAPI):
    global _bridge_installed, _shutdown_event
    _shutdown_event = asyncio.Event()
    if not _bridge_installed:
        install_runtime_store(STORE)
        _bridge_installed = True
    # 旧版升级一次性迁移:顶栏「语言模型」默认智能分配,按当前引擎完成各 Agent 设置
    try:
        core.migrate_agentmodel_smart_default()
    except Exception as error:  # noqa: BLE001
        print(f"[migrate] 智能分配默认策略迁移失败(忽略):{error}", flush=True)
    # 旧版升级一次性迁移:≤v1.0.20 的对话记忆布尔开关统一重置为缺省额度 16KB
    try:
        core.migrate_agent_memory_default()
    except Exception as error:  # noqa: BLE001
        print(f"[migrate] 对话记忆缺省额度迁移失败(忽略):{error}", flush=True)
    # 服务停机期间 DAG 可能被外部 Agent 更新；启动即补核对一次，不依赖自动运行开关。
    # ensure 只创建持久签字单，不会把人工 gate 自动置为 passed。
    for project_dir in sorted(core.PROJECTS_DIR.iterdir()):
        if not project_dir.is_dir() or project_dir.name.startswith("."):
            continue
        try:
            await core.ensure_human_gate_approvals(project_dir.name)
        except Exception as error:  # noqa: BLE001
            print(f"[approval] 启动核对 {project_dir.name} 失败(忽略):{error}", flush=True)
    watchdog = asyncio.create_task(core.idle_watchdog())
    relays = [asyncio.create_task(m.relay_loop())
              for m in (wechat, feishu, whatsapp, media_push)]
    try:
        yield
    finally:
        request_shutdown()
        watchdog.cancel()
        for task in relays:
            task.cancel()
        await asyncio.gather(watchdog, *relays, return_exceptions=True)
        await core.shutdown_runtime()


app = FastAPI(
    title="VideoAgents API",
    version=__version__,
    lifespan=lifespan,
    docs_url="/api/v1/docs",
    openapi_url="/api/v1/openapi.json",
)
api = APIRouter(prefix="/api/v1")


@app.exception_handler(core.ServiceError)
async def service_error_handler(_: Request, exc: core.ServiceError) -> JSONResponse:
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code)


@api.get("/health", response_model=HealthResponse, tags=["system"])
async def health() -> HealthResponse:
    return HealthResponse(version=__version__)


_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost"}


def _is_local_request(request: Request) -> bool:
    """请求是否来自本机:直连须回环地址;经 Web 代理转发时(代理恒为回环)再看代理
    覆写的 X-Forwarded-For(代理丢弃客户端自带的同名头,无法伪造)。"""
    host = request.client.host if request.client else ""
    if host not in _LOOPBACK_HOSTS:
        return False
    forwarded = (request.headers.get("x-forwarded-for") or "").strip()
    return not forwarded or forwarded in _LOOPBACK_HOSTS


def _require_local(request: Request) -> None:
    if not _is_local_request(request):
        raise core.ServiceError(403, "local_only")


@api.get("/capabilities", response_model=CapabilityResponse, tags=["system"])
async def capabilities(request: Request) -> CapabilityResponse:
    return CapabilityResponse(local_backend=_is_local_request(request))


@api.get("/projects", tags=["projects"])
async def projects() -> list[str]:
    return await core.api_projects()


@api.get("/projects/overview", tags=["projects"])
async def projects_overview() -> dict[str, Any]:
    """顶栏项目选择弹窗:各项目类型 / 自动运行 / 运行中 Agent 数 / 最近更新 / 所属源项目(备份折叠)。"""
    return await core.api_projects_overview()


@api.get("/projects/disk", tags=["projects"])
async def projects_disk(names: str = "") -> dict[str, Any]:
    """顶栏项目选择弹窗:逗号分隔的项目目录磁盘占用(字节,缓存 10 分钟)。"""
    return await core.api_projects_disk(names)


@api.post("/projects", tags=["projects"])
async def create_project(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_projects_create(body)


@api.post("/projects/import", tags=["projects"])
async def import_project(request: Request, filename: str = "", name: str = "") -> dict[str, Any]:
    """顶栏项目下拉「› 导入项目…」:请求体即 zip 原始字节,流式落盘后解压到 data/projects/<name>/。
    须注册在 /projects/{project} 之前,否则 "import" 会被当项目名路由到删除接口。"""
    return await core.api_projects_import(request.stream(), filename, name)


@api.post("/projects/{project}", tags=["projects"])
async def delete_project(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_projects_delete(body)


@api.post("/projects/{project}/init", tags=["projects"])
async def init_project(project: str) -> dict[str, Any]:
    """新建向导 defer_init 建出的项目:素材上传完后派总制片初始化(只能调一次)。"""
    return await core.api_projects_init(project)


@api.post("/projects/{project}/copy", tags=["projects"])
async def copy_project(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_projects_copy(body)


@api.get("/projects/{project}/copy", tags=["projects"])
async def copy_project_status(project: str) -> dict[str, Any]:
    return await core.api_projects_copy_status(project)


@api.get("/config/auto-backup", tags=["projects"])
async def auto_backup_get(project: str = "") -> dict[str, Any]:
    """版本管理页「自动备份」:全局开关 + 备份目录;带 project 时附该项目的打包状态与最近几份备份。"""
    return await core.api_auto_backup_get(project)


@api.post("/config/auto-backup", tags=["projects"])
async def auto_backup_set(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_auto_backup_set(body)


@api.post("/config/auto-backup/pick-dir", tags=["projects"])
async def auto_backup_pick_dir(body: dict[str, Any]) -> dict[str, Any]:
    """在服务所在电脑上弹系统「选择文件夹」窗口,返回 {path} 或 {cancelled: true}(只选不存)。"""
    return await core.api_auto_backup_pick_dir(body)


@api.get("/rhythms", tags=["projects"])
async def get_rhythms() -> dict[str, Any]:
    """叙事节奏目录(单集/跨集),供新建项目向导与创作定调弹窗展示。"""
    return await core.api_rhythms_get()


@api.get("/projects/{project}/brief", tags=["projects"])
async def get_brief(project: str) -> dict[str, Any]:
    return await core.api_brief_get(project)


@api.post("/projects/{project}/brief", tags=["projects"])
async def set_brief(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_brief_set(body)


@api.get("/projects/{project}/config", tags=["projects"])
async def get_project_config(project: str) -> dict[str, Any]:
    return await core.api_projconfig_get(project)


@api.post("/projects/{project}/config", tags=["projects"])
async def set_project_config(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_projconfig_set(body)


@api.get("/projects/{project}/skills", tags=["projects"])
async def project_skills_get(project: str) -> dict[str, Any]:
    return await core.api_project_skills_get(project)


@api.get("/projects/{project}/skills/records", tags=["projects"])
async def project_skill_records(project: str, offset: int = 0, limit: int = 50) -> dict[str, Any]:
    return await core.api_project_skill_records(project, offset, limit)


@api.post("/runs/{run_id}/task-context", tags=["automation"])
async def task_context(run_id: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_task_context(run_id, body)


@api.post("/runs/{run_id}/skills", tags=["automation"])
async def skill_report(run_id: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_skill_report(run_id, body)


@api.post("/projects/{project}/skills", tags=["projects"])
async def project_skills_set(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_project_skills_set(project, body)


@api.get("/projects/{project}/prompt-skill", tags=["projects"])
async def get_prompt_skill(project: str) -> dict[str, Any]:
    return await core.api_prompt_skill_get(project)


@api.post("/projects/{project}/prompt-skill", tags=["projects"])
async def set_prompt_skill(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_prompt_skill_set({**body, "project": project})


@api.get("/projects/{project}/references", tags=["artifacts"])
async def references(project: str) -> dict[str, Any]:
    return _artifact_urls(await core.api_refs_list(project), project)


@api.get("/projects/{project}/novel", tags=["artifacts"])
async def novel_files(project: str) -> dict[str, Any]:
    """小说文本页:novel/ 下所有 .md 文件清单(正文按 url 经 artifacts 接口取)。"""
    return _artifact_urls(await core.api_novel_list(project), project)


@api.post("/projects/{project}/references", tags=["artifacts"])
async def upload_reference(
    project: str,
    request: Request,
    category: str = "style",
    filename: str = "",
) -> dict[str, Any]:
    data = await request.body()
    return _artifact_urls(
        await core.api_refs_upload(data, project, category, filename), project
    )


@api.post("/projects/{project}/references/note", tags=["artifacts"])
async def note_reference(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_refs_note(body)


@api.post("/projects/{project}/references/delete", tags=["artifacts"])
async def delete_reference(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_refs_delete(body)


@api.post("/projects/{project}/references/import", tags=["artifacts"])
async def import_reference(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """参考文件页「🔎 图库」:把选中的一张图下载进 refs/<分类>/。{provider, id, category, note?, query?}"""
    return _artifact_urls(await core.api_refs_import({**body, "project": project}), project)


@api.post("/projects/{project}/references/footage-frame", tags=["artifacts"])
async def footage_frame_reference(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """参考文件页「🎞 素材库」:把素材项目原片某一时刻的画面截进 refs/<分类>/。{footage, t, category}"""
    return _artifact_urls(await core.api_refs_footage_frame({**body, "project": project}), project)


@api.post("/projects/{project}/references/generate", tags=["artifacts"])
async def generate_reference(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """参考文件页「✨ 生成」:按页面顶部的图像模型出一张待选图。{prompt, category, aspect?, style?, discard?}"""
    return _artifact_urls(await core.api_refgen_start({**body, "project": project}), project)


@api.get("/projects/{project}/references/generate/{job}", tags=["artifacts"])
async def generate_reference_status(project: str, job: str) -> dict[str, Any]:
    return _artifact_urls(await core.api_refgen_status(project, job), project)


@api.post("/projects/{project}/references/generate/{job}/adopt", tags=["artifacts"])
async def adopt_generated_reference(project: str, job: str, body: dict[str, Any]) -> dict[str, Any]:
    """把生成好的图加入 refs/<分类>/。{category?}"""
    return _artifact_urls(await core.api_refgen_adopt({**body, "project": project, "job": job}), project)


@api.get("/projects/{project}/references/generate3d/options", tags=["artifacts"])
async def generate3d_options(project: str) -> dict[str, Any]:
    """参考文件页「🧊 3D 模型」→「✨ 生成」窗口的模型下拉(各渠道是否已配置、每个模型是否收多视图、默认模型)。"""
    return await core.api_refgen3d_options(project)


@api.post("/projects/{project}/references/generate3d/upload", tags=["artifacts"])
async def generate3d_upload(project: str, request: Request, filename: str = "") -> dict[str, Any]:
    """生成 3D 模型窗口里本地上传的参考图(请求体即图片字节),回项目内相对路径。"""
    data = await request.body()
    return _artifact_urls(await core.api_refgen3d_upload(data, project, filename), project)


@api.post("/projects/{project}/references/generate3d", tags=["artifacts"])
async def generate3d_start(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """按参考图生成 3D 模型(GLB 待选)。{images: {front, left?, back?, right?}, names?, provider?, model?, texture?, discard?}"""
    return _artifact_urls(await core.api_refgen3d_start({**body, "project": project}), project)


@api.get("/projects/{project}/references/generate3d/{job}", tags=["artifacts"])
async def generate3d_status(project: str, job: str) -> dict[str, Any]:
    return _artifact_urls(await core.api_refgen3d_status(project, job), project)


@api.post("/projects/{project}/references/generate3d/{job}/adopt", tags=["artifacts"])
async def generate3d_adopt(project: str, job: str, body: dict[str, Any]) -> dict[str, Any]:
    """把生成好的 GLB 加入 refs/models3d/。"""
    return _artifact_urls(await core.api_refgen3d_adopt({**body, "project": project, "job": job}), project)


@api.post("/projects/{project}/script/{ep}/keypoints", tags=["artifacts"])
async def script_keypoints(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    from modules import script_keypoints as kp
    try:
        items = await asyncio.to_thread(kp.mutate, core._proj_base(project), ep, body)
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    return {"items": items}


@api.get("/projects/{project}/previews/{kind}", tags=["artifacts"])
async def preview(project: str, kind: str, ep: str = "") -> dict[str, Any]:
    handlers = {
        "characters": lambda: core.api_preview_characters(project),
        "props": lambda: core.api_preview_props(project),
        "creatures": lambda: core.api_preview_creatures(project),
        "scenes": lambda: core.api_preview_scenes(project),
        "worldview": lambda: core.api_preview_worldview(project),
        "script": lambda: core.api_preview_script(project, ep),
        "storyboard": lambda: core.api_preview_storyboard(project, ep),
        "board": lambda: core.api_preview_board(project, ep),
        "videos": lambda: core.api_preview_videos(project, ep),
        "defects": lambda: core.api_preview_defects(project),
        "music-library": lambda: core.api_preview_music_library(project),
        "post": lambda: core.api_preview_post(project, ep),
        "workflow": lambda: core.api_preview_workflow(project),
        "asset-episodes": lambda: core.api_preview_asset_episodes(project),
    }
    if kind not in handlers:
        raise HTTPException(404, "unknown preview type")
    return _artifact_urls(await handlers[kind](), project)


@api.post("/projects/{project}/publish/channels", tags=["artifacts"])
async def publish_channels_set(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """成片发布页「发布渠道」勾选(2026-10-07,原输出设置「发布平台」):{platforms:[...], ep?} → output.platforms。"""
    return await core.api_publish_channels_set(project, body or {})


@api.post("/projects/{project}/publish/{ep}/defaults", tags=["artifacts"])
async def publish_default_set(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    """成片发布页「设为默认」:{kind:"title", item, title_id|null} 写回 seo.json picked;{kind:"cover", name|null} 记 publish/defaults.json。"""
    return await core.api_publish_default_set(project, ep, body or {})


@api.post("/projects/{project}/publish/{ep}/dispatch", tags=["runs"])
async def publish_dispatch(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    """成片发布页「发布到 <渠道>」按钮:{platform} → 给 12-publishing/publisher 派该集该渠道的发布工单。"""
    return await core.api_publish_dispatch(project, ep, body or {})


@api.post("/projects/{project}/music-library/sync", tags=["artifacts"])
async def music_library_sync(project: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """音乐库页「同步入库」(2026-09-27):按各集 cue sheet 把没入库的 BGM 入库并重算使用记录;{ep?} 缺省 = 全部集。"""
    return _artifact_urls(await core.api_music_library_sync(project, body or {}), project)


@api.get("/projects/{project}/board/{ep}/sketches", tags=["artifacts"])
async def board_sketches(project: str, ep: str) -> dict[str, Any]:
    """故事板页:分镜草图台账 + 后台出图任务状态(轮询/SSE 兜底)。"""
    return _artifact_urls(await core.api_board_sketches(project, ep), project)


@api.get("/projects/{project}/board/{ep}/sketch-pick", tags=["artifacts"])
async def board_sketch_pick(project: str, ep: str) -> dict[str, Any]:
    """分镜预览「添加参考图 → 🖊 草图」:本集故事板草案镜列表 + 每镜名下全部草图(选一张加入组 refs)。"""
    return _artifact_urls(await core.api_board_sketch_pick(project, ep), project)


@api.post("/projects/{project}/board/{ep}/signoff", tags=["artifacts"])
async def board_signoff(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    """故事板页签字:{confirm_id, answer: 签字|暂缓} → 答复 H3S 签字卡并落 storyboard_signoff.json。"""
    return await core.api_board_signoff(project, ep, body)


@api.post("/projects/{project}/storyboard/{ep}/prompt-signoff", tags=["artifacts"])
async def storyboard_prompt_signoff(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    """分镜预览页视频提示词签字(H3V):{confirm_id, answer: 签字|暂缓} → 答复签字卡并落 assets/prompts/<ep>/prompt_signoff.json。"""
    return await core.api_prompt_signoff(project, ep, body)


@api.post("/projects/{project}/episodes/{ep}/npc", tags=["artifacts"])
async def npc_staging_set(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    """剧本预览页 / 故事板页场次头「👥 NPC 参与构图」开关(2026-10-09):{scene, mode: auto|on|off, density?}
    → story/episodes/<ep>/scene_npc.json;返回本集最新生效表。"""
    return await core.api_npc_set(project, ep, body or {})


@api.post("/projects/{project}/script/{ep}/notes", tags=["artifacts"])
async def script_note(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    """剧本预览页「🗒 注释」(2026-09-27):{key, text, label?}(空 text = 删除)→ story/episodes/<ep>/script_notes.json。"""
    return await core.api_script_note_set(project, ep, body)


@api.post("/projects/{project}/script/{ep}/notes/submit", tags=["artifacts"])
async def script_notes_submit(project: str, ep: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """剧本预览页「📨 提交注释」(2026-09-27):本集全部注释一张修改单发主创,派单成功后清空;{rerun_downstream?}。"""
    return await core.api_script_notes_submit(project, ep, body or {})


@api.post("/projects/{project}/board/{ep}/notes", tags=["artifacts"])
async def board_note(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    """故事板页「🗒 注释」:{key: '*'|'S01'|'S01-03', text}(空 text = 删除)→ directing/<ep>/storyboard_notes.json,供分镜设计参考。"""
    return await core.api_board_note_set(project, ep, body)


@api.post("/projects/{project}/board/{ep}/notes/submit", tags=["artifacts"])
async def board_notes_submit(project: str, ep: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """故事板页「📨 提交注释」(2026-09-26):本集全部注释(含对象定位信息)拼成一张修改单发主创,派单成功后清空注释;{rerun_downstream?}。"""
    return await core.api_board_notes_submit(project, ep, body or {})


@api.post("/projects/{project}/board/{ep}/animatic", tags=["artifacts"])
async def board_animatic(project: str, ep: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """故事板/成片发布页「出动态样片」:{no_audio?};宿主后台跑 code/animatic.py,结束发 SSE board_animatic。"""
    return await core.api_board_animatic_start(project, ep, body or {})


@api.get("/projects/{project}/episodes/{ep}/dialogue-tts", tags=["artifacts"])
async def dialogue_tts_get(project: str, ep: str) -> dict[str, Any]:
    """对白语音库现状(输出设置「生成对白语音」,2026-09-13):总句/一致/过期/缺失/未选角 + 后台同步状态。"""
    return await core.api_dialogue_tts_get(project, ep)


@api.get("/projects/{project}/episodes/{ep}/dialogue-direction", tags=["artifacts"])
async def dialogue_direction_get(project: str, ep: str) -> dict[str, Any]:
    """台词演法逐句清单(2026-10-02):台词 / 剧本情绪 / 演法 / 目标时长 + 对白语音库里这句的音频与状态。"""
    return _artifact_urls(await core.api_dialogue_direction_get(project, ep), project)


@api.post("/projects/{project}/episodes/{ep}/dialogue-direction", tags=["artifacts"])
async def dialogue_direction_set(project: str, ep: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """改一句的演法:{shot_id, idx?, direction, scene?, pace?|target_s?};direction 为空 = 摘掉。写分镜表 dialogue_lines[].delivery。"""
    return _artifact_urls(await core.api_dialogue_direction_set(project, ep, body or {}), project)


@api.post("/projects/{project}/episodes/{ep}/dialogue-tts/sync", tags=["artifacts"])
async def dialogue_tts_sync(project: str, ep: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """「刷新对白语音」:{force?} 宿主后台跑 code/dialogue_tts.py 惰性同步,结束发 SSE dialogue_tts。"""
    return await core.api_dialogue_tts_sync(project, ep, body or {})


@api.get("/projects/{project}/episodes/{ep}/offscreen-lines", tags=["artifacts"])
async def offscreen_lines_get(project: str, ep: str) -> dict[str, Any]:
    """画外对白(O.S./V.O.)现状(输出设置「声画分离」,2026-10-03):模式、逐句摆位 / 合成状态、台账是否过期 + 后台合成状态。"""
    return _artifact_urls(await core.api_offscreen_lines_get(project, ep), project)


@api.post("/projects/{project}/episodes/{ep}/offscreen-lines/sync", tags=["artifacts"])
async def offscreen_lines_sync(project: str, ep: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """「合成画外对白」:{force?} 宿主后台跑 code/offscreen_lines.py synth,结束发 SSE offscreen_lines。"""
    return await core.api_offscreen_lines_sync(project, ep, body or {})


# ---- 后期处理(/preview/post):处方台账 / 出片作业 / 音效点位 / 拼装预检 / H3P 签字(2026-09-11) ----
@api.post("/projects/{project}/post/{ep}/recipes", tags=["artifacts"])
async def post_recipe_create(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    return _artifact_urls(await core.api_post_recipe_create(project, ep, body), project)


@api.put("/projects/{project}/post/{ep}/recipes/{rid}", tags=["artifacts"])
async def post_recipe_update(project: str, ep: str, rid: str, body: dict[str, Any]) -> dict[str, Any]:
    return _artifact_urls(await core.api_post_recipe_update(project, ep, rid, body), project)


@api.delete("/projects/{project}/post/{ep}/recipes/{rid}", tags=["artifacts"])
async def post_recipe_delete(project: str, ep: str, rid: str) -> dict[str, Any]:
    return await core.api_post_recipe_delete(project, ep, rid)


@api.post("/projects/{project}/post/{ep}/recipes/{rid}/{action}", tags=["artifacts"])
async def post_recipe_action(project: str, ep: str, rid: str, action: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    return _artifact_urls(await core.api_post_recipe_action(project, ep, rid, action, body or {}), project)


@api.post("/projects/{project}/post/{ep}/rollback", tags=["artifacts"])
async def post_rollback(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_post_rollback(project, ep, body)


@api.post("/projects/{project}/post/{ep}/frame", tags=["artifacts"])
async def post_frame(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    return _artifact_urls(await core.api_post_frame(project, ep, body), project)


@api.post("/projects/{project}/post/{ep}/pick-file", tags=["artifacts"])
async def post_pick_file(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    """分镜剪辑:本机原生文件对话框选另一版本视频(默认打开本组当前视频所在目录)。"""
    return await core.api_post_pick_file(project, ep, body)


@api.post("/projects/{project}/post/{ep}/import", tags=["artifacts"])
async def post_import(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    """分镜剪辑:{group_id, path} 按本机路径把另一版本视频登记为该组新版本。"""
    return _artifact_urls(await core.api_post_import(project, ep, body), project)


@api.post("/projects/{project}/post/{ep}/import-upload", tags=["artifacts"])
async def post_import_upload(project: str, ep: str, request: Request, group_id: str = "", filename: str = "") -> dict[str, Any]:
    """分镜剪辑:浏览器上传另一版本视频(原生对话框不可用时)。"""
    data = await request.body()
    return _artifact_urls(await core.api_post_import_upload(project, ep, group_id, data, filename), project)


@api.get("/projects/{project}/post/{ep}/cuts", tags=["artifacts"])
async def post_cuts(project: str, ep: str, group_id: str = "", v: int = 0) -> dict[str, Any]:
    """某组某版本的镜头切点(秒);后期页「标记时间段」据此吸附到镜头边界。"""
    return await core.api_post_cuts(project, ep, group_id, v)


@api.get("/projects/{project}/post/{ep}/insert-probe", tags=["artifacts"])
async def post_insert_probe(project: str, ep: str, group_id: str = "", base_v: int = 0, ins_v: int = 0) -> dict[str, Any]:
    """分镜剪辑·插段预检:两个版本的分辨率 / 帧率 / 时长 + 宽高比是否不同 + 各填充方式放大倍数。"""
    return await core.api_post_insert_probe(project, ep, group_id, base_v, ins_v)


@api.post("/projects/{project}/post/{ep}/insert-clip", tags=["artifacts"])
async def post_insert_clip(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    """分镜剪辑·插段:{group_id, base_v, ins_v, pos:start|end|here, t?, audio?, fit?} → ins_v 整段插入 base_v,拼成新版本(时长变长)。"""
    return _artifact_urls(await core.api_post_insert_clip(project, ep, body), project)


@api.post("/projects/{project}/post/{ep}/cutout", tags=["artifacts"])
async def post_cutout(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    """分镜剪辑·删段:{group_id, base_v, cuts:[{t0,t1}]} → 选中段直接删除,剩余内容拼成新版本。"""
    return _artifact_urls(await core.api_post_cutout(project, ep, body), project)


@api.post("/projects/{project}/post/{ep}/insert-hold", tags=["artifacts"])
async def post_insert_hold(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    """分镜剪辑·插黑 / 定格:{group_id, base_v, t, freeze_s, hold_s, audio} → 在 t 秒处插入定格帧 + 黑场,拼成新版本(时长变长,出成片时声轨/字幕按 timemap 平移)。"""
    return _artifact_urls(await core.api_post_insert_hold(project, ep, body), project)


@api.post("/projects/{project}/post/{ep}/edit-dispatch", tags=["artifacts"])
async def post_edit_dispatch(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    """分镜剪辑·派单剪辑师:{group_id, base_v, instruction, cuts?} → 指令发给 10-editing/edit,产物登记为本组新版本。"""
    return await core.api_post_edit_dispatch(project, ep, body)


@api.post("/projects/{project}/post/{ep}/assets", tags=["artifacts"])
async def post_asset_upload(project: str, ep: str, request: Request, filename: str = "", kind: str = "asset") -> dict[str, Any]:
    data = await request.body()
    return _artifact_urls(await core.api_post_asset_upload(project, ep, data, filename, kind), project)


@api.get("/projects/{project}/post/{ep}/assets", tags=["artifacts"])
async def post_assets(project: str, ep: str) -> dict[str, Any]:
    return _artifact_urls(await core.api_post_assets(project, ep), project)


@api.get("/projects/{project}/post/{ep}/sfx", tags=["artifacts"])
async def post_sfx_get(project: str, ep: str) -> dict[str, Any]:
    return _artifact_urls(await core.api_post_sfx_get(project, ep), project)


@api.put("/projects/{project}/post/{ep}/sfx", tags=["artifacts"])
async def post_sfx_set(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_post_sfx_set(project, ep, body)


@api.post("/projects/{project}/post/{ep}/sfx/dispatch", tags=["artifacts"])
async def post_sfx_dispatch(project: str, ep: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    return await core.api_post_sfx_dispatch(project, ep, body or {})


@api.post("/projects/{project}/post/{ep}/precheck", tags=["artifacts"])
async def post_precheck(project: str, ep: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    return _artifact_urls(await core.api_post_precheck(project, ep, body or {}), project)


@api.post("/projects/{project}/post/{ep}/assemble", tags=["artifacts"])
async def post_assemble(project: str, ep: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    return await core.api_post_assemble(project, ep, body or {})


@api.get("/projects/{project}/post/{ep}/job", tags=["artifacts"])
async def post_job(project: str, ep: str) -> dict[str, Any]:
    return await core.api_post_job(project, ep)


@api.post("/projects/{project}/post/{ep}/signoff", tags=["artifacts"])
async def post_signoff(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_post_signoff(project, ep, body)



@api.get("/projects/{project}/board-sketch-style", tags=["artifacts"])
async def board_sketch_style(project: str) -> dict[str, Any]:
    """故事板页顶栏「画风」:项目草图画风 film(电影分镜,默认)/ konte(动画分镜)。"""
    return await core.api_board_sketch_style_get(project)


@api.post("/projects/{project}/board-sketch-style", tags=["artifacts"])
async def set_board_sketch_style(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_board_sketch_style_set(project, body)


@api.post("/projects/{project}/board/{ep}/sketch", tags=["artifacts"])
async def board_sketch(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    """故事板页「出草图」:{scene, order?, note?, provider?, model?, force?}。"""
    return await core.api_board_sketch_start(project, ep, body)


@api.post("/projects/{project}/scenes/{sid}/world", tags=["artifacts"])
async def scene_world_start(project: str, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    """场景预览页「生成世界模型」(World Labs Marble):{source, anchor?, scheme?};每次新增一个世界模型,已有的不动。"""
    return await core.api_scene_world_start(project, sid, body)


@api.post("/projects/{project}/scenes/{sid}/worlds/{key}", tags=["artifacts"])
async def scene_world_update(project: str, sid: str, key: str, body: dict[str, Any]) -> dict[str, Any]:
    """世界模型全屏视窗的设置(2026-10-04):{default?: true, yaw_fix_deg?, scale_fix?} → 设为默认 / 保存对齐微调。"""
    return _artifact_urls(await core.api_scene_world_update(project, sid, key, body), project)


@api.post("/projects/{project}/scenes/{sid}/panos", tags=["artifacts"])
async def scene_pano_start(project: str, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    """场景预览页「创建全景图」:{x, z, yaw?, y?, scheme?}(白模米制坐标;y = 相机脚下平面海拔)→ 后台加锁定锚点并只出这一张全景;进度经 SSE scene_panos。
    悬空高视点且体块稀少的位置先返回 {ok: false, needs_confirm: "sparse"}(不起任务),确认后带 allow_sparse: true 重发。"""
    return await core.api_scene_pano_start(project, sid, body)


@api.post("/projects/{project}/scenes/{sid}/panos/probe", tags=["artifacts"])
async def scene_pano_probe(project: str, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    """场景预览页「创建全景图」点位后自动填 y(2026-09-29):{x, z} → 该点按自动口径所站平面的海拔 y、眼高、可站的各平面(只读)。"""
    return await core.api_scene_pano_probe(project, sid, body)


@api.post("/projects/{project}/scenes/{sid}/panos/adopt", tags=["artifacts"])
async def scene_pano_adopt(project: str, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    """场景预览页全景「归档图」子行「认领」:{anchor, file} → 用户目视认可后把该被拒 / 归档图认领为正式全景(不花钱)。"""
    return await core.api_scene_pano_adopt(project, sid, body)


@api.post("/projects/{project}/scenes/{sid}/panos/discard", tags=["artifacts"])
async def scene_pano_discard(project: str, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    """场景预览页全景「归档图」子行「弃用」(2026-09-28):{anchor, file} → 该归档图挪进 <锚点>/discarded/,页面不再显示(不删文件)。"""
    return await core.api_scene_pano_discard(project, sid, body)


@api.post("/projects/{project}/scenes/{sid}/plates/crop", tags=["artifacts"])
async def scene_plate_crop(project: str, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    """场景预览页「✂ 裁剪」分镜背景图:{key, left, top, width, height}(0..1 归一化选区)→ 按项目画幅比例裁切并覆盖原图。"""
    return _artifact_urls(await core.api_scene_plate_crop(project, sid, body), project)


@api.post("/projects/{project}/scenes/{sid}/plates/copy", tags=["artifacts"])
async def scene_plate_copy(project: str, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    """场景预览页「⧉ 复制」分镜背景图(2026-09-28):{key} → 库里新增一张副本 <key>_copyN(不参与自动选图,供「换图」手选)。"""
    return _artifact_urls(await core.api_scene_plate_copy(project, sid, body), project)


@api.post("/projects/{project}/scenes/{sid}/plates/flip", tags=["artifacts"])
async def scene_plate_flip(project: str, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    """场景预览页「⇋ 翻转」分镜背景图(2026-09-28):{key} → 水平翻转并覆盖原图(首次改动保留 .orig 备份)。"""
    return _artifact_urls(await core.api_scene_plate_flip(project, sid, body), project)



@api.post("/projects/{project}/scenes/{sid}/plates/manual", tags=["artifacts"])
async def scene_plate_manual(project: str, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    """场景预览页「💾 背景图」(2026-09-26):把全景 360° 视窗 / 世界模型视窗当前画面(客户端渲染的 dataURL)连同机位坐标存为本场景一张新背景图。"""
    return _artifact_urls(await core.api_scene_plate_manual(project, sid, body), project)


@api.post("/projects/{project}/scenes/{sid}/plates/mode", tags=["artifacts"])
async def scene_plates_mode(project: str, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    """场景级「场景图」模式覆盖(inherit|single|pair;白模关闭项目的正向/反向场景图方案,2026-09-17)。"""
    return await core.api_scene_plates_mode(project, sid, body)

# ---------------- 画板(2026-10-10,docs/image_canvas.md):/preview/canvas 的数据与动作 ----------------
@api.get("/projects/{project}/canvas", tags=["artifacts"])
async def canvas_get(project: str, file: str = "", kind: str = "", label: str = "", oid: str = "") -> dict[str, Any]:
    """画板页面数据:图片信息、全部历史版本、最终版、参考图托盘、进行中的任务、图像渠道清单、保真超分可选项。"""
    return _artifact_urls(await core.api_canvas_get(project, file, kind, label, oid), project)


@api.get("/projects/{project}/canvas/limits", tags=["artifacts"])
async def canvas_limits(project: str, file: str = "", version: str = "", provider: str = "", model: str = "") -> dict[str, Any]:
    """「放大」页:所选图像渠道 / 模型在这张图的画幅下能出多大(具体宽高 / 分辨率档 / 上限未知)。"""
    return await core.api_canvas_limits(project, file, version, provider, model)


@api.get("/projects/{project}/canvas/library", tags=["artifacts"])
async def canvas_library(project: str, q: str = "") -> dict[str, Any]:
    """「从项目库选」参考图的候选清单。"""
    return _artifact_urls(await core.api_canvas_library(project, q), project)


@api.get("/projects/{project}/canvas/impact", tags=["artifacts"])
async def canvas_impact(project: str, file: str = "") -> dict[str, Any]:
    """「设为最终版」之前的影响清单:谁在用这张图 + 提示代号。"""
    return await core.api_canvas_impact(project, file)


@api.post("/projects/{project}/canvas/edit", tags=["artifacts"])
async def canvas_edit(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """画板「编辑」发送:圈选区域 + 文字 + 参考图 + 图像渠道 / 模型;经画板修图 Agent 整理提示词,或直接发送。"""
    return _artifact_urls(await core.api_canvas_edit(project, body), project)


@api.post("/projects/{project}/canvas/confirm", tags=["artifacts"])
async def canvas_confirm(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """待确认的提示词:确认后出图,或取消任务。"""
    return _artifact_urls(await core.api_canvas_confirm(project, body), project)


@api.post("/projects/{project}/canvas/upscale", tags=["artifacts"])
async def canvas_upscale(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """画板「放大」:图像模型重绘放大 / 保真超分,结果进历史。"""
    return _artifact_urls(await core.api_canvas_upscale(project, body), project)


@api.post("/projects/{project}/canvas/motion", tags=["artifacts"])
async def canvas_motion(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """画板「动图」:以当前查看的版本为首帧生成一段视频(或只让 Agent 看图写一段视频提示词)。"""
    return _artifact_urls(await core.api_canvas_motion(project, body), project)


@api.post("/projects/{project}/canvas/motion/delete", tags=["artifacts"])
async def canvas_motion_delete(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """从这张图的动图列表里删一段(挪进回收目录,不真删)。"""
    return _artifact_urls(await core.api_canvas_motion_delete(project, body), project)


@api.post("/projects/{project}/canvas/transform", tags=["artifacts"])
async def canvas_transform(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """画板非 AI 操作:裁剪 / 翻转 / 旋转 / 缩放,同样记为一个版本。"""
    return _artifact_urls(await core.api_canvas_transform(project, body), project)


@api.post("/projects/{project}/canvas/version", tags=["artifacts"])
async def canvas_version(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """历史版本:删除(挪进 trash)/ 圈外锁定的版本改用整图。"""
    return _artifact_urls(await core.api_canvas_version(project, body), project)


@api.post("/projects/{project}/canvas/adopt", tags=["artifacts"])
async def canvas_adopt(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """画板「设为最终版」:固定路径的图写回原路径;分镜背景图登记为 <key>_revN 并改指引用它的分镜。"""
    return _artifact_urls(await core.api_canvas_adopt(project, body), project)


@api.post("/projects/{project}/canvas/refs", tags=["artifacts"])
async def canvas_ref(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """参考图托盘:从项目库选一张 / 改注释 / 移出托盘。"""
    return _artifact_urls(await core.api_canvas_ref(project, body), project)


@api.post("/projects/{project}/canvas/refs/upload", tags=["artifacts"])
async def canvas_ref_upload(request: Request, project: str, file: str = "", filename: str = "") -> dict[str, Any]:
    """参考图上传:请求体就是图片字节。"""
    data = await request.body()
    return _artifact_urls(await core.api_canvas_ref_upload(data, project, file, filename), project)


@api.post("/projects/{project}/scenes/{sid}/plates/plate-mode", tags=["artifacts"])
async def scene_plate_mode(project: str, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    """场景级「背景图模式」覆盖(inherit|pano|world;白模开启项目的分镜背景图参考来源:全景图重投影 / 世界模型截图,2026-09-22)。"""
    return await core.api_scene_plate_mode(project, sid, body)


@api.get("/projects/{project}/scenes/{sid}/world", tags=["artifacts"])
async def scene_world_status(project: str, sid: str) -> dict[str, Any]:
    return await core.api_scene_world_status(project, sid)


@api.get("/projects/{project}/artifacts/{artifact_path:path}", tags=["artifacts"])
async def artifact(project: str, artifact_path: str) -> FileResponse:
    base = core.PROJECTS_DIR / core.safe_slug(project)
    path = (base / artifact_path).resolve()
    try:
        path.relative_to(base.resolve())
    except ValueError as exc:
        raise HTTPException(400, "invalid artifact path") from exc
    if not path.is_file():
        raise HTTPException(404, "artifact not found")
    return FileResponse(path)


@api.get("/sfx-library/{sfx_path:path}", tags=["artifacts"])
async def sfx_library_file(sfx_path: str) -> FileResponse:
    """data/sfx/ 音效素材库文件(后期处理页音效点位随播用;只放音频)。"""
    base = (core.DATA_DIR / "sfx").resolve()
    path = (base / sfx_path).resolve()
    try:
        path.relative_to(base)
    except ValueError as exc:
        raise HTTPException(400, "invalid sfx path") from exc
    if not path.is_file() or path.suffix.lower() not in core.AUDIO_EXTS:
        raise HTTPException(404, "sfx not found")
    return FileResponse(path)


@api.get("/agents", tags=["agents"])
async def agents(refresh: bool = False) -> list[dict[str, Any]]:
    return await core.api_agents(refresh)


@api.get("/plugins", tags=["plugins"])
async def plugins() -> list[dict[str, Any]]:
    return await core.api_plugins()


@api.post("/plugins", tags=["plugins"])
async def install_plugin(request: Request) -> dict[str, Any]:
    return await core.api_plugins_upload(await request.body())


@api.post("/plugins/{name}", tags=["plugins"])
async def update_plugin(name: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_plugins_toggle(body)


@api.post("/plugins/{name}/delete", tags=["plugins"])
async def delete_plugin(name: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_plugins_delete(body)


@api.get("/agents/models", tags=["agents"])
async def agent_models() -> dict[str, Any]:
    return await core.api_agentmodels()


@api.post("/agents/models", tags=["agents"])
async def set_agent_model(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_agentmodels_set(body)


@api.get("/agents/{agent:path}/soul", tags=["agents"])
async def agent_soul(agent: str) -> dict[str, Any]:
    return await core.api_soul(agent)


@api.get("/projects/{project}/agents/{agent:path}/messages", tags=["runs"])
async def history(project: str, agent: str, limit: int = 200, offset: int = 0) -> list[dict[str, Any]]:
    return await core.api_history(agent, project, limit, offset)


@api.get("/projects/{project}/studio/archives", tags=["runs"])
async def studio_archives(project: str) -> list[dict[str, Any]]:
    return await core.api_studio_archives(project)


@api.get("/projects/{project}/studio/handoff", tags=["runs"])
async def studio_handoff(project: str, lang: str = "zh") -> JSONResponse:
    return JSONResponse(await core.api_studio_handoff(project, lang), headers={"Cache-Control": "no-store"})


@api.get("/projects/{project}/studio/external", tags=["runs"])
async def external_progress(project: str) -> JSONResponse:
    base = core._proj_base(core.require_project_slug(project))
    snapshot = await asyncio.to_thread(harness.snapshot, core.RUNTIME_DIR, base)
    return JSONResponse(snapshot, headers={"Cache-Control": "no-store"})


@api.get("/projects/{project}/studio/tasks", tags=["runs"])
async def studio_tasks(project: str) -> dict[str, Any]:
    return await core.api_studio_tasks(project)


@api.get("/runs", tags=["runs"])
async def runs() -> list[dict[str, Any]]:
    return await core.api_runs()


@api.get("/projects/{project}/revisions", tags=["runs"])
async def revisions(project: str, limit: int = 100) -> list[dict[str, Any]]:
    """项目主创完成的修改记录,最新在前(runs/revisions/*.json)。"""
    return await core.api_revisions(project, limit)


@api.post("/runs", tags=["runs"])
async def create_run(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_chat(body)


@api.post("/runs/steer", tags=["runs"])
async def steer_run(body: dict[str, Any]) -> dict[str, Any]:
    """控制台 Ctrl+Enter 插话:追加进该 Agent 正在执行的任务(引擎不支持时并进排队单或照常新建)。"""
    return await core.api_steer(body)


@api.get("/runs/{run_id}", tags=["runs"])
async def run(run_id: str) -> dict[str, Any]:
    return await core.api_run(run_id)


@api.post("/runs/{run_id}/progress", tags=["runs"])
async def run_progress(run_id: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_run_progress(run_id, body)


@api.post("/runs/cancel", tags=["runs"])
async def cancel_runs() -> dict[str, Any]:
    return await core.api_stop_all()


@api.post("/runs/{run_id}/cancel", tags=["runs"])
async def cancel_run(run_id: str) -> dict[str, Any]:
    return await core.api_stop_run(run_id)


@api.get("/approvals", tags=["approvals"])
async def approvals() -> list[dict[str, Any]]:
    return await core.api_confirms()


@api.post("/approvals", tags=["approvals"])
async def create_approval(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_confirm_create(body)


@api.get("/approvals/{approval_id}", tags=["approvals"])
async def approval(approval_id: str) -> dict[str, Any]:
    return await core.api_confirm_get(approval_id)


@api.post("/approvals/{approval_id}/answer", tags=["approvals"])
async def answer_approval(approval_id: str, body: ApprovalAnswer) -> dict[str, Any]:
    return await core.api_confirm_answer(approval_id, _body(body))


@api.get("/config/generation", tags=["configuration"])
async def generation_config() -> dict[str, Any]:
    return await core.api_genconfig_get()


@api.get("/config/global-model", tags=["configuration"])
async def global_model() -> dict[str, Any]:
    return await core.api_globalmodel_get()


@api.post("/config/global-model", tags=["configuration"])
async def set_global_model(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_globalmodel_set(body)


@api.get("/config/video-model", tags=["configuration"])
async def video_model() -> dict[str, Any]:
    return await core.api_video_model_get()


@api.get("/config/sketch-model", tags=["configuration"])
async def sketch_model() -> dict[str, Any]:
    """故事板页顶部单独选的草图图像渠道/模型(空=跟随全局图像渠道)+ 各图像渠道配置状态。"""
    return await core.api_sketch_model_get()


@api.post("/config/sketch-model", tags=["configuration"])
async def set_sketch_model(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_sketch_model_set(body)


@api.get("/config/image-model/{kind}", tags=["configuration"])
async def image_model(kind: str) -> dict[str, Any]:
    """预览页按类别单独选的图像渠道/模型(kind: sketch|scenes|panos|characters|creatures|props;空=跟随全局;panos=场景预览页「全景模型」)+ 各图像渠道配置状态。"""
    return await core.api_image_model_get(kind)


@api.post("/config/image-model/{kind}", tags=["configuration"])
async def set_image_model(kind: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_image_model_set(kind, body)


@api.get("/config/ui-prefs", tags=["configuration"])
async def ui_prefs() -> dict[str, Any]:
    return await core.api_uiprefs_get()


@api.post("/config/ui-prefs", tags=["configuration"])
async def set_ui_prefs(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_uiprefs_set(body)


@api.post("/config/generation", tags=["configuration"])
async def set_generation_config(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_genconfig_set(body)


@api.get("/engines/{engine}/availability", tags=["configuration"])
async def engine_availability(engine: str, request: Request) -> dict[str, Any]:
    out = await core.api_enginecheck(engine)
    out["local_backend"] = _is_local_request(request)   # 一键安装 / 登录只对本机开放
    return out


@api.post("/engines/{engine}/install", tags=["configuration"])
async def engine_install(engine: str, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    """一键安装执行引擎 CLI(官方安装脚本;mode=terminal 改为弹出终端运行)。仅本机。"""
    _require_local(request)
    return await core.api_engine_install(engine, body)


@api.get("/engines/{engine}/install", tags=["configuration"])
async def engine_install_status(engine: str) -> dict[str, Any]:
    return await core.api_engine_install_status(engine)


@api.post("/engines/{engine}/login", tags=["configuration"])
async def engine_login(engine: str, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    """弹出终端运行执行引擎 CLI 自己的登录命令。仅本机。"""
    _require_local(request)
    return await core.api_engine_login(engine)


@api.get("/engines/{engine}/version", tags=["configuration"])
async def engine_version_check(engine: str, request: Request, refresh: bool = False) -> dict[str, Any]:
    """执行引擎 CLI 本机版本 vs 官方最新版本(最新版本缓存 6 小时,refresh=true 重查)。"""
    out = await core.api_engine_version(engine, refresh)
    out["local_backend"] = _is_local_request(request)   # 一键更新只对本机开放
    return out


@api.post("/engines/{engine}/update", tags=["configuration"])
async def engine_update(engine: str, request: Request, body: dict[str, Any]) -> dict[str, Any]:
    """一键更新执行引擎 CLI(该 CLI 自带的更新命令;mode=terminal 改为弹出终端运行)。仅本机。"""
    _require_local(request)
    return await core.api_engine_update(engine, body)


@api.get("/engines/{engine}/update", tags=["configuration"])
async def engine_update_status(engine: str) -> dict[str, Any]:
    return await core.api_engine_update_status(engine)


@api.get("/engines/pi/models", tags=["configuration"])
async def pi_models(refresh: bool = False) -> dict[str, Any]:
    return await core.api_pi_models(refresh)


@api.get("/engines/codex/models", tags=["configuration"])
async def codex_models(refresh: bool = False) -> dict[str, Any]:
    return await core.api_codex_models(refresh)


@api.get("/engines/kimi/models", tags=["configuration"])
async def kimi_models(refresh: bool = False) -> dict[str, Any]:
    return await core.api_kimi_models(refresh)


@api.get("/engines/opencode/models", tags=["configuration"])
async def opencode_models(refresh: bool = False) -> dict[str, Any]:
    return await core.api_opencode_models(refresh)


@api.get("/engines/grok/models", tags=["configuration"])
async def grok_models(refresh: bool = False) -> dict[str, Any]:
    return await core.api_grok_models(refresh)


@api.get("/engines/antigravity/models", tags=["configuration"])
async def antigravity_models(refresh: bool = False) -> dict[str, Any]:
    return await core.api_antigravity_models(refresh)


@api.get("/providers/openrouter/models", tags=["providers"])
async def openrouter_models(modality: str = "image", refresh: bool = False) -> dict[str, Any]:
    return await core.api_openrouter_models(modality, refresh)


@api.get("/providers/agentics/models", include_in_schema=False)
@api.get("/providers/videoagents/models", tags=["providers"])
async def videoagents_models(modality: str = "image", refresh: bool = False) -> dict[str, Any]:
    return await core.api_videoagents_models(modality, refresh)


@api.post("/providers/openrouter/test", tags=["providers"])
async def test_openrouter(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_test_openrouter(body.model_dump())


@api.post("/providers/comfyui/test", tags=["providers"])
async def test_comfyui(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_test_comfyui(body.model_dump())


@api.post("/providers/digital-human/test", tags=["providers"])
async def test_digital_human(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_test_digitalhuman(body.model_dump())


@api.post("/providers/worldlabs/test", tags=["providers"])
async def test_worldlabs(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_test_worldlabs(body.model_dump())


@api.post("/providers/hunyuan/test", tags=["providers"])
async def test_hunyuan(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_test_hunyuan(body.model_dump())


@api.post("/providers/tripo/test", tags=["providers"])
async def test_tripo(body: ProviderProbe) -> dict[str, Any]:
    """3D 模型 › Tripo:{site: ai|cn, api_key} → 余额(credits)。"""
    return await core.api_test_tripo(body.model_dump())


@api.post("/providers/tencent3d/test", tags=["providers"])
async def test_tencent3d(body: ProviderProbe) -> dict[str, Any]:
    """3D 模型 › 腾讯云:{site: cn|intl, api_key} → Key 能否通过 TokenHub 鉴权(不建任务)。"""
    return await core.api_test_tencent3d(body.model_dump())


@api.post("/providers/hunyuan3d/test", tags=["providers"])
async def test_hunyuan3d(body: ProviderProbe) -> dict[str, Any]:
    """3D 模型 › 本地 Hunyuan3D:{base_url} → 核对 Hunyuan3D-2 api_server 接口。"""
    return await core.api_test_hunyuan3d(body.model_dump())


@api.post("/providers/runninghub/workflow", tags=["providers"])
async def rh_workflow_verify(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_rh_workflow_verify(body.model_dump())


@api.get("/comfy/workflows", tags=["providers"])
async def comfy_workflows() -> dict[str, Any]:
    return await core.api_comfy_workflows()


@api.get("/comfy/workflows/doc", tags=["providers"])
async def comfy_workflow_doc(name: str) -> dict[str, Any]:
    return await core.api_comfy_workflow_doc(name)


@api.get("/providers/deepagents/models", include_in_schema=False)
@api.get("/providers/videoagents/endpoint-models", tags=["providers"])
async def videoagents_endpoint_models(provider: str = "") -> dict[str, Any]:
    return await core.api_videoagents_endpoint_models(provider)


@api.post("/providers/deepagents/test", include_in_schema=False)
@api.post("/providers/videoagents/test", tags=["providers"])
async def test_videoagents(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_test_videoagents(body.model_dump())


@api.post("/providers/moderation/test", tags=["providers"])
async def test_moderation(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_test_moderation(body.model_dump())


@api.post("/providers/elevenlabs/voices", tags=["providers"])
async def elevenlabs_voices(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_elevenlabs_voices(body.model_dump())


@api.post("/providers/elevenlabs/voices/add", tags=["providers"])
async def add_elevenlabs_voice(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_elevenlabs_voice_add(body.model_dump())


@api.post("/providers/volcengine/speakers", tags=["providers"])
async def volcengine_speakers(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_volc_speakers(body.model_dump())


@api.post("/avatar-assets/list", tags=["avatar-assets"])
async def avatar_assets_list(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_avatar_list(body)


@api.post("/avatar-assets/delete", tags=["avatar-assets"])
async def avatar_assets_delete(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_avatar_delete(body)


@api.post("/avatar-assets/clear", tags=["avatar-assets"])
async def avatar_assets_clear(body: dict[str, Any]) -> dict[str, Any]:
    """清空虚拟人像库全部素材(不可恢复)。"""
    return await core.api_avatar_clear(body)


@api.post("/avatar-assets/upload", tags=["avatar-assets"])
async def avatar_assets_upload(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_avatar_upload(body)


@api.post("/avatar-assets/status", tags=["avatar-assets"])
async def avatar_assets_status(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_avatar_status(body)


@api.get("/avatar-assets/ready", tags=["avatar-assets"])
async def avatar_assets_ready() -> dict[str, Any]:
    """入库前置自检:对象存储配置 + 存储 SDK 可导入(方舟 CreateAsset 只收公网 URL)。"""
    return await core.api_avatar_ready()


@api.get("/providers/rhapi/models", tags=["providers"])
async def rhapi_models(site: str = "ai", kind: str = "video", refresh: bool = False) -> dict[str, Any]:
    return await core.api_rhapi_models(site, kind, refresh)


@api.get("/providers/fal/models", tags=["providers"])
async def fal_models(kind: str = "video", q: str = "", refresh: bool = False) -> dict[str, Any]:
    return await core.api_fal_models(kind, q, refresh)


@api.post("/providers/openverse/search", tags=["providers"])
async def openverse_search(body: dict[str, Any]) -> dict[str, Any]:
    """音效 › Openverse 标签页「搜索测试」:{q, license?, source?, client_id?, client_secret?},缺项用已保存的配置。"""
    return await core.api_openverse_search(body)


@api.get("/stock/providers", tags=["providers"])
async def stock_providers() -> dict[str, Any]:
    """参考文件页「🔎 图库」的图源:Openverse 免 Key;Pexels / Pixabay 有 Key 才可用。"""
    return await core.api_stock_providers()


@api.post("/stock/test", tags=["providers"])
async def stock_test(body: dict[str, Any]) -> dict[str, Any]:
    """「存储与图库」页图库 Key 测试:{provider: pexels|pixabay, api_key?} → {ok, total}(真搜一次,不缓存)。"""
    return await core.api_stock_test(body)


@api.post("/stock/search", tags=["providers"])
async def stock_search(body: dict[str, Any]) -> dict[str, Any]:
    """{provider, q, page?, orientation?, kind?} → 一页图片(服务端代理,结果缓存 24 小时)。"""
    return await core.api_stock_search(body)


@api.post("/stock/translate", tags=["providers"])
async def stock_translate(body: dict[str, Any]) -> dict[str, Any]:
    """{text} → 英文检索关键词(VideoAgents 引擎当前文本模型,每次调用计费按该渠道)。"""
    return await core.api_stock_translate(body)


@api.get("/projects/{project}/motion3d", tags=["artifacts"])
async def motion3d_preview(project: str) -> dict[str, Any]:
    from modules import motion3d
    base = core._proj_base(project)
    if core.project_type_of(project) != "3d-motion":
        raise core.ServiceError(400, "Not a 3D Motion project")
    info = await asyncio.to_thread(motion3d.preview, base)
    info["gates"] = {c["gate_id"]: c["id"] for c in core.CONFIRMS.values()
                     if c.get("kind") == "sign" and c.get("answer") is None
                     and core._approval_project(c) == project and c.get("gate_id") in motion3d.GATES}
    return info


# ---- 动效短片(code-video,2026-10-20;services/runtime/codevideo_api.py)----
@api.get("/codevideo/packs", tags=["providers"])
async def codevideo_packs() -> dict[str, Any]:
    """「生成模型」页代码作曲 / 代码音效:采样库与 HDRI 包状态(含下载进度)。"""
    return await asyncio.to_thread(codevideo_api.packs_status)


@api.post("/codevideo/packs/{name}/fetch", tags=["providers"])
async def codevideo_pack_fetch(name: str) -> dict[str, Any]:
    """后台下载一个包(lemo-opuscar release,sha256 校验);完成发 SSE codevideo_pack。"""
    return codevideo_api.packs_fetch(name)


@api.delete("/codevideo/packs/{name}", tags=["providers"])
async def codevideo_pack_remove(name: str) -> dict[str, Any]:
    return await asyncio.to_thread(codevideo_api.packs_remove, name)


@api.post("/codevideo/audio-demo/{kind}", tags=["providers"])
async def codevideo_audio_demo(kind: str) -> dict[str, Any]:
    """代码作曲 / 代码音效「试听」:跑内置示范脚本(与 Agent 写的脚本同一条链路),返回音频地址。"""
    return await asyncio.to_thread(codevideo_api.audio_demo, kind)


@api.get("/codevideo/audio-demo/{kind}.wav", tags=["providers"])
async def codevideo_audio_demo_file(kind: str):
    return FileResponse(codevideo_api.audio_demo_file(kind), media_type="audio/wav")


@api.get("/projects/{project}/codevideo", tags=["artifacts"])
async def codevideo_preview(project: str) -> dict[str, Any]:
    """「🖥️ 代码预览」页:时间轴、各段渲染新鲜度、混音 / 成片、注释、后台渲染任务。"""
    return await asyncio.to_thread(codevideo_api.preview_info, project)


@api.post("/projects/{project}/codevideo/render", tags=["artifacts"])
async def codevideo_render(project: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """后台按段渲染:{sections?:[段 id], force?};不带 sections = 只渲过期段。完成发 SSE codevideo_render。"""
    return await asyncio.to_thread(codevideo_api.render_start, project, body or {})


@api.post("/projects/{project}/codevideo/render/cancel", tags=["artifacts"])
async def codevideo_render_cancel(project: str) -> dict[str, Any]:
    return codevideo_api.render_cancel(project)


@api.post("/projects/{project}/codevideo/notes", tags=["artifacts"])
async def codevideo_note(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """代码预览页「🗒 注释」:{id?, t, text}(无 id 新增;空 text 删除)→ codevideo/notes.json。"""
    return await asyncio.to_thread(codevideo_api.note_set, project, body)


@api.post("/projects/{project}/codevideo/notes/submit", tags=["artifacts"])
async def codevideo_notes_submit(project: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """代码预览页「📨 提交注释」:全部注释一张修改单发主创(kind=codevideo),派单成功后清空。"""
    return await codevideo_api.notes_submit(project, body or {})


@api.post("/providers/minimax/voices", tags=["providers"])
async def minimax_voices(body: ProviderProbe) -> dict[str, Any]:
    return await core.api_minimax_voices(body.model_dump())


@api.get("/resources", tags=["resources"])
async def resources(fresh: bool = False) -> dict[str, Any]:
    return await core.api_resources(fresh)


@api.get("/resources/usage", tags=["resources"])
async def usage() -> dict[str, Any]:
    return await core.api_usage()


@api.get("/resources/config", tags=["resources"])
async def resource_config() -> dict[str, Any]:
    return await core.api_resources_config_get()


@api.post("/resources/config", tags=["resources"])
async def set_resource_config(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_resources_config_set(body)


@api.get("/watchdog/policy", tags=["automation"])
async def watchdog_policy() -> dict[str, Any]:
    return await core.api_watchdog_threshold_get()


@api.post("/watchdog/policy", tags=["automation"])
async def set_watchdog_policy(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_watchdog_threshold_set(body)


@api.get("/config/agent-advanced", tags=["automation"])
async def agent_advanced_get() -> dict[str, Any]:
    return await core.api_agent_advanced_get()


@api.post("/config/agent-advanced", tags=["automation"])
async def agent_advanced_set(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_agent_advanced_set(body)


@api.get("/config/skills", tags=["automation"])
async def skills_get(refresh: bool = False) -> dict[str, Any]:
    return await core.api_skills_get(refresh)


@api.get("/config/skills/text", tags=["automation"])
async def skills_text(id: str) -> dict[str, Any]:
    return await core.api_skills_text(id)


@api.post("/config/skills", tags=["automation"])
async def skills_set(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_skills_set(body)


@api.post("/config/skills/upload", tags=["automation"])
async def skills_upload(request: Request, agent: str, filename: str = "") -> dict[str, Any]:
    return await core.api_skills_upload(agent, await request.body(), filename)


@api.delete("/config/skills", tags=["automation"])
async def skills_delete(id: str) -> dict[str, Any]:
    return await core.api_skills_delete(id)


@api.get("/config/agent-tools", tags=["automation"])
async def agent_tools_get() -> dict[str, Any]:
    return await core.api_agent_tools_get()


@api.post("/config/agent-tools", tags=["automation"])
async def agent_tools_set(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_agent_tools_set(body)


@api.get("/config/agent-tools/source", tags=["automation"])
async def agent_tools_source(id: str) -> dict[str, Any]:
    return await core.api_agent_tools_source(id)


@api.delete("/config/agent-tools", tags=["automation"])
async def agent_tools_delete(id: str) -> dict[str, Any]:
    return await core.api_agent_tools_delete(id)


@api.get("/config/concurrency", tags=["automation"])
async def agent_concurrency() -> dict[str, Any]:
    return await core.api_agent_concurrency_get()


@api.post("/config/concurrency", tags=["automation"])
async def set_agent_concurrency(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_agent_concurrency_set(body)


@api.get("/config/agent-memory", tags=["automation"])
async def agent_memory() -> dict[str, Any]:
    return await core.api_agent_memory_get()


@api.post("/config/agent-memory", tags=["automation"])
async def set_agent_memory(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_agent_memory_set(body)


@api.get("/config/nsfw", tags=["nsfw"])
async def nsfw_get() -> dict[str, Any]:
    return await core.api_nsfw_get()


@api.post("/config/nsfw", tags=["nsfw"])
async def nsfw_set(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_nsfw_set(body)


@api.get("/voice-input", tags=["voice-input"])
async def voice_input_get() -> dict[str, Any]:
    return await core.api_voice_input_get()


@api.post("/config/voice-input", tags=["voice-input"])
async def voice_input_set(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_voice_input_set(body)


@api.post("/voice-input/download", tags=["voice-input"])
async def voice_input_download(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_voice_input_download(body)


@api.post("/voice-input/transcribe", tags=["voice-input"])
async def voice_input_transcribe(request: Request, lang: str = "") -> dict[str, Any]:
    return await core.api_voice_input_transcribe(
        await request.body(), request.headers.get("content-type", ""), lang)


@api.get("/config/diagnostics", tags=["diagnostics"])
async def get_diagnostics_flags() -> dict[str, Any]:
    return await core.api_diagnostics_flags()


@api.post("/config/diagnostics", tags=["diagnostics"])
async def set_diagnostics(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_diagnostics_set(body)


@api.get("/issue-feedback", tags=["diagnostics"])
async def issue_feedback_list() -> dict[str, Any]:
    return await core.api_issue_feedback_get()


@api.get("/issue-feedback/{issue_id}/body", tags=["diagnostics"])
async def issue_feedback_body(issue_id: str) -> dict[str, Any]:
    return await core.api_issue_feedback_body(issue_id)


@api.post("/issue-feedback/{issue_id}/submitted", tags=["diagnostics"])
async def issue_feedback_submitted(issue_id: str) -> dict[str, Any]:
    return await core.api_issue_feedback_submitted(issue_id)


@api.post("/issue-feedback/publish", tags=["diagnostics"])
async def issue_feedback_publish() -> dict[str, Any]:
    return await core.api_issue_feedback_publish()


@api.get("/network/proxy", tags=["network"])
async def network_proxy() -> dict[str, Any]:
    return await asyncio.to_thread(netcheck.api_proxy)


@api.post("/network/probe", tags=["network"])
async def network_probe(body: dict[str, Any]) -> dict[str, Any]:
    return await asyncio.to_thread(netcheck.api_probe, body)


@api.post("/network/ip", tags=["network"])
async def network_ip(body: dict[str, Any]) -> dict[str, Any]:
    return await asyncio.to_thread(netcheck.api_ip, body)


@api.get("/projects/{project}/watchdog", tags=["automation"])
async def watchdog(project: str) -> dict[str, Any]:
    return await core.api_watchdog_get(project)


@api.post("/projects/{project}/watchdog", tags=["automation"])
async def set_watchdog(project: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_watchdog_set(body)


@api.get("/projects/{project}/full-auto", tags=["automation"])
async def full_auto(project: str) -> dict[str, Any]:
    """全自动模式(工作流预览页勾选,按项目,默认关)。"""
    return await core.api_full_auto_get(project)


@api.post("/projects/{project}/full-auto", tags=["automation"])
async def set_full_auto(project: str, body: dict[str, Any]) -> dict[str, Any]:
    """{enabled}:开启后签字卡由宿主代签、确认卡按默认项代答,Agent 按保证出片的标准自行决定各项选择。"""
    return await core.api_full_auto_set(project, body or {})


@api.post("/draw-sessions", tags=["storyboard"])
async def draw_session(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_draw_session(body)


@api.get("/draw-sessions/{token}", tags=["storyboard"])
async def draw_info(token: str) -> dict[str, Any]:
    return await core.api_draw_info(token)


@api.post("/draw-sessions/{token}", tags=["storyboard"])
async def submit_draw(token: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_draw_submit(token, body)


@api.get("/storyboard/sketchgen", tags=["storyboard"])
async def sketchgen_status(project: str = "", ep: str = "", grp: str = "") -> dict[str, Any]:
    return await core.api_sketchgen_status(project, ep, grp)


@api.post("/storyboard/notes", tags=["storyboard"])
async def storyboard_note(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_grpnote_set(body)


@api.post("/storyboard/notes/submit", tags=["storyboard"])
async def storyboard_notes_submit(body: dict[str, Any]) -> dict[str, Any]:
    """分镜预览页「📨 提交注释」(2026-09-26):{project, ep, rerun_downstream?} 本集全部组注释一次性发主创,派单成功后逐组清空。"""
    return await core.api_grpnotes_submit(body)


@api.post("/storyboard/prompt", tags=["storyboard"])
async def storyboard_prompt(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_grpprompt_set(body)


@api.post("/storyboard/refs", tags=["storyboard"])
async def storyboard_ref(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_grpref_add(body)


@api.post("/storyboard/refs/delete", tags=["storyboard"])
async def storyboard_ref_delete(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_grpref_delete(body)


@api.post("/storyboard/refs/upload", tags=["storyboard"])
async def storyboard_ref_upload(
    request: Request,
    project: str = "",
    ep: str = "",
    grp: str = "",
    filename: str = "",
) -> dict[str, Any]:
    data = await request.body()
    return await core.api_grpref_upload(data, project, ep, grp, filename)


@api.get("/projects/{project}/storyboard/{ep}/plates/{shot_id}/candidates", tags=["storyboard"])
async def storyboard_plate_candidates(project: str, ep: str, shot_id: str, role: str = "start") -> dict[str, Any]:
    """分镜预览「🔁 换图」:本镜所在场景背景图库全部图 + 本镜当前起点/终点所用 key(2026-09-23);
    role 给定时按该角色机位标出「同向镜在用」的推荐并排在前面(2026-11-07)。"""
    return _artifact_urls(await core.api_shot_plate_candidates(project, ep, shot_id, role), project)


@api.post("/projects/{project}/storyboard/{ep}/plates/{shot_id}/swap", tags=["storyboard"])
async def storyboard_plate_swap(project: str, ep: str, shot_id: str, body: dict[str, Any]) -> dict[str, Any]:
    """分镜预览「🔁 换图」:{role: start|end, key} → 本镜该角色背景图改指向库里这张图,并 sync 本组 prompt refs。"""
    return _artifact_urls(await core.api_shot_plate_swap(project, ep, shot_id, body), project)


@api.get("/projects/{project}/storyboard/{ep}/{grp}/vrefs", tags=["storyboard"])
async def storyboard_vrefs_get(project: str, ep: str, grp: str) -> dict[str, Any]:
    """本组参考视频清单(video_refs + 实测时长 + 本组生效模型上限;分镜预览「🎬 视频」弹窗)。"""
    return _artifact_urls(await core.api_grpvref_list(project, ep, grp), project)


@api.post("/storyboard/vrefs/upload", tags=["storyboard"])
async def storyboard_vref_upload(
    request: Request,
    project: str = "",
    ep: str = "",
    grp: str = "",
    filename: str = "",
) -> dict[str, Any]:
    data = await request.body()
    return _artifact_urls(await core.api_grpvref_upload(data, project, ep, grp, filename), project)


@api.post("/storyboard/vrefs/delete", tags=["storyboard"])
async def storyboard_vref_delete(body: dict[str, Any]) -> dict[str, Any]:
    return _artifact_urls(await core.api_grpvref_delete(body), str(body.get("project") or ""))


@api.get("/projects/{project}/storyboard/{ep}/settings", tags=["storyboard"])
async def storyboard_episode_settings_get(project: str, ep: str) -> dict[str, Any]:
    """集级视频模型覆盖(分镜预览顶部下拉;默认跟随全局,组级覆盖仍优先)。"""
    return await core.api_epsettings_get(project, ep)


@api.post("/projects/{project}/storyboard/{ep}/settings", tags=["storyboard"])
async def storyboard_episode_settings_set(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_epsettings_set({**(body or {}), "project": project, "ep": ep})


@api.get("/projects/{project}/transitions/{ep}", tags=["storyboard"])
async def transitions_get(project: str, ep: str) -> dict[str, Any]:
    """过场设计载荷(分镜预览页过场卡,2026-09-24):逐边界诊断/设计/候选/状态/预览 + 汇总 + 生效模式。"""
    return _artifact_urls(await core.api_transitions_get(project, ep), project)


@api.post("/projects/{project}/transitions/{ep}/mode", tags=["storyboard"])
async def transitions_mode(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    return _artifact_urls(await core.api_transitions_mode(project, ep, body), project)


@api.post("/projects/{project}/transitions/{ep}/propose", tags=["storyboard"])
async def transitions_propose(project: str, ep: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    return _artifact_urls(await core.api_transitions_propose(project, ep, body or {}), project)


@api.post("/projects/{project}/transitions/{ep}/close", tags=["storyboard"])
async def transitions_close(project: str, ep: str, body: dict[str, Any]) -> dict[str, Any]:
    """集尾收束(2026-09-25):集级覆盖 shot_list 顶层 episode_close(mode=project 跟随项目设置 / custom 写入)。"""
    return _artifact_urls(await core.api_transitions_close(project, ep, body or {}), project)


@api.post("/projects/{project}/transitions/{ep}/{bid}/decide", tags=["storyboard"])
async def transitions_decide(project: str, ep: str, bid: str, body: dict[str, Any]) -> dict[str, Any]:
    return _artifact_urls(await core.api_transitions_decide(project, ep, bid, body), project)


@api.post("/projects/{project}/transitions/{ep}/{bid}/preview", tags=["storyboard"])
async def transitions_preview(project: str, ep: str, bid: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    return _artifact_urls(await core.api_transitions_preview(project, ep, bid, body or {}), project)


@api.get("/projects/{project}/storyboard/{ep}/{grp}/settings", tags=["storyboard"])
async def storyboard_group_settings_get(project: str, ep: str, grp: str) -> dict[str, Any]:
    """组级视频模型/提示词技能覆盖(分镜预览「🎛 模型」弹窗)。"""
    return await core.api_grpsettings_get(project, ep, grp)


@api.post("/projects/{project}/storyboard/{ep}/{grp}/settings", tags=["storyboard"])
async def storyboard_group_settings_set(project: str, ep: str, grp: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_grpsettings_set({**(body or {}), "project": project, "ep": ep, "grp": grp})


@api.get("/projects/{project}/storyboard/{ep}/{grp}/sketches", tags=["storyboard"])
async def sketches(project: str, ep: str, grp: str) -> list[dict[str, Any]]:
    return await core.api_sketches(project, ep, grp)


@api.delete("/projects/{project}/storyboard/{ep}/{grp}/sketches/{name}", tags=["storyboard"])
async def delete_sketch(project: str, ep: str, grp: str, name: str) -> dict[str, Any]:
    return await core.api_sketch_delete(project, ep, grp, name)


@api.get("/wechat/status", tags=["wechat"])
async def wechat_status() -> dict[str, Any]:
    return await wechat.api_wechat_status()


@api.post("/wechat/bind", tags=["wechat"])
async def wechat_bind(body: dict[str, Any]) -> dict[str, Any]:
    return await wechat.api_wechat_bind_start()


@api.get("/wechat/bind", tags=["wechat"])
async def wechat_bind_poll(qrcode: str = "") -> dict[str, Any]:
    return await wechat.api_wechat_bind_poll(qrcode)


@api.post("/wechat/unbind", tags=["wechat"])
async def wechat_unbind(body: dict[str, Any]) -> dict[str, Any]:
    return await wechat.api_wechat_unbind()


@api.get("/feishu/status", tags=["feishu"])
async def feishu_status() -> dict[str, Any]:
    return await feishu.api_feishu_status()


@api.post("/feishu/bind", tags=["feishu"])
async def feishu_bind(body: dict[str, Any]) -> dict[str, Any]:
    return await feishu.api_feishu_bind(body)


@api.post("/feishu/unbind", tags=["feishu"])
async def feishu_unbind(body: dict[str, Any]) -> dict[str, Any]:
    return await feishu.api_feishu_unbind()


@api.post("/feishu/settings", tags=["feishu"])
async def feishu_settings(body: dict[str, Any]) -> dict[str, Any]:
    return await feishu.api_feishu_settings(body)


@api.get("/whatsapp/status", tags=["whatsapp"])
async def whatsapp_status() -> dict[str, Any]:
    return await whatsapp.api_whatsapp_status()


@api.post("/whatsapp/bind", tags=["whatsapp"])
async def whatsapp_bind(body: dict[str, Any]) -> dict[str, Any]:
    return await whatsapp.api_whatsapp_bind()


@api.post("/whatsapp/unbind", tags=["whatsapp"])
async def whatsapp_unbind(body: dict[str, Any]) -> dict[str, Any]:
    return await whatsapp.api_whatsapp_unbind()


@api.get("/events", tags=["events"])
async def events() -> StreamingResponse:
    queue = core.HUB.subscribe()
    shutdown = _shutdown_event or asyncio.Event()

    async def stream():
        try:
            yield 'data: {"type":"hello"}\n\n'
            while not shutdown.is_set():
                event_task = asyncio.create_task(queue.get())
                stop_task = asyncio.create_task(shutdown.wait())
                waiters = {event_task, stop_task}
                try:
                    done, _ = await asyncio.wait(
                        waiters, timeout=15,
                        return_when=asyncio.FIRST_COMPLETED,
                    )
                finally:
                    pending = {task for task in waiters if not task.done()}
                    for task in pending:
                        task.cancel()
                    if pending:
                        await asyncio.gather(*pending, return_exceptions=True)
                if stop_task in done:
                    break
                if event_task in done:
                    event = event_task.result()
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                else:
                    yield ": ping\n\n"
        finally:
            core.HUB.unsubscribe(queue)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------------- 素材库(设置→高级→素材库;data/footage/<name>/) ----------------

@api.get("/footage/projects", tags=["footage"])
async def footage_list() -> dict[str, Any]:
    return await core.api_footage_list()


@api.post("/footage/projects", tags=["footage"])
async def footage_create(body: dict[str, Any] | None = None) -> dict[str, Any]:
    return await core.api_footage_create(body or {})


@api.get("/footage/projects/{name}", tags=["footage"])
async def footage_get(name: str) -> dict[str, Any]:
    return await core.api_footage_get(name)


@api.delete("/footage/projects/{name}", tags=["footage"])
async def footage_delete(name: str) -> dict[str, Any]:
    return await core.api_footage_delete(name)


@api.post("/footage/projects/{name}/upload", tags=["footage"])
async def footage_upload(
    name: str, request: Request, upload_id: str = "", index: int = 0, total: int = 1,
    filename: str = "video.mp4",
) -> dict[str, Any]:
    """分块上传:请求体即分块原始字节(与参考文件上传同款,避免 multipart 依赖)。"""
    data = await request.body()
    return await core.api_footage_upload(name, data, upload_id, index, total, filename)


@api.post("/footage/projects/{name}/settings", tags=["footage"])
async def footage_settings_set(name: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_footage_settings_set(name, body)


@api.post("/footage/projects/{name}/download", tags=["footage"])
async def footage_download(name: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_footage_download(name, body)


@api.post("/footage/projects/{name}/reprocess", tags=["footage"])
async def footage_reprocess(name: str) -> dict[str, Any]:
    return await core.api_footage_reprocess(name)


@api.post("/footage/projects/{name}/transcribe", tags=["footage"])
async def footage_transcribe(name: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    return await core.api_footage_retranscribe(name, body or {})


@api.post("/footage/projects/{name}/cancel", tags=["footage"])
async def footage_cancel(name: str) -> dict[str, Any]:
    return await core.api_footage_cancel(name)


@api.post("/footage/projects/{name}/analyze-all", tags=["footage"])
async def footage_analyze_all(name: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    return await core.api_footage_analyze_all(name, body or {})


@api.post("/footage/projects/{name}/clips/{clip_id}", tags=["footage"])
async def footage_clip_update(name: str, clip_id: str, body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_footage_clip_update(name, clip_id, body)


@api.delete("/footage/projects/{name}/clips/{clip_id}", tags=["footage"])
async def footage_clip_delete(name: str, clip_id: str) -> dict[str, Any]:
    return await core.api_footage_clip_delete(name, clip_id)


@api.post("/footage/projects/{name}/clips/{clip_id}/analyze", tags=["footage"])
async def footage_clip_analyze(name: str, clip_id: str) -> dict[str, Any]:
    return await core.api_footage_clip_analyze(name, clip_id)


@api.get("/footage/projects/{name}/files/{file_path:path}", tags=["footage"])
async def footage_file(name: str, file_path: str) -> FileResponse:
    return FileResponse(core.footage_file_path(name, file_path))


# ---------------- 直播(设置→高级→直播;data/live/) ----------------

@api.get("/live", tags=["live"])
async def live_status(touch: int = 1, played: int | None = None) -> dict[str, Any]:
    """页面轮询:参考图/设置/当前会话;touch=1 记观看心跳(「无人观看自动停止」依据),
    played=页面当前播到的段号(待播队列上限 3 段的闸门依据)。"""
    return await core.api_live_status(touch=bool(touch), played=played)


@api.post("/live/refs", tags=["live"])
async def live_ref_add(request: Request, filename: str = "ref.png") -> dict[str, Any]:
    """请求体即图片原始字节(与素材库上传同款,避免 multipart 依赖)。"""
    data = await request.body()
    return await core.api_live_ref_add(data, filename)


@api.delete("/live/refs/{ref_id}", tags=["live"])
async def live_ref_delete(ref_id: str) -> dict[str, Any]:
    return await core.api_live_ref_delete(ref_id)


@api.post("/live/start", tags=["live"])
async def live_start(body: dict[str, Any] | None = None) -> dict[str, Any]:
    return await core.api_live_start(body or {})


@api.post("/live/stop", tags=["live"])
async def live_stop() -> dict[str, Any]:
    return await core.api_live_stop()


@api.post("/live/prompt", tags=["live"])
async def live_prompt(body: dict[str, Any]) -> dict[str, Any]:
    """运行中改提示词:下一段生效。"""
    return await core.api_live_prompt(body)


@api.post("/live/settings", tags=["live"])
async def live_settings(body: dict[str, Any]) -> dict[str, Any]:
    return await core.api_live_settings(body)


@api.post("/live/clear", tags=["live"])
async def live_clear() -> dict[str, Any]:
    return await core.api_live_clear()


@api.get("/live/sessions", tags=["live"])
async def live_sessions() -> dict[str, Any]:
    return await core.api_live_sessions()


@api.post("/live/sessions/new", tags=["live"])
async def live_session_new() -> dict[str, Any]:
    return await core.api_live_session_new()


@api.post("/live/sessions/{sid}/load", tags=["live"])
async def live_session_load(sid: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    return await core.api_live_session_load(sid, body or {})


@api.delete("/live/sessions/{sid}", tags=["live"])
async def live_session_delete(sid: str) -> dict[str, Any]:
    return await core.api_live_session_delete(sid)


@api.get("/live/files/{file_path:path}", tags=["live"])
async def live_file(file_path: str) -> FileResponse:
    return FileResponse(core.live_file_path(file_path))


# 导演模式(minimax/h3-max/director,Fal WMA 实时 WebRTC):页面直连媒体,这里只代附 Key 转发信令 + 记账 + 收录像
@api.post("/live/director/bridge/{bridge_path:path}", tags=["live"])
async def live_director_bridge(bridge_path: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
    """转发 wma.fal.run/{ice|session|session/heartbeat}(Key 由服务端附加,不下发页面)。"""
    return await core.api_live_director_bridge(bridge_path, body or {})


@api.get("/live/director/config", tags=["live"])
async def live_director_config() -> dict[str, Any]:
    """页面 data channel 打开后发 configure 消息所需字段(提示词/首帧 URL/分辨率/画幅/memory)。"""
    return await core.api_live_director_config()


@api.post("/live/director/event", tags=["live"])
async def live_director_event(body: dict[str, Any]) -> dict[str, Any]:
    """页面上报 connected / chunk / message / ended / failed 事件。"""
    return await core.api_live_director_event(body)


@api.post("/live/director/record", tags=["live"])
async def live_director_record(request: Request, seq: int, ext: str = "webm") -> dict[str, Any]:
    """MediaRecorder 分块录像:请求体即媒体字节,seq 递增;停止后服务端转码为片段。"""
    data = await request.body()
    return await core.api_live_director_record(seq, data, ext)


api.include_router(whitebox_router)
api.include_router(director_router)
app.include_router(api)


@app.api_route(
    "/api/{path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS", "HEAD"],
    include_in_schema=False,
)
async def unknown_api(path: str) -> JSONResponse:
    return JSONResponse({"detail": f"Unknown API endpoint: /api/{path}"}, status_code=404)


def create_app() -> FastAPI:
    return app
