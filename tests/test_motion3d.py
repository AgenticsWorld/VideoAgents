"""3D Motion 的立项、预览和宿主签字。项目及审批记录只写临时目录。"""
import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from modules import motion3d as mt
from services.api.app import app
from services.runtime import core


@pytest.fixture
def studio(tmp_path, monkeypatch):
    messages = []

    async def chat(body):
        messages.append(body)
        return {"ok": True, "run_id": "stub"}

    monkeypatch.setattr(core, "PROJECTS_DIR", tmp_path)
    monkeypatch.setattr(core, "CONFIRMS", {})
    monkeypatch.setattr(core, "api_chat", chat)
    monkeypatch.setattr(core, "notify_user", lambda *args: None)
    monkeypatch.setattr(core, "_auto_backup_after_sign", lambda *args: None)
    monkeypatch.setitem(core.STATE, "full_auto", {})
    client = TestClient(app)
    response = client.post("/api/v1/projects", json={
        "name": "Orbit", "project_type": "3d-motion", "brief": "杯身旋转展示", "novel": "收尾定格",
        "settings": {"output": {"final_resolution": "720p"}},
        "motion3d": {"length_s": 5, "fps": 30}, "defer_init": True})
    assert response.json()["init"] == "pending"
    return tmp_path / "Orbit", client, messages


def test_motion_creation_and_dispatch(studio):
    base, client, messages = studio
    assert not messages
    asyncio.run(core.api_refs_upload(b"glTF\x02\0\0\0", "Orbit", "models3d", "cup.glb"))
    asyncio.run(core.api_projects_init("Orbit"))
    assert len(messages) == 1
    message = messages[0]["message"]
    assert "motion3d.yaml" in message and "refs/models3d/cup.glb" in message
    assert "5 秒 / 30 fps" in message and "讲述音频" not in message
    assert (base / "refs/text/transcript.txt").read_text().strip() == "收尾定格"
    assert not (base / "novel/original.txt").exists()
    cfg = core.load_project_settings("Orbit")
    assert cfg["project"] == {"type": "3d-motion", "length_s": 5, "fps": 30}
    assert not cfg["output"]["spatial_blocking"]
    assert "motion3d/selection.json" in core.build_role_prompt(core.ORCHESTRATOR_AGENT, "Orbit")
    assert core.is_fanout_run("19-motion3d/animator", "执行工单 mt3-shot-grp0010")
    assert not core.is_fanout_run("19-motion3d/animator", "执行工单 mt3-engine")
    assert [core._wf_phase_of({"id": n}) for n in ("mt3-shot-grp0010", "gt1", "gt2", "gt3")] == [
        "mt3", "mt1", "mt2", "mt5"]
    for params in [{}, {"brief": "x", "motion3d": {"fps": 20}}, {"novel": "x", "motion3d": {"length_s": 0}}]:
        r = client.post("/api/v1/projects", json={"name": "Bad", "project_type": "3d-motion", **params})
        assert r.status_code == 400 and not (base.parent / "Bad").exists()


def put(path, data="sample"):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(data, encoding="utf-8")


def gate(base, client, gid, question="请签字"):
    put(base / "runs/dag.json", json.dumps({"nodes": [
        {"id": "upstream", "state": "done"},
        {"id": gid, "state": "pending", "human": True, "depends_on": ["upstream"]}]}))
    r = client.post("/api/v1/approvals", json={"kind": "sign", "gate_id": gid,
                                               "question": question, "project": base.name})
    return "/api/v1/approvals/" + r.json()["confirm_id"] + "/answer"


def plan(base):
    put(base / "motion3d/STORYBOARD.md")
    put(base / "codevideo/timeline.json", json.dumps({
        "dur": 5, "fps": 30, "size": [1280, 720],
        "sections": [{"id": "z", "t0": 0, "t1": 2}, {"id": "a", "t0": 2, "t1": 5}]}))


