"""火山 TTS 音色设计新增 Doubao-音频生成 1.5(Seed Audio 1.5,2026-12-03):两格各自选模型、按用途分流
(出嗓音样本用 Voice Design 格,对白 / 旁白用 Voice Clone 格)、方舟 Key 取用与兜底、1.5 请求体与响应解析。"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules import dialogue_tts as dt  # noqa: E402
from modules import genmedia as gm  # noqa: E402
from modules import voice_library as vl  # noqa: E402

V15 = vl.SEEDAUDIO15_MODEL


def test_seedaudio_model_per_side_and_effective_model():
    pc = {"voice_mode": "design", "design_model": "seed-audio-1.0", "clone_model": V15, "model": "seed-tts-2.0"}
    assert vl.seedaudio_model(pc, "design") == "seed-audio-1.0"
    assert vl.seedaudio_model(pc, "clone") == V15
    # 对白 / 旁白(对白库 key、timed 等)按 Voice Clone 格
    assert vl.effective_model("volcengine", pc) == V15
    # 没存过 / 存的不认识 → 1.0(存量配置两格都是 1.0,对白库 key 不变)
    assert vl.effective_model("volcengine", {"voice_mode": "design"}) == "seed-audio-1.0"
    assert vl.seedaudio_model({"design_model": "seed-audio-9"}, "design") == "seed-audio-1.0"
    # 音色库模式:存量把 1.5 存在 model 里也回落 Seed-TTS 2.0
    assert vl.effective_model("volcengine", {"voice_mode": "library", "model": V15}) == "seed-tts-2.0"
    assert vl.voice_mode("volcengine", {"model": V15}) == "design"


def test_speech_key_only_needed_for_library_or_10():
    assert vl.volc_tts_needs_speech_key({"voice_mode": "library"})
    assert vl.volc_tts_needs_speech_key({"voice_mode": "design"})                         # 默认两格 1.0
    assert vl.volc_tts_needs_speech_key({"voice_mode": "design", "design_model": V15})    # clone 格还是 1.0
    assert not vl.volc_tts_needs_speech_key({"voice_mode": "design", "design_model": V15, "clone_model": V15})


def test_dialogue_mode_and_timed_follow_15():
    assert dt.voice_mode("volcengine", V15) == ("design", "")


def _write_cfg(tmp_path, monkeypatch, tts_volc, extra=None):
    cfg = tmp_path / "genconfig.json"
    cfg.write_text(json.dumps({"tts": {"provider": "volcengine", "volcengine": tts_volc}, **(extra or {})}))
    monkeypatch.setattr(gm, "CONFIG_PATH", cfg)
    monkeypatch.setattr(vl, "CONFIG_PATH", cfg)
    monkeypatch.delenv("ARK_API_KEY", raising=False)
    return cfg


def test_get_config_without_speech_key_when_both_15(tmp_path, monkeypatch):
    _write_cfg(tmp_path, monkeypatch, {"voice_mode": "design", "api_key": "", "model": "seed-tts-2.0",
                                       "design_model": V15, "clone_model": V15})
    cfg = gm.get_config("tts")
    assert cfg["model"] == V15 and cfg["voice_mode"] == "design"
    # 用到 1.0 就仍要语音 Key
    _write_cfg(tmp_path, monkeypatch, {"voice_mode": "design", "api_key": "", "model": "seed-tts-2.0",
                                       "design_model": "seed-audio-1.0", "clone_model": V15})
    with pytest.raises(RuntimeError, match="未配置 API Key"):
        gm.get_config("tts")


def test_seedaudio_cfg_routes_samples_to_design_side():
    cfg = {"provider": "volcengine", "model": "seed-audio-1.0", "design_model": V15, "clone_model": "seed-audio-1.0"}
    assert gm._seedaudio_cfg(cfg, "/p/assets/audio/voice/refs/CHAR-0001_voiceprint.mp3")["model"] == V15
    assert gm._seedaudio_cfg(cfg, "/p/assets/audio/dialogue/ep01/l1.mp3")["model"] == "seed-audio-1.0"
    lib = {"provider": "volcengine", "model": "seed-tts-2.0", "design_model": V15}
    assert gm._seedaudio_cfg(lib, "/x/CHAR-0001_voiceprint.mp3") is lib            # 音色库模式不动


def test_ark_key_prefers_tts_then_shares_image_video(tmp_path, monkeypatch):
    _write_cfg(tmp_path, monkeypatch, {}, {"video": {"volcengine": {"api_key": "ark-video"}},
                                           "image": {"volcengine": {"api_key": "ark-image"}}})
    assert gm._volc_tts_ark_key({"ark_api_key": "ark-tts"}) == "ark-tts"
    assert gm._volc_tts_ark_key({}) == "ark-video"
    _write_cfg(tmp_path, monkeypatch, {})
    monkeypatch.setenv("ARK_API_KEY", "ark-env")
    assert gm._volc_tts_ark_key({}) == "ark-env"


def test_seedaudio15_request_body_and_download(tmp_path, monkeypatch):
    ref = tmp_path / "CHAR-0001_voiceprint.mp3"
    ref.write_bytes(b"ID3fake")
    calls = []

    def fake_request(url, data=None, headers=None, method=None, timeout=120):
        calls.append((url, json.loads(data) if data else None, headers or {}))
        if url == gm.SEEDAUDIO15_URL:
            return json.dumps({"content": {"audios": [{"url": "https://dl.example/a.mp3"}]},
                               "usage": {"duration_ms": 3300, "final_duration_ms": 3200}}).encode()
        return b"MP3BYTES"

    monkeypatch.setattr(gm, "_request", fake_request)
    data, dur = gm._seedaudio_generate({"ark_api_key": "ark-1"}, V15, "@音频1 是嗓音参考……", [ref],
                                       str(tmp_path / "out.mp3"), 1.2)
    assert (data, dur) == (b"MP3BYTES", 3.2)
    url, body, headers = calls[0]
    assert headers["Authorization"] == "Bearer ark-1"
    assert body["model"] == V15 and body["output_format"] == "mp3" and body["watermark"] is False
    assert body["audio_config"] == {"sample_rate": 24000, "speech_rate": 20}
    a, t = body["content"]
    assert a["type"] == "audio_url" and a["role"] == "reference_audio"
    assert a["audio_url"]["url"].startswith("data:audio/mp3;base64,")
    assert t == {"type": "text", "text": "@音频1 是嗓音参考……"}
    assert calls[1][0] == "https://dl.example/a.mp3"


def test_seedaudio15_errors(tmp_path, monkeypatch):
    _write_cfg(tmp_path, monkeypatch, {})
    with pytest.raises(RuntimeError, match="方舟 API Key"):
        gm._seedaudio_generate({}, V15, "x", [], str(tmp_path / "o.mp3"), None)
    monkeypatch.setattr(gm, "_request", lambda *a, **k: json.dumps(
        {"error": {"code": "ModelNotOpen", "message": "not activated"}}).encode())
    with pytest.raises(RuntimeError, match="ModelNotOpen"):
        gm._seedaudio_generate({"ark_api_key": "k"}, V15, "x", [], str(tmp_path / "o.mp3"), None)
    def not_open(*a, **k):
        raise gm._HTTPStatusError(404, gm.SEEDAUDIO15_URL, '{"error":{"code":"ModelNotOpen"}}')
    monkeypatch.setattr(gm, "_request", not_open)
    with pytest.raises(RuntimeError, match="开通管理"):
        gm._seedaudio_generate({"ark_api_key": "k"}, V15, "x", [], str(tmp_path / "o.mp3"), None)
    with pytest.raises(RuntimeError, match="10000"):
        gm._seedaudio_generate({"ark_api_key": "k"}, V15, "字" * 10001, [], str(tmp_path / "o.mp3"), None)


def test_seedaudio10_path_unchanged(tmp_path, monkeypatch):
    """1.0 仍走 openspeech /tts/create + X-Api-Key + references[].audio_data。"""
    ref = tmp_path / "r.mp3"
    ref.write_bytes(b"vp")
    seen = {}

    def fake_request(url, data=None, headers=None, method=None, timeout=120):
        seen.update(url=url, body=json.loads(data), headers=headers)
        return json.dumps({"audio": "TVAz", "original_duration": 2.5}).encode()

    monkeypatch.setattr(gm, "_request", fake_request)
    data, dur = gm._seedaudio_generate({"api_key": "speech-1"}, "seed-audio-1.0", "p", [ref],
                                       str(tmp_path / "o.mp3"), None)
    assert (data, dur) == (b"MP3", 2.5)
    assert seen["url"].endswith("/api/v3/tts/create") and seen["headers"]["X-Api-Key"] == "speech-1"
    assert seen["body"]["model"] == "seed-audio-1.0" and "audio_data" in seen["body"]["references"][0]


def test_clone_support_names_model():
    ok, why = gm.clone_support({"provider": "volcengine", "model": V15})
    assert ok and "1.5" in why
    ok, _ = gm.clone_support({"provider": "volcengine", "model": "seed-tts-2.0"})
    assert not ok


def test_server_saves_15_and_normalizes_unknown(tmp_path, monkeypatch):
    """设置页保存:两格存 1.5 原样保留、ark_api_key 落盘;不认识的模型值回落 1.0;model 字段仍只存音色库档。"""
    import asyncio
    from services.runtime import core
    path = tmp_path / "genconfig.json"
    monkeypatch.setattr(core, "GENCONFIG_PATH", path)
    monkeypatch.setattr(core, "save_state", lambda *a, **k: None)
    monkeypatch.setitem(core.STATE, "ui_lang", "")

    async def no_refresh(cfg):
        return []
    monkeypatch.setattr(core, "_refresh_rh_wf_caches", no_refresh)
    assert core.DEFAULT_GENCONFIG["tts"]["volcengine"]["ark_api_key"] == ""
    asyncio.run(core.api_genconfig_set({"tts": {"provider": "volcengine", "volcengine": {
        "voice_mode": "design", "design_model": V15, "clone_model": "seed-audio-9",
        "ark_api_key": "ark-x", "model": V15}}}))
    v = json.loads(path.read_text())["tts"]["volcengine"]
    assert (v["design_model"], v["clone_model"], v["ark_api_key"], v["model"]) == (
        V15, "seed-audio-1.0", "ark-x", "seed-tts-2.0")
