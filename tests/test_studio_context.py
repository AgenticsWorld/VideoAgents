"""The creator loads real task material without launching an external engine."""
import asyncio
import hashlib
import json

import pytest

from services.runtime import core, studio, task_context

PROMPT = core.PROMPT_AGENT_ID
SD25 = core.PROMPT_SKILL_SD25
SD20 = core.PROMPT_SKILL_SD20
PERFORMANCE = core.PERFORMANCE_SKILL_ID
WHITEBOX = "07-directing/whitebox-staging"


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "PROJECTS_DIR", tmp_path / "projects")
    monkeypatch.setattr(core, "USER_SKILLS_DIR", tmp_path / "skills")
    monkeypatch.setattr(core, "_SKILLS_CACHE", (0, []))
    monkeypatch.setattr(core, "STATE", {})
    monkeypatch.setattr(core, "RUNS", {})
    monkeypatch.setattr(core, "GENCONFIG_PATH", tmp_path / "genconfig.json")
    monkeypatch.setattr(core, "publish_run", lambda run: None)
    monkeypatch.setattr(core, "episode_parallel_setting", lambda: False)
    monkeypatch.delenv("VIDEOAGENTS_SOUL_SLIM", raising=False)
    base = core.PROJECTS_DIR / "demo"
    (base / "runs").mkdir(parents=True)
    settings()
    return base


def settings(overrides=None):
    core.project_settings_path("demo").write_text(json.dumps({
        "prompt_skill": {"mode": "manual", "skill_id": SD25},
        "project_skills": {"overrides": overrides or {}},
    }))


def dag(project, *nodes):
    (project / "runs/dag.json").write_text(json.dumps({"nodes": nodes}))


def turn(task=studio.CHAT, message="继续", target=None, **extra):
    run = dict(id="ctx", agent=studio.CHAT, agent_name="主创", project="demo", task_role=task,
               execution_mode="single", status="running", created=1, message=message, target=target, **extra)
    core.init_skill_records(run)
    core.RUNS["ctx"] = run
    return run, core.build_role_prompt(task, "demo", target, run=run)


def test_continue_loads_ready_only_and_refreshes_queued_turn(project):
    dag(project, dict(id="w-ep01", agent=WHITEBOX, state="pending"),
        dict(id="g-ep01", human=True, state="pending", agent=PROMPT),
        dict(id="p-ep01", state="pending", agent=PROMPT, depends_on=["g-ep01"]),
        dict(id="p-ep02", state="pending", agent=PROMPT))
    run, text = turn()
    assert run["loaded_roles"] == [WHITEBOX]
    assert core.load_soul(WHITEBOX) in text and "## 白模自检设定" in text
    assert not run["_skill_records"] and core.load_soul(PROMPT) not in text
    dag(project, dict(id="p-ep01", agent=PROMPT, state="pending"))
    core.init_skill_records(run)
    assert run["loaded_roles"] == [PROMPT] and run["_skill_bound_ids"] == [SD25]
    assert turn(message="查看项目状态")[0]["loaded_roles"] == []
    assert turn(message="看下p-ep01")[0]["loaded_roles"] == [PROMPT]
    assert turn(message="审查白模", source="watchdog")[0]["loaded_roles"] == [PROMPT]


def test_revision_includes_all_roles_and_respects_specific_target(project):
    run, text = turn(target=dict(kind="transition"))
    assert len(run["loaded_roles"]) == 3
    for aid in run["loaded_roles"]:
        assert core.load_soul(aid) in text
    for aid in (studio.CHAT, core.REVISER_ID):
        assert core.load_soul(aid) not in text
    run, text = turn(target=dict(kind="group_media", agents=[WHITEBOX]))
    assert run["loaded_roles"] == [WHITEBOX]
    assert "## 白模自检设定" in text


def test_project_skill_body_version_and_owner_for_lead_and_shared_task(project):
    settings({SD20: True, PERFORMANCE: True})
    run, text = turn(target=dict(kind="shot", ep="ep01", id="grp003"))
    assert set(run["_skill_bound_ids"]) == {SD25, PERFORMANCE}
    assert f"### 技能原文 {SD20}" not in text
    for record in run["_skill_records"]:
        assert record["agent_id"] == PROMPT and record["status"] == "pending"
        assert (record["episode"], record["group"]) == ("ep01", "grp003")
        path = core.AGENTS_DIR / PROMPT / "skills" / record["skill_id"].split("/")[-1] / "SKILL.md"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == record["version"]
        assert record["version"] in text and path.read_text() in text
    run, text = turn(message="请按07-directing/blocking处理")
    assert run["_skill_bound_ids"] == [PERFORMANCE]
    assert run["_skill_records"][0]["agent_id"] == PROMPT
    assert f"### 技能原文 {PERFORMANCE}" in text
    settings({PERFORMANCE: False, SD25: False})
    run, text = turn(PROMPT)
    assert run["_skill_bound_ids"] == [] and "### 技能原文 " not in text
    assert "表演控制:项目未勾选" in text


