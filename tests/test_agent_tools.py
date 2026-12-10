"""自研工具(modules/agent_tools.py)与工具提交(modules/issue_feedback.py 的 tool / tool-fix 条目)。
全部在 tmp_path 里跑:工具目录、使用台账、issue 台账都指到临时目录,不读真实数据、不联网、不发 issue。"""
import importlib
import json
import sys
import urllib.parse
from pathlib import Path

import pytest

from modules import agent_tools as at
from modules import issue_feedback as fb

AGENT = "05-scenes/lighting"
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def base(tmp_path, monkeypatch):
    b = tmp_path / "agent-tools"
    monkeypatch.setenv("VIDEOAGENTS_AGENT_TOOLS_DIR", str(b))
    return b


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(fb, "ISSUES_DIR", tmp_path / "issues")
    monkeypatch.setattr(fb, "STATE_PATH", tmp_path / "state.json")
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    monkeypatch.delenv("VIDEOAGENTS_GITHUB_TOKEN", raising=False)
    return tmp_path / "issues"


def _tool(base, name="ref-audit", summary="核对组提示词里的参考图引用"):
    tdir = at.scaffold(AGENT, name, summary, base=base)
    at.stamp(tdir, AGENT, run_id="run-0")
    return tdir


def _scan(base, tmp_path, **kw):
    return at.scan(base=base, projects_dir=tmp_path / "projects", **kw)


def _one(base, tmp_path, name="ref-audit", **kw):
    return next(t for t in _scan(base, tmp_path, **kw) if t["name"] == name)


def test_scaffold_validates_and_starts_as_draft(base, tmp_path):
    tdir = _tool(base)
    assert tdir == base / AGENT / "ref-audit"
    man, errors, _ = at.validate(tdir)
    assert errors == [] and man["author"] == AGENT and man["kind"] == "tool"
    t = _one(base, tmp_path)
    assert t["id"] == f"{AGENT}/ref-audit" and t["status"] == "draft" and t["ok_runs"] == 0
    with pytest.raises(FileExistsError):
        at.scaffold(AGENT, "ref-audit", "x", base=base)
    with pytest.raises(ValueError):
        at.scaffold(AGENT, "Bad Name", "x", base=base)


def test_candidate_needs_three_distinct_passing_runs_of_the_current_version(base, tmp_path):
    tdir = _tool(base)
    tid, sha = f"{AGENT}/ref-audit", at.content_sha(tdir)
    for rid in ("run-1", "run-1", "run-2"):                       # 同一次运行里调多次只算一次
        at.record_use(tid, sha, rc=0, seconds=0.1, run_id=rid, agent=AGENT, project="demo", base=base)
    at.record_use(tid, sha, rc=1, seconds=0.1, run_id="run-9", agent=AGENT, project="demo", base=base)
    t = _one(base, tmp_path)
    assert t["status"] == "trial" and t["ok_runs"] == 2
    at.record_use(tid, sha, rc=0, seconds=0.1, run_id="run-3", agent=AGENT, project="demo", base=base)
    assert _one(base, tmp_path)["status"] == "candidate"
    (tdir / "main.py").write_text((tdir / "main.py").read_text() + "\n# changed\n")
    t = _one(base, tmp_path)                                      # 源码一改,通过次数从头计
    assert t["status"] == "draft" and t["ok_runs"] == 0 and t["sha256"] != sha


def test_runs_that_failed_the_commit_gate_do_not_count(base, tmp_path):
    tdir = _tool(base)
    tid, sha = f"{AGENT}/ref-audit", at.content_sha(tdir)
    gate = tmp_path / "projects" / "demo" / "runs" / "commit_gate"
    gate.mkdir(parents=True)
    (gate / "run-2.json").write_text(json.dumps({"run_id": "run-2", "ok": False, "mode": "shadow"}))
    for rid in ("run-1", "run-2", "run-3"):
        at.record_use(tid, sha, rc=0, seconds=0.1, run_id=rid, agent=AGENT, project="demo", base=base)
    t = _one(base, tmp_path)
    assert t["ok_runs"] == 2 and t["status"] == "trial"


