#!/usr/bin/env python3
"""旧入口的兼容垫片:等同 `python3 code/submit_tool.py report …`(纯文字上报宿主问题)。

2026-12-10 起以「带代码的工具提交」取代纯文字 issue 上报(见 code/submit_tool.py、code/agent_tool.py):
能靠自研工具解决的需求 / 普通工具缺陷,写成工具提交;只有自研工具解决不了的宿主问题
(内核、modules/ 共享库、规约自相矛盾)才走纯文字上报。续用旧会话的成员还会按旧提示词调本文件,所以保留。

用法不变:
  python3 code/report_issue.py --type bug|feature --title "<一句话标题>" \\
      --component <仓库相对路径> --body-file <正文.md>
退出码恒为 0。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import submit_tool  # noqa: E402

if __name__ == "__main__":
    sys.argv = [sys.argv[0], "report", *sys.argv[1:]]
    sys.exit(submit_tool.main())