def test_episode_and_group_contract_and_changed_output_check(project):
    settings({SD20: True})
    ep = core._epsettings_path("demo", "ep01")
    ep.parent.mkdir(parents=True)
    ep.write_text(json.dumps({"prompt_skill": {"mode": "manual", "skill_id": SD20}}))
    core._grpsettings_path("demo", "ep01", "grp002").write_text(json.dumps({"prompt_skill": {"mode": "off"}}))
    run, text = turn(PROMPT, "修改ep01的grp001提示词")
    assert run["_skill_bound_ids"] == [SD20] and f"### 技能原文 {SD25}" not in text
    core._bind_prompt_skill(run)
    assert run["skill"] == "sd20-pe"
    run, text = turn(target=dict(kind="group", ep="ep01", id="grp002"))
    assert not run["_skill_bound_ids"] and f"### 技能原文 {SD25}" not in text
    changed = [project / "assets/prompts/ep01/grp002.json"]
    core._bind_prompt_skill(run, changed)
    assert not run["skill_path"]
    changed += [project / "assets/prompts/ep01/grp001.json", project / "assets/prompts/ep02/grp003.json"]
    core._bind_prompt_skill(run, changed)
    assert set(run["_required_prompt_skills"].values()) == {"sd20-pe", "sd25-pe"}
    run.update(status="done", engine="claude", activity=["Read: agents/" + PROMPT + "/skills/sd25-pe/SKILL.md"])
    core._prompt_skill_postcheck(run)
    assert run["status"] == "error" and "sd20-pe" in run["error"]


def test_runtime_endpoint_binds_new_roles_without_reset_or_dispatch(project):
    import httpx
    from services.api.app import app
    run, text = turn(message="核对工作流")
    assert "task_context.py --node" in text
    dag(project, dict(id="p-ep01-grp001", agent=PROMPT), dict(id="g", agent=WHITEBOX, human=True))

    async def probe():
        url = "/api/v1/runs/ctx/task-context"
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            for body in ({"node": "g"}, {"role": "../bad"}, {"role": PROMPT, "node": "g"},
                         {"role": PROMPT, "ep": "../bad"}):
                assert (await client.post(url, json=body)).status_code in (400, 404)
            response = await client.post(url, json={"node": "p-ep01-grp001"})
            assert response.status_code == 200, response.text
            material = response.json()["text"]
            assert core.load_soul(PROMPT) in material and f"### 技能原文 {SD25}" in material
            assert run["task_role"] == studio.CHAT and list(core.RUNS) == ["ctx"]
            record = run["_skill_records"][0]
            assert (record["episode"], record["group"]) == ("ep01", "grp001")
            await core.api_skill_report("ctx", dict(skill_id=SD25, status="running", reason="测试",
                                                   episode="ep01", group="grp001"))
            assert (await client.post(url, json={"role": PROMPT})).status_code == 200
            assert len(run["_skill_records"]) == 1 and run["_skill_records"][0]["status"] == "running"
            run["status"] = "done"
            assert (await client.post(url, json={"role": PROMPT})).status_code == 409
    asyncio.run(probe())


def test_user_skill_missing_skill_and_slim_role(project, monkeypatch):
    aid = "05-scenes/lighting"
    monkeypatch.setitem(core.STATE, "soul_slim_agents", [aid])
    path = core.USER_SKILLS_DIR / aid / "mine" / "SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text("# New lighting skill\nUnique user material.")
    settings({aid + "/mine": True, aid + "/missing": True})
    run, text = turn(message="请按 " + aid + " 核对")
    assert "SOUL.slim.md" in text and core.load_soul(aid) in text
    assert path.read_text() in text and str(path) in text
    assert run["_skill_bound_ids"] == [aid + "/mine"]
    assert run["_skill_missing_ids"] == [aid + "/missing"] and "未安装" in text