def test_static_check_rejects_key_access_direct_channels_and_dispatch_files(base, tmp_path):
    for i, line in enumerate(('cfg = open("genconfig.json").read()',
                              'URL = "https://ark.cn-beijing.volces.com/api/v3"',
                              'dag = open("runs/dag.json").read()',
                              'P = "/Users/someone/data/projects/x"')):
        tdir = _tool(base, name=f"bad-{i}")
        (tdir / "main.py").write_text(f"import sys\n{line}\n")
        _, errors, _ = at.validate(tdir)
        assert errors, line
        assert _one(base, tmp_path, name=f"bad-{i}")["status"] == "invalid"
    tdir = _tool(base, name="warn-only")
    (tdir / "main.py").write_text("import subprocess\nsubprocess.run('ls', shell=True)\n")
    _, errors, warnings = at.validate(tdir)
    assert errors == [] and warnings


def test_fix_tools_copy_a_host_script_and_kernel_is_refused(base, tmp_path):
    repo = tmp_path / "repo"
    (repo / "code").mkdir(parents=True)
    (repo / "code" / "demo_check.py").write_text("print('host v1')\n")
    tdir = at.scaffold(AGENT, "demo-check-fix", "修 demo_check 的边界判断", fixes="code/demo_check.py",
                       base=base, repo_root=repo)
    man = at.stamp(tdir, AGENT, run_id="r", repo_root=repo)
    assert man["kind"] == "fix" and man["fixes"] == "code/demo_check.py" and man["fixes_sha256"]
    assert (tdir / "demo_check.py").read_text() == "print('host v1')\n"
    assert _one(base, tmp_path, name="demo-check-fix", repo_root=repo)["status"] == "draft"
    (repo / "code" / "demo_check.py").write_text("print('host v2')\n")          # 原脚本变了:多半已修
    assert _one(base, tmp_path, name="demo-check-fix", repo_root=repo)["status"] == "retired"
    for kernel in ("modules/genmedia.py", "services/runtime/dispatch.py", "code/_common.py", "code/post_apply.py"):
        assert at.is_kernel(kernel)
        with pytest.raises(ValueError):
            at.scaffold(AGENT, "k", "x", fixes=kernel, base=base)
    assert not at.is_kernel("code/storyboard_pose_check.py")


def test_visibility_author_always_others_only_when_enabled(base, tmp_path):
    _tool(base)
    tid = f"{AGENT}/ref-audit"
    assert [t["id"] for t in at.visible_to(AGENT, _scan(base, tmp_path))] == [tid]
    assert at.visible_to("11-qa/timeline-qa", _scan(base, tmp_path)) == []
    tools = _scan(base, tmp_path, enabled={tid})
    assert [t["id"] for t in at.visible_to("11-qa/timeline-qa", tools)] == [tid]
    assert at.resolve_id("ref-audit", AGENT) == tid and at.resolve_id(tid, "11-qa/timeline-qa") == tid


def test_privacy_findings_flag_project_names_and_long_chinese_literals(base):
    tdir = _tool(base)
    (tdir / "main.py").write_text('X = "fengshen3"\nY = "渭水边的老者放下鱼竿,回头望向远处的车队,良久才开口说话,声音低沉而缓慢,像是早已等了很多年"\n')
    found = at.privacy_findings(tdir, ["fengshen3"])
    kinds = {f["type"] for f in found}
    assert kinds == {"project_name", "cjk_literal"}
    assert all(at.format_finding(f) for f in found)


