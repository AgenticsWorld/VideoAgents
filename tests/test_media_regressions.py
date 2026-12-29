"""Offline checks for CLI and media task handling."""
import io
import json
import sys

import pytest

from modules import genmedia, scene_panos, time_cost, voice_variants
from modules.codevideo import CodeVideoError, fetch


def test_voice_slug_and_timing():
    assert voice_variants.parse_voiceprint("CHAR-a-b_young_voiceprint.mp3") == ("CHAR-a-b", "young")
    assert time_cost.inner_pauses("等，走；谁？我！走。") == 4
    blocking = {"characters": [{"id": "CHAR-A", "beats": []}],
                "creatures": [{"id": "CRE-B", "beats": [{"action": "起身", "t": 0}, {"action": "跳跃", "t": .1}]}]}
    assert len(time_cost.blocking_beats(blocking)) == 2
    assert len(time_cost.beat_spacing_issues(blocking)) == 1
    assert scene_panos.openings_rule({"key_source": "日光灯管"}, [{"name": "door"}], "night")[0]
    assert not scene_panos.openings_rule({"key_source": "窗外日光"}, [{"name": "door"}], "night")[0]


def test_download_resumes_on_premature_eof(tmp_path, monkeypatch):
    part = tmp_path / "sample.part"
    requests = []

    def open_response(req, timeout):
        requests.append(req.get_header("Range"))
        response = io.BytesIO(b"abc" if len(requests) == 1 else b"def")
        response.status = 200 if len(requests) == 1 else 206
        return response

    monkeypatch.setattr(fetch.urllib.request, "urlopen", open_response)
    monkeypatch.setattr(fetch.time, "sleep", lambda _: None)
    fetch._download("https://example.invalid/pack", part, 6)
    assert requests == [None, "bytes=3-"]
    assert part.read_bytes() == b"abcdef"
    with pytest.raises(CodeVideoError, match="下载不完整"):
        fetch._download("https://example.invalid/pack", part, 100)
    assert part.read_bytes().startswith(b"abcdef")


@pytest.mark.parametrize("kind", ["image", "video"])
def test_prompt_file(tmp_path, monkeypatch, kind):
    source = tmp_path / "prompt.txt"
    source.write_text("正文\n第二行 $HOME\n", encoding="utf-8")
    calls = []
    monkeypatch.setattr(genmedia, "_cmd_" + kind, lambda args: calls.append(args.prompt))
    argv = ["genmedia", kind, "--output", "out", "--prompt-file", str(source)]
    monkeypatch.setattr(sys, "argv", argv)
    genmedia.main()
    assert calls == ["正文\n第二行 $HOME"]
    monkeypatch.setattr(sys, "argv", argv + ["--prompt", "second"])
    with pytest.raises(SystemExit):
        genmedia.main()


def test_videoagents_limits_and_reclaim_metadata(tmp_path, monkeypatch):
    genmedia._check_videoagents_files(["i"] * 9, ["a"])
    with pytest.raises(RuntimeError, match="11"):
        genmedia._check_videoagents_files(["i"] * 9, ["a"], ["v"])
    monkeypatch.setattr(genmedia, "_forbid_dispatch_layer", lambda kind: None)
    task_id = "3fd38092-a00e-4853-8ebc-827f65e16f16"
    task = {"task_id": task_id, "status": 2, "profile_code": "video-test", "cost_usd": "0.5",
            "result": {"artifacts": [{"url": "https://example.invalid/private"}]}}
    monkeypatch.setattr(genmedia, "_videoagents_json", lambda *a, **kw: {"task": task})
    monkeypatch.setattr(genmedia, "_videoagents_download", lambda *a: b"video")
    path = tmp_path / "sample.mp4"
    genmedia.reclaim_video(task_id, str(path))
    usage = json.loads(path.with_suffix(".meta.json").read_text())["usage"]
    assert usage["cost_usd"] == "0.5" and usage["model"] == "video-test"
    ledger = (tmp_path / "usage_ledger.jsonl").read_text()
    assert task_id in ledger and "private" not in ledger


def test_runninghub_reclaim_never_creates_or_cancels(tmp_path, monkeypatch):
    monkeypatch.setattr(genmedia, "_forbid_dispatch_layer", lambda kind: None)
    monkeypatch.setattr(genmedia, "get_config", lambda *args: {"mode": "rh_cn", "rh_api_key": "dummy", "rh_workflow_id": "10"})
    calls = []

    def query(base, key, path, payload, timeout):
        calls.append(path)
        assert payload == {"taskId": "123"}
        return {"code": 0, "data": "SUCCESS"}

    monkeypatch.setattr(genmedia, "_rh_post", query)
    monkeypatch.setattr(genmedia, "_rh_download_output", lambda *args: args[3])
    monkeypatch.setattr(genmedia, "RH_POLL_INTERVAL", 0)
    output = str(tmp_path / "test.mp4")
    assert genmedia.reclaim_video("123", output, runninghub=True) == output
    monkeypatch.setattr(genmedia, "COMFY_TIMEOUT", 0)
    with pytest.raises(RuntimeError, match="未取消"):
        genmedia.reclaim_video("123", output, runninghub=True)
    assert calls == ["/task/openapi/status"]


def test_videoagents_bad_profile_fails_before_upload():
    profile = {"profile_code": "bad", "media_type": genmedia.VIDEOAGENTS_MEDIA_TYPES["music"],
               "token_schema": {"version": 1, "media_type": "music",
               "parameters": {"duration": {"targets": [{"input": "top_k"}]}}}}
    with pytest.raises(RuntimeError, match="duration"):
        genmedia._videoagents_payload(profile, {"duration": 12}, {})


def test_videoagents_video_metadata_allowlist(tmp_path, monkeypatch):
    profile = {"profile_code": "selected", "media_type": 1, "token_schema": {"version": 1, "media_type": "video", "parameters": {"prompt": {}}}}
    task = {"task_id": "job", "status": 2, "consume_coins": 7, "api_key": "exclude",
            "result": {"artifacts": [{"url": "https://example.invalid/token"}]}}
    monkeypatch.setattr(genmedia, "_videoagents_profile", lambda *args: profile)
    monkeypatch.setattr(genmedia, "_videoagents_json", lambda *args, **kwargs: {"task": task})
    monkeypatch.setattr(genmedia, "_videoagents_download", lambda *args: b"video")
    monkeypatch.setattr(genmedia, "_probe_video_meta", lambda path: {"width": 1280, "height": 720})
    output = tmp_path / "sample.mp4"
    genmedia._generate_video_with({"provider": "videoagents", "_user_resolution": True}, "hello", str(output),
                                  "", "", 5, "720p", "16:9", 1, [], [], False, "", [], "")
    usage = json.loads(output.with_suffix(".meta.json").read_text())["usage"]
    assert usage["consume_coins"] == 7 and usage["usage_status"] == "reported"
    assert "exclude" not in str(usage) and "example.invalid" not in str(usage)
