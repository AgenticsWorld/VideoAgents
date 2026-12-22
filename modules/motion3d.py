"""3D Motion 工作流的产物约定和签字快照。渲染工程复用 codevideo/。"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from urllib.parse import quote

from modules.codevideo import CodeVideoError, project_block, project_settings, render_size, timeline

NS = "motion3d"
DIRECTIONS = ("A", "B", "C")
GATES = {"gt1": "storyboard", "gt2": "styles", "gt3": "review"}
MASTER = "edit/ep01/final.mp4"


def atomic_write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    os.replace(tmp.name, path)


def asset(base: Path, rel: str) -> str | None:
    """只发布项目内非空文件。版本号同时用于刷新浏览器缓存和过期检测。"""
    path = base / rel
    try:
        if path.is_file() and path.resolve().is_relative_to(base.resolve()):
            st = path.stat()
            if st.st_size:
                return f"{quote(rel)}?v={st.st_mtime_ns}-{st.st_size}"
    except (OSError, RuntimeError):
        pass
    return None


def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def style_frames(base: Path) -> dict:
    return {d: [asset(base, f"{NS}/styles/{d}{i}.png") for i in range(1, 4)] for d in DIRECTIONS}


def revision(files: list) -> str | None:
    if not all(files):
        return None
    return hashlib.sha256(json.dumps(files).encode()).hexdigest()


def board_version(base: Path):
    return revision([asset(base, f"{NS}/STORYBOARD.md"), asset(base, "codevideo/timeline.json")])


def style_version(base: Path):
    return revision([board_version(base), asset(base, f"{NS}/STYLES.md"),
                     *[f for row in style_frames(base).values() for f in row]])


def selection(base: Path) -> str | None:
    rec = read_json(base / NS / "selection.json")
    if rec.get("direction") in DIRECTIONS and rec.get("revision") and rec["revision"] == style_version(base):
        return rec["direction"]
    return None


def require_board(base: Path):
    version = board_version(base)
    if not version or read_json(base / NS / "board-signoff.json").get("revision") != version:
        raise CodeVideoError("请先确认当前故事板和时间轴 (MTH1)")


def sign(base: Path, gate: str, cid: str, body: dict, auto: bool):
    if project_block(base).get("type") != "3d-motion":
        raise CodeVideoError("项目类型不是 3D Motion")
    rec = {"confirm_id": cid, "auto": auto}
    if gate == "gt1":
        version = board_version(base)
        if not version:
            raise CodeVideoError("故事板或时间轴尚未生成")
        tl = timeline.load(base)
        if tl["fps"] != project_block(base)["fps"] or any(len(s["shots"]) != 1 for s in tl["sections"]):
            raise CodeVideoError("请按项目帧率制作时间轴，每组只放一个镜头")
        if tl["size"] != list(render_size(project_settings(base))):
            raise CodeVideoError("请按项目画幅与成片分辨率设置时间轴")
        rec["revision"] = version
        name = "board-signoff.json"
    elif gate == "gt2":
        require_board(base)
        direction = body.get("direction")
        version = style_version(base)
        if auto:
            direction = read_json(base / NS / "recommendation.json").get("direction")
        if direction not in DIRECTIONS:
            raise CodeVideoError("请在 3D Motion 预览页选择风格 A、B 或 C 并签字")
        if not version or (not auto and body.get("revision") != version):
            raise CodeVideoError("风格帧不完整或已更新，请刷新预览后重新选择")
        rec.update(direction=direction, revision=version)
        name = "selection.json"
    else:
        require_board(base)
        version = review_version(base)
        if not selection(base) or not version:
            raise CodeVideoError("请先核对当前风格与母版，确保抽帧完整且本轮审片通过 (PASS)")
        rec["revision"] = version
        name = "master-signoff.json"
    atomic_write(base / NS / name, json.dumps(rec, indent=2).encode())


def review_version(base: Path):
    review = read_json(base / NS / "review.json")
    n = review.get("round")
    master = asset(base, MASTER)
    chosen = asset(base, f"{NS}/selection.json")
    if (n not in (1, 2, 3) or not master or review.get("master") != master
            or not chosen or review.get("selection") != chosen):
        return None
    folder = f"{NS}/review/round{n}"
    report = f"{folder}/REVIEW.md"
    if not asset(base, report):
        return None
    with (base / report).open(encoding="utf-8") as fp:
        if fp.readline().strip() != "PASS":
            return None
    tl = timeline.load(base)
    count = (tl["frames"] * 2 + tl["fps"] - 1) // tl["fps"]
    frames = [asset(base, f"{folder}/{i:05}.jpg") for i in range(1, count + 1)]
    return revision([master, chosen, asset(base, report), *frames])


def preview(base: Path) -> dict:
    docs = ["brief.md", "refs/text/transcript.txt", f"{NS}/ASSETS.md", f"{NS}/STORYBOARD.md",
            "codevideo/timeline.json", f"{NS}/STYLES.md", "codevideo/tokens.js",
            f"{NS}/DECISIONS.md", f"{NS}/HANDOFF.md"]
    out = {"docs": {p.split("/")[-1]: asset(base, p) for p in docs}, "styles": style_frames(base),
           "revision": style_version(base), "selection": selection(base), "shots": [], "reviews": [],
           "master": asset(base, MASTER), "exports": {k: asset(base, f"{NS}/exports/{k}.mp4")
                                                     for k in ("16x9", "9x16")}}
    out["mix"] = asset(base, "codevideo/out/mix.wav")
    out["references"] = [file for p in sorted((base / NS / "references").glob("*/[0-9][0-9].jpg"))
                         if (file := asset(base, p.relative_to(base).as_posix()))]
    if out["docs"]["timeline.json"]:
        try:
            for s in timeline.load(base)["sections"]:
                gid = s["group_id"]
                out["shots"].append({"id": s["id"], "title": s.get("title"), "t0": s["t0"], "t1": s["t1"],
                                     "clip": asset(base, f"assets/clips/ep01/{gid}.mp4"),
                                     "frames": [asset(base, f"{NS}/shots/{gid}/{f}.png") for f in (0, 50, 100)]})
        except (CodeVideoError, ValueError, KeyError, TypeError, OSError, AttributeError) as exc:
            out["error"] = str(exc)
    for n in range(1, 4):
        folder = f"{NS}/review/round{n}"
        frames = [asset(base, f"{folder}/{p.name}") for p in sorted((base / folder).glob("[0-9]" * 5 + ".jpg"))]
        report = asset(base, f"{folder}/REVIEW.md")
        if frames or report:
            out["reviews"].append({"round": n, "frames": frames, "report": report})
    return out
