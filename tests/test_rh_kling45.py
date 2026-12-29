"""Kling 4.5 Preview 多图参考。模拟目录、上传与生成，不使用真实密钥。"""
import asyncio
import json
import re
from pathlib import Path

import pytest

from modules import genmedia, kling45, rh_models, shot_timing
from services.runtime import core

ROOT = Path(__file__).resolve().parents[1]
MODEL = "kling-v4.5-preview/reference-to-video"
LIMITS = dict(max_group_s=45, max_ref_images=9, max_ref_videos=0, max_ref_audios=0)


def test_model_limits_and_prompt_skill(monkeypatch, tmp_path):
    cfg = tmp_path / "genconfig.json"
    cfg.write_text(json.dumps({"video": {"provider": "rhapi", "rhapi": {"model": MODEL}}}))
    monkeypatch.setattr(core, "GENCONFIG_PATH", cfg)
    monkeypatch.setattr(core, "PROJECTS_DIR", tmp_path)
    monkeypatch.setattr(rh_models, "CACHE_DIR", tmp_path / "catalog")
    monkeypatch.delenv("VIDEOAGENTS_USER_JWT", raising=False)
    project = tmp_path / "demo"
    project.mkdir()
    sg = dict(LIMITS, preset="kling45")
    core._validate_shot_group(sg)
    (project / "settings.json").write_text(json.dumps({"shot_group": sg}))
    assert asyncio.run(core.api_video_model_get())["family"] == "kling45"
    assert core.video_model_caps(MODEL) == dict(LIMITS, max_ref_video_s=0)
    assert core.SKILL_ACTIVATIONS[core.PROMPT_SKILL_KLING45]["kind"] == "conditional"
    group = core.resolve_group_settings("demo", "ep01", "grp001")
    assert (group["ref_cap"], group["vref_cap"], group["vref_cap_s"]) == (9, 0, 0)
    assert group["skill_id"] == core.PROMPT_SKILL_KLING45
    assert group["skill_path"] == core.KLING45_PE_SKILL
    role = core.build_role_prompt(core.PROMPT_AGENT_ID, "demo")
    assert core.KLING45_PE_SKILL in role and core.KLING4_PE_SKILL not in role
    kind = shot_timing.model_kind(MODEL)
    assert kind == shot_timing.model_kind(group["skill_id"]) == "kling45"
    prompt = shot_timing.apply_prompt("Shot 1: A.\n\nShot 2: B.", [20, 25], 45, kind, True)
    assert "20-45秒" in prompt
    assert shot_timing.check_prompt(prompt, [20, 25], 45, kind, "grp001") == ([], [])


def test_six_image_skill_example():
    skill = (ROOT / core.KLING45_PE_SKILL).read_text()
    example = skill.split("```text\n", 1)[1].split("```", 1)[0]
    converted = kling45.rh_prompt(example, 6)
    assert set(re.findall(r"@image_(\d+)", converted)) == set("123456")
    assert shot_timing.check_prompt(example, [3, 3], 6, shot_timing.model_kind(MODEL), "grp001") == ([], [])


def test_both_preset_buttons_match_limits():
    html = (ROOT / "apps/web/static/index.html").read_text()
    assert html.count('data-preset="kling45">Kling 4.5</button>') == 2
    preset = re.search(r"\n\s*kling45:\{([^}]+)\}", html).group(1)
    assert {k: int(v) for k, v in re.findall(r"(\w+):(\d+)", preset)} == LIMITS


@pytest.mark.parametrize("model", ["kling-v4.5-preview/image-to-video", "kling-v4.5-preview/text-to-video",
                                   "kling-v4/omni-video", "kling-v4.50-preview/reference-to-video"])
def test_different_endpoints_do_not_inherit_reference_limits(model):
    assert core.video_family_for(model) == ""
    assert core.auto_prompt_skill_for_model(model) == ""
    assert core.video_model_caps(model) is None


@pytest.fixture
def catalog(tmp_path, monkeypatch):
    monkeypatch.setattr(rh_models, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(rh_models, "_CACHED_LIST_MEMO", {})
    index = b"- Standard Model API > image-to-video [Other](https://example.org/api-1.md)"
    monkeypatch.setattr(rh_models, "_http", lambda url, **kw: index if url.endswith("llms.txt") else b"doc")
    monkeypatch.setattr(rh_models, "_parse_doc", lambda text: ("other/image-to-video", {"required": [], "properties": {}}))
    return rh_models.catalog("ai")


def test_catalog_fallback_and_online_precedence(catalog, monkeypatch):
    assert [m["id"] for m in catalog].count(MODEL) == 1
    assert MODEL in {r["id"] for r in rh_models.cached_list("ai", "video")}
    assert MODEL not in {r["id"] for r in rh_models.list_models("cn", "video")}
    schema = {"required": [], "properties": {"prompt": {"type": "string", "description": "online"}}}
    monkeypatch.setattr(rh_models, "_parse_doc", lambda text: (MODEL, schema))
    assert [r["schema"] for r in rh_models.catalog("ai", refresh=True) if r["id"] == MODEL] == [schema]


def submit(prompt, refs, duration=3, resolution="480p", first="", last="", **kw):
    cfg = {"site": "ai", "model": MODEL, "api_key": "test"}
    return genmedia._video_rhapi(cfg, prompt, first, last, duration, resolution, "9:16", None, "out", refs=refs, **kw)


@pytest.mark.parametrize("n,seconds,res", [(1, 3, "480p"), (9, 45, "1080p")])
def test_reference_order_and_body(catalog, monkeypatch, n, seconds, res):
    monkeypatch.setattr(rh_models, "upload", lambda site, key, p: "url/" + p)
    monkeypatch.setattr(genmedia, "_rh_api_run", lambda cfg, entry, body, *args: ((entry["id"], body), {}))
    monkeypatch.setattr(genmedia, "_save", lambda data, output: data)
    refs = [f"{i}.png" for i in range(1, n + 1)]
    prompt = " ".join(f"[Image {i}]" for i in range(1, n + 1)) + ' 店员@Image 1：“{你好}”'
    mid, body = submit(prompt, refs, seconds, res)
    assert mid == MODEL
    assert body == {"prompt": " ".join(f"@image_{i}" for i in range(1, n + 1)) + " 店员@image_1：“你好”",
                    "imageUrls": ["url/" + p for p in refs], "duration": str(seconds),
                    "resolution": res, "aspectRatio": "9:16"}
    assert kling45.rh_prompt("@image_1 说{保留 [Image 2]}", 1) == "@image_1 说“保留 [Image 2]”"


@pytest.mark.parametrize("n,prompt,kwargs,reason", [
    (0, "无图", {}, "1–9"), (10, "超限", {}, "1–9"),
    (2, "[Image 1]", {}, "缺少 @image_2"), (1, "@image_2", {}, "引用了 @image_2"),
    (1, "[Image 0]", {}, "引用了 @image_0"), (1, "[Image 1]", {"first": "a"}, "首尾帧"),
    (1, "[Image 1]", {"last": "b"}, "首尾帧"), (1, "[Image 1]", {"audio_refs": ["a"]}, "参考音频"),
    (1, "[Image 1]", {"video_refs": ["v"]}, "参考视频"),
])
def test_invalid_refs_stop_before_upload(catalog, monkeypatch, n, prompt, kwargs, reason):
    monkeypatch.setattr(rh_models, "upload", lambda *a: pytest.fail("unexpected upload"))
    with pytest.raises(RuntimeError, match=reason):
        submit(prompt, ["img"] * n, **kwargs)
