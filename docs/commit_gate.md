# 提交闸(commit gate)

权限、事务隔离、状态校验、撤销四件事由宿主在「运行」和「数据」上保证,不依赖成员用的是哪个工具,也不依赖 SOUL 里的禁令。成员自己开发的工具与宿主工具过的是同一道闸。

实现:`services/runtime/commit_gate.py`(纯标准库),接线在 `services/runtime/core.py` 的 `commit_gate_begin` / `commit_gate_finish`。

## 一次运行里发生什么

1. **起引擎前**:给项目目录建文件索引(路径 → 大小与修改时间),存 `<运行时目录>/commit_gate/<run_id>.idx`;项目自上次快照后有改动时补拍一份快照(`project_snapshot`,仅 macOS 的 APFS 克隆,两次快照至少间隔 `VIDEOAGENTS_SNAPSHOT_MIN_GAP` 秒,缺省 30)。
2. **运行结束**(成功、失败、被停止都算):再建一次索引求差,得到本次运行期间项目里新增 / 修改 / 删除的文件。
3. **判权限**:每条改动按该成员的可写路径归类。
4. **跑机检**:运行状态为 done 且有改动时,执行改动命中的宿主机检。
5. **落记录**:`<项目>/runs/commit_gate/<run_id>.json`。没有改动也没有机检的运行不落记录。

## 可写路径

- 成员自己的:`agents/<类别>/<成员>/agent.json` 的 `writes`;插件成员另加其 `outputs_ns/**`。
- 全员公共:`runs/**`、`code/**`、`qa/defects/**`。
- 调度成员专属:`runs/dag.json`、`runs/gates/**`。
- 宿主自有(不进差集):`runs/commit_gate/**`、`runs/skill_records/**`、`runs/revisions/**`,以及宿主经 `atomic_write_json` 写的文件。

改动的归类:`own` / `common` 合规;`protected`(调度专属路径)与 `out_of_scope`(不在自己与公共的可写路径里)算越界;`foreign` = 落在**此刻同项目还在跑的另一个运行**的可写路径里,文件层面分不清是谁写的,只记录、不判越界;没有 `agent.json` 的成员一律 `unscoped`,不判越界。

`python3 scripts/gen_agent_manifests.py --report` 用运行历史回测清单(当前 98.1% 的历史产物落在清单内);`--write` 重新生成带 `_generated` 键的清单。

## 机检

- 登记表 `agents/validators.json`:产物路径 → 仓库内只读脚本。占位符 `{project}`、`{ep}`(命中路径里的每个集号各跑一次)、`{groups}`(展开成命中的组号,只查这次改到的组,存量问题不算到本次运行头上)。
- 内置两条:`json_valid`(改过的 JSON 能解析)、`ascii_filename`(新文件名只含 ASCII,`novel/`、`refs/` 除外)。
- 永远跑仓库自带的脚本,去掉成员身份环境变量;成员自写的机检不参与。

## 模式

「设置 → 高级 → Agent 高级设置 → 提交闸」,或 `state.json` 的 `commit_gate`;环境变量 `VIDEOAGENTS_COMMIT_GATE` 优先。

| 模式 | 行为 |
|---|---|
| `shadow` 只记录(默认) | 照常建索引、判定、落记录,不影响任何运行与闸门 |
| `enforce` 记录并拦截 | 未过(有越界或机检失败)的运行在对话与 `dispatch.py` 状态输出里标「⛔提交闸未过」;`dispatch.py --wait` 退出码 1;`dagcheck.py` 不允许对应节点置 done |
| `off` 不启用 | 不建索引、不落记录(运行前快照照旧) |

`enforce` 下越界的改动**不自动还原**:运行期间控制台与其它宿主入口也会写项目文件,文件层面分不清是谁写的,所以只标记,由用户决定。

## 查看、撤销、豁免

```sh
python3 services/runtime/commit_gate.py list  --project <slug> [--failed]
python3 services/runtime/commit_gate.py show  <run_id> --project <slug>
python3 services/runtime/commit_gate.py undo  <run_id> --project <slug> [--dry-run] [--path <相对路径> …] [--force]
python3 services/runtime/commit_gate.py waive <run_id> --project <slug> --reason "<原因>"
```

- `undo` 以运行前快照为基线:新增的文件移走,修改与删除的文件从快照还原。只有当快照里的文件与运行开始时的索引一致、且当前文件仍是该运行留下的版本时才动;之后又被改过的文件跳过并列出(`--force` 强制)。被替换下来的文件挪到 `runs/commit_gate/undone/<run_id>/`,不直接删除。
- 没有可用快照(非 macOS、快照已被修剪)的运行只能撤销「新增」类改动。近 24 小时提交闸记录引用的快照(最多 20 份)在修剪时保留。
- `waive` 记一条豁免,对应节点可以关单。
- 带成员身份环境变量(`VIDEOAGENTS_AGENT`)的进程调用 `undo` / `waive` 会被拒绝:这两条只供用户与宿主。

## 已知边界

- 改动归属按「运行期间」算:多个运行并行改同一项目时,一处改动会同时出现在各自的记录里。另一个运行在本运行结束时还在跑,它的合规写入在本运行的记录里记为 `foreign`(不判越界);它若先结束,这些写入在本运行的记录里会被算成 `out_of_scope`——这是误报。`shadow` 阶段用来观察这类误报的量,切到 `enforce` 前先看 `list --failed`。
- 没有经 `atomic_write_json` 的宿主写入(个别预览页保存接口)同样会进差集。
- 派单子进程没有文件系统沙箱:提交闸是事后核对,不是事前拦截。事前拦截仍由删除守卫与 `.claude/hooks/` 负责。
- 成员进程能读到 `genconfig.json` 里的 Key,这一点提交闸不管(另行立项)。
