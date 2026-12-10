"""提交闸(services/runtime/commit_gate.py):可写路径判定、运行前后求差、内置机检、按运行撤销、豁免,
以及 dagcheck 对 enforce 未过运行的关单拦截。全部在 tmp_path 里跑,不读真实项目、不联网。"""
import json
import os
import shutil
import time

import pytest

from services.runtime import commit_gate as cg
from services.runtime import dagcheck


def _w(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


@pytest.fixture
def proj(tmp_path):
    d = tmp_path / "projects" / "demo"
    _w(d / "bible/scenes/SCN-0001/lighting.json", '{"a":1}')
    _w(d / "bible/world.json", '{"w":1}')
    _w(d / "story/x.md", "x")
    _w(d / "runs/dag.json", '{"nodes":[]}')
    return d


SCOPE = {"known": True, "own": ["bible/scenes/*/lighting.json"], "dispatch": False}
# 同项目里此刻还在跑的其它运行的可写路径:落在其中的改动分不清是谁写的,记为 foreign、不判越界
FOREIGN = [{"known": True, "own": ["bible/world.json"], "dispatch": False}]


def test_glob_star_does_not_cross_directories():
    assert cg.matches("bible/scenes/SCN-1/lighting.json", ["bible/scenes/*/lighting.json"])
    assert not cg.matches("bible/scenes/SCN-1/sub/lighting.json", ["bible/scenes/*/lighting.json"])
    assert cg.matches("assets/a/b/c.png", ["assets/**"])
    assert not cg.matches("assets2/a.png", ["assets/**"])


def test_classify():
    foreign = FOREIGN
    assert cg.classify("bible/scenes/S/lighting.json", SCOPE, foreign) == "own"
    assert cg.classify("runs/t1/receipt.md", SCOPE, foreign) == "common"
    assert cg.classify("bible/world.json", SCOPE, foreign) == "foreign"
    assert cg.classify("runs/dag.json", SCOPE, foreign) == "protected"
    assert cg.classify("runs/dag.json", {**SCOPE, "dispatch": True}, foreign) != "protected"
    assert cg.classify("edit/ep01/x.json", SCOPE, foreign) == "out_of_scope"
    assert cg.classify("edit/ep01/x.json", {"known": False, "own": [], "dispatch": False}, foreign) == "unscoped"


def test_mode_env_overrides_state(monkeypatch):
    monkeypatch.delenv("VIDEOAGENTS_COMMIT_GATE", raising=False)
    assert cg.mode({}) == "shadow"
    assert cg.mode({"commit_gate": "enforce"}) == "enforce"
    assert cg.mode({"commit_gate": "bogus"}) == "shadow"
    monkeypatch.setenv("VIDEOAGENTS_COMMIT_GATE", "off")
    assert cg.mode({"commit_gate": "enforce"}) == "off"


def _run(proj, tmp_path, rid, mutate, *, gate_mode="enforce", snapshot=True, status="done", scope=SCOPE,
         foreign=()):
    rt = tmp_path / "rt"
    cg.begin(rid, proj, runtime_dir=rt)
    snap = ""
    if snapshot:
        snap = str(tmp_path / f"snap-{rid}")
        shutil.copytree(proj, snap, copy_function=shutil.copy2)
    time.sleep(0.02)
    mutate()
    return cg.finish(rid, "demo", proj, agent_id="05-scenes/lighting", scope=scope,
                     foreign_scopes=foreign, status=status, started=time.time() - 1,
                     snapshot=snap, gate_mode=gate_mode, validators=[], runtime_dir=rt)


def test_finish_records_changes_and_violations(proj, tmp_path):
    def mutate():
        _w(proj / "bible/scenes/SCN-0001/lighting.json", '{"a":2}')
        _w(proj / "bible/world.json", '{"w":2,"x":1}')
        (proj / "story/x.md").unlink()
        _w(proj / "runs/t1/receipt.md", "ok")
        _w(proj / "runs/dag.json", '{"nodes":[1]}')
    rec = _run(proj, tmp_path, "r1", mutate, foreign=FOREIGN)
    by = {c["path"]: c for c in rec["changes"]}
    assert by["bible/scenes/SCN-0001/lighting.json"]["scope"] == "own"
    assert by["bible/world.json"]["scope"] == "foreign"
    assert by["story/x.md"]["op"] == "deleted" and by["story/x.md"]["scope"] == "out_of_scope"
    assert by["runs/t1/receipt.md"]["scope"] == "common"
    assert by["runs/dag.json"]["scope"] == "protected"
    assert set(rec["violations"]) == {"story/x.md", "runs/dag.json"}
    assert rec["ok"] is False and rec["mode"] == "enforce"
    assert cg.load_record(proj, "r1")["counts"]["violations"] == 2
    assert not (tmp_path / "rt" / "commit_gate" / "r1.idx").exists()      # 索引用完即删
    s = cg.summary(rec)
    assert s and s["ok"] is False


def test_no_changes_writes_no_record(proj, tmp_path):
    rec = _run(proj, tmp_path, "r0", lambda: None)
    assert rec["ok"] is True and rec["counts"]["changed"] == 0
    assert cg.load_record(proj, "r0") is None


def test_path_owned_by_an_idle_agent_is_a_violation(proj, tmp_path):
    rec = _run(proj, tmp_path, "r0b", lambda: _w(proj / "bible/world.json", '{"w":2,"x":1}'))
    assert rec["violations"] == ["bible/world.json"]


def test_unscoped_agent_never_violates(proj, tmp_path):
    rec = _run(proj, tmp_path, "r2", lambda: _w(proj / "bible/world.json", '{"w":3,"y":1}'),
               scope={"known": False, "own": [], "dispatch": False})
    assert rec["ok"] is True and rec["violations"] == []


def test_native_checks_json_and_ascii(proj, tmp_path):
    def mutate():
        _w(proj / "bible/scenes/SCN-0001/lighting.json", '{"a":')
        _w(proj / "runs/t1/中文.png", "x")
        _w(proj / "novel/第一章.md", "x")            # novel/ 下的用户文件不查文件名
    rec = _run(proj, tmp_path, "r3", mutate)
    checks = {c["id"]: c for c in rec["checks"]}
    assert checks["json_valid"]["ok"] is False and "lighting.json" in checks["json_valid"]["detail"]
    assert checks["ascii_filename"]["ok"] is False
    assert "novel/" not in checks["ascii_filename"]["detail"]
    assert rec["ok"] is False and rec["counts"]["checks_failed"] == 2


def test_checks_skipped_when_run_not_done(proj, tmp_path):
    rec = _run(proj, tmp_path, "r4", lambda: _w(proj / "bible/scenes/SCN-0001/lighting.json", '{"a":'),
               status="error")
    assert rec["checks"] == []


def test_host_owned_and_host_writes_are_not_changes(proj, tmp_path):
    def mutate():
        _w(proj / "runs/commit_gate/zzz.json", "{}")
        _w(proj / "runs/skill_records/a.json", "{}")
        _w(proj / "edit/host.json", "{}")
        cg.note_host_write(proj / "edit/host.json")
    rec = _run(proj, tmp_path, "r5", mutate)
    assert rec["counts"] == {"changed": 0, "host": 1, "violations": 0, "checks_failed": 0}
    assert cg.load_record(proj, "r5") is None


def test_undo_restores_from_snapshot(proj, tmp_path):
    def mutate():
        _w(proj / "bible/world.json", '{"w":2,"x":1}')
        (proj / "story/x.md").unlink()
        _w(proj / "edit/new.json", "{}")
        _w(proj / "bible/scenes/SCN-0001/lighting.json", '{"a":2}')
    rec = _run(proj, tmp_path, "r6", mutate)
    bad = sorted(rec["violations"])
    assert bad == ["bible/world.json", "edit/new.json", "story/x.md"]
    dry = cg.undo(proj, "r6", paths=bad, dry_run=True)
    assert len(dry["restored"]) == 3 and json.loads((proj / "bible/world.json").read_text())["w"] == 2
    out = cg.undo(proj, "r6", paths=bad)
    assert out["ok"] and len(out["restored"]) == 3
    assert json.loads((proj / "bible/world.json").read_text()) == {"w": 1}
    assert (proj / "story/x.md").read_text() == "x"
    assert not (proj / "edit/new.json").exists()
    assert (proj / "runs/commit_gate/undone/r6/edit/new.json").exists()        # 挪走,不直接删
    assert json.loads((proj / "bible/scenes/SCN-0001/lighting.json").read_text()) == {"a": 2}   # 合规改动没点名,不动
    assert cg.load_record(proj, "r6")["undone_all"] is True


def test_undo_skips_files_changed_after_the_run(proj, tmp_path):
    rec = _run(proj, tmp_path, "r7", lambda: _w(proj / "bible/world.json", '{"w":2,"x":1}'))
    assert rec["violations"] == ["bible/world.json"]
    time.sleep(0.02)
    _w(proj / "bible/world.json", '{"w":"later edit"}')
    out = cg.undo(proj, "r7")
    assert out["restored"] == [] and out["skipped"][0]["path"] == "bible/world.json"
    assert "later edit" in (proj / "bible/world.json").read_text()
    assert cg.undo(proj, "r7", force=True)["restored"]
    assert json.loads((proj / "bible/world.json").read_text()) == {"w": 1}


def test_undo_without_snapshot_only_removes_added_files(proj, tmp_path):
    def mutate():
        _w(proj / "bible/world.json", '{"w":2,"x":1}')
        _w(proj / "edit/new.json", "{}")
    _run(proj, tmp_path, "r8", mutate, snapshot=False)
    out = cg.undo(proj, "r8")
    assert [d["path"] for d in out["restored"]] == ["edit/new.json"]
    assert [s["path"] for s in out["skipped"]] == ["bible/world.json"]


def test_waive_and_blocked_runs(proj, tmp_path):
    _run(proj, tmp_path, "r9", lambda: _w(proj / "bible/world.json", '{"w":2,"x":1}'))
    _run(proj, tmp_path, "r10", lambda: _w(proj / "bible/world.json", '{"w":3,"x":12}'), gate_mode="shadow")
    assert set(cg.gate_blocked_runs(proj)) == {"r9"}                          # shadow 的记录不拦
    assert cg.waive(proj, "r9", "用户认可")["ok"]
    assert cg.gate_blocked_runs(proj) == {}


def test_cli_refuses_undo_from_agent_process(proj, tmp_path, monkeypatch, capsys):
    _run(proj, tmp_path, "r11", lambda: _w(proj / "edit/new.json", "{}"))
    monkeypatch.setenv("VIDEOAGENTS_AGENT", "05-scenes/lighting")
    monkeypatch.setenv("VIDEOAGENTS_PROJECTS_DIR", str(proj.parent))
    assert cg._cli(["undo", "r11", "--project", "demo"]) != 0
    assert (proj / "edit/new.json").exists()


def test_dagcheck_blocks_closing_a_node_whose_run_failed_the_gate(proj, tmp_path):
    _run(proj, tmp_path, "r12", lambda: _w(proj / "bible/world.json", '{"w":2,"x":1}'))
    dag = proj / "runs/dag.json"
    doc = {"nodes": [{"id": "p5-lighting", "agent": "05-scenes/lighting", "state": "done", "run_id": "r12", "deps": []},
                     {"id": "p5-other", "agent": "05-scenes/scene", "state": "running", "run_id": "r12", "deps": []}]}
    dag.write_text(json.dumps(doc))
    errs = dagcheck.gate_errors(dag)
    assert len(errs) == 1 and "p5-lighting" in errs[0] and "r12" in errs[0]
    cg.waive(proj, "r12", "ok")
    assert dagcheck.gate_errors(dag) == []


def test_validators_registry_is_wellformed_and_points_at_repo_scripts():
    vals = cg.load_validators()
    assert vals, "agents/validators.json 应至少登记一条机检"
    for v in vals:
        script = cg.ROOT / v["cmd"][0]
        assert script.is_file(), v["id"]
        assert all(isinstance(p, str) and not p.startswith("/") for p in v["paths"])


def test_validator_runs_once_per_episode_with_changed_groups(proj, tmp_path, monkeypatch):
    calls = []

    class P:
        returncode = 0
        stdout = "ok"
        stderr = ""

    def fake_run(cmd, **kw):
        calls.append(cmd)
        return P()
    monkeypatch.setattr(cg.subprocess, "run", fake_run)
    v = {"id": "demo_check", "paths": ["assets/prompts/*/grp*.json"],
         "cmd": ["code/blocking_bound_check.py", "--project", "{project}", "--ep", "{ep}", "{groups}"]}
    changes = [{"path": "assets/prompts/ep01/grp001.json", "op": "modified"},
               {"path": "assets/prompts/ep01/grp003.json", "op": "added"},
               {"path": "assets/prompts/ep02/grp002.json", "op": "added"},
               {"path": "bible/world.json", "op": "modified"}]
    res = cg.run_checks("demo", proj, changes, validators=[v])
    mine = [c for c in calls if any("blocking_bound_check.py" in str(x) for x in c)]
    assert len(mine) == 2
    tails = sorted(tuple(str(x) for x in c[c.index("--ep"):]) for c in mine)
    assert tails == [("--ep", "ep01", "grp001", "grp003"), ("--ep", "ep02", "grp002")]
    assert all(r["ok"] for r in res if r["id"].startswith("demo_check"))
