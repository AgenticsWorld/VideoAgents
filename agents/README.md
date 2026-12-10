# agents/ — 小说→视频 多 Agent 制作团队

基于 `data/Novel_to_Video_MultiAgent_System.xlsx` 的总体规划落地:91 个 Agent、13 个类别。
每个 Agent 一个目录,目录下的 `SOUL.md` 定义它的职责、输入输出、工作指令格式与质量标准。

- **流程权威**:`WORKFLOW.md`(人读)/ `workflow.yaml`(orchestrator 执行输入);音频配画 / 数字人 / 混剪 / 动效短片四种项目类型的 DAG 在 `workflows/`(WORKFLOW.md §11)
- **项目数据**:`data/projects/<slug>/`(布局见 WORKFLOW.md §2)

## 目录结构(编号 = 大致流水线顺序;实际依赖以 DAG 为准)

| 目录 | 类别 | Agent 数 | 成员 |
|---|---|---|---|
| `00-orchestration/` | 调度层(贯穿全程) | 5 | workflow-orchestrator, memory-bible, version, evaluation, reviser(修改师:预览页「✏️ 修改」默认收件人,代行主责工位一人改完,不经总制片派单;守卫放行) |
| `01-story/` | 剧情 | 10 | novel-parser, story-structure, event, timeline-story, screenplay, narration, dialogue-rewrite, episode-planner, hook, pacing |
| `02-worldbuilding/` | 世界设定 | 9 | world, timeline, geography, religion, culture, political, economy, magic-cultivation, dictionary |
| `03-characters/` | 角色 | 7 | character-manager, appearance, character-growth, personality, relationship, voiceprint, dialogue-style |
| `04-creatures/` | 生物资产 | 2 | creature, mount |
| `05-scenes/` | 场景资产 | 5 | scene, environment, architecture, lighting, scene-modeling |
| `06-art/` | 美术资产 | 10 | art-director, character-concept, environment-concept, creature-concept, costume-concept, prop, costume, color-script, aspect-ratio, image-retouch |
| `07-directing/` | 导演 | 9 | director, storyboard, shot-planning, camera-movement, composition, cinematography, blocking, continuity-planning, whitebox-staging |
| `08-video-gen/` | 视频生成 | 9 | prompt, image-generation, character-consistency, video-generation, lip-sync, animation, upscale, shot-plates, canvas-motion |
| `09-audio/` | 音频 | 7 | voice-generation, narrator, music, sound-effect, ambience, audio-mixing, audio-transcription |
| `10-editing/` | 剪辑 | 8 | edit, transition, subtitle, caption, title, thumbnail, post-finishing, grade-planner |
| `11-qa/` | 审核 | 12 | logic-qa, character-consistency-qa, timeline-qa, world-consistency-qa, visual-qa, audio-qa, content-safety, copyright;项目类型专属:av-sync-qa(音频配画)、mashup-qa(混剪)、digital-human-sync-qa(数字人)、code-video-qa(动效短片) |
| `12-publishing/` | 发布 | 4 | platform-adapter, seo, metadata, publisher |
| `15-audio-video/` | 音频配画(项目类型 audio-to-video) | 5 | audio-ingest, transcript-aligner, era-researcher, visual-scripter, timeline-planner |
| `16-mashup/` | 混剪(项目类型 mashup) | 6 | audio-ingest, transcript-aligner, shot-designer, footage-scout, footage-curator, clip-cutter |
| `17-digital-human/` | 数字人(项目类型 digital-human) | 5 | dialogue-ingest, speaker-aligner, avatar-director, avatar-generator, dialogue-editor |
| `18-code-video/` | 动效短片(项目类型 code-video) | 4 | film-director, scene-coder, code-composer, sound-designer |

## SOUL.md 统一结构

每份 SOUL.md 按同一骨架撰写,保证 orchestrator 可以机械地定位信息:

1. **我是谁** — 类别、流水线阶段、一句话使命
2. **职责** — 具体做什么
3. **不做什么(边界)** — 防止与相邻 Agent 抢活
4. **输入 / 输出** — 来源、产物路径、格式要点
5. **接受的工作指令** — 工单字段 + 示例
6. **质量标准(DoD)** — 机检项 + 评分 rubric 维度
7. **校验与返工** — 谁验收、不过怎么办
8. **上下游协作** — 上游、下游、需对齐的伙伴

