"""Studio routing and telemetry, no external models or paid jobs."""
import asyncio
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from modules.studio_tasks import track
from services.runtime import core, studio


def test_one_chat_preserves_task_role_and_respects_model_choice(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "PROJECTS_DIR", tmp_path)
    monkeypatch.setattr(core, "RUNS", {})
    monkeypatch.setattr(core, "RUN_TASKS", {})
    for name in ("ensure_project", "init_skill_records", "append_chat", "publish_run", "nsfw_route_for_run"):
        monkeypatch.setattr(core, name, lambda *a: None)
    monkeypatch.setattr(core, "agent_dir", lambda role: tmp_path)
    monkeypatch.setattr(core, "list_agents", lambda: [])
    monkeypatch.setattr(core, "global_model_pref", lambda: dict(engine="claude", model="global"))
    monkeypatch.setattr(core, "load_genconfig", lambda: {"agentmodel_mode": "smart_claude"})
    monkeypatch.setattr(core, "smart_tier_models", lambda *a: {
        k: dict(engine="claude", model=k) for k in ("high", "low")})

    async def noop(*args):
        pass

    monkeypatch.setattr(core, "execute_run", noop)

    async def submit(**params):
        result = await core.api_chat(dict(project="demo", message="test", **params))
        return core.RUNS[result["run_id"]]

    async def scenario():
        first = await submit()
        assert first["model"] == "high"
        assert "target" not in first
        target = dict(kind="prop", id="P01", ep="ep01", files=["item.png"], rerun_downstream=True)
        for opts in ({}, {"agent": studio.CHAT}, {"agent": core.REVISER_ID}, {"agent": "06-art/prop"}):
            edit = await submit(target=target, **opts)
            assert edit["agent"] == edit["task_role"] == first["agent"] == studio.CHAT
            assert edit["target"]["files"] == ["item.png"]
            assert edit["target"]["rerun_downstream"] is True
            assert edit["message"].startswith("[修改单] kind=prop id=P01 ep=ep01")
            assert edit["user_message"] == "test"
            assert edit["task_name"] == "预览修改"
        task = await submit(agent=studio.CHAT, task_role="07-directing/whitebox-staging")
        assert task["agent"] == studio.CHAT and task["task_role"] == "07-directing/whitebox-staging"
        assert "target" not in task
        assert (await submit(agent="07-directing/whitebox-export"))["task_role"] == task["task_role"]
        for alias in ("00-orchestration/version", "00-orchestration/context"):
            assert (await submit(agent=alias))["task_role"] == studio.CHAT
        core.RUNS["old"] = dict(id="old", engine="codex", project="demo", status="done")
        resumed = await submit(source="approval", parent="old", engine="claude", model="fixed")
        assert resumed["engine"] == "claude" and resumed["model"] == "fixed"
        edit["status"] = "running"
        res = await core.api_steer(dict(message="change", project="demo", target=target))
        assert res["mode"] == "new" and res["run_id"] != edit["id"]
        routine = await submit(agent="08-video-gen/upscale")
        assert routine["agent"] == first["agent"] == studio.CHAT
        assert routine["task_role"] == "08-video-gen/upscale"
        assert routine["model"] == "low"
        assert (await submit(task_tier="low"))["model"] == "low"
        fixed = await submit(model="my-model")
        assert fixed["model"] == "my-model" and fixed["model_tier"] == "fixed"
        for args in (dict(parent=first["id"]), dict(source="director"), dict(task_tier="missing")):
            with pytest.raises(core.ServiceError):
                await submit(**args)
        await asyncio.gather(*core.RUN_TASKS.values())

    asyncio.run(scenario())


@pytest.mark.parametrize("limit", [1, 2])
def test_media_slots_and_status(monkeypatch, tmp_path, limit):
    monkeypatch.setenv("VIDEOAGENTS_TASK_DIR", str(tmp_path))
    monkeypatch.setenv("VIDEOAGENTS_MEDIA_CONCURRENCY", str(limit))
    release = threading.Event()
    run = dict(id="turn", status="running")

    @track("image")
    def work(prompt, output):
        assert release.wait(5)
        if output.endswith("bad.png"):
            raise ValueError("secret error")
        return output

    with ThreadPoolExecutor(max_workers=2) as pool:
        good = pool.submit(work, "secret prompt", "/private/ok.png")
        bad = pool.submit(work, "secret prompt", output="/private/bad.png")
        try:
            until = time.monotonic() + 3
            while time.monotonic() < until:
                counts = studio.summarize(studio.media_rows(tmp_path, run))["counts"]
                if counts["running"] == limit and counts["queued"] == 2 - limit:
                    break
                time.sleep(.01)
            else:
                pytest.fail(str(counts))
            stopped = list(studio.media_rows(tmp_path, dict(run, status="error")))
            assert all(row["status"] == "interrupted" for row in stopped)
        finally:
            release.set()
        assert good.result() == "/private/ok.png"
        with pytest.raises(ValueError):
            bad.result()

    rows = list(studio.media_rows(tmp_path, run))
    assert {r["label"]: r["status"] for r in rows} == {"ok.png": "done", "bad.png": "error"}
    for path in tmp_path.glob("*.json"):
        assert "secret" not in path.read_text() and "private" not in path.read_text()