def looks(base):
    put(base / "motion3d/STYLES.md")
    for d in mt.DIRECTIONS:
        for i in range(1, 4):
            put(base / f"motion3d/styles/{d}{i}.png")


def test_preview_and_gate_snapshots(studio):
    base, client, messages = studio
    url = "/api/v1/projects/Orbit/motion3d"
    assert client.get(url).json()["shots"] == []
    sign = {"answer": "签字"}
    first = gate(base, client, "gt1")
    assert client.post(first, json=sign).status_code == 409
    plan(base)
    assert client.post(first, json=sign).is_success
    second = gate(base, client, "gt2")
    assert gate(base, client, "gt2", "请确认方向") == second
    assert client.post(second, json=sign).status_code == 409
    assert client.post(second, json={**sign, "direction": "A"}).status_code == 409
    looks(base)
    put(base / "motion3d/references/demo.mp4/01.jpg")
    put(base / "codevideo/out/mix.wav")
    data = client.get(url).json()
    assert data["references"][0].startswith("motion3d/references/demo.mp4/01.jpg?v=")
    assert data["mix"].startswith("codevideo/out/mix.wav?v=")
    assert data["gates"]["gt2"] in second
    assert [s["id"] for s in data["shots"]] == ["z", "a"]
    assert len(data["styles"]) == 3 and all(len(a) == 3 for a in data["styles"].values())
    assert client.get("/api/v1/projects/Orbit/artifacts/" + data["styles"]["A"][0]).content == b"sample"
    pick = {**sign, "direction": "B", "revision": data["revision"]}
    put(base / "motion3d/styles/A1.png", "replacement")
    assert client.post(second, json=pick).status_code == 409
    pick["revision"] = client.get(url).json()["revision"]
    assert client.post(second, json=pick).is_success
    assert client.get(url).json()["selection"] == "B"
    final = gate(base, client, "gt3")
    assert client.post(final, json=sign).status_code == 409
    put(base / mt.MASTER)
    put(base / "motion3d/review.json", json.dumps({"round": 1, "master": mt.asset(base, mt.MASTER),
                                                   "selection": mt.asset(base, "motion3d/selection.json")}))
    folder = base / "motion3d/review/round1"
    for i in range(1, 11):
        put(folder / f"{i:05d}.jpg")
    put(folder / "REVIEW.md", "HOLD")
    assert client.post(final, json=sign).status_code == 409
    put(folder / "REVIEW.md", "PASS\nNo issues")
    assert client.post(final, json=sign).is_success
    assert [m["source"] for m in messages] == ["approval"] * 3
    assert len(client.get(url).json()["reviews"][0]["frames"]) == 10
    put(base / mt.MASTER, "different master")
    assert not mt.review_version(base)
    put(base / "motion3d/STORYBOARD.md", "new board")
    assert not mt.selection(base)
    with pytest.raises(mt.CodeVideoError):
        mt.require_board(base)


def test_auto_requires_a_recommendation_and_all_stills(studio):
    base, _, _ = studio
    plan(base)
    mt.sign(base, "gt1", "board", {}, True)
    looks(base)
    with pytest.raises(mt.CodeVideoError):
        mt.sign(base, "gt2", "looks", {}, True)
    put(base / "motion3d/recommendation.json", '{"direction":"C"}')
    mt.sign(base, "gt2", "looks", {}, True)
    assert mt.selection(base) == "C"
    put(base / "motion3d/styles/B3.png", "")
    assert not mt.selection(base)


def test_preview_partial_timeline_and_outside_link(studio, tmp_path):
    base, client, _ = studio
    put(base / "codevideo/timeline.json", "{")
    put(tmp_path / "outside.png")
    (base / "motion3d/styles").mkdir(parents=True)
    (base / "motion3d/styles/A1.png").symlink_to(tmp_path / "outside.png")
    result = client.get("/api/v1/projects/Orbit/motion3d").json()
    assert result["error"] and not result["styles"]["A"][0]
    assert result["docs"]["brief.md"]