def test_publish_order_only_loads_requested_channel(project):
    aid = core.PUBLISHER_ID
    settings({aid + "/" + d: True for d in core.PUBLISH_PLATFORM_SKILLS.values()})
    msg = core.publish_dispatch_message("demo", "ep01", "youtube", True, ["final.mp4"])
    run, text = turn(aid, msg)
    assert run["_skill_bound_ids"] == [aid + "/skill-youtube-cdp-draft"]
    assert f"### 技能原文 {aid}/skill-tiktok" not in text


def test_context_cli_read_in_pages(monkeypatch, capsys):
    monkeypatch.setattr(task_context, "post", lambda endpoint, args: json.dumps({"text": "首" * 6000 + "末"}))
    assert task_context.main(["--role", PROMPT]) == 0
    assert "--offset 6000" in capsys.readouterr().out
    assert task_context.main(["--role", PROMPT, "--offset", "6000"]) == 0
    assert "末" in capsys.readouterr().out


def test_plugin_soul_namespace_and_skill_resolve_from_enabled_plugin(project, monkeypatch):
    aid = "plugin-demo/writer"
    path = project.parent / "extension"
    role_dir = path / "agents" / aid
    skill_dir = role_dir / "skills/polish"
    skill_dir.mkdir(parents=True)
    (role_dir / "SOUL.md").write_text("# Plugin-specific writing instructions")
    (skill_dir / "SKILL.md").write_text("# Unique plugin editing instructions")
    plugin = dict(name="demo-plugin", description="", path=str(path), categories={"plugin-demo": "demo"},
                  agents=[dict(id=aid, dispatcher=False)], workflows=["workflow.yaml"], outputs_ns="demo-data")
    monkeypatch.setattr(core, "active_plugins", lambda: [plugin])
    monkeypatch.setattr(core, "_AGENTS_CACHE", (0, []))
    settings({aid + "/polish": True})
    run, text = turn(message="检查插件 plugin-demo/writer")
    assert run["loaded_roles"] == [aid] and run["_skill_bound_ids"] == [aid + "/polish"]
    assert str(role_dir / "SOUL.md") in text and core.load_soul(aid) in text
    assert str(skill_dir / "SKILL.md") in text and "Unique plugin editing instructions" in text
    assert "demo-data/" in text


def test_current_node_scope_overrides_project_default_on_continue(project):
    dag(project, dict(id="p7", agent=PROMPT, state="pending", for_each=dict(episode="ep02", group="grp004")))
    path = core._grpsettings_path("demo", "ep02", "grp004")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"prompt_skill": {"mode": "off"}}))
    run, text = turn()
    assert run["loaded_roles"] == [PROMPT] and run["_skill_bound_ids"] == []
    assert run["_prompt_contract"]["scope"] == "ep02/grp004"
    assert f"### 技能原文 {SD25}" not in text
    result = asyncio.run(core.api_task_context("ctx", {"node": "p7"}))
    assert f"### 技能原文 {SD25}" not in result["text"]


def test_prompt_read_path_in_user_data_directory(project):
    path = core.USER_SKILLS_DIR / PROMPT / "custom" / "SKILL.md"
    run = dict(project="demo", skill="custom", skill_path=str(path), status="done", engine="claude",
               activity=[core.tool_summary("Read", {"file_path": str(path)})[0]])
    core._prompt_skill_postcheck(run)
    assert run["skill_read"] is True and run["status"] == "done"


def test_common_request_and_project_skill_isolation(project):
    settings({PERFORMANCE: True})
    run, text = turn(message="请继续生成道具图")
    assert run["loaded_roles"] == ["06-art/prop"] and not run["_skill_records"]
    assert core.load_soul("06-art/prop") in text and core.load_soul(PROMPT) not in text
    assert "专业规范索引" in text and "18-code-video/scene-coder" not in text
    assert not any(f"### 技能原文 {sid}" in text for sid in (SD25, PERFORMANCE))
    assert turn(message="生成视频提示词")[0]["loaded_roles"] == [PROMPT]


def test_dependency_library_is_not_a_standalone_skill(project):
    aid = core.PUBLISHER_ID
    sid = aid + "/skill-xhs-cdp-draft"
    settings({sid: True, aid + "/XiaohongshuSkills": True})
    run, text = turn(aid)
    assert run["_skill_bound_ids"] == [sid]
    assert f"### 技能原文 {aid}/XiaohongshuSkills" not in text


