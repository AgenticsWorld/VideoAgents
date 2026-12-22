#!/usr/bin/env python3
"""3D Motion 宿主命令。制作协议见 agents/workflows/motion3d.md。"""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _common import reexec_with_host_python  # noqa: E402
from modules import codevideo as cv, motion3d as mt  # noqa: E402
from modules.codevideo import CodeVideoError, audio, render, timeline  # noqa: E402


def ff(*args):
    result = subprocess.run([cv.ffmpeg(), "-hide_banner", "-loglevel", "error", "-y", *args],
                            capture_output=True, text=True)
    if result.returncode:
        raise CodeVideoError(result.stderr[-1000:])


def references(base):
    """每个参考视频只取九个静帧。保留源文件，独立目录避免同名冲突。"""
    dest = base / mt.NS / "references"
    for src in sorted((base / "refs/video").glob("*")):
        if src.suffix.lower() not in (".mp4", ".mov", ".webm", ".mkv", ".m4v"):
            continue
        if not mt.asset(base, src.relative_to(base).as_posix()):
            continue
        duration = float(audio.probe(src).get("format", {}).get("duration", 0))
        if not duration > 0:
            raise CodeVideoError(f"无法读取视频时长：{src.name}")
        folder = dest / src.name
        folder.mkdir(parents=True, exist_ok=True)
        ff("-i", src, "-vf", f"fps=9/{duration}:start_time=0,scale='min(960,iw)':-2",
           "-frames:v", "9", "-q:v", "2", folder / "%02d.jpg")
        print(src.name, folder)


async def styles(base, tl):
    dest = base / mt.NS / "styles"
    dest.mkdir(parents=True, exist_ok=True)
    async with render.Session(base, tuple(tl["size"])) as session:
        page = await session.page()
        for direction in mt.DIRECTIONS:
            for i in range(1, 4):
                await page.page.evaluate("([d, i]) => window.styleFrame(d, i)", [direction, i])
                page.check()
                mt.atomic_write(dest / f"{direction}{i}.png", await page.png())
        if page.external:
            raise CodeVideoError("风格帧引用了外部资源")


def shot(base, tl, key):
    sec = timeline.section_of(tl, key)
    render.render(base, sections=[sec["id"]], workers=1)
    gid = sec["group_id"]
    video = render.clip_paths(base, gid)[0]
    folder = base / mt.NS / "shots" / gid
    folder.mkdir(parents=True, exist_ok=True)
    length = sec["f1"] - sec["f0"]
    for pct, frame in [(0, 0), (50, length // 2), (100, length - 1)]:
        # 从实际 MP4 精确取帧，末帧不越界到下一镜。
        path = folder / f"{pct}.png"
        ff("-i", video, "-vf", f"select=eq(n\\,{frame})", "-frames:v", "1", "-f", "image2",
           path.with_suffix(".tmp.png"))
        path.with_suffix(".tmp.png").replace(path)


def master(base, tl):
    root = base / mt.NS
    previous = mt.read_json(root / "review.json")
    n = previous.get("round", 0) + 1
    if n > 3:
        raise CodeVideoError("已到三轮审片上限，停止并交接")
    if n > 1 and not mt.asset(base, f"{mt.NS}/review/round{n-1}/REVIEW.md"):
        raise CodeVideoError("尚缺上一轮审片记录")
    for s in tl["sections"]:
        if not all(mt.asset(base, f"{mt.NS}/shots/{s['group_id']}/{f}.png") for f in (0, 50, 100)):
            raise CodeVideoError(f"{s['id']} 缺少抽帧，请重新运行 shot")
    audio.master(base)
    dest = root / "review" / f"round{n}"
    dest.mkdir(parents=True, exist_ok=True)
    ff("-i", base / mt.MASTER, "-vf", "fps=2:start_time=0:round=up,scale='min(960,iw)':-2",
       "-q:v", "2", dest / "%05d.jpg")
    report = {"round": n, "master": mt.asset(base, mt.MASTER), "interval_s": 0.5,
              "selection": mt.asset(base, f"{mt.NS}/selection.json")}
    mt.atomic_write(root / "review.json", json.dumps(report).encode())
    print(f"第 {n} 轮审片：{dest}")


async def export(base, tl):
    root = base / mt.NS
    signed = mt.read_json(root / "master-signoff.json")
    if not signed.get("revision") or signed["revision"] != mt.review_version(base):
        raise CodeVideoError("请先审阅并签字确认当前母版 (MTH3)")
    if any(x["state"] != "fresh" for x in render.status(base)):
        raise CodeVideoError("工程已变化，请先重新渲染并审片")
    dest = root / "exports"
    dest.mkdir(parents=True, exist_ok=True)
    # 第二画幅按新视口重新构图，复用已审母版声轨，不改项目的时间轴、段缓存或台账。
    with tempfile.TemporaryDirectory(dir=dest) as tmp:
        for label, preset in (("16x9", "youtube"), ("9x16", "douyin")):
            size = cv.render_size({"output": {**cv.project_settings(base)["output"], "aspect_preset": preset}})
            target = Path(tmp) / f"{label}.mp4"
            if list(size) == tl["size"]:
                shutil.copyfile(base / mt.MASTER, target)
            else:
                silent = Path(tmp) / "video.mp4"
                async with render.Session(base, size) as session:
                    page = await session.page()
                    await render._encode(page, range(tl["frames"]), tl["fps"], silent)
                ff("-i", silent, "-i", base / mt.MASTER, "-map", "0:v", "-map", "1:a",
                   "-c", "copy", "-movflags", "+faststart", target)
            target.replace(dest / target.name)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("cmd", choices=["references", "styles", "shot", "master", "export"])
    ap.add_argument("--project", required=True)
    ap.add_argument("--section", help="镜头的 section id 或 grp 编号")
    args = ap.parse_args()
    if args.cmd == "shot" and not args.section:
        ap.error("shot 需要 --section")
    reexec_with_host_python()
    base = cv.project_base(args.project)
    if cv.project_block(base).get("type") != "3d-motion":
        raise CodeVideoError("请指定 3D Motion 项目")
    if args.cmd == "references":
        return references(base)
    mt.require_board(base)
    tl = timeline.load(base)
    if args.cmd == "styles":
        asyncio.run(styles(base, tl))
    elif not mt.selection(base):
        raise CodeVideoError("请先在 3D Motion 预览页选择当前风格并签字 (MTH2)")
    elif args.cmd == "shot":
        shot(base, tl, args.section)
    elif args.cmd == "master":
        master(base, tl)
    else:
        asyncio.run(export(base, tl))


if __name__ == "__main__":
    try:
        main()
    except (CodeVideoError, OSError, ValueError) as exc:
        sys.exit(str(exc))