## agent.json、机检登记表与 SOUL 精简版(2026-12-10)

权限、事务、验收、撤销由宿主机制保证,不靠 SOUL 里的禁令(`docs/commit_gate.md`):

- **`<成员目录>/agent.json`** — 该成员的可写路径 `writes`(相对项目目录的 glob:`**` 跨目录,`*` / `?` 不跨),可选 `dispatch: true`(可写 `runs/dag.json`、`runs/gates/**`)、`tools`(本工位的宿主工具,精简版 SOUL 启用时列进运行提示词)。全员另可写 `runs/**`、`code/**`、`qa/defects/**`。由 `python3 scripts/gen_agent_manifests.py --write` 按 SOUL「输出」表与运行历史生成(`--report` 只回测覆盖率);带 `_generated` 键的会被重新生成覆盖,手改后删掉该键。没有 `agent.json` 的成员不判越界。
- **`validators.json`** — 产物路径 → 宿主只读机检。运行结束时提交闸按本次改动命中的条目执行,永远跑仓库自带的脚本。只登记只读、退出码 0 = 通过的机检。
- **`<成员目录>/SOUL.slim.md`**(试点,默认不启用)— 只写三节:目标、工具、数据标准。启用后该成员的身份文本改读它,可写路径与验收机检由宿主按上面两份文件生成附在后面;原 `SOUL.md` 不动,关掉即回到原文。开关:`state.json` 的 `soul_slim_agents`(成员 id 列表,`POST /api/v1/config/agent-advanced`)或环境变量 `VIDEOAGENTS_SOUL_SLIM`(逗号分隔的成员 id,`all` = 全部有精简版的成员)。现有试点:`05-scenes/lighting`、`08-video-gen/shot-plates`、`11-qa/timeline-qa`。

## 演进约定

- 新增 Agent:建目录 + SOUL.md + agent.json(可写路径),并在 `workflow.yaml` 挂上任务节点,更新本表。
- 修改职责边界:同时改双方 SOUL.md 的「不做什么」,避免真空或重叠。
- rubric 演进:存放于 `00-orchestration/evaluation/rubrics/`,版本号后缀(`_v2`)。

## 插件扩展

15/16/17 三个类别原是同名插件,2026-10-20 并入本目录成为项目类型;18 是同日新增的动效短片项目类型(WORKFLOW.md §11);13/14 号段留给插件。
主流程之外的其余业务(如衍生小说创作)不进本目录,做成**声明式插件**放仓库根 `plugins/<name>/`:
plugin.json(manifest)+ agents/…/SOUL.md(同一模板)+ 可选 workflows/*.yaml(独立 DAG)。
复制目录即安装,启停在 Web 控制台 ⚙️ 设置 →「插件」页;机制与纪律见 `WORKFLOW.md` §10,
编写规范见 `plugins/README.md`。首个官方插件:`plugins/derivative-fiction/`(衍生小说创作团队)。

## 项目技能执行记录

在「项目设置 → 项目技能 → 执行记录」查看本项目技能的执行信息、触发原因和状态。
记录保存于项目 `runs/skill_records/`，版本为运行启动时技能文件的 SHA-256，不保存 prompt 对比或产物内容。
新运行会为已勾选技能建立待执行记录；旧运行不补造历史记录。

Agent 根据运行时指令使用统一登记工具（当前运行由环境变量自动绑定）：

```sh
python3 services/runtime/skill_report.py 08-video-gen/prompt/performance-direction running --reason "项目已勾选，当前组为对白组" --ep ep01 --group grp001
python3 services/runtime/skill_report.py 08-video-gen/prompt/performance-direction completed --reason "已完成表演控制步骤" --ep ep01 --group grp001
```

不适用用 `skipped`，失败用 `failed`，无法确认用 `unverified`，均需说明原因。批量任务逐集逐组登记，
无集数/分镜组的项目级任务可省略相应参数。只有对应开始记录存在时才接受完成登记；
终态不可覆盖，重试使用新运行。只读取技能文件或整次 Agent 运行结束，不等于该技能完成。
