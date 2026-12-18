#!/usr/bin/env python3
"""Load the current workflow node's professional material in the same creator turn."""
import argparse
import json
import sys
import urllib.error

if __package__:
    from .skill_report import post
else:
    from skill_report import post


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    choice = parser.add_mutually_exclusive_group(required=True)
    choice.add_argument("--node")
    choice.add_argument("--role")
    parser.add_argument("--ep")
    parser.add_argument("--group")
    parser.add_argument("--offset", type=int, default=0, help="character offset in material")
    args = vars(parser.parse_args(argv))
    start = args.pop("offset")
    if start < 0:
        parser.error("offset must be nonnegative")
    try:
        material = json.loads(post("task-context", args))["text"]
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