@pytest.mark.parametrize("provider,mode,expected", [
    ("comfyui", "rh_cn", "runninghub-cloud-workflow"),
    ("comfyui", "local", ""),
    ("videoagents", "example", "videoagents-media-generation"),
])
def test_provider_skill_and_instruction_use_group_selection(project, monkeypatch, provider, mode, expected):
    aid = core.VIDEO_AGENT_ID
    settings({aid + "/runninghub-cloud-workflow": True, aid + "/videoagents-media-generation": True})
    resolve = core.resolve_group_settings

    def group_settings(*args, **kwargs):
        return dict(resolve(*args, **kwargs), provider=provider, video_model=mode)

    monkeypatch.setattr(core, "resolve_group_settings", group_settings)
    run, text = turn(aid, "生成 ep01/grp001")
    assert run["_skill_bound_ids"] == ([aid + "/" + expected] if expected else [])
    assert ("## RunningHub 云端工作流视频生成 Skill" in text) == (mode == "rh_cn")
    assert ("## VideoAgents 视频生成 Skill" in text) == (provider == "videoagents")


@pytest.mark.parametrize("shape", ["tasks", "dict", "nodes"])
def test_old_dependencies_not_bypassed_when_resuming(project, shape):
    from services.runtime import dagcheck

    rows = [
        dict(id="prepare", state="blocked"),
        dict(id="export", state="pending", deps=["prepare"], agent="07-directing/whitebox-export"),
        dict(id="sign", state="pending", human=True, deps=["prepare"], gate={"checkpoint": "H3W"}),
    ]
    if shape == "tasks":
        doc = {"tasks": [dict(task_id=row.pop("id"), **row) for row in rows]}
    elif shape == "dict":
        doc = {"nodes": {row["id"]: dict(row, id="stale") for row in rows}}
    else:
        doc = {"nodes": rows}
    path = project / "runs/dag.json"
    path.write_text(json.dumps(doc))
    before = path.read_bytes()
    assert core._dag_runnable("demo") == ([], [])
    assert not core._ready_human_gates("demo")
    assert turn()[0]["loaded_roles"] == []
    errors, warnings = dagcheck.validate(doc)
    assert not errors and any("deps" in w for w in warnings)
    assert dagcheck.ready_nodes(dagcheck.normalize_nodes(doc)[0]) == ([], [])
    view = core._preview_workflow("demo")
    assert view["nodes"][1]["depends_on"] == ["prepare"]
    assert view["nodes"][2]["checkpoint"] == "H3W"
    assert path.read_bytes() == before
    path.write_text(before.decode().replace('"blocked"', '"done"'))
    assert core._dag_runnable("demo") == (["export"], ["sign"])
    assert turn()[0]["loaded_roles"] == [WHITEBOX]
    assert asyncio.run(core.api_task_context("ctx", {"node": "export"}))["role"] == WHITEBOX
    assert core.revision_agents_for({"kind": "group_media", "agents": ["07-directing/whitebox-export"]}) == [WHITEBOX]


@pytest.mark.parametrize("instance", ["ep02/grp003", {"episode": 2, "group_id": 3}])
def test_old_fanout_scope_selects_group_skill_and_gate(project, instance):
    settings({SD20: True})
    path = core._grpsettings_path("demo", "ep02", "grp003")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"prompt_skill": {"mode": "manual",
                                                 "skill_id": PROMPT + "/sd20-prompt-writing"}}))
    dag(project, dict(id="old", agent=PROMPT, state="pending", for_each_instance=instance),
        dict(id="g6w", state="pending", human=True, for_each_instance=instance))
    run, _ = turn()
    assert run["_skill_bound_ids"] == [SD20]
    assert run["_workflow_scope"] == ("ep02", "grp003")
    assert core._whitebox_gate_episodes("demo", "g6w") == ["ep02"]
    assert core._dag_frontier("demo")["current_episode"] == 2
    core.STATE["skills_disabled"] = [PROMPT + "/sd20-prompt-writing"]
    assert turn()[0]["_skill_bound_ids"] == []
    assert core._preview_workflow("demo")["inactive_skills"] == [{"scope": "ep02/grp003", "skill_id": SD20}]


