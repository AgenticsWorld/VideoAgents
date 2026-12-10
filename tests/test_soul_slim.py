"""SOUL 精简版开关与「可写路径与验收」一节(services/runtime/core.py),以及快照的补拍 / 保留规则。
core 首次 import 即钉住数据目录,所以放进 fixture 里 import;不派单、不联网。"""
import json
import time

import pytest

LIGHTING = "05-scenes/lighting"
PLATES = "08-video-gen/shot-plates"


@pytest.fixture
def core(monkeypatch):
    from services.runtime import core as c
    monkeypatch.delenv("VIDEOAGENTS_SOUL_SLIM", raising=False)
    monkeypatch.delenv("VIDEOAGENTS_COMMIT_GATE", raising=False)
    monkeypatch.setitem(c.STATE, "soul_slim_agents", [])
    return c


def test_slim_is_off_by_default_and_original_soul_is_used(core):
    assert LIGHTING in core.soul_slim_available()
    assert not core.soul_slim_on(LIGHTING)
    assert core.load_soul(LIGHTING) == (core.AGENTS_DIR / LIGHTING / "SOUL.md").read_text(encoding="utf-8")


def test_state_and_env_switch(core, monkeypatch):
    monkeypatch.setitem(core.STATE, "soul_slim_agents", [LIGHTING])
    assert core.soul_slim_on(LIGHTING) and not core.soul_slim_on(PLATES)
    assert core.load_soul(LIGHTING) == (core.AGENTS_DIR / LIGHTING / "SOUL.slim.md").read_text(encoding="utf-8")
    monkeypatch.setenv("VIDEOAGENTS_SOUL_SLIM", "")                   # 环境变量设了就以它为准
    assert not core.soul_slim_on(LIGHTING)
    monkeypatch.setenv("VIDEOAGENTS_SOUL_SLIM", "all")
    assert core.soul_slim_on(LIGHTING) and core.soul_slim_on(PLATES)
    monkeypatch.setenv("VIDEOAGENTS_SOUL_SLIM", "01-story/screenplay")   # 没有精简版的成员:仍读原文
    assert not core.soul_slim_on("01-story/screenplay")


def test_slim_souls_have_the_three_sections_and_stay_short(core):
    for aid in core.soul_slim_available():
        d = core.AGENTS_DIR / aid
        slim = (d / "SOUL.slim.md").read_text(encoding="utf-8")
        heads = [l.strip() for l in slim.splitlines() if l.startswith("## ")]
        assert heads == ["## 目标", "## 工具", "## 数据标准"], aid
        assert len(slim) < len((d / "SOUL.md").read_text(encoding="utf-8")), aid
        assert json.loads((d / "agent.json").read_text(encoding="utf-8")).get("writes"), aid


def test_contract_section_lists_writes_tools_and_checks(core, monkeypatch):
    monkeypatch.setattr(core, "ui_lang_code", lambda: "zh")
    sec = core.agent_contract_section(PLATES)
    assert "`directing/*/shot_plates.json`" in sec and "`runs/**`" in sec
    assert "`code/render_shot_plates.py`" in sec
    assert "{project}" not in sec and "<项目>" in sec
    assert "不能关单" not in sec                                         # 只记录模式不提拦截
    monkeypatch.setitem(core.STATE, "commit_gate", "enforce")
    assert "不能关单" in core.agent_contract_section(PLATES)
    assert "`runs/dag.json`" in core.agent_contract_section("00-orchestration/workflow-orchestrator")
    assert "`runs/dag.json`" not in sec
    monkeypatch.setattr(core, "ui_lang_code", lambda: "en")
    assert core.agent_contract_section(PLATES).lstrip().startswith("## Write scope")


def test_every_manifest_parses_and_tools_exist(core):
    n = 0
    for f in core.AGENTS_DIR.glob("*/*/agent.json"):
        man = json.loads(f.read_text(encoding="utf-8"))
        assert isinstance(man.get("writes"), list) and all(isinstance(x, str) and not x.startswith("/")
                                                           for x in man["writes"]), f
        for t in man.get("tools") or []:
            assert (core.ROOT / t).is_file(), (f, t)
        n += 1
    assert n >= 100


def test_snapshot_prune_keeps_protected_snapshots(tmp_path):
    from services.runtime import project_snapshot as ps
    store = tmp_path / "demo"
    now = time.mktime(time.strptime("20260110-120000", ps._STAMP))
    names = [f"20260110-11{m:02d}00" for m in range(6)]                 # 同一天 6 份,新→旧只该留 2 份
    for n in names:
        (store / n).mkdir(parents=True)
    oldest = store / names[0]
    removed = {p.name for p in ps.prune(store, keep=2, days=7, now=now, protect={str(oldest)})}
    assert names[0] not in removed                                      # 提交闸记录引用的撤销基线:保留
    assert removed == set(names[1:4])
    assert sorted(p.name for p in store.iterdir()) == [names[0], names[4], names[5]]