def test_tool_submission_goes_through_clipboard_not_the_prefilled_link(base, tmp_path, ledger):
    tdir = _tool(base)
    tid, sha = f"{AGENT}/ref-audit", at.content_sha(tdir)
    for rid in ("run-1", "run-2", "run-3"):
        at.record_use(tid, sha, rc=0, seconds=0.1, run_id=rid, agent=AGENT, project="demo", base=base)
    tools = _scan(base, tmp_path)
    recs = fb.sync_tool_candidates(tools)
    assert len(recs) == 1
    rec = recs[0]
    assert rec["kind"] == "tool" and rec["state"] == "pending" and rec["tool_id"] == tid
    assert fb.body_via_clipboard(rec)
    url = fb.manual_url(rec)
    q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    assert set(q) == {"title", "labels"} and q["labels"] == ["agent-report,agent-tool"]
    body = fb.full_body(rec)
    assert "## 源码" in body and "def main" in body and sha in body
    assert fb.sync_tool_candidates(_scan(base, tmp_path)) == []              # 同一版本只登记一次
    assert fb.pending_count() == 1


def test_new_version_replaces_the_unsubmitted_record(base, tmp_path, ledger):
    tdir = _tool(base)
    t = _one(base, tmp_path)
    r1 = fb.file_tool(t, tdir)
    (tdir / "main.py").write_text((tdir / "main.py").read_text() + "\n# v2\n")
    r2 = fb.file_tool(_one(base, tmp_path), tdir)
    assert r2["id"] != r1["id"] and r2["tool_sha"] != r1["tool_sha"]
    assert [r["id"] for r in fb.list_issues()] == [r2["id"]]


def test_fix_submission_carries_notes_and_only_text_reports_prefill_the_body(base, tmp_path, ledger):
    repo = tmp_path / "repo"
    (repo / "code").mkdir(parents=True)
    (repo / "code" / "demo_check.py").write_text("print('host v1')\n")
    tdir = at.scaffold(AGENT, "demo-check-fix", "修边界判断", fixes="code/demo_check.py", base=base, repo_root=repo)
    at.stamp(tdir, AGENT, run_id="r", repo_root=repo)
    t = _one(base, tmp_path, name="demo-check-fix", repo_root=repo)
    rec = fb.file_tool(t, tdir, notes="复现:demo_check.py --ep ep01;原脚本把空组当失败")
    assert rec["kind"] == "tool-fix" and "code/demo_check.py" in rec["title"]
    assert "复现与改动说明" in rec["body"] and "空组" in rec["body"]
    assert "body=" not in fb.manual_url(rec)
    bug = fb.file_issue("bug", "dispatch 等待超时后不回收", "现象 / 复现 / 期望", component="services/runtime/dispatch.py")
    assert not fb.body_via_clipboard(bug) and "body=" in fb.manual_url(bug)
    with pytest.raises(Exception):
        fb.file_issue("tool", "x", "y")                                       # 工具条目只能经 file_tool 登记


def test_submission_is_skipped_when_feedback_is_switched_off(base, tmp_path, ledger):
    (tmp_path / "state.json").write_text(json.dumps({"issue_feedback": False}))
    tdir = _tool(base)
    tid, sha = f"{AGENT}/ref-audit", at.content_sha(tdir)
    for rid in ("run-1", "run-2", "run-3"):
        at.record_use(tid, sha, rc=0, seconds=0.1, run_id=rid, agent=AGENT, project="demo", base=base)
    assert fb.sync_tool_candidates(_scan(base, tmp_path)) == []


def test_common_json_helpers(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "modules"))
    monkeypatch.syspath_prepend(str(ROOT / "code"))
    common = importlib.import_module("_common")
    p = tmp_path / "idx" / "ledger.json"
    common.atomic_write_json(p, {"n": 1})
    assert json.loads(p.read_text()) == {"n": 1}

    def bump(doc):
        doc["n"] = doc.get("n", 0) + 1
    out = common.locked_update_json(p, bump)
    assert out == {"n": 2} and json.loads(p.read_text()) == {"n": 2}
    fresh = common.locked_update_json(tmp_path / "idx" / "new.json", lambda d: {**d, "a": 1}, default={"z": 0})
    assert fresh == {"z": 0, "a": 1}
    assert not [x for x in (tmp_path / "idx").iterdir() if x.name.endswith(".tmp")]