def test_missing_plugin_and_old_run_ids_are_visible_without_rewriting(project, monkeypatch):
    aid = "13-derivative-fiction/prose-writer"
    monkeypatch.setattr(core, "_PLUGINS_CACHE", (0, []))
    monkeypatch.setattr(core, "_AGENTS_CACHE", (0, []))
    dag(project, dict(id="nv3-draft", agent=aid, state="dispatched", run_id=["ended", "batch"]),
        dict(id="other", agent=WHITEBOX, state="running", run_id="ctx"))
    before = (project / "runs/dag.json").read_bytes()
    run, text = turn()
    assert run["missing_roles"] == {aid: "derivative-fiction"}
    assert "插件 derivative-fiction" in text and run["loaded_roles"] == [WHITEBOX]
    view = core._preview_workflow("demo")
    assert view["missing_roles"] == run["missing_roles"]
    assert [n["needs_review"] for n in view["nodes"]] == [True, False]
    core.RUNS["batch"] = dict(id="batch", project="demo", status="running")
    core.STATE["plugins_enabled"] = ["derivative-fiction"]
    core._expire_agent_caches()
    assert aid in turn()[0]["loaded_roles"]
    assert not core._preview_workflow("demo")["nodes"][0]["needs_review"]
    assert (project / "runs/dag.json").read_bytes() == before


def test_archives_are_project_scoped_read_only_and_skip_truncated_lines(project, monkeypatch):
    monkeypatch.setattr(core, "CHATS_DIR", project.parent.parent / "chats")
    old = "00-orchestration/context"
    path = core.chat_path(old, "demo")
    path.write_text('{"text":"a"}\n{"text":"b"}\n{"partial":')
    core.chat_path(studio.CHAT, "demo").write_text('{"text":"main"}\n')
    core.chat_path("06-art/prop", "other").write_text('{"text":"private"}\n')
    assert [r["agent"] for r in asyncio.run(core.api_studio_archives("demo"))] == [old]
    assert asyncio.run(core.api_history(old, "demo", 1)) == [{"text": "b"}]
    assert asyncio.run(core.api_history(old, "demo", 1, 1)) == [{"text": "a"}]
    assert asyncio.run(core.api_history(studio.CHAT, "demo")) == [{"text": "main"}]
    assert path.read_text().endswith('{"partial":')
    assert not core.RUNS


def test_old_approval_project_inferred_guards_kept_and_duplicate_scoped(project, monkeypatch):
    monkeypatch.setattr(core, "CONFIRMS", {})
    monkeypatch.setattr(core, "notify_user", lambda *a: None)
    monkeypatch.setattr(core.HUB, "publish", lambda *_: None)
    core.RUNS["old"] = dict(id="old", project="demo", agent="06-art/prop", status="done")
    dag(project, dict(id="g6w-ep01", state="pending", human=True))
    args = dict(kind="sign", question="H3W", gate_id="g6w-ep01")
    key = asyncio.run(core.api_confirm_create(dict(args, parent="old")))["confirm_id"]
    card = core.CONFIRMS[key]
    card.pop("project")
    card.pop("checkpoint", None)
    assert core.confirm_public(card)["project"] == "demo"
    other = project.parent / "other"
    (other / "runs").mkdir(parents=True)
    dag(other, dict(id="g6w-ep01", state="pending", human=True))
    assert asyncio.run(core.api_confirm_create(dict(args, project="other")))["confirm_id"] != key

    def hold(proj, gate):
        assert (proj, gate) == ("demo", "g6w-ep01")
        raise core.ServiceError(409, "hold")

    monkeypatch.setattr(core, "_whitebox_issue_sign_guard", hold)
    with pytest.raises(core.ServiceError, match="hold"):
        asyncio.run(core.api_confirm_answer(key, {"answer": "签字"}))
    assert card["answer"] is None


def test_old_revisions_provided_on_continue_without_consuming_on_read(project):
    path = project / "runs/revisions/rev1.json"
    path.parent.mkdir()
    path.write_text(json.dumps(dict(id="rev1", status="done", target=dict(kind="prop", id="P1"),
                                    record={"dirty_nodes": ["p7"]}, rerun_downstream=False)))
    assert "runs/revisions/rev1.json" in turn()[1]
    assert "runs/revisions/rev1.json" not in turn(message="查看制作状态")[1]
    assert not json.loads(path.read_text()).get("consumed")


