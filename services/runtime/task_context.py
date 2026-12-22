#!/usr/bin/env python3
"""Load task material for a console run or read it locally for an external harness."""
import argparse
import json
import os
import sys
import urllib.error
from pathlib import Path

if __package__:
    from .skill_report import post
else:
    from skill_report import post


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", help="read local project context without a console run")
    parser.add_argument("--report", choices=("running", "waiting", "done", "error"),
                        help="report external progress only, without loading context")
    parser.add_argument("--note", default="", help="short public progress message for the WebUI")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--node")
    choice.add_argument("--role")
    parser.add_argument("--ep")
    parser.add_argument("--group")
    parser.add_argument("--offset", type=int, default=0, help="character offset in material")
    args = vars(parser.parse_args(argv))
    start = args.pop("offset")
    project = args.pop("project")
    report, note = args.pop("report"), args.pop("note")
    if project is None and (report or note):
        parser.error("external progress requires --project")
    if project is None and not (args["node"] or args["role"]):
        parser.error("specify --node or --role for a console run")
    if start < 0:
        parser.error("offset must be nonnegative")
    try:
        if project is None:
            material = json.loads(post("task-context", args))["text"]
        else:
            if not __package__:
                sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
            from services.runtime import core, harness
            try:
                if not report:
                    material = core.external_task_context(project, args)
                if report or (start == 0 and os.getenv("VIDEOAGENTS_EXTERNAL") == "1"):
                    base = core._proj_base(core.require_project_slug(project))
                    harness.report(core.RUNTIME_DIR, base, report or "running", args["node"], note)
                if report:
                    return 0
            except core.ServiceError as exc:
                print(exc.detail, file=sys.stderr)
                return 1
    except urllib.error.HTTPError as exc:
        print(exc.read().decode(), file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError) as exc:
        print(f"加载专业规范失败: {exc}", file=sys.stderr)
        return 1
    end = min(len(material), start + 6000)
    print(f"专业规范 {start}–{end} / {len(material)}")
    print(material[start:end])
    if end < len(material):
        print(f"尚未读完。保持其他参数不变，继续使用 --offset {end}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