def test_tasks_are_project_scoped(monkeypatch, tmp_path):
    monkeypatch.setattr(core, "PROJECTS_DIR", tmp_path)
    (tmp_path / "demo").mkdir()
    monkeypatch.setattr(core, "RUNS", {})
    monkeypatch.setattr(core, "POST_JOBS", {"demo/ep01": dict(status="failed"),
                                           "another/ep01": dict(status="running")})
    view = asyncio.run(core.api_studio_tasks("demo"))
    assert view["counts"] == dict(running=0, queued=0, done=0, error=1)
    assert view["tasks"][0]["label"] == "ep01"


def test_creator_checks_changed_outputs_only(monkeypatch, tmp_path):
    from modules import script_keypoints
    prompts = tmp_path / "assets/prompts/ep01"
    shots = tmp_path / "directing/ep02"
    prompts.mkdir(parents=True)
    shots.mkdir(parents=True)
    (prompts / "grp001.json").write_text("{}")
    before = studio.review_files(tmp_path)
    monkeypatch.setattr(core, "resolve_prompt_skill", lambda p: dict(dir="sd25-pe", path="skills/sd25-pe/SKILL.md"))
    monkeypatch.setattr(core, "sync_group_settings_effective", lambda p: [])
    monkeypatch.setattr(script_keypoints, "coverage", lambda *a: ["kp001"])
    run = dict(agent=studio.CHAT, project="demo", status="done", engine="claude")
    core._review_studio_outputs(run, tmp_path, before)
    assert run["status"] == "done" and "skill" not in run
    (prompts / "grp002.json").write_text("{}")
    (shots / "shot_list.json").write_text("{}")
    core._review_studio_outputs(run, tmp_path, before)
    assert run["status"] == "error"
    assert "prompt_skill_read" in run["error"] and "kp001" in run["error"]
    assert not run.get("_skill_followup")


def test_typed_workflow_keeps_requirements_without_delegation():
    section = core.project_types.orchestrator_section(
        {"type": "digital-human", "voice_source": "clone"}, "demo", [], single=True)
    assert "dh0-voice" in section and "digitalhuman.yaml" in section
    assert "禁止直接执行" not in section and "唯一主创" in section

@pytest.mark.parametrize("rerun,fail", [(False, False), (True, False), (True, True)])
def test_revision_receipt_and_downstream_queue(tmp_path, monkeypatch, rerun, fail):
    monkeypatch.setattr(core, "PROJECTS_DIR", tmp_path)
    calls = []

    async def submit(body):
        calls.append(body)
        if fail:
            raise RuntimeError("queue unavailable")
        return {"run_id": "next"}

    monkeypatch.setattr(core, "api_chat", submit)
    run = dict(id="edit", agent=studio.CHAT, task_role=studio.CHAT, project="demo",
               target=dict(kind="prop", id="P01", rerun_downstream=rerun), status="done",
               result="## 变更记录\nchanged_files: item.png\ndirty_nodes: p7-test", user_message="换颜色")
    asyncio.run(core._finish_revision(run))
    rec, = core.load_revisions("demo")
    assert rec["message"] == "换颜色"
    assert rec["record"]["changed_files"] == ["item.png"]
    assert bool(rec["consumed"]) == (rerun and not fail)
    assert len(calls) == int(rerun)
    if rerun:
        assert calls[0]["agent"] == studio.CHAT and "p7-test" in calls[0]["message"]
        assert "target" not in calls[0]


def test_board_redraw_tracks_studio_and_legacy_runs(monkeypatch):
    from modules.storyboard_board import SKETCH_AGENT
    monkeypatch.setattr(core, "RUNS", {
        "one": dict(id="one", project="demo", agent=studio.CHAT, status="queued",
                    target=dict(kind="sketch", id="S01-03", ep="ep01")),
        "two": dict(id="two", project="demo", agent=SKETCH_AGENT, status="running",
                    message="[草图 ep01/S01-04]"),
    })
    assert core._board_redraw_runs("demo", "ep01") == {"S01-03": "one", "S01-04": "two"}
    assert core._board_redraw_runs("demo", "ep02") == {}