def test_handoff_reads_legacy_frontier_without_dispatch(project, monkeypatch):
    from fastapi.testclient import TestClient
    from services.api.app import app

    monkeypatch.setattr(core, "DATA_DIR", project.parent.parent)
    monkeypatch.setattr(core, "RUNTIME_DIR", project.parent.parent / "runtime with spaces")
    monkeypatch.setenv("VIDEOAGENTS_API_TOKEN", "private-token")
    (project / "brief.md").write_text("private-brief")
    (project / "settings.json").write_text(json.dumps({"project": {"type": "code-video"}}))
    path = project / "runs/dag.json"
    path.write_text(json.dumps({"tasks": [
        dict(task_id="old", state="done"), dict(task_id="work-ep01", state="pending", deps=["old"]),
        dict(task_id="gate-ep01", state="pending", human=True, deps=["old"]),
        dict(task_id="later-ep01", state="pending", deps=["gate-ep01"]),
        dict(task_id="held-ep02", state="pending"), dict(task_id="paused", state="blocked"),
        dict(task_id="bad\nprivate-command", state="pending"),
    ]}))
    before = path.read_bytes()
    client = TestClient(app)
    url = "/api/v1/projects/demo/studio/handoff"
    response = client.get(url)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    data = response.json()
    assert data["path"] == str(project.resolve().as_posix()) and not data["busy"] and not data["automatic"]
    text = data["prompt"]
    for value in ("work-ep01", "gate-ep01", "agents/workflows/codevideo.yaml", "agents/workflows/codevideo.md",
                  "task_context.py --project=demo", "dagcheck.py --project=demo --frontier", "runtime with spaces"):
        assert value in text
    for value in ("held-ep02", "later-ep01", "paused", "private-token", "private-brief", "private-command"):
        assert value not in text
    assert not core.RUNS
    core.RUNS["busy"] = dict(project="other", status="running")
    assert not client.get(url).json()["busy"]
    core.RUNS["busy"] = dict(project="demo", status="queued")
    core.STATE["watchdog"] = {"demo": True}
    refreshed = client.get(url + "?lang=en").json()
    assert refreshed["busy"] and refreshed["automatic"] and "Awaiting sign-off" in refreshed["prompt"]
    assert path.read_bytes() == before and list(core.RUNS) == ["busy"] and core.STATE["watchdog"]["demo"]
    assert client.get(url.replace("demo", "ghost")).status_code == 404
    assert client.get(url.replace("demo", "bad.name")).status_code == 400
    assert not (project.parent / "ghost").exists()


def test_handoff_without_or_with_broken_dag(project):
    def prompt():
        return asyncio.run(core.api_studio_handoff("demo", "zh"))["prompt"]

    assert "尚无 DAG" in prompt()
    (project / "runs/dag.json").write_text("{")
    assert "勿覆盖" in prompt()


def test_external_context_loads_project_and_node_offline(project, monkeypatch, capsys):
    monkeypatch.setattr(task_context, "post", lambda *args: pytest.fail("must not post to the console"))
    monkeypatch.setattr(core, "persist_skill_records", lambda *args: pytest.fail("must not create a ledger"))
    dag(project, dict(id="p7", state="pending", agent=PROMPT, for_each_instance={"episode": 1, "group": 2}),
        dict(id="sign", state="pending", human=True, agent=PROMPT))
    settings({SD20: True})
    path = core._grpsettings_path("demo", "ep01", "grp002")
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"prompt_skill": {"mode": "manual", "skill_id": SD20}}))
    (project / "brief.md").write_text("Read this locally.")
    core.STATE["full_auto"] = {"demo": True}
    text = core.external_task_context("demo", {})
    assert "Read this locally." in text and "task_context.py --project=demo --node" in text
    assert "skill_report.py" not in text and "## 全自动模式" not in text
    material = core.external_task_context("demo", {"node": "p7"})
    assert core.load_soul(PROMPT) in material and f"### 技能原文 {SD20}" in material
    assert f"### 技能原文 {SD25}" not in material
    assert task_context.main(["--project=demo", "--node", "p7"]) == 0
    assert "--offset 6000" in capsys.readouterr().out
    assert task_context.main(["--project=demo", "--node", "p7", "--offset", "6000"]) == 0
    assert material[6000:6200] in capsys.readouterr().out
    for args in (["--project=demo", "--node", "sign"], ["--project=demo", "--role", "../bad"],
                 ["--project=ghost"], ["--project=../demo"]):
        assert task_context.main(args) == 1
    assert not core.RUNS and not (project.parent / "ghost").exists()


