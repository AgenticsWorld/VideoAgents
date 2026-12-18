"""RH HappyWan Standard / Prime. No credentials, uploads or paid requests."""
import asyncio
import json
import re
import runpy
from pathlib import Path

import pytest

from modules import continuity_refs, genmedia, rh_models, shot_timing, whitebox_refs
from services.runtime import core

ROOT = Path(__file__).resolve().parents[1]
LIMITS = dict(max_group_s=45, max_ref_images=50, max_ref_videos=10, max_ref_audios=10)
BASE = "alibaba/happywan-standard/"


@pytest.mark.parametrize("tier", ["standard", "prime"])
@pytest.mark.parametrize("task", ["text-to-video", "image-to-video", "reference-to-video"])
def test_rh_family_limits_and_timing(tier, task):
    model = f"alibaba/happywan-{tier}/{task}"
    assert core.video_family_for(model) == "happywan"
    assert core.video_model_caps(model) == dict(LIMITS, max_ref_video_s=45)
    assert core.auto_prompt_skill_for_model(model) == core.PROMPT_SKILL_HAPPYWAN
    assert continuity_refs.video_caps(model, "rhapi") == (10, 45.)
    assert whitebox_refs._model_caps(model) == {"max_ref_videos": 10, "max_total_s": 45}
    kind = shot_timing.model_kind(model)
    assert kind == shot_timing.model_kind(core.PROMPT_SKILL_HAPPYWAN) == "happywan"
    text = shot_timing.apply_prompt("Shot 1: A.\n\nShot 2: B.", [20, 25], 45, kind, True)
    assert "20-45秒" in text
    assert shot_timing.check_prompt(text, [20, 25], 45, kind, "g") == ([], [])


def test_project_preset_and_auto_skill(tmp_path, monkeypatch):
    cfg = tmp_path / "genconfig.json"
    cfg.write_text(json.dumps({"video": {"provider": "rhapi", "rhapi": {"model": BASE + "reference-to-video"}}}))
    monkeypatch.setattr(core, "GENCONFIG_PATH", cfg)
    monkeypatch.delenv("VIDEOAGENTS_USER_JWT", raising=False)
    monkeypatch.setattr(core, "PROJECTS_DIR", tmp_path)
    monkeypatch.setattr(rh_models, "CACHE_DIR", tmp_path / "rh_models")
    project = tmp_path / "demo"
    project.mkdir()
    sg = dict(LIMITS, preset="happywan")
    core._validate_shot_group(sg)
    for key, value in LIMITS.items():
        with pytest.raises(core.ServiceError):
            core._validate_shot_group({**sg, key: value + 1})
    (project / "settings.json").write_text(json.dumps({"shot_group": sg}))
    assert asyncio.run(core.api_video_model_get())["family"] == "happywan"
    assert core.max_group_ref_images("demo") == 50
    assert runpy.run_path(str(ROOT / "code/check_av_sync.py"))["project_max_group_s"](project) == 45
    group = core.resolve_group_settings("demo", "ep01", "grp001")
    assert (group["ref_cap"], group["vref_cap"], group["vref_cap_s"]) == (50, 10, 45)
    assert group["skill_id"] == core.PROMPT_SKILL_HAPPYWAN
    assert group["skill_path"] == core.HAPPYWAN_PE_SKILL
    assert core.HAPPYWAN_PE_SKILL in core.build_role_prompt(core.PROMPT_AGENT_ID, "demo")
    assert core.auto_prompt_skill_for_model("alibaba/wan-3.0") == core.PROMPT_SKILL_WAN30
    assert core.video_family_for("alibaba/happyhorse-1.1/image-to-video") == ""


def test_model_limits_ui():
    html = (ROOT / "apps/web/static/index.html").read_text()
    assert html.count('data-preset="happywan">HappyWan</button>') == 2
    preset = re.search(r"\n\s*happywan:\{([^}]+)\}", html).group(1)
    assert {k: int(v) for k, v in re.findall(r"(\w+):(\d+)", preset)} == LIMITS
    for prefix in ("sg", "npsg"):
        for field, limit in (("maxs", 45), ("imgs", 50)):
            assert re.search(fr'id="{prefix}-{field}"[^>]*max="{limit}"', html)


def test_rh_request_routing_and_submission(monkeypatch):
    common = {"prompt": {"type": "string"}, "duration": {"type": "string", "enum": ["auto", "5", "45"]}}
    tasks = {"text-to-video": {}, "image-to-video": {"firstFrameUrl": {"type": "string"}},
             "reference-to-video": {k: {"type": "array", "maxItems": n}
                                    for k, n in (("imageUrls", 50), ("videoUrls", 10), ("audioUrls", 10))}}
    entries = rh_models._with_caps([{"id": BASE + task, "schema": {"required": ["duration"], "properties": {**common, **extra}}}
                                    for task, extra in tasks.items()])
    monkeypatch.setattr(rh_models, "catalog", lambda site, refresh=False: entries)
    ref = BASE + "reference-to-video"
    assert rh_models.pick_video_entry("ai", ref, False, False, 0, 0, 0)["task"] == "text-to-video"
    assert rh_models.pick_video_entry("ai", ref, True, False, 0, 0, 0)["task"] == "image-to-video"
    monkeypatch.setattr(rh_models, "upload", lambda site, key, p: "url/" + p)
    monkeypatch.setattr(genmedia, "_audio_duration_s", lambda p: 4.5)
    monkeypatch.setattr(genmedia, "_rh_api_run", lambda cfg, entry, body, *args: ((entry["id"], body), {}))
    monkeypatch.setattr(genmedia, "_save", lambda data, output: data)
    args = ({"site": "ai", "model": BASE + "text-to-video", "api_key": "test"},
            '[Image 50] [Video 10] [Audio 1] “{等等！}”', "", "", 45, "720p", "16:9", None, "out")
    mid, body = genmedia._video_rhapi(*args, refs=list(map(str, range(50))), video_refs=["v"]*10, audio_refs=["a"]*10)
    assert mid == ref and body["duration"] == "45"
    assert body["prompt"] == "图50 视频10 音频1 “等等！”"
    assert body["imageUrls"][-1] == "url/49" and len(body["audioUrls"]) == len(body["videoUrls"]) == 10
    monkeypatch.setattr(genmedia, "_audio_duration_s", lambda p: 23.)
    with pytest.raises(RuntimeError, match="参考音频"):
        genmedia._video_rhapi(*args, audio_refs=["a", "b"])
    with pytest.raises(RuntimeError, match="参考视频"):
        genmedia._video_rhapi(*args, video_refs=["a", "b"])
