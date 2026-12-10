# 自研工具(agent tools)

系统不限制成员(Agent)自己开发工具。工具保存在独立目录、跨项目复用;权限、事务、验收、撤销由提交闸保证(`docs/commit_gate.md`),不因工具是谁写的而改变。

实现:`modules/agent_tools.py`(纯标准库)、`code/agent_tool.py`、`code/submit_tool.py`;运行提示词「自研工具」一节由 `services/runtime/core.py` 的 `agent_tools_prompt_section` 生成。

## 目录

```
<数据目录>/agent-tools/<类别>/<成员>/<工具名>/
  tool.json        清单
  main.py          入口(名字由 tool.json 的 entry 定)
  …                其它源文件(合计 ≤ 12 个、≤ 400 KB)
<数据目录>/agent-tools/.usage.jsonl    使用台账(宿主写)
<数据目录>/agent-tools/.trash/         界面上删除的工具挪到这里
```

`VIDEOAGENTS_AGENT_TOOLS_DIR` 可改位置。只服务某个项目一次的脚本仍放项目 `code/`,不进这里。

`tool.json`:

```json
{
  "name": "prompt-ref-audit",
  "summary": "一句话说明它做什么",
  "entry": "main.py",
  "usage": "python3 code/agent_tool.py run prompt-ref-audit -- --project <slug> --ep <ep>",
  "kind": "tool",
  "fixes": ""
}
```

`kind` 为 `fix` 时 `fixes` 写它所改的宿主脚本(仓库相对路径)。`author`、`created_at`、`created_run`、`fixes_sha256` 由宿主补。

## 命令

```sh
python3 code/agent_tool.py new <名字> --summary "<一句话>" [--fixes code/<原脚本>.py]
python3 code/agent_tool.py check [<工具>]
python3 code/agent_tool.py list [--all] [--json]
python3 code/agent_tool.py run <工具> -- <参数…>
python3 code/agent_tool.py path <工具>
```

`run` 以当前成员的身份执行(`PYTHONPATH` 带上仓库的 `code/`、`modules/`),并把退出码记进使用台账。

## 两级工具

- **内核**:只能调用,不能替代或绕过。`new --fixes` 指向内核路径会被拒绝。清单是 `modules/agent_tools.py` 的 `KERNEL_PATHS`:`services/`(派单与状态、删除守卫、提交闸、快照)、`apps/`、`.claude/`、`modules/genmedia.py`(媒体生成与计费)、`modules/file_lock.py`、`code/_common.py`(锁与原子写)、`code/post_apply.py`(后期落盘),以及自研工具与提交本身的几个文件。
- **普通宿主脚本**:照其用法调用;有缺陷或做不到本单要求时,可以用 `--fixes` 复制一份作底改好,保留原脚本内置的机检。
- **验收机检**永远跑仓库自带的版本。成员写的机检只作自查。

`check` 的静态规则:读 `genconfig.json` 或密钥、直连生成渠道域名、读写 `runs/dag.json` / `runs/gates` / `runs/commit_gate`、硬编码绝对路径为错误;`shutil.rmtree`、`shell=True` 为提醒。

## 状态

宿主按清单与使用台账推导,不由成员填写:

| 状态 | 含义 |
|---|---|
| 不合格 `invalid` | 清单或静态规则不过,不能运行 |
| 草稿 `draft` | 还没有通过的运行 |
| 试用中 `trial` | 当前版本已有通过的运行,未到门槛 |
| 候选 `candidate` | 当前版本(按源码哈希)在 3 次不同的运行里通过;运行所在的提交闸记录未过的不算 |
| 已退役 `retired` | 改好版本所对应的宿主原脚本之后变了(多半是修复已合入),或仓库 `code/` 下已有与工具同名的脚本;不再列给成员,用仓库那份 |

源码一改,哈希变化,通过次数从头计。

## 谁能用

- 写它的成员:随时可用。
- 其他成员:用户在「设置 → 高级 → 自研工具」勾选「全员可用」后可见、可用(`state.json` 的 `agent_tools_enabled`)。
- 界面上可以看源码、删除(挪进 `.trash/`)。

## 提交给开发者

取代原来的 Issue 反馈。条目列在 Web 客户端左下角「待提交工具」,由用户确认后到浏览器提交 GitHub Issues。

| 情形 | 怎么登记 | 标签 |
|---|---|---|
| 新工具达到候选门槛 | 宿主在运行收尾自动登记(也可 `submit_tool.py tool <工具>`) | `agent-tool` |
| 宿主脚本的改好版本 | 成员 `submit_tool.py fix <工具> --body-file <说明.md>` | `agent-tool-fix` |
| 内核 / `modules/` 共享库 / 规约矛盾 | 成员 `submit_tool.py report --type bug\|feature …`(纯文字) | `bug` / `enhancement` |

- 工具条目的正文带清单与全部源码,放不进预填链接:链接只预填标题与标签,点「提交」时客户端把正文复制到剪贴板,用户粘贴到页面正文框。
- 登记时宿主脱敏(路径、项目名、密钥),并扫描源码里的项目名与较长的中文字符串字面量,在条目上提醒用户核对。
- 同一工具未提交的旧版本条目会被新版本替换;按「类型 + 工具 id + 源码哈希」去重。
- 提交开关沿用 Issue 反馈的开关(默认开)。