def test_external_live_progress_artifacts_and_media(project, monkeypatch, capsys):
    from fastapi.testclient import TestClient
    from modules import studio_tasks
    from services.api.app import app

    monkeypatch.setattr(core, "RUNTIME_DIR", project.parent.parent / "runtime")
    monkeypatch.setattr(core, "DATA_DIR", project.parent.parent)
    client = TestClient(app)
    url = "/api/v1/projects/demo/studio"
    response = client.get(url + "/handoff").json()
    env, _ = json.JSONDecoder().raw_decode(response["prompt"][response["prompt"].index("{\n"):])
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    assert "--report running" in response["prompt"]
    assert client.get(url + "/external").json()["session"] is None
    (project / "old.md").write_text("before this session")
    dag(project, dict(id="work", agent=WHITEBOX, state="running", run_id=env["VIDEOAGENTS_RUN_ID"]))
    args = ["--project=demo"]
    assert task_context.main(args + ["--node", "work"]) == 0
    capsys.readouterr()
    assert not core._preview_workflow("demo")["nodes"][0]["needs_review"]
    assert task_context.main(args + ["--report", "running", "--note", "制作中"]) == 0
    (project / "story").mkdir()
    (project / "story/ep01.md").write_text("unpublished")
    (project / "story/.private.json").write_text("private")
    (project / "story/incomplete.tmp").write_text("temp")
    (project / "story/untrusted.html").write_text("unsafe")
    (project / "runs/work").mkdir()
    (project / "runs/work/result.json").write_text('{"status":"completed"}')
    live = client.get(url + "/external").json()
    assert live["session"]["node"] == "work" and live["session"]["note"] == "制作中"
    assert {f["path"] for f in live["files"]} == {"story/ep01.md", "runs/work/result.json"}
    assert "unpublished" not in str(live)
    assert client.get("/api/v1/projects/demo/artifacts/story/ep01.md").text == "unpublished"
    assert client.get(url + "/handoff").json()["external_id"] == env["VIDEOAGENTS_RUN_ID"]
    (project.parent / "other").mkdir()
    assert client.get(url.replace("demo", "other") + "/external").json()["session"] is None
    assert client.get(url.replace("demo", "ghost") + "/external").status_code == 404

    @studio_tasks.track("image")
    def image(prompt, output):
        assert client.get(url + "/tasks").json()["counts"]["running"] == 1
        assert not client.get(url + "/handoff").json()["busy"]  # own media job

    image("private", "story/image.png")
    assert client.get(url + "/tasks").json()["counts"]["done"] == 1
    dag(project, dict(id="work", agent=WHITEBOX, state="done", run_id=env["VIDEOAGENTS_RUN_ID"]))
    assert task_context.main(args + ["--report", "done"]) == 0
    final = client.get(url + "/external").json()
    assert final["session"]["status"] == "done" and final["dag"] != live["dag"]
    assert len(final["files"]) == 2 and not core.RUNS
    assert client.get(url + "/handoff").json()["external_id"] is None


def test_external_stale_conflicts_and_corrupt_records(project, monkeypatch):
    from services.runtime import harness
    runtime = project.parent.parent / "runtime"
    monkeypatch.setattr(core, "RUNTIME_DIR", runtime)
    monkeypatch.setenv("VIDEOAGENTS_PROJECT", "demo")
    monkeypatch.setenv("VIDEOAGENTS_RUN_ID", "123456abcdef")
    harness.report(runtime, project, "running", "work")
    dag(project, dict(id="work", agent=WHITEBOX, state="running", run_id="123456abcdef"))
    monkeypatch.setenv("VIDEOAGENTS_RUN_ID", "112233445566")
    with pytest.raises(ValueError):
        harness.report(runtime, project, "running")
    record = runtime / "external/demo/current.json"
    data = json.loads(record.read_text())
    data["updated"] -= harness.SILENCE + 1
    record.write_text(json.dumps(data))
    assert harness.snapshot(runtime, project)["session"]["status"] == "stale"
    assert core._preview_workflow("demo")["nodes"][0]["needs_review"]
    harness.report(runtime, project, "running")
    for status in ("waiting", "error"):
        harness.report(runtime, project, status)
        assert harness.snapshot(runtime, project)["session"]["status"] == status
    for corrupt in ("{", json.dumps(dict(data, id="../bad")), json.dumps(dict(data, node=[]))):
        record.write_text(corrupt)
        assert harness.snapshot(runtime, project)["session"] is None
