"""火山引擎 / BytePlus 合并为一个「火山引擎」渠道(2026-12-03):生成模型页图像 / 视频段只剩一个「火山引擎」标签,
标签内「接口区域」切国内版(volcengine)/ 海外版(byteplus),默认国内版;渠道 id 与各自 Key / 模型照旧分存。
其它页面的渠道清单里,不是当前区域的那个带 hidden(页面不列,已选中的照常显示)。全部离线。"""
import asyncio
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "apps" / "web" / "static"
core = None   # 测试时才 import,见 _core


@pytest.fixture(autouse=True)
def _core():
    """收集阶段不 import core:core 首次 import 时就定下数据目录,本文件按字母排在 test_audio_separation 等先
    setdefault VIDEOAGENTS_DATA_DIR 的测试之前,提前 import 会让那些测试的临时项目落空(Project not found)。"""
    global core
    from services.runtime import core as mod
    core = mod


@pytest.fixture
def cfg_file(_core, tmp_path, monkeypatch):
    path = tmp_path / "genconfig.json"
    monkeypatch.setattr(core, "GENCONFIG_PATH", path)
    for k in ("VIDEOAGENTS_USER_JWT", "ARK_API_KEY", "BYTEPLUS_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(core, "save_state", lambda *a, **k: None)
    monkeypatch.setitem(core.STATE, "ui_lang", "")

    async def no_refresh(cfg):
        return []
    monkeypatch.setattr(core, "_refresh_rh_wf_caches", no_refresh)
    return path


def _save(body):
    return asyncio.run(core.api_genconfig_set(body))


def _write(path, image=None, video=None):
    path.write_text(json.dumps({"image": image or {}, "video": video or {}}))


def test_default_region_is_volcengine(cfg_file):
    for kind in ("image", "video"):
        assert core.DEFAULT_GENCONFIG[kind]["volcengine"]["region"] == "volcengine"
        assert core.ark_region(core.load_genconfig(), kind) == "volcengine"


def test_region_follows_effective_provider_then_saved_region():
    cfg = {"image": {"provider": "byteplus", "volcengine": {"region": "volcengine"}},
           "video": {"provider": "fal", "volcengine": {"region": "byteplus"}}}
    assert core.ark_region(cfg, "image") == "byteplus"      # 生效渠道是方舟之一:就是它
    assert core.ark_region(cfg, "video") == "byteplus"      # 否则按存的区域
    assert core.ark_region({"video": {"provider": "fal", "volcengine": {"region": "x"}}}, "video") == "volcengine"
    assert core.ark_hidden(cfg, "image", "volcengine") and not core.ark_hidden(cfg, "image", "byteplus")
    assert not core.ark_hidden(cfg, "image", "fal")


def test_save_syncs_region_and_rejects_bad_region(cfg_file):
    out = _save({"image": {"provider": "byteplus", "volcengine": {"region": "volcengine"}}})["config"]
    assert out["image"]["volcengine"]["region"] == "byteplus"   # 火山引擎标签生效时 provider 与区域一致
    saved = json.loads(cfg_file.read_text())
    assert saved["image"]["provider"] == "byteplus" and saved["image"]["volcengine"]["region"] == "byteplus"
    # 换到别的渠道:区域照存(下次回到火山引擎标签仍是海外版)
    _save({"image": {"provider": "fal", "volcengine": {"region": "byteplus"}}})
    assert core.ark_region(core.load_genconfig(), "image") == "byteplus"
    with pytest.raises(core.ServiceError) as e:
        _save({"video": {"volcengine": {"region": "eu"}}})
    assert e.value.status_code == 400 and "region" in str(e.value.detail)


def test_image_channels_hide_the_other_region(cfg_file):
    _write(cfg_file, image={"provider": "videoagents", "volcengine": {"api_key": "k1", "region": "byteplus"},
                            "byteplus": {"api_key": "k2"}})
    rows = {r["id"]: r for r in core._image_channels()}
    assert rows["volcengine"]["hidden"] and not rows["byteplus"]["hidden"]
    assert not any(r["hidden"] for pid, r in rows.items() if pid not in core.ARK_PROVIDERS)
    _write(cfg_file, image={"provider": "volcengine", "volcengine": {"api_key": "k1", "region": "byteplus"}})
    rows = {r["id"]: r for r in core._image_channels()}
    assert rows["byteplus"]["hidden"] and not rows["volcengine"]["hidden"]   # 生效渠道优先于存的区域


def test_video_options_hide_the_other_region_but_keep_it_valid(cfg_file):
    _write(cfg_file, video={"provider": "fal", "volcengine": {"api_key": "k1"}, "byteplus": {"api_key": "k2"}})
    cfg = core.load_genconfig()
    rows = {r["id"]: r for r in core.video_provider_options(cfg)}
    assert not rows["volcengine"]["hidden"] and rows["byteplus"]["hidden"]
    # 隐藏的仍在清单里、仍算已配置:存量的集级 / 组级 / 画板选择照常校验与生效
    assert rows["byteplus"]["configured"] and core.episode_provider_models(cfg, "byteplus")
    assert core._canvas_video_channel({"provider": "byteplus", "model": ""})[0] == "byteplus"


def test_models_page_single_volcengine_tab():
    html = (STATIC / "models.html").read_text(encoding="utf-8")
    for kind in ("image", "video"):
        prov = re.search(rf"\n  {kind}:\{{providers:\[([^\]]*)\]", html).group(1)
        assert "'volcengine'" in prov and "'byteplus'" not in prov
    assert "const ARK_KINDS=['image','video'];" in html
    assert re.search(r"const ARK_REGIONS=\[\['volcengine',[^\]]+\],\['byteplus',", html)   # 首项 = 默认国内版
    assert "c.volcengine.region=arkRegion(kind);" in html
    assert "arkRegion(kind):CHAN[kind].eff" in html          # 火山引擎标签生效 → provider = 所选区域
    assert "const prov=arkTab(kind,c.provider);" in html      # 已存 byteplus → 落在火山引擎标签、区域切海外版
    assert "}else if(p==='byteplus'){" not in html


@pytest.mark.parametrize("name", ["image-model-picker.js", "preview_canvas.html", "preview_storyboard.html",
                                  "index.html", "ref-generate.js", "preview_board.html"])
def test_other_pages_name_byteplus_volcengine(name):
    src = (STATIC / name).read_text(encoding="utf-8")
    assert "byteplus:'火山引擎'" in src and "byteplus:'BytePlus'" not in src


@pytest.mark.parametrize("name", ["image-model-picker.js", "preview_canvas.html", "preview_storyboard.html", "index.html"])
def test_other_pages_skip_hidden_channels(name):
    src = (STATIC / name).read_text(encoding="utf-8")
    assert re.search(r"\b[cp]\.hidden\b", src)
    assert "火山引擎(国内版)" in src and "火山引擎(海外版)" in src


def test_new_strings_in_every_dictionary():
    keys = ["国内版(火山方舟)", "海外版(BytePlus ModelArk)", "火山引擎(国内版)", "火山引擎(海外版)",
            "需要支持首尾帧的视频模型:如火山引擎的 Seedance、Fal 的 Kling、ComfyUI 的 H3 FL2VA 工作流;"
            "MiniMax-H3 Ref2VA 这类参考图工作流不收首尾帧"]
    for f in sorted((STATIC / "i18n").glob("*.js")):
        if f.name == "i18n.js":
            continue
        text = f.read_text(encoding="utf-8")
        for k in keys:
            assert text.count(json.dumps(k, ensure_ascii=False) + ":") == 1, (f.name, k)
        assert "如火山 / BytePlus 的 Seedance" not in text
