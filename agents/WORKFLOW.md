# WORKFLOW.md — 小说 → 视频 多 Agent 流水线总纲

> **项目技能自动激活**：技能安装后不会默认在所有项目执行。「项目设置 → 项目技能」按 Agent 列出已安装技能，
> 选择保存在项目 `settings.json#project_skills.overrides`。默认仅激活视频模型/提示词设置选中的技能；
> 手动勾选覆盖保留，未覆盖的提示词技能继续随模型联动，全局禁用仍生效。勾选技能按任务适用条件在相关工作前
> 读取并执行，回执记录完成/跳过/失败与产物依据。**表演控制 performance-direction 默认关闭**：
> 只有项目勾选后，blocking 的 performance 意图层、prompt 的证据层以及 performance_present/performance_bound
> 才按下文条件执行；未勾选时不要求补写、不因缺少这些字段返工，表演机检跳过。


## 长镜头自动续接（2026-09-07，优先于下文旧尾帧条款）

统一规则见 `docs/continuity.md`。项目 long_take 开启时，实际连接素材由时长设置的「连接方式」
`duration.long_take_mode` 决定（2026-09-23）：`last_frame`（默认）同场景组界一律挂前组尾帧图；
`tail_video` 一律优先取前组最后 2–3 秒视频向后续写，模型不支持/尾段不足/预算不足回退尾帧。
不区分 `group_transitions.boundary_type`：`continuous`（同一动作/运镜跨组）与 `cut`（反打/换构图，旧数据缺省）
只影响宿主写入的开场声明句。跨场景/转场仍 anchor:none。continuous 首镜不得换构图切镜；角色进入画面必须有连续走位，不能瞬移。
prompt 写完必跑 `python3 code/sync_continuity_refs.py --project <slug> --ep epNN --write`；
生成前等前组出片，再对本组跑同命令 `<grpNNN> --prepare`，重新读取 JSON 后提交。
宿主裁剪尾段、回退尾帧、统一白模预算与素材编号，机检/生成前校验不通过不得提交。
`continuity_ref.mode` 为实际模式，tail_video 使用 `video_refs` 的 `.continuation.mp4` 和明确向后延长声明，
不再挂前组尾帧图；保留人物/场景参考。尾帧保存不变。关闭开关清理两类续接引用。
链依赖及重 roll 前向接缝必须同时检查 refs 尾帧与 video_refs 尾段/continuity_ref.from_group，
不能再仅凭“refs 无尾帧”判硬断点。前组重生成后后组重新 prepare，已成片的后组复查接缝。
边界不足2秒、预算不足或不支持视频参考回退尾帧并记录原因；完全不支持参考素材的端点走既有拆段首尾帧兜底。


> 输入:一本小说(txt/epub,按章节存放)。
> 输出:可发布的成片(分集视频 + 字幕 + 封面 + 各平台包)。
> 团队:87 个 Agent,13 个类别,目录见 `agents/README.md`;可经插件扩展新工位与业务流程(§10,如衍生小说创作插件 `plugins/derivative-fiction/`)。
> 本文档是唯一的流程权威(single source of truth for process);各 Agent 的职责细节见其目录下的 `SOUL.md`。

---

## 1. 核心原则

1. **单一事实源**:所有世界观/角色/场景设定只存在于 Project Bible(`bible/`),由 `memory-bible` 唯一管理。任何 Agent 发现冲突只能上报,不得擅自改 Bible。
2. **产物皆文件**:每个 Agent 的输出是落盘文件(JSON/MD/媒体),路径即契约;修改直接覆盖原路径。
3. **任务皆工单**:Orchestrator 用统一的 Work Order(见 §6)派活;Agent 只做工单里的事。
4. **质量三道闸**:机器校验(schema/指标)→ Evaluation 评分(rubric,阈值 80)→ 专项 QA Agent 审核。不过关自动带意见退回重做,重跑次数默认 0(即默认不自动重跑,首次不过即升级人工;用户可在设置「高级→Agent 高级设置→重跑次数」全局改,运行提示词「用户重跑次数设定」注入的值覆盖本文档所有写死的 3 次/≤3 次/max_retries: 3),仍不过升级人工。
5. **上下文按需组装**:Agent 不读全库。上下文由 orchestrator 派单时**内联进工单本体**:把该任务需要的输入文件路径清单(Bible 当前受控版片段所在文件、上游产物、相关 `qa/defects/` 缺陷单)+ 硬约束直接写进工单 `instruction`/`inputs`,执行 Agent 只读工单列出的文件,不自行读全库补料(缺料走回执上报)。`attempt > 1` 的重做单必须在 `instruction` 附上次失败原因与 evaluation 逐条修改意见(`runs/<task_id>/eval.json` 路径列入 `inputs`);扇出批次的共用说明只在 instruction 写一次,不逐实例复制。(2026-09-08:原「上下文管家」Agent 及 full/inline 两级 Context Package 已删除——每单先打包一次约 4 分钟,实测收益抵不过时间与 token 开销;`runs/<task_id>/context.md` 不再产出。)
6. **人工确认点(H1–H5 + H1A/H3A/H3V/H3B)不可跳过**:世界圣经、**角色与资产(H1A)**、美术风格、首集剧本、**每集分镜(H3A)**、**每集视频提示词(H3V,2026-10-05:本集全部组视频提示词写完后、生成视频前,用户在「分镜预览」页审看并签字)**、**每集视觉生成(H3B)**、首集成片、发布,均需用户签字;其中分镜确认与视觉生成确认为每集一次——用户在控制台「分镜设定」预览页审看分镜/生成组划分并签字后,该集才允许进入 Phase 7 视频生成;本集全部生成组机检/抽检通过后,用户在「后期处理」页审看组 clip 并签字(H3B),该集才允许进入 Phase 9 剪辑合成。
7. **用户全局时长设定优先**:每集目标时长与单个分镜时长范围由用户在 Web 控制台「🎵 视频节奏」配置(默认每集 10 分钟、单镜 1–10 秒),运行时注入各 Agent 系统提示词;episode-planner 的每集预算、storyboard/shot-planning 的每镜时长必须以此为准,本文档各表中的具体秒数(如 180s/集、4.0s/镜)仅为示例。每集时长可设为「根据剧本自动」(settings.json `duration.episode_minutes: "auto"`):此时不设固定每集预算,episode-planner 按剧情结构自行决定集数与每集时长并在 episode_plan 中写明各集实际预算,pacing/edit 以 episode_plan 实际预算为基准。
8. **视频按生成组产出**:相邻同场景镜头打包为「生成组」(Σ时长 ≤项目「视频模型设置」的组时长上限,整数秒;默认 15s=Seedance 2.0 单次生成上限,仅当视频模型为 Seedance 2.5 且用户调高该设置时最高 30s——本文档余下部分出现的 15s 组上限示例值均指该设置的默认值,以系统提示词注入的项目实际设置为准),一组一次 Seedance 多镜头生成(见 §4 Phase 6/7 与 §9);组 clip 是一级产物,镜级时长是节奏意图而非硬约束。
9. **输出文件命名仅限英文与数字(2026-07-20)**:所有 Agent 落盘的文件名与目录名只准使用英文字母(a-z/A-Z)、数字(0-9)及分隔符 `-`/`_`/`.`,**禁止中文及其他任何非 ASCII 字符**——中文文件名在 ffmpeg/对象存储预签名 URL/跨平台路径处理中随时炸链。角色/场景等实体一律用 ID 或拼音/英文 slug 入文件名(如 `CHAR-0001_voiceprint.mp3`,不是 `林风_声纹.mp3`);机检项 ascii_filename,命中非 ASCII 文件名直接退回。本条只限**文件名**,文件内容(JSON 字段值、字幕、剧本)不受限。用户放入 `novel/`、`refs/` 的输入文件不强制,但引用时应先规范化改名。
10. **制作必需字段禁 UNKNOWN,缺失自行发挥补全(2026-08-04)**:输入文本对出场人物/场景/道具没有具体描述是常态(短篇尤甚;10days003 前科:世界观/场景/道具卡大量 `UNKNOWN` 占位,下游概念图与 prompt 无锚可依)。分层处理——**事实抽取层**(01-story:novel-parser/event)判不准照旧如实标 UNKNOWN,那是留给设定层的补全信号,不是终值;**设定/设计层**(02-worldbuilding、03-characters、04-creatures、05-scenes、06-art)凡产出制作必需字段(绘图/视频生成/配音要直接消费的外观、材质、光照、色彩、尺寸、声线等规格),遇原文与上游均无依据(含上游标 UNKNOWN)时,**先自行发挥设计出定值,再继续往后执行**:设计须与已有 Bible/style.json/题材惯例自洽,标 `inferred: true` + `reason`(写明设计依据),不得以信息缺失为由留白、停摆、上报或退单。**机检 `no_unknown_placeholder`**:设定层产物的制作必需字段值出现 UNKNOWN/未知/待定/TBD/N-A 或留空即退回。两条边界:① 原文或 Bible 已有定值的字段禁止发挥,以原文为准(原则 1);② 剧情悬念(原文**刻意不揭示**的信息,如幕后黑手身份、密室角色感知不到时间)不算信息缺失——如实记为剧情事实并写明「原文刻意未揭示」,但同一实体的制作必需字段仍须给出定值呈现方案(谜面也要能画出来)。自主设计随 H1/H1A/H2 签字转正,与原文抽取的设定同等受控;后文发现原文依据与之冲突,上报 memory-bible 走变更流程。

---

## 2. 项目数据布局

每个项目一个工作目录:

```
data/projects/<slug>/
├── novel/          # 输入:小说原文(按章节)
├── refs/           # 输入:用户放置的参考图(视觉风格/角色/场景/道具)、音乐与文本资料(见下方约定)
├── story/          # chapter_manifest.json(章节批清单), structured_story.json(总表),
│                   # structured_story/(chNNN.json 章节分片,供按章裁剪), story_graph.json,
│                   # events.json, story_timeline.json, episodes/ep01/{screenplay.md, dialogue.md,
│                   # narration.md, hooks.json, pacing.json, script_breakdown.json(剧本拆解表,剧本预览页数据源)} ...
├── bible/          # 世界圣经:world.json, timeline.json, geography.json, religion.json,
│                   # culture.json, politics.json, economy.json, cultivation.json,
│                   # dictionary.json, characters/(index.json + <id>/*.json), creatures/(index.json),
│                   # scenes/(index.json), style.json, props.json, costumes.json, color_script.json,
│                   # changelog.md(变更日志;p0-bible-init 骨架机检 code/check_bible_skeleton.py)
├── directing/      # ep01/directing_plan.md, storyboard.json(含 groups_draft),
│                   # shot_list.json(含 generation_groups), continuity_plan.json,
│                   # shots/sh014/{camera,composition,blocking}.json
├── assets/         # prompts/(镜级锚点图 prompt shNNN.json + 组级视频 prompt grpNNN.json),
│                   # keyframes/(组锚点包:meta.json 清单+新生成锚图;复用锚只登记引用
│                   #   不复制副本,2026-08-24 引用化), clips/(组 clip grpNNN.mp4 + meta),
│                   # sketches/(用户手绘分镜 epNN/grpNNN/,经控制台「✏️ 手绘分镜」手机扫码绘制;
│                   #   2026-07-09 规则:原稿不直接进视频 refs——image-generation 先据手绘稿渲染
│                   #   风格化图像 anchor_sketch_*.png 入锚点包,组视频以该生成图为参考图;
│                   #   渲染图默认 [Image N] 软引用、严禁默认作整组 first_frame,硬锁须拆段+批准,见 §7A),
│                   # canvas/(「🖌 画板」页每张图的历史版本、参考图与任务,docs/image_canvas.md,2026-10-10;用户在页面上
│                   #   「设为最终版」之前不属于任何产物:各工位不读、不引用、不写——只有画板修图 Agent 按工单写其中的 prompt.txt),
│                   # audio/{voice,narration,bgm,sfx,ambience}/
│                   #   voice/casting.json=项目级选角注册表(角色×形态→tts_model+tts_voice,全片唯一事实源),
│                   #   voice/refs/=项目级 voiceprint 样本 + manifest.json;voice/epNN/ 只放集级产物(dub/、tts/、offscreen/,见下;
│                   #   旧 lines/ 组级干声 2026-07-20 废止、patches/ 2026-07-09 废止,存量只留档不再新增)
│                   #   (2026-07-12 改版:选角登记从 epNN/refs/manifest.json 上收到项目级,治跨集音色漂移)
│                   #   voice/epNN/dub/grpNNN/=后期配音逐句 TTS + dub_manifest.json(仅项目「对白配音=后期配音」,§8C;
│                   #   clips/epNN/grpNNN.native_audio.wav 为替换前的原生轨备份)
│                   #   voice/epNN/tts/=对白语音库(2026-09-13,仅项目「输出设置→生成对白语音」开启;modules/dialogue_tts.py):
│                   #   按 shot_list dialogue_lines 逐句、人物嗓音模板合成的自然语速 TTS <shot>_l<idx>_<CHAR>.mp3 + tts_manifest.json,
│                   #   台词/音色/样本/渠道任一变了在使用时惰性补合成(宿主 CLI code/dialogue_tts.py);消费方=故事板动态样片、
│                   #   分镜白模样片(挂对白轨)、p7-dub(先取库音频再贴合);未选角句 unbound 跳过+WARN;视频原声模式下严禁进成片对白
│                   #   tts/_paced/=节奏贴合版(2026-09-28,宿主后处理不重合成):自然时长超过 est_duration_s 的句子先压句中停顿、
│                   #   再变速不变调贴到估时(倍率上限 output.dialogue_tts_max_tempo,默认 1.5,1.0=关闭);只供两种样片挂对白轨,
│                   #   p7-dub 仍取自然语速的库文件
│                   #   library/music/=项目音乐库(2026-09-27,modules/music_library.py):index.json 台账 + MUS-NNNN.<ext>;
│                   #   每集新增的 BGM 由 p8-music 交付时入库(复制一份,标记情绪/曲风/节奏/乐器/时长/提示词/授权链),
│                   #   used_in[] 记哪些集的哪个 cue 在用(由各集 cue sheet 推导);之后的剧集配乐先查库
│                   #   (宿主 CLI code/music_library.py;查看入口=控制台「🎛️ 项目设置 → 音乐库」/music-library)
│                   #   2026-10-07 两层库 + 复用配额:themes[] 主题表,theme_id 非空 = 主题曲(可跨集原样复用),空 = 一次性 cue(只出本集);
│                   #   variant_of = 库内某首的主题变奏(同动机换节奏 / 配器 / 强度重出,继承基曲主题);每集原样复用 ≤40% 配乐点、
│                   #   新生成 + 变奏 ≥30%、同曲同集 1 次、一曲 ≤3 集、时长 ≥60%、强度差 ≤0.25,机检 music_library_synced 硬拦
├── edit/           # ep01/{timeline.json, cut_v1.mp4, subtitles.srt, subtitles_final.srt,
│                   # captions.json, intro_outro/, thumbnail.png, final.mp4}
│                   #   subtitles.srt=正片(cut)0 秒基准;subtitles_final.srt=成片基准
│                   #   (接入片头后整体 +intro 实测时长,烧录/发布一律用 final 版)
├── qa/             # reports/, defects/(缺陷工单)
├── publish/        # <platform>/package/<ep>/(每集一子目录+parts.json), seo.json(items 按 ep×platform), metadata.json(episodes[] 按 ep), receipts/
├── code/           # 本项目的一次性制作脚本(Agent 为完成任务写的脚本,内嵌本项目创作数据)
└── runs/           # 工单、评分记录、日志(runs/<task_id>/)
```

**项目制作脚本约定(code/)**:Agent 为某任务编写的一次性脚本(批量出图/合成、机检、媒体处理等**确有计算或外部调用**的脚本)
是项目产物,落 `data/projects/<slug>/code/`;
**不要**写到仓库根 `code/`(那里只放项目无关的通用工具,共享库在 `modules/`),也**不要**散落在 `runs/<task_id>/`
(那里只放运行记录三件套,§6.1)。脚本内定位仓库根
用「向上找 modules/」标准头(见根 `code/README.md`),禁止硬编码绝对路径。
**宿主 `code/` 下的 CLI 分两级(2026-12-10,取代 2026-08-27「一律禁止自写替代脚本」)**:
① **内核只能调用,不能替代或绕过**——媒体生成与计费(`modules/genmedia.py`)、派单与状态(`services/runtime/dispatch.py`,连同 `runs/dag.json`、`runs/gates/`)、后期落盘(`code/post_apply.py`)、锁与原子写(`modules/file_lock.py`、`code/_common.py`)、删除守卫与提交闸(在 `services/` 下)、整个 `services/`、`apps/`、`.claude/`,以及自研工具与提交本身的 CLI(`code/agent_tool.py`、`code/submit_tool.py`);清单以 `modules/agent_tools.py` 的 `KERNEL_PATHS` 为准。
② **其余宿主脚本照其用法调用**;仅当某个脚本有缺陷或做不到本单要求时,成员可以以它为底写一份改好的版本(`python3 code/agent_tool.py new <名字> --fixes code/<原脚本>.py`),**保留原脚本内置的机检**后用它完成本单,并按 §6.1「自研工具与提交」提交给开发者。不满足这个条件就直接用原脚本,不复制、不改写。
③ **验收机检永远跑仓库自带版本**:成员写的机检只作自查,不代替宿主机检的结论(运行结束时由提交闸执行,`agents/validators.json`)。

**自研工具(2026-12-10)**:系统不限制成员自己开发工具。跨项目可复用的工具放 `<数据目录>/agent-tools/<类别>/<成员>/<工具名>/`(`tool.json` + 入口脚本,用 `python3 code/agent_tool.py new|check|list|run` 建、查、调;规则见 `docs/agent_tools.md`),只服务本项目一次的脚本仍落项目 `code/`。写不写由成员按本单需要判断:仅当本单有确需计算或外部调用的步骤、而现有宿主工具做不到或明显绕路时才写;现有工具够用就直接用。工具以调用它的成员身份运行,写出的文件算该成员写的,可写路径(各成员目录下的 `agent.json`)、事务(锁与原子写)、验收机检、按运行撤销都不因工具是谁写的而改变(`docs/commit_gate.md`)。

**静态数据产物直接落盘,禁止「写脚本去写 JSON」(2026-08-16)**:JSON/MD/YAML 类设计产物(每镜 camera/composition/blocking、
shot_list、cue 表、prompt 组包等)的内容全部来自 Agent 自己的判断,没有任何需要程序计算的部分——一律用文件写入工具**逐份直接写出最终文件**;
严禁先把数据写成 Python dict/字面量脚本再执行脚本落盘(等于同一内容输出两遍,还多一轮读改跑),严禁为此分批写多个 `gen_*.py`。
只有产物确需计算(时长/坐标推导、扫描目录、调 genmedia/ffmpeg、跨文件机检)时才写脚本,且落 `code/`。
批处理工单(for_each 一次执行 N 份)同样逐份直写、一次做完,不按 2–3 份一批拆多轮。**同批产物间的共用说明(输入清单、坐标系定义、
画幅/安全区约定等)不得逐份复制进每个文件**——写在 SOUL/上游文件里的引用路径即可,或至多在回执 result.json 写一份;
单份产物只含 SOUL 输出表规定的字段与本实例特有的值(前科 2026-08-16 archigram p6-composition-ep01:13 镜先写 7 个 gen 脚本共 190KB
分 6 批跑,单份 20KB 中近半是逐份复制的共用说明,耗时 3712s = 同批 camera/blocking 单的 4 倍,产物合格但方法选贵了)。

### 用户参考目录 refs/(人工输入口)

用户把「希望成片长成什么样」的参考图、希望使用的音频、文本资料与其他类型的参考文件放进本目录(入口:Web 控制台顶栏「预览设定产物」菜单 →【参考文件】页,按分类上传并逐文件填写注释;需要引导用户补参考素材时,一律指引其进该页面,不要让用户手动开文件夹),视觉设定类 Agent 与配乐 Agent **必须先查看、优先参考/选用**:

```
refs/
├── style/        # 整体视觉风格:画风/渲染质感/色调/构图(截图、画集、他人作品均可)
├── characters/   # 角色形象参考;对应哪个角色看 NOTES.md 里该文件的注释
├── scenes/       # 场景与世界观:建筑/地貌/氛围参考
├── creatures/    # 生物/坐骑/异兽形象参考;对应哪个生物看 NOTES.md 里该文件的注释
├── props/        # 道具/服装/法宝参考;是哪件道具或服装看 NOTES.md 里该文件的注释
├── models3d/     # 3D 模型(GLB):角色/生物/道具/场景的立体参考(用户上传,或在【参考文件】页用参考图生成),按注释使用(规则 11)
├── music/        # 用户希望使用的音频文件(背景音轨,BGM 候选,mp3/wav/flac 等)
├── video/        # 参考视频:动作/运镜/节奏/转场范例(mp4/mov/webm),视频生成 Agent 优先参考
├── thumbnail/    # 封面参考:他人爆款封面/构图/版式/文字风格范例(thumbnail Agent 优先参考)
├── fonts/        # 用户字体(ttf/otf/ttc):花字/封面/片头片尾/字幕等一切需要字体的工位统一优先使用;
│                 # 花字引擎自动并入字体清单,font_id 为 proj:<family>(render_captions.py fonts-list 可查)
├── text/         # 文本资料:设定/文案等文本文件(txt/md 等),相关 Agent 参考使用
├── other/        # 其他:上面各类都放不进去的参考文件,任意格式(PDF/表格/压缩包/工程文件等),按注释使用(规则 10)
├── NOTES.md      # 逐文件注释(哪个文件管什么、想用在哪);有则必读——用户在【参考文件】页逐文件填写,
│                 # 自动写入本文件标记块(机器可读版 annotations.json);用户手写内容(标记块外)同样有效
└── CREDITS.md    # 用户从【参考文件】页「🔎 图库」导入的图的来源、作者与许可(自动生成,不必读);
                  # 这些图与用户上传的图同等对待;标「需署名」(CC BY)的图出现在成片或物料里时按其署名
```

**使用规则**:
1. **优先级**:用户参考图 > Agent 自行发挥。风格类决策(style.json、色彩、画风)与参考图冲突时,以参考图为准;与文字设定(Bible)冲突时上报用户裁决,不擅自取舍。
2. **落痕迹**:凡参考了 refs/ 的产物,须在其 meta/prompts.json 里记录所用参考图路径(`user_refs` 字段);art-director 在 style.json 中写明每张风格参考图影响了哪些决策。
3. **直接注入**:生成图像时把命中的参考图经 `genmedia --ref` 传入(见 §9);角色参考图同时作为 character-concept 三视图和 character-consistency 校正的形象锚点之一。
4. **目录为空不阻塞**:照常自行设计;但 art-director 应在 H2 确认时提醒用户「可从预览菜单进入【参考文件】页上传参考图后重跑风格」。
5. **匹配规则**(2026-10-26 改):【参考文件】页不再建子目录,characters/、creatures/、props/ 里的图对应哪个角色 / 生物 / 道具或服装,按 NOTES.md 里该文件注释写的名字或 id 做模糊匹配;存量项目里已有的子目录(如 characters/<角色名或id>/、props/costumes/)仍按目录名匹配;散放在 refs/ 根目录的图一律视为整体风格参考。
6. **用户音乐**:`refs/music/` 有文件时,配乐 Agent(`09-audio/music`)必须先逐曲试听分析(曲风/情绪/节奏/时长),再对照本集情绪曲线自行判断每首曲子适合用在视频的哪些位置(哪些场次/情绪段),优先选用用户音乐,不足的段落才生成补齐;NOTES.md 指定了用途的按指定执行。选用情况(含未选用及原因)写入 cue sheet,`license.source` 记 `user_provided` 并如实标注来源文件路径,版权仍由 `11-qa/copyright` 终审。
7. **封面参考**:`refs/thumbnail/` 有图时,封面 Agent(`10-editing/thumbnail`)必须先逐图分析可借鉴点(构图/主体占比/文字位置与字重/色彩策略),作为 A/B 版设计的优先依据,并在送选清单 `user_refs` 字段落痕迹;NOTES.md 指定了用法的按指定执行。
8. **参考视频**:`refs/video/` 有文件时,视频生成类 Agent(`08-video-gen/*`)必须先逐段查看分析可借鉴点(动作/运镜/节奏/转场),按 NOTES.md 注释对位到相应镜头/生成组;所选视频模型支持参考视频时经 `genmedia.py video --ref-video` 注入(Seedance 2.x 等,受该模型的数量/时长上限约束),不支持时作为提示词描述的依据;所用路径记入产物 meta/prompts.json 的 `user_refs` 字段。
9. **用户字体**(2026-09-15 增):`refs/fonts/` 有字体文件(ttf/otf/ttc,「参考文件」页「字体」板块上传)时,一切需要字体的工位——花字(`10-editing/caption`)、封面(`10-editing/thumbnail`)、片头片尾/字卡(`10-editing/title`)、字幕(`10-editing/subtitle`)——必须先盘点并**全片统一优先使用用户字体**(多个字体时按 NOTES.md 注释分配用途,未注释的由 caption/art-director 在项目视觉语言约定中定下标题/正文分工并全片沿用);花字引擎自动把它们并入字体清单,`font_id` 为 `proj:<family>`(`python3 code/render_captions.py fonts-list --project <slug>` 查看,不必重跑 fonts-scan),模版里写 `font://proj:<family>`;所用字体路径记入产物 `user_refs`,`license.source` 记 `user_provided`(版权仍由 `11-qa/copyright` 终审)。目录为空时照常从 `data/fonts/manifest.json` 挑选。
10. **其他参考文件**(2026-10-10 增):`refs/other/` 收用户在「参考文件」页「其他」板块上传的任意格式文件(PDF/表格/压缩包/工程文件等,不限类型)。**不要求任何工位逐单盘点**,只在下面两种情况读取使用:① `refs/NOTES.md` 里该文件的注释说明的用途落在你本单要做的对象上(如注释写「角色关系表,编剧参考」,则只有写到这些角色的剧本单读它);② 工单点名了该文件路径。没有注释也没被工单点名的文件不读、不上报、不阻塞。用到的文件把路径记入产物 `user_refs`;格式读不了(专有工程文件、加密文档等)时在回执里写明哪个文件没读成,不猜内容。总制片派单时,注释指向了某个工位或对象的文件,在对应工单里点名其路径。
11. **3D 模型**(2026-11-25 增):`refs/models3d/` 收 GLB 模型(「参考文件」页「3D 模型」板块上传,或在该板块「✨ 生成」用参考图生成;生成记录在 annotations.json 的 `gen3d`)。**不要求任何工位逐单盘点**,与规则 10 同样只在两种情况使用:① `refs/NOTES.md` 里该文件的注释指向你本单要做的角色 / 生物 / 道具 / 场景;② 工单点名了该文件路径。用法是作立体造型、各角度比例与部件结构的参考;GLB 不是图片,**不得当 `--ref` 传给 genmedia 的图像 / 视频命令**,需要某个角度的图时在回执里写明,由用户在【参考文件】页旋转查看后截图上传到对应图片板块。用到的文件把路径记入产物 `user_refs`。

---

## 3. 总流程 DAG(阶段视图)

```
                          小说原文
                             │
              ┌──── Phase 0 摄入与立项 ────┐
              │  orchestrator /            │
              │  memory-bible / novel-parser│
              └─────────────┬──────────────┘
                        [G0 闸门]
                             │
                 Phase 1 剧情理解(并行)
            story-structure / event / timeline-story
                             │
                        [G1 闸门]
                             │
                 Phase 2 世界圣经(9 Agent 并行)
      world/timeline/geography/religion/culture/political/
              economy/magic-cultivation/dictionary
                → memory-bible 合并 → [G2 + H1 人工确认]
                             │
                 Phase 3 角色与资产
     character-manager →(appearance/growth/personality/
       relationship/voiceprint/dialogue-style 并行)
     creature/mount;scene →(environment/architecture/lighting)
                  [G3 + H1A 人工确认]
        (Phase 4 概念图:character-concept / costume-concept;场景/道具/生物 Phase 4 只做设定不出图,2026-09-30)
                             │
          ┌──────────────────┴───────────────────┐
   Phase 4 美术风格                        Phase 5 剧本改编
   art-director →(character-concept/       episode-planner →(每集:
   prop 设定卡/costume/                     screenplay→dialogue-rewrite→
   color-script/aspect-ratio)               narration→hook→pacing)
   [G4 + H2 人工确认]                       [G5 + H3 人工确认(第1集)]
          └──────────────────┬───────────────────┘
                             │(以下按集推进,首集为试点)
                 Phase 6 导演分镜(每集)
        按集出图:本集用到且库里还没有的场景(environment-concept/scene-modeling)
        ‖ director → storyboard → shot-planning → 本集道具/生物出图(prop/creature-concept)‖
        (camera-movement/composition/cinematography/blocking 每镜并行)
        → dialogue-direction(台词演法,开启对白语音时;p6-dialogue-fit 之后)
        → continuity-planning → transition-design(过场设计,模式≠极简)
                               [G6 闸门 + H3A 分镜确认(每集签字;签字即接受剩余过场建议)]
                             │
          ┌──────────────────┴───────────────────┐
   Phase 7 视觉生成(每组流水)              Phase 8 音频(每集)
   prompt(全集)→ [H3V 视频提示词确认(每集签字)]  sfx-cue/ambience-cue/音色样本/
   → image-generation →                     旁白轨(先于 p7-video)→ music(后期)
   character-consistency →
   video-generation(组序串行,原生音频)      → audio-mixing(原生轨+BGM+旁白,
   → [dub 后期配音,仅设置开启 §8C]            依赖全组 p7-video)[G8 闸门]
   → lip-sync(兜底)/animation → upscale
   [G7 闸门 + H3B 视觉生成确认(每集签字),人工抽检 10%]
          └──────────────────┬───────────────────┘
                 Phase 9 剪辑合成(每集)
        edit → transition → subtitle/caption → title → thumbnail
                    [G9 闸门 + H4 首集人工确认]
                             │
                 Phase 10 终审(8 个 QA 并行)
     logic-qa / character-consistency-qa / timeline-qa /
     world-consistency-qa / visual-qa / audio-qa /
     content-safety / copyright        [G10 + H5 发布签字]
                             │
                 Phase 11 发布
     platform-adapter →(seo + metadata 并行)→ publisher
```

调度层 3 个 Agent(orchestrator / memory-bible / evaluation)贯穿全程,不属于任何单一 Phase。

### 3.1 DAG 按集动态展开(强制)

立项时生成的 dag.json 允许先用**阶段级模板节点**(p0–p11 各一套,不带集号)。但 `story/episode_plan.json` 通过 G5 后,orchestrator 必须**立即把「按集推进」的阶段展开为逐集节点**,此后模板节点不得再承接任何工单:

1. **展开范围**:Phase 5 的每集任务(screenplay/dialogue/narration/hook/pacing)与 Phase 6–10 全部节点,按 `pX-<task>-epNN` 逐集生成;每集自带闸门节点 `g6-epNN`(H3A 分镜签字,human)、`g7p-epNN`(H3V 视频提示词签字,human;依赖本集全部组的 `p7-prompt`,本集各组 `p7-image` / `p7-video` 依赖它,2026-10-05)、`g7-epNN`(H3B 视觉生成签字,human)、`g8-epNN`、`g9-epNN`(H4 仅首集 human)、`g10-epNN`(H5 发布签字,human)。Phase 11 按发布单元展开。集间推进按用户「Agent 高级设置→多集并行」(见 §8「集间推进」):关闭(默认)按集顺序逐集推进,开启时遵循试点策略(首集全链路过 H4 后,后续集方可批量推进)。
2. **模板节点处置**:被展开覆盖的模板节点(如 `p6-plan`、`g6`)在展开时置为 `state: expanded` 并在 `note` 里指向逐集节点;**严禁拿单套模板节点跨集复用**——首集跑完把模板标 passed、后续集工单游离于 DAG 之外,会让空转看门狗失明。
3. **补录回填**:若展开时该集已有既往工单(历史修复场景),按 `runs/<task_id>/` 实际记录回填节点 `state` 与 `run_id`,changelog 标注 `backfill`。
4. **一致性机检**:episode_plan 中的每个 epNN 在 DAG 中必须至少有一个节点;未完结的 epNN 必须存在可跑或待签节点。任一不满足即视为调度缺陷(同 §6.1 三方不一致)。Web 控制台空转看门狗会对「plan 有集、DAG 无节点」自动告警并唤醒 orchestrator 补展开。

同理,`dynamic_expansion` 的其余维度(chapter_batch、shot/组、character、scene、platform)在对应索引产物冻结后按需展开(chapter_batch 在 `story/chapter_manifest.json` 通过 p0-scan 校验后展开为 `p0-parse-bNN`),粒度至少到能让「依赖已满足的待办节点」反映真实前沿为止。

### 3.2 dag.json 规范格式(强制)

`runs/dag.json` 由 orchestrator 生成与维护,**必须严格按以下结构落盘,不得增改键名**(历史项目曾出现 `nodes` 字典、`tasks`+`task_id` 等自创变体,导致空转看门狗解析失败、自动运行静默失明):

```json
{
  "project": "<slug>",
  "workflow_version": 1,
  "generated_by": "00-orchestration/workflow-orchestrator",
  "generated_at": "<ISO8601>",
  "nodes": [
    {
      "id": "p1-structure",
      "agent": "01-story/story-structure",
      "state": "pending",
      "depends_on": ["g0"],
      "human": false,
      "run_id": null,
      "outputs": ["story/story_graph.json"],
      "gate": null,
      "note": ""
    }
  ]
}
```

| 字段 | 必填 | 说明 |
|---|---|---|
| `nodes` | ✓ | **列表**,顶层唯一的节点容器(不是 `tasks`,不是字典) |
| `id` | ✓ | 节点唯一标识,`depends_on` 引用的锚(不是 `task_id`) |
| `state` | ✓ | 枚举:`pending / dispatched / running / failed / blocked / done / passed / passed_human_override / expanded / template / skipped / cancelled / waived` |
| `depends_on` | ✓ | 依赖节点 id 列表(可为空 `[]`);**每个引用必须存在于 DAG 中且无环** |
| `agent` |  | 承接的执行 Agent(闸门节点可为 null) |
| `human` |  | `true` 表示人工签字节点;签字后可扩展为裁决记录对象(`decision`/`signed_by`/`signed_at`) |
| `run_id` / `outputs` / `gate` / `note` |  | 收尾钩子回填的运行 id、产物路径、闸门结果、备注 |

**机检(强制)**:立项生成 DAG 后、以及每次修改 dag.json 后,必须运行 `python3 services/runtime/dagcheck.py --project <slug> --strict` 并通过,才算完成(校验:结构合规、id 唯一、state 合法、依赖引用存在、无环)。机检责任在**写入方**(orchestrator);自动运行看门狗不做结构校验,仅在 dag.json 缺失或解析不出任何节点时唤醒 orchestrator 修复。存量旧格式项目只读兼容,但任何**重写/新建**的 dag.json 一律按本节格式。

---

## 4. 分阶段明细:发给谁、什么指令、怎么校验

每张表的「校验」列按三道闸展开:**机检**(自动)/ **评分**(evaluation Agent,rubric 阈值 80——实际以项目「审核设置·质量评委」为准,0=跳过评分不派 evaluation 单)/ **QA**(专项审核 Agent 或人工)。

### Phase 0 — 摄入与立项

| Agent | 工作指令(要点) | 输入 | 输出 | 校验 |
|---|---|---|---|---|
| workflow-orchestrator | 为小说 `<slug>` 立项:初始化目录、生成全流程 DAG、登记全部工单 | 小说原文、本文档、workflow.yaml | `<项目目录>/runs/dag.json`、工单队列 | 机检:DAG 无环、每个任务的依赖/产物路径合法 |
| memory-bible | 初始化空 Bible 骨架与写入规则:§2 所列文件 / 目录全建,宿主固定读取的顶层键写成空容器(`characters/index.json#characters`、`creatures/index.json#creatures`、`scenes/index.json#scenes`(三者须是数组,空骨架写 `[]`)、`props.json#props`、`costumes.json#costumes`、`style.json` 顶层 `style_fragment_en` / `style_fragment_ui`(空串,不得嵌套进别的对象)、`color_script.json#episodes`),并建变更日志 `bible/changelog.md` | 项目目录 | `bible/` 骨架(含 `changelog.md`) | 机检:**bible_skeleton_ok + ascii_filename(2026-10-22;宿主 CLI `python3 code/check_bible_skeleton.py --project <slug>`,退出码 0 = 过,Agent 只准调用、不得自写内联检查自证)**:§2 文件 / 目录齐全且 JSON 可解析(顶层为对象);上述顶层键在(空容器 / 空串即算通过,别名口径同宿主读取函数——props 另认 entries、costumes 另认 entries / characters[].outfits;只有部分宿主模块兼容的写法如 index.json 写成 entries 只 WARN);`bible/` 下文件名全 ASCII;变更日志在(写入规则文件名不限、不查) |
| novel-parser(p0-scan) | 扫描 `novel/` 章节文件并分批:整章归组,每批 1–1.5 万字,短章合并、超长章独立成批,**不拆章** | `novel/`(仅目录与字数,不读正文) | `story/chapter_manifest.json` | 机检:schema;章节文件覆盖率 100%;批字数在目标区间 |
| novel-parser(p0-parse,每章节批并行) | 解析本批章节:章节切分、场景切分、对白提取(带说话人)、实体标注(人/地/物/招式);跨批指代判不准标 UNKNOWN | 本批章节原文、chapter_manifest | `story/structured_story/chNNN.json`(每章一分片) | 机检:分片 schema;本批章节覆盖率 100%;每条 UNKNOWN 附候选与判不准理由(unknown_speaker_annotated;**批级不判 UNKNOWN 占比**,全书 <2% 在 p0-merge 判,#130;本批 ≥5 条且 ≥10% 只在回执 WARN)。评分:extraction_v1 ≥85(按批)。QA:抽样 3 章人工比对原文 |
| novel-parser(p0-merge) | 按 manifest 顺序把分片机械拼装为总表;只拼装校验不改写,分片缺漏退回对应批 | 全部章节分片、chapter_manifest | `story/structured_story.json`(下游契约不变;分片保留) | 机检:总表 schema;全书章节覆盖率 100%(章数+总字数与 `novel/` 对账);ID 全局唯一;全书 UNKNOWN <2% |

> 分章 map + 全局 merge(2026-07-23 改版):治整本单任务「原文+产物」上下文溢出;不设字数阈值分支,短篇即少数几批,统一走此路,粒度由 p0-scan 分批逻辑控制。

**G0 闸门**:structured_story 通过全部校验,后续任务才解锁。

### Phase 1 — 剧情理解(并行)

| Agent | 工作指令(要点) | 输入 | 输出 | 校验 |
|---|---|---|---|---|
| story-structure | 分析全书结构:幕/弧线、主线支线、伏笔与回收点 | structured_story | `story/story_graph.json` | 机检:每个节点引用合法章节。评分:analysis_v1。QA:logic-qa 预审(伏笔无回收须显式标注) |
| event | 提取事件卡:时间/地点/人物/起因/经过/结果/因果链 | structured_story | `story/events.json` | 机检:人物/地点字段非空、事件 ID 唯一。评分:extraction_v1。QA:因果链断裂清单人工抽查 |
| timeline-story | 建立叙事顺序 vs 故事时间双轴,标注闪回/插叙 | structured_story、events | `story/story_timeline.json` | 机检:时间轴无矛盾(先死后活类冲突=0)。QA:timeline-qa 预审 |

**G1 闸门**:三者互查通过(事件均能挂上时间轴与结构图)。

### Phase 2 — 世界圣经(9 Agent 并行 → 合并)

统一指令模板:「从 structured_story + events 中抽取你负责的领域设定;**每条设定必须注明原文出处(章节)**;原文没写但制作必需的,标 `inferred: true` 并给推断理由;**原文与上游均无依据的制作必需字段,先自行发挥设计定值(与已有设定自洽)再继续,禁止 UNKNOWN/未知/待定占位(§1 原则 10,机检 no_unknown_placeholder)**;术语以 dictionary 为准。」

| Agent | 领域 | 输出 | 校验 |
|---|---|---|---|
| world | 世界总览、国家、势力 | `bible/world.json` | 共用:机检 schema + 出处字段必填;评分 extraction_v1 ≥80;QA:world-consistency-qa 对 9 份文件交叉审(同一事实两处说法不一 = 缺陷单) |
| timeline | 世界史、纪年、大事件 | `bible/timeline.json` | 同上 + timeline-qa 审纪年自洽 |
| geography | 地形、山川、城市布局 | `bible/geography.json` | 同上 + 与 world.json 地名互查 |
| religion | 宗教、神明、信仰 | `bible/religion.json` | 同上 |
| culture | 风俗、语言、礼仪 | `bible/culture.json` | 同上 |
| political | 政体、阵营、外交关系 | `bible/politics.json` | 同上 + 与 world 势力表对齐 |
| economy | 货币、贸易、物价 | `bible/economy.json` | 同上 |
| magic-cultivation | 修炼/力量体系、等级、技能 | `bible/cultivation.json` | 同上 + 等级体系单调性检查(境界排序无环) |
| dictionary | 全库专有名词统一释义 | `bible/dictionary.json` | 机检:词条唯一;QA:其余 8 份文件的术语 100% 能在词典命中 |
| memory-bible | 将 9 份文件合并为 Bible v1,解决冲突或上报 | 上述 9 份 | `bible/` v1 + changelog | 机检:合并后交叉引用完整——`cross_refs_valid` 必须覆盖**全部 ID 命名空间**(事件 `ev*`、角色 `CHAR-*`、场景 `SCN-*`、地名/势力/术语),任何引用指向不存在的 ID 即 FAIL,禁止只查部分命名空间的空洞通过。QA:world-consistency-qa 终审 |

> **实体 ID 写法(2026-10-22)**:**新项目适用**——各工位起 ID、跨文件引用 ID 按下表写,各 SOUL 示例同口径;**存量项目以 `bible/*/index.json` 已发 ID 与项目写入规则为准,不改已发 ID、不做迁移**(memory-bible 合并时也不据此重编号)。新项目里「宿主解析」为「是」的命名空间写法不合时,宿主正则会静默漏抓(拆场、过场设计、故事板、台词说话人 / 出场名单等)。引用方一律写权威定义处已发的 ID,不用别名、不自造前缀。

| 命名空间 | 前缀 / 形态 | 例 | 权威定义处 | 宿主是否解析 |
|---|---|---|---|---|
| 场景 | `SCN-` + 数字 | `SCN-0012` | `bible/scenes/index.json`(05-scenes/scene) | 是:拆场、过场设计、故事板、剧本场头只认 `SCN-\d+`;`SCN-cangjinge` / `sc-…` / `s012` 抓不到 |
| 人物 | `CHAR-` + 数字;或字母开头的 ASCII slug(连字符分段);区分大小写 | `CHAR-0003` | `bible/characters/index.json`(03-characters/character-manager) | 是:`modules/entity_ids.py` `CHAR_ID_PAT`(台词说话人、出场名单);`char-…` / `c003` / `chr_…` 抓不到 |
| 生物(含坐骑本体) | `CRE-` + 数字(或 slug) | `CRE-0012` | `bible/creatures/index.json`(04-creatures/creature) | 是:`ACTOR_ID_PAT` 只认 `CRE-`;`is_creature_id` 另兼容存量 `cre_` |
| 坐骑卡 | `mnt_` + slug | `mnt_bingjiao_01` | `bible/creatures/mount.json`(04-creatures/mount,单文件内部编号) | 否;跨文件一律引 `creature_ref` 指向的 `CRE-` |
| 事件 | `ev` + 数字(以数字结尾) | `ev0042` | `story/events.json`(01-story/event) | 是:剧本 `[事件]` 位、事件取舍机检按 `ev…数字` 抓;`evt_slug` 抓不到 |
| 道具 | `PROP-` + 数字 | `PROP-0017` | `bible/props.json`(06-art/prop);参考图目录 `assets/concepts/props/<道具 ID>/` | 是:故事板只收 `PROP-` 开头的道具引用;`prop_017` 抓不到 |
| 服装 | `<人物 ID>_<场合>_<序号>` | `CHAR-0003_battle_02` | `bible/costumes.json`(06-art/costume) | 否(按键查) |
| 地理节点 | `geo_` + 类别 + slug(`geo_region_` / `geo_mt_` / `geo_city_` …) | `geo_city_yunzhou` | `bible/geography.json`(02-worldbuilding/geography) | 否 |
| 国家 / 势力 | `nation_` / `faction_` + slug | `faction_qingyun` | `bible/world.json`(02-worldbuilding/world) | 否 |
| 政体 / 阵营 | `pol_` / `camp_` + slug | `camp_zhengdao` | `bible/politics.json` 的 `polities[]` / `camps[]`(02-worldbuilding/political) | 否 |
| 货币 | `cur_` + slug;分档引用 `<货币 id>#<档位 id>` | `cur_lingshi#low` | `bible/economy.json` 的 `currencies[]`(档位 `grades[].id`)(02-worldbuilding/economy) | 否 |
| 修炼等级 | `rank_` + slug | `rank_jindan` | `bible/cultivation.json`(02-worldbuilding/magic-cultivation) | 否 |

**G2 闸门 + H1 人工确认**:用户审阅 Bible 摘要并签字。签字后 Bible 进入受控状态(改动需走变更流程)。

### Phase 3 — 角色与资产

> 本阶段与 Phase 4 同受 **§1 原则 10** 约束:原文对出场角色/生物/场景/道具没有具体描述时(仅出场无刻画是常态),各设定 Agent **自行发挥设计定值**并标 `inferred: true` + 设计依据,然后继续往后执行;制作必需字段禁止 UNKNOWN/未知/待定占位(机检 no_unknown_placeholder,G3/G4 前退回补全)。

| Agent | 工作指令(要点) | 输入 | 输出 | 校验 |
|---|---|---|---|---|
| character-manager | 注册全部角色:唯一 ID、别名/曾用名合并、戏份分级(S/A/B/群演) | structured_story、events | `bible/characters/index.json` | 机检:ID 唯一、别名无二义。QA:character-consistency-qa 抽查重名合并正确性 |
| appearance | 每个 S/A/B 级角色的外观卡(性别、发色、瞳色、体型、标志物…可直接喂给绘图;gender 必填「男/女」,原文未写也须推断定值,易装角色另附 presented_gender) | index + 原文出处 | `bible/characters/<id>/appearance.json` | 机检:必填字段齐(含 gender);评分 extraction_v1;QA:与原文描写冲突 = 缺陷单 |
| character-growth | 有年龄跨度的角色的分龄形象版本 | appearance、story_timeline | `<id>/age_versions.json` | 机检:每版本挂在合法时间轴区间 |
| personality | 性格、动机、行为习惯、禁忌 | structured_story | `<id>/personality.json` | 评分 analysis_v1;QA:logic-qa 抽查「性格-行为」矛盾 |
| relationship | 全角色关系图(类型、强度、随剧情的变化) | events、index | `bible/characters/relationship.json` | 机检:边引用合法 ID;QA:关键关系与原文抽样比对 |
| voiceprint | 每个有台词角色的声音设定(音色、语速、口音、参考声线;跨龄角色按 age_versions 分版)——**设定卡完成即触发选角落地:orchestrator 随后派 09-audio/voice-generation 登记 casting.json 并合成该角色×各年龄形态的 voiceprint 样本(§8A 2026-07-20,人物 Voice 在人物设定阶段完成,不等到集级)** | personality、appearance | `<id>/voice.json`(下游链产 casting 条目 + `voice/refs/` 样本) | 机检:字段齐;QA:audio-qa 审「声音-人设」匹配度 |
| dialogue-style | 每个角色的说话风格卡(口头禅、句式、用词禁区) | structured_story 对白集 | `<id>/dialogue_style.json` | 评分 analysis_v1;QA:用原文台词回测风格卡命中率 ≥80% |
| creature | 妖兽/动物图鉴(形态、习性、战力);`bible/creatures/index.json` 是 CRE-* 权威登记处,登记条目即 Phase 4 `creature-concept` 的扇出实例(2026-08-26) | structured_story | `bible/creatures/creature.json` | 同 appearance 标准 |
| mount | 坐骑/飞禽设定(`anatomy`/`visual_identifiers`/`tack`/`endurance_state_log` 须可直接喂绘图,供 creature-concept 出图) | creature | `bible/creatures/mount.json` | 同上 |
| scene | 注册全部场景:唯一 ID、层级(地域>建筑>房间)、出场章节;**一个 SCN 只登记一个空间(2026-09-07)**——同场次两处空间(平行剪辑的路边/后厨、候机厅→机舱、两国街道)按空间分别发 ID,禁止 `sub_spaces`/`sub_settings`/A-B 形态并入一个 ID(前科 dzg6 SCN-0075/0076/0079 → SCN-0254/0255/0256);**内外景登记(2026-09-17)**——每条 `int_ext` ∈ INT/EXT/INT/EXT,同一处地点原著里室内、室外两边都有走位的戏才分立两条 ID(院落 EXT + 厅内 room 级 INT 挂 parent),不预拆(前科 fengshen3 SCN-0108 → 补立 SCN-0140) | structured_story、geography | `bible/scenes/index.json` | 机检:ID 唯一、挂靠 geography 合法、scene_single_space(条目无 sub_spaces/sub_settings/type_mixed);`code/check_scene_int_ext.py --project`(scene_int_ext_match:枚举合法,存量未登记 WARN) |
| environment | 每场景的天气/季节/昼夜可变维度 | scene index、story_timeline | `bible/scenes/<id>/environment.json` | 机检:与时间轴一致(冬天的戏不能是盛夏场景) |
| architecture | 建筑风格卡(可喂给绘图) | scene、culture | `<id>/architecture.json` | QA:visual-qa 预审风格描述可执行性 |
| lighting | 每场景基准光照方案(日/夜/室内外) | scene、environment | `<id>/lighting.json` | QA:visual-qa 预审 |

**G3 闸门 + H1A 人工确认**:引用完整性全查——所有角色/场景子文件挂在合法 ID 上;character-consistency-qa 出报告;机检/QA 通过后,用户审看角色/生物/场景设定并签字,未签字不进 Phase 4/5。

### Phase 4 — 美术风格(依赖 G3)

> **场景 / 道具 / 生物按集出图(2026-09-30)**:这三类在 Phase 4 **只做设定、不出任何图**——场景设定 = Phase 3 environment/architecture/lighting,生物设定 = Phase 3 creature/mount,道具设定 = 本阶段 prop 只写 `bible/props.json` 文字卡(`scale` 三字段、`readable_face` 等文字字段照常定值)。出图挪到 **Phase 6 每集开头**,只出**本集用到且概念图库里还没有**的实体:场景 `p6-env-concept`(+白模开启时 `p6-scene-model`)按本集 `script_breakdown.json` 场次在分镜前出;道具 `p6-prop-concept`、生物 `p6-creature-concept` 按定稿 `shot_list` 出;已出过的跨集直接复用,不重出。原因:首集做完常改风格,全书一次出齐的场景/道具/生物图会整批作废。下表 environment-concept / prop(图部分)/ creature-concept 三行的**出图规范原样适用于 Phase 6 这些按集节点**,只是时机与范围变了;角色人设图与服装 sheet 仍在本阶段出,H2 风格锁定以它们为准。

| Agent | 工作指令(要点) | 输入 | 输出 | 校验 |
|---|---|---|---|---|
| art-director | 制定全片风格圣经:画风、渲染流派、参考片、负面清单(禁止元素);**先盘点 refs/,风格决策以用户参考图为准并在 style.json 记录对应关系** | Bible、用户偏好、**refs/(用户参考图,§2)** | `bible/style.json` | 评分 creative_v1;**H2 由用户签字锁定** |
| character-concept | 为 S/A 级角色出人设参考图;**整图单次生成、单张即锚(2026-08-04 二订)**:四格版式模板(`agents/06-art/character-concept/templates/character_sheet_template.png`,随平台分发;2026-08-14 版式改版:两格特写并为一格通高大头像;2026-11-30 特写由最右移到最左)作第一张 `--ref` 一次生成全身三视图+一格头肩大特写同框的整版 sheet,定稿 `<id>/sheet.png` 单张直接作下游视频参考,**不裁切子图**(front/side/back 多文件旧契约废止),替代逐视角多次生成;**`--n 1` 单张直出,禁多候选赛马(2026-08-04 三订,CHAR-0003 前科:多候选整批不满足风格)——自检不过(自检重出计入用户重跑次数设定,为 0 或额度用尽则不自行重出、缺陷上报用户裁决)或用户检查有意见时按缺陷/反馈定向重出一张,用户反馈是修改唯一驱动**;整图多视角同框的复制诱因由 p7 prompt 的 Identity lock 句+防重复长句硬约束兜住;**refs/characters/ 命中该角色的参考图必须经 --ref 注入(排在模板后)并记录** | appearance、style.json、refs/characters/ 与 refs/style/ | `assets/concepts/characters/<id>/` | 机检:与 appearance 字段逐项对照;sheet 四格版式齐全、2560x1440 起、主目录无单视角散图;QA:visual-qa + character-consistency-qa 打分 ≥80 |
| environment-concept | **(出图在 Phase 6 每集开头 `p6-env-concept`,只出本集用到且库里还没有的场景,2026-09-30)** 场景**布局包(2026-08-19,替代单张主视角概念图;仅项目「输出设置 → 人物精确空间位置」开启时,默认开——关闭则走「场景图(正向/反向)」A 方案(2026-09-17,docs/scene_plates.md):正向图 `main_01.png`(入口往内看,无人)+ 登记 `scene_plates.json`(站位/看向/画内/身后清单)+ 按项目 `output.scene_plates`(auto|single|pair,场景级可覆盖)需要时的反向图 `reverse_01.png`(以正向图为母版,宿主 `code/render_scene_plates.py`;auto 在 p6-scene-plates 按分镜 `plate_view` 按需出),不出布局包、下列动线机检全部跳过;机检 scene_plates_complete)**:先写 `layout.json`(地图朝向、≥3 地标 `id/name_en/xy` 归一化坐标、机位语义 `views[1..9]`——每条 camera_from/looking_at/size/`angle∈{eye,low,high_oblique}`(2026-09-09 起不再对应九宫格图,仍是分镜 view_tile 与白模视轴推断的事实源),**不出垂直俯视(俯视由 layout_top 专职)且须满足机位多样性规则:机位对两两不同、同一 looking_at ≤3、wide ≤4、close/detail ≥2、low ≥1、按地标 xy 算的方位角同一 ±30° 内 ≤3(2026-08-26,自核不入脚本)**),再出**俯视空间布局图** `layout_top.png`(top-down,无人无标注,≥2560x1440;**中性均匀光、不带时段,不按 `lighting.json` 任何方案画——俯视图只作空间参考,2026-10-04**);**九宫格 `grid_9views.png` 自 2026-09-09 退役:不再生成、不进视频参考图**(场景多角度参考改由分镜背景图 p6-shot-plates 按镜位出,docs/shot_plates.md);**refs/scenes/ 命中的参考图经 --ref 注入并记录**;**一目录一空间(2026-09-07)**:不得出 `layout_top_<space>.png` / `grid_9views_<space>.png` / `landmarks_<space>` 子空间附加包,index 含多空间时上报拆 ID 再各出一套(机检 scene_single_space)。单方向场景图只覆盖一个朝向、分镜换机位场景就漂;俯视图 2026-09-09 起只供分镜预览页与白模/背景图脚本读取、**不进组视频 refs**(人物空间位置由白模参考视频承担,画面由分镜背景图承担) | scene、architecture、lighting、style、refs/scenes/ 与 refs/style/ | `assets/concepts/scenes/<id>/{layout_top.png,layout.json}` | 机检 `scene_layout_pack_ok`(`code/blocking_map_check.py --scene <id>`:两件齐全、俯视图 ≥2560x1440、地标 ≥3 且坐标合法、views tile 1..9 齐)+ `scene_single_space`(layout.json 无 `landmarks_*`/`views_*`/`orientation_*` 子空间键);QA:visual-qa 对照 style.json |
| prop | 武器/道具/法宝设定卡+参考图——**Phase 4 只写设定卡(文字字段全部定值,机检 prop_scale_fields_defined),道具图 `main_01.png` 由 Phase 6 `p6-prop-concept` 按本集 shot_list 出场道具出(2026-09-30;每件道具只出这一张,不出尺寸对比图,2026-10-05)**;优先参考 refs/props/;**剧情道具必填 `scale` 三字段(canonical_size 数值仲裁/relative_anchor 相对参照/prompt_token 全片唯一短语、须自带可比对参照——内容语言随界面语言,2026-08-24)**——跨 clip 尺度一致性的源头锚,也是唯一的尺寸通道:**比例锚图 scale_ref_01.png(道具与尺度参照物同框的尺寸对比图)2026-10-05 停出,道具尺寸只靠 prompt_token 文字逐字进 video prompt;视频参考图每个道具默认挂道具图 main_01.png 一张;存量项目已出的比例锚图留在原处不删、不再挂**;**道具图无人物红线(2026-08-18)**:道具全部参考图不得出现人物/身体局部/剪影,`--ref` 禁传角色/服装概念图——含人易触发渠道审核拒图,且人物抢占主体致道具信息稀释(cui3 前科:道具参考图全是角色手持小物),道具图一律中性素底、画面不摆其他物件,身体相对尺寸只留在 relative_anchor/prompt_token 文字;**可手持的单面可读道具(手机/文书/照片/地图/典籍/符等)必标 `readable_face`(face_desc/back_desc/back_ref),其道具图 main_01.png 出成同一道具正/背双视图同框一张(整图单次生成,同角色 sheet 范式;侧面有信息的可三视图,不单出背面图,2026-08-25 二订)——正面平铺参考图偏置会把文字面/屏幕面喂向镜头,持读镜下游需背面视图可参照** | structured_story、style、refs/props/ | `bible/props.json` | 机检:关键道具(剧情道具)覆盖率 100%;剧情道具 scale 字段齐 + 道具图 main_01.png 落盘(prop_scale_defined;2026-10-05 起不核比例锚图);道具图无人物(prop_image_no_person);readable_face 道具三子字段齐 + main 为双/三视图 sheet(prop_readable_face_defined,2026-08-25)——**2026-09-30 起 Phase 4 只核文字字段(prop_scale_fields_defined),图类机检在 p6-prop-concept 执行** |
| creature-concept | **(出图在 Phase 6 `p6-creature-concept`,只出本集 shot_list 用到且库里还没有的生物与本集所需阶段变体,2026-09-30)** 为登记在册的生物/造物/坐骑(`bible/creatures/index.json` CRE-*)出形象参考图(2026-08-26):沿用角色四格版式整图单次生成,定稿 `<CRE-id>/sheet.png`(全身正/侧/背 + 头部大特写)单张即锚,**不裁切子图、`--n 1` 禁赛马**;**阶段变体必做**:详情卡多阶段(`creature.json` forms[] / `mount.json` endurance_state_log 与损伤进程)逐阶段各出 `sheet_<stage>.png` 并标注适用章节,差异不可见者写明免出理由;**坐骑图无骑手红线**(同道具无人物红线):不出现人物/骑手/身体局部,`--ref` 禁传角色概念图,鞍具按 `tack[]` 画在坐骑身上,人-兽尺度靠 `selection.json#scale.prompt_token` 文字锚、骑乘姿态由 p7 prompt 按 `riding_pose` 写入;目录键用 CRE-*(MNT-* 是 mount.json 内部编号,不跨文件引用);优先参考 refs/creatures/ | creatures/index.json、creature.json、mount.json、dictionary media_cues、style、refs/creatures/ | `assets/concepts/creatures/<CRE-id>/` | 机检:visual_identifiers/forms.appearance 逐项命中(creature_identifiers_match)、无人物(creature_image_no_person)、阶段变体齐或有免出理由(creature_stage_variants_ok)、sheet ≥2560×1440;QA:visual-qa ≥80;主要生物随其首次出场集的 H3A 交用户确认 |
| costume | 服装系统(按角色×场合×时期);优先参考 refs/props/ 里注释为服装的图与 refs/characters/;**2026-08-26 起 p4-char-concept 依赖本任务:定稿 sheet.png 着装 = 默认装 `visual_en` 逐字** | appearance、culture、story_timeline、refs/ | `bible/costumes.json` | QA:continuity 维度预审(换装点明确);机检 no_unknown_placeholder |
| costume-concept | **服装 sheet(2026-08-26)**:以该角色定稿 `sheet.png` 为形象锚(固定第二张 `--ref`),按 `bible/costumes.json` 该角色每套**非默认**服装各出一张整版四视图 `sheet_<COS-id>.png`(同四格版式、`--n 1` 禁赛马、≥2560×1440),prompt 逐字拼入该套 `visual_en`(图文同源,与 p7 costume_bound 注入串一致);默认装登记复用 `sheet.png`;复合躯体/共享外观的敞露态一并挂对方 sheet;所属时期无分龄基准 `sheet_<tag>.png` 的套装记 `blocked_on` 回派 character-concept;外观不可分辨/禁绘的套装记 `skip_reason`;台账 `costume_sheets.json` 是 p6 分镜挂图、§6A 审计、p7 refs、人物预览页「👕 服装」区取图的唯一入口 | costumes.json、`<id>/sheet.png`(+ 版本基准)、appearance/age_versions、style、refs/props/costumes/ | `assets/concepts/characters/<id>/sheet_<COS-id>.png` + `costume_sheets.json` | 机检:costume_sheet_coverage(每套有图或 skip/blocked 理由)、costume_visual_en_in_prompt、costume_sheet_identity_ref、四格/像素/ASCII 同角色 sheet;QA:visual-qa + character-consistency-qa ≥80(与 sheet.png 同一人);主角服装 sheet 随 H2 交用户确认 |
| image-retouch(按需,不在 DAG;2026-10-10) | 画板修图:用户在「🖌 画板」页(`/preview/canvas`,场景图 / 分镜背景图 / 人物图 / 服装图 / 生物图 / 道具图 / 故事板草图 / 封面各处「✏️ 修改」后的入口)圈出位置、写修改内容、附参考图后点「发送」(未勾「直接发送」)时派单;看底图、带圈标注图与参考图,把用户的圈选和说明写成**一条英文编辑提示词**,只跑工单里给的那一条宿主命令 `code/canvas_edit.py submit --prompt-file …` 交上去(用户勾了「发送前先看提示词」时命令只存待确认、不出图)。不选模型、不改图像渠道、不自己调 genmedia、不改任何项目文件、一单一张不出候选;失败原样报告不重试。出图、圈外锁定、落历史版本、设为最终版都是宿主与页面的事(`docs/image_canvas.md`) | 工单里列出的底图 / 带圈标注图 / 区域裁切图 / 参考图(绝对路径)与宿主模板提示词 | 画板任务目录下的 `prompt.txt`(仅此一个文件) | 每个被圈区域有对应的一句且写明「现在是什么 → 改成什么」;图序编号与工单一致;提交命令只跑一次 |
| color-script | 全片色彩曲线(每集/每幕的主色调与情绪);色调基准优先取自 refs/style/;**字段契约 2026-09-17 锁死**(`episodes[].episode_id:"epNN"` + `key_palette` + `acts[]{act, event_refs(episode_plan 衍生模式写 `[]`,§5A), scene_ids, palette 直接写色值, mood, rationale, [variant]}`;有闪回 / 梦境段必写顶层 `variants.<kind>{note, palette, grade 数值}`——后期处理页场次色板、`scene_palette` 处方与 grade-planner 按这些键读;宿主读取走 `modules/color_script.py`,存量旧结构仍兼容) | story_graph、episode_plan、refs/style/ | `bible/color_script.json` | 机检 **color_script_ok**(`code/check_color_script.py --strict`;存量项目不带 `--strict` 只 WARN);评分 creative_v1;QA:art-director 会签 |
| aspect-ratio | 决定画幅与分辨率矩阵(横/竖/多平台);**目标平台清单取自「🎞️ 成片发布」页发布渠道勾选(`output.platforms`,2026-10-07 起由输出设置移到该页;提示词注入,非口述猜测),母版画幅 = 输出设置主画幅(aspect_preset),平台矩阵须覆盖所选平台的全部画幅,与母版不同画幅的平台标裁切/缩放规则** | 「🎞️ 成片发布」页发布渠道与「📤 输出设置」主画幅 | `bible/aspect_ratio.json` | 机检:所选发布平台 100% 有条目、母版可派生各平台规格 |

> **概念图目录卫生(candidates 留档,2026-07-30)**:`assets/concepts/{characters,scenes,props,creatures}/<id>/` 主目录仅保留**最终采用的最新版本**图与 prompts.json/selection.json;落选候选、中间尝试、测试图(文件名含 candidate/attempt/test 或被新版替换的旧图)一律移入 `<id>/candidates/` 子目录留档,不删除以备追溯。下游按主目录整目录取图作形象锚(p7-image 锚点包、§6A 覆盖审计现货比对、§7E 修正取锚),弃用图混在主目录会被误取注入;`candidates/` 不计入 §6A 现货。五个概念 Agent(character-concept/costume-concept/environment-concept/prop/creature-concept,含 §6A 回派补图)出图挑选后即归位,重 roll 替换定稿时旧图先移入 `candidates/` 再落新图。

**G4 闸门 + H2 人工确认**:风格锁定。H2 时向用户展示「参考图 → 风格决策」对照(refs/ 为空则提醒用户可从预览菜单【参考文件】页上传参考图后重跑)。此后所有画面产物以 style.json 为准,改风格 = 走变更流程并评估重做成本。

### Phase 5 — 剧本改编(与 Phase 4 并行,依赖 G1/G2/G3)

| Agent | 工作指令(要点) | 输入 | 输出 | 校验 |
|---|---|---|---|---|
| episode-planner | 全书拆集:每集事件范围、目标时长、卡点位置;**每集逐事件定取舍 `treatments[]`(2026-09-12,§5A):dramatize 演 / mention 带过 / merge 并入 / cut 删,演的事件数受集预算封顶;仅 brief / 用户指令明确不改编原著情节时走衍生模式(§5A 末段)**;产出总表 | story_graph、events、pacing 约束、目标平台 | `story/episode_plan.json` | 机检 `code/verify_episode_plan.py --project`:事件 100% 归类到唯一一集(events_classified_once)、treatments 齐全且 mention/merge/cut 有 reason(treatments_complete)、dramatize 数 ≤ max(⌈集预算 ÷ 90s⌉, 本集首尾钩点的不同事件数)(dramatize_within_cap)、卡点事件必须 dramatize(hook_points_dramatized)、cut 事件不在主线因果链上(cut_not_on_causal_chain)、merge_into 合法;每集时长在预算内。评分 writing_v1 |
| screenplay(每集) | 把该集 **dramatize 事件**改写为剧本(场景标题/动作/对白/转场);mention 事件只在旁白候选/台词里一句带过、merge 事件并进 merge_into 事件的场、cut 事件不写(§5A);每场首行标 `[事件]` 行;**机器锚点不随输出语言变(2026-09-23,`docs/screenplay_anchors.md`):非中文输出语言用 `[EVENTS]/[CAST]/[DURATION]`、`ACTION:`/`TRANSITION:`/`TIME:`/`SOUND:`/`[NARRATION (…)]:`/`[NO DIALOGUE]` 英文规范写法,解析器中英两套等价**;**画外标记(2026-10-03,§8D,仅声画分离 ≠ 关):声源客观不在画内的台词在说话人括注写 `(O.S.)`(电话 / 隔门 / 出画仍说 / 远处喊话)或 `(V.O.)`(心理描写改台词 / 读信 / 回忆中的话 / 幻听传音),白名单 S-phone/S-door/S-exit/S-remote/S-inner/S-letter/S-memory;不做剪辑风格决策(反应镜承接之类归分镜)**;**场间衔接初稿(2026-10-10,`docs/scene_links.md`):场尾转场行默认 `CUT TO`;只有两头内容在正文里真的写了、命中七种白名单(形状 / 动作 / 同机位 / 运动 / 声音 / 台词 / 反差)、且接相邻下一场时,才在行末加 `{衔接: 类型, 出: 本场最后一个画面或声音, 入: 下一场第一个画面或声音}`(英文锚点 `{link, out, in}`);只写两头内容,不写时长 / 景别 / 字卡,采不采纳由导演在转场清单逐条处置** | episode_plan(含 treatments)、structured_story、Bible | `story/episodes/epNN/screenplay.md` | 机检:场景/角色引用合法 ID;`code/check_screenplay_events.py --project --ep`:dramatize 事件全部成场(dramatized_events_covered)、cut 事件不出现(cut_events_absent)、每场至少挂一个 dramatize 事件(scene_has_dramatized_event)、场间衔接花括号合法(scene_link_valid,2026-10-10:类型在白名单、出入俱全、只在场尾且接相邻下一场;没写衔接的剧本不受影响,`generated_at` 早于 2026-10-10 的存量剧本只 WARN);`code/check_scene_int_ext.py --project --ep`:场头 INT/EXT 与所挂 SCN 的 `int_ext` 相容(scene_int_ext_match,2026-09-17)——不相容改挂现成 ID,没有则回执 `scene_gaps[]` → orchestrator 派 scene 新立 ID + environment-concept 补布局包 → 剧本改挂;存量未登记按名称推断只 WARN。评分 writing_v1 ≥80。QA:logic-qa 逐集审 |
| dialogue-rewrite(每集) | 优化对白:符合各角色 dialogue_style、口语化、时长可控;**改写时原样保留说话人括注 `(O.S.)`/`(V.O.)`(2026-10-03,§8D),不自行增删画外标记;§7D ① 无声组三级回派的第 ② 级(补人物 V.O. 句)由本岗按原著心理描写 / 信件依据加 `(V.O.)` 句** | screenplay、dialogue_style | 更新 screenplay 的对白层 | 机检:风格卡命中率 ≥80%;单句时长估算 ≤ 配音上限(`code/check_dialogue_fit.py --project --ep` 仅剧本层模式:line_le_cap = shot_max_s×0.7、line_est_consistent,2026-08-30);**分镜定稿后另有 p6-dialogue-fit 精简环节回到本岗(§7D ①′)** |
| narration(每集) | **仅「📤 输出设置」旁白开关(output.narration_enabled,默认关;2026-09-16 起未配置过的存量项目也视为关)开启时派发——关=全片无任何旁白,不派发、闸门不 HOLD(§7D)**;生成旁白稿:人称统一(默认第三人称)、补足画面外信息;**逐条挂场景锚点并标 `est_duration_s`(2026-10-20 起数值由宿主 `code/narration_est.py --write` 回写:时间尺 × 按本项目旁白实测学到的系数,工位不手算;只检模式 = 机检 narration_est_consistent,docs/time_cost.md「旁白」);接 §7D 无声组补写回派时新增条目并以新版本写回 narration.md(旁白唯一事实源)** | screenplay、structured_story | `epNN/narration.md` | 机检:人称一致性 100%;**每条有锚点(在本集 screenplay 内合法)与 est_duration_s**;QA:logic-qa 审「旁白-画面」冗余 |
| hook(每集) | 设计开头 3 秒钩子与结尾悬念;给出备选 3 条 | screenplay、下一集 episode_plan | `epNN/hooks.json` | 评分 creative_v1;QA:人工从备选中挑选或要求重写 |
| pacing(每集) | 节奏审定:逐场时长分配、情绪曲线、删减建议 | screenplay、color_script | `epNN/pacing.json` | 机检:总时长 = 预算 ±10%;QA:director 会签 |
| timeline-story(p5-breakdown,每集,2026-09-11) | **剧本拆解表**:把本集剧情层全部产物拆成一份结构化 JSON(逐场 场次/场景/内外时段/出场/事件/一句话内容/节拍功能/情绪/节奏/预计时长(对白·旁白·无声)/台词逐句/旁白/钩子/人物表/情绪曲线/删减建议/分集计划/事件卡),供控制台「📜 剧本预览」页一张两列表展示(左列剧本按 `blocks[]` 小块逐行、右列该块关联信息:时长/情绪/节奏/事件/钩子/删减/估时)与逐块反馈;**只读拆解,不改写任何剧本/对白/旁白/钩子/节奏文件**;schema 与字段见 `docs/script_breakdown.md`。老项目没有该文件时预览页显示启发式推导视图并提供「重新分析」按钮直接派单本工位(拆解归 timeline-story;页面上对剧本/对白/旁白等内容的反馈仍发各自工位) | screenplay、dialogue、narration、hooks、pacing、episode_plan、events、story_graph、Bible 索引 | `epNN/script_breakdown.json` | 机检 `script_breakdown_ok`(`code/check_script_breakdown.py --project --ep`:schema/场次唯一/情绪 0–1/时长非负/台词 speaker+text/旁白锚点合法;比输入旧 = WARN 须重跑) |

> **§5A 事件取舍契约(2026-09-12)**:旧规「事件 100% 分配」+「剧本本集事件全覆盖」让每个事件都被演成一场戏,成片节奏平铺、没有爆点。现改为「事件 100% 归类、按取舍演」:episode-planner 仍须把对账范围内每个事件归到唯一一集(不许静默丢;总表带 `roadmap` 时只对账精确规划集章节范围内的事件),但每集 `treatments[]` 逐事件定 `treatment` ∈ `dramatize`(演,正片成场)/ `mention`(带过,旁白或台词一句交代,不成场)/ `merge`(并入,`merge_into` 指向同集一个 dramatize 事件,并进它的场里)/ `cut`(删,不出现);mention/merge/cut 须写 `reason`。**默认每集 dramatize 事件数 ≤ max(⌈duration_budget_s ÷ 90⌉, 本集首尾钩点的不同事件数)**(600s 集 ≤7 个、300s ≤4 个、180s ≤2 个;这个上限只能由用户/orchestrator 经 CLI `--sec-per-event` 调整,Agent 不得在总表里自定);开场钩位与结尾卡点事件必须 dramatize;cut 事件不得是 major 事件、不得是任何保留事件的 `caused_by`(因果链断裂,至少 mention)、不得是卡点。screenplay 只把 dramatize 事件写成场,每场首行 `**[事件] evXXXX | [出场] CHAR-… | [时长] NNs**` 标所演事件(一场可挂多个,含并入的 merge 事件);mention 事件只能出现在旁白候选/台词里、不得独立成场;cut 事件不得出现。两侧机检:`code/verify_episode_plan.py --project`、`code/check_screenplay_events.py --project --ep`(宿主 CLI,Agent 只准调用)。**存量项目**:episode_plan 无 treatments 的旧格式,剧本侧机检回退为「全部按 dramatize 核」并 WARN,不阻断;重跑 p5-episode-plan 即按新契约。评分 writing_v1 同步调权:忠实原著 30→15、戏剧性 25→35——为节奏做的带过/并入/删减只要有标注不算「不忠实」,平铺覆盖式改编在「戏剧性」扣分。**衍生(原创)模式(2026-10-09,#128,条件触发)**:**仅当** `brief.md` 或用户指令原文明确写了「不改编原著情节 / 不围绕原小说情节 / 只借原著世界观做原创衍生」之一时,episode-planner 才在总表顶层写 `derivative_mode: true` + `derivative_note`(引原话与出处),各集 `events: []`、`treatments: []`(整部衍生,不得一部分集改编原著事件、另一部分集走衍生);此时拆集六项事件机检与剧本三项事件机检报 SKIPPED、改核 derivative_mode_consistent(note 非空、各集事件全空),剧本场次事件位写 `none` 占位(`[EVENTS] none` / `[事件] 无`),色彩脚本不核 `event_refs`;duration_in_budget / ids_valid / scene_spacetime_continuous 照常。其余情况一律不写该字段——机检 FAIL 不是写它的理由;orchestrator 不再为衍生项目逐单豁免。writing_v1「忠实原著」在衍生模式改评世界观忠实(借用的 Bible 设定不走样,不因没演原著情节扣分)。

**G5 闸门 + H3 人工确认**:第 1 集剧本用户签字后,后续集按同标准批量流转(用户可抽查)。用户在控制台「📜 剧本预览」页审看本集拆解表(场次/人物/对白/旁白/节奏/情绪/钩子,2026-09-11 起剧本与旁白全文不再放在分镜预览页),每个板块的「✏️ 修改」直发对应 01-story 工位。

### Phase 6 — 导演分镜(每集,依赖 G4+G5)

| Agent | 工作指令(要点) | 输入 | 输出 | 校验 |
|---|---|---|---|---|
| 按集出图(environment-concept / scene-modeling / prop / creature-concept,2026-09-30) | 场景/道具/生物概念图**只出本集用到且库里还没有的**,已出过的跨集复用不重出:**`p6-env-concept`** 在本集开头(不等分镜,与 director 并行)按 `script_breakdown.json` scenes[].scene_id(缺则取 screenplay 场头 SCN-*)出场景图——白模开启出布局包、关闭出正向图(规范同 Phase 4 environment-concept 行),白模开启时再接 **`p6-scene-model`** 为本集未建模场景建白模;storyboard 依赖 p6-env-concept(blocking_map 引地标);**`p6-prop-concept`** / **`p6-creature-concept`** 在 shot-planning 定稿后按本集 shot_list 出场剧情道具 / 生物(含本集所需阶段变体)出图(规范同 Phase 4 prop / creature-concept 行,道具图无人物、坐骑图无骑手红线照旧);本集零缺口 = 零实例,不派发;§6A 覆盖审计排在这些节点之后兜底 | script_breakdown / shot_list、bible 场景/道具/生物设定、style.json、refs/ | `assets/concepts/{scenes,props,creatures}/<id>/`(道具回写 `bible/props.json` 图路径) | 同 Phase 4 对应三行的机检与 QA |
| director | 撰写本集导演阐述:视觉基调、重点场次处理、镜头语言倾向;**固定小节「转场清单」(2026-08-28,§9C):逐条列非硬切转场的位置/类型/时长/意图/理由,无则写「全片硬切」——是 shot_list `transition_in` 的唯一创意来源,Phase 9 只按字段实施不再读散文**;**剧本场间衔接逐条处置(2026-10-10,`docs/scene_links.md`;仅当 `code/check_scene_links.py --list` 列出衔接时):转场清单里每条一行 `剧本衔接 Sxx→Syy(类型):采纳 | 修改 | 弃用 —— …`,采纳 / 修改写落到的转场类型(形状 / 动作 / 同机位 → match_cut,反差 → smash_cut,运动 / 声音 / 台词接力 → 显式 hard_cut)与两侧镜头要对上的东西,弃用写理由且不退回编剧;形状 / 动作为试验型,采纳只当标注** | screenplay(含场间衔接初稿)、pacing、style、color_script | `directing/epNN/directing_plan.md` | 评分 creative_v1;机检:转场清单章节存在、类型在枚举内;`code/check_scene_links.py --project --ep`:剧本每条衔接都有处置行(script_links_disposed,剧本无衔接 = 不适用 PASS);QA:art-director 会签 |
| storyboard | 分镜设计:逐场拆分镜头草案(画面内容、构图草描、**每镜每个出场角色的姿态/动作 `poses`:`pose` 受控枚举 stand/sit/lie/kneel/crouch/prone + 中文 `action`,2026-09-14;草图 → shot_list → blocking pose/站位片段开头 → 白模关键帧 → 视频 prompt 主体动作逐层继承,机检 pose_present `code/storyboard_pose_check.py --strict`**);**每镜登记旁白起播挂点 `narration_ref`(2026-09-15:旁白稿每条落到起播镜,只挂首镜;故事板页据此显示旁白正文/估时,没写时宿主按旁白稿锚点引文推定并打「推定」灰标;shot-planning 以此为起点定 narration_anchors;机检 narration_ref_ok `code/storyboard_narration_check.py --strict`)**;**每组按导演转场清单登记入口转场 `transition_in` 与叙事块 `narrative_block`(闪回/梦境/蒙太奇/想象段成对:入口组与块尾下一组都有 transition_in,2026-08-28,§9C)**;**每场标结构化 `time_of_day`(受控枚举,依场景圣经 time_variants 定值,2026-07-20)**;按叙事节拍划分生成组草案 groups_draft(同场景、连续、Σ≤15s、对话轮不跨组);**每组登记出场角色服装 `costumes`(角色→`bible/costumes.json` 的 COS-id,按套装 scenes/chapters/episodes 与 change_points 定值;换装点只能落在组边界,落在节拍中间就在换装点切组,2026-08-26)**;**关联场景布局包并标注人物动线(2026-08-19,仅「人物精确空间位置」开启时)**:每组 `scene_refs`(俯视图/layout.json 路径;**俯视图只供分镜预览,不进视频参考图,2026-09-09**)+ `blocking_map`(组内每个出场角色 start / path / end,位置引用 layout.json 地标 id,附动线句 `route_en` 供 prompt 逐字注入(语言随界面语言,2026-08-24 二订);无移动只写 start;同场景相邻组 start 接前组 end),每镜 `view_tile`(1–9,机位最近的九格格号);每角色 `label` = 短规范名(非代词、无括号说明、全集同角色同词,2026-08-27);独立态生物(牵引/拴着/独自入画)也写进 blocking_map 一条(id CRE-*,2026-08-27),骑乘态由骑手 mounted;跑宿主 CLI `code/blocking_map_check.py --source storyboard` 自核(2026-09-07 起不再渲染动线草图,人物空间位置由白模参考视频承担;禁改写宿主脚本/自绘);**声画分离(2026-10-03,§8D,仅 ≠ 关):剧本括注 `(O.S.)`/`(V.O.)` 的句在草案里标画外并指定听见的镜;sound_split=auto 时按白名单 D1–D5 提议把画内句转画外(写 trigger + 证据,定稿写 placement 由 shot-planning 负责),承担表演证据层的说话人与情绪峰值句不提议** | directing_plan、screenplay、scenes index(time_variants)、**场景布局包** `assets/concepts/scenes/<sid>/{layout_top.png,layout.json}`、**用户注释 `epNN/storyboard_notes.json`(2026-09-15,有则必读:故事板页「🗒 注释」,整集 `*` / 场次 `S01` / 镜 `S01-03`,分镜设计的参考,重做时逐条落实、落实不了的汇报说明;shot-planning 与修改师同样必读)** | `epNN/storyboard.json`(含 groups_draft、每场 time_of_day、每组 scene_refs/blocking_map、每镜 view_tile) | 机检:剧本场景覆盖率 100%;每镜均入组;**storyboard_time_consistent:每场 time_of_day 必填且场内光照描写与之无昼夜矛盾**;**blocking_map_present(`blocking_map_check.py --source storyboard --strict`):有角色的组标注齐全、地标引用合法、route_en 非空(语言随界面语言,2026-08-24 二订)、相邻组动线衔接**。评分 visual_plan_v1 |
| storyboard-sketch(按需,不在 DAG;2026-09-11) | 分镜草图修改:用户在控制台「📋 故事板」页(`/preview/board`,分镜层产物逐场逐镜表 + 导演计划 Markdown 折叠)对某张铅笔草图点「✏️ 改草图」派单;把意见翻成一句可画的画面指令作 `--note`,跑宿主 CLI `code/storyboard_sketch.py --scene --order` 重出该镜;不改任何分镜文件,分镜内容类意见转告用户发总制片。页面单集标题行「🖊 出草图」按钮直接由宿主后台调用同一 CLI 的 `--grid --keys` 宫格批量(每 4 镜一张 2×2 宫格图切成小图,2026-09-12 由 3×3 降下来;已出的跳过;单镜「出图/重出」仍是单张)(渠道/模型在页面顶部单独选,存 state.json `sketch_model`,与全局图像渠道分开;参考图=仅出场人物 sheet(缩到 512px;场景只靠文字描述,俯视图会误导模型;不用风格参考图,铅笔风格靠提示词;2026-09-12 起提示词人物优先、背景留白:只看机位/人物比例/神态/动作,地点只留一句短提示,机位与神态从分镜文字自动推导英文短语));故事板其余修改一律发总制片 | storyboard.json、台账 `assets/storyboard/<ep>/index.json`、用户意见 | `assets/storyboard/<ep>/<S01-01>.png` + 台账(schema storyboard_sketches/1.0) | CLI exit 0;台账 status=done |
| shot-planning | 定稿镜头表:镜号、时长、景别、机位、出场角色/场景 ID、是否对白镜头;定稿生成组 generation_groups;**剧本场间衔接落表(2026-10-10,`docs/scene_links.md`;仅当 `code/check_scene_links.py` 列出导演采纳的衔接时):后一场第一组显式 `transition_in` 且类型与导演写的一致(机检 script_links_landed),登记卡 `transition_in.link` / 成对运镜 / 声桥由宿主写、不手写**;**定稿组入口转场 `transition_in`(type/duration_s/intent/reason/source 受控枚举:可渲染 dissolve/fade_black/fade_white/dip_black/dip_white + 标注型 smash_cut/match_cut;Σ可渲染 ≤ 集预算 1%)与 `narrative_block`,拆并组后按新边界重挂;机检 transition_ok(2026-08-28,§9C)**;**每镜 `costumes{CHAR:COS}` 与每组 `costumes_by_char`(继承 storyboard 组 `costumes`,组内同角色同一套;下游 continuity `costume_states.outfit`、p7 `costume_by_char`/refs 服装 sheet、§6A 服装缺口、分镜预览页组卡服装图均以此为源,2026-08-26)**;**定稿旁白挂点 narration_anchors 与逐组音频形态 audio_plan(dialogue/narration_over/ambient_only),对无声组(ambient_only)逐组核查纯画面能否讲清叙事,讲不清回派 narration 补写旁白(新版本写回 narration.md)或上报剧本变更加对白(§7D ①);dialogue 组逐组核对台词估时能否装进组时长,超限优先回派 dialogue-rewrite 改短台词(§7D ①);**对话场景切组时组内说话人 ≤3(Seedance reference_audio 上限 3 段,§8A 设计层硬约束;2026-10-03 起只数画内句说话人)——说话人多的群戏按说话回合拆组**;**声画分离(2026-10-03,§8D,仅 ≠ 关):每句 `dialogue_lines[].placement`(on/os/vo)继承剧本括注 `(O.S.)`/`(V.O.)`(剧本标了不得改回 on),sound_split=auto 时对画内句按白名单 D1 反应镜承接 / D2 时间尺超限转画外 / D3 群戏第四人插话 / D4 出画后续说 / D5 场首定场镜 改 os 并写 `placement_reason{trigger,evidence}` + `placement_source=directing`,os/vo 句必填 `heard_in`(同组镜);硬保护:承担表演证据层的说话人与情绪峰值句不转;audio_plan 四值 dialogue/voice_over/ambient_only 只按画内句判;旁白窗口 window_s 扣画内句 + 同窗 os/vo 句;每条画外决策连 reason 进「分镜设定」预览供 H3A 审看**;**原生先入(三期 2026-10-03,§8D ⑨,仅 auto + 视频原声 + Seedance 2.5):定稿后跑宿主 `python3 code/sync_native_leads.py plan` 看自动建议(N1 插入镜 / N2 听者先行 / N3 定场起声),逐条审后 `apply` 写 `dialogue_lines[].native_lead`(只配 J:同组前一镜说话人不在画内、本镜首句);机检 native_lead_valid**;**组边界尽量令组尾镜与下组首镜人物阵容一致(solo 反应镜放组头不放组尾);阵容变化边界的首镜构图须与前组尾镜显著不同,交 continuity-planning 核查 boundary_cast_framing(2026-07-23,前科 grp018→grp019 汤米瞬现)**;**每组钉死 `time_of_day`(继承 storyboard 场块)与 `lighting_scheme_id`(该场景 lighting.json 中时段匹配的方案 ID,2026-07-20)——下游 prompt 取光照的唯一依据,无匹配方案回派 05-scenes/lighting 补,不得就近凑**;**继承 storyboard 的 scene_refs / blocking_map / view_tile 进 generation_groups / shots(2026-08-19,仅「人物精确空间位置」开启时),定稿分组与草案不同时按新组边界重切动线(拆组:前段 end=拆点=后段 start;并组:首 start+末 end),角色集合=characters_union,label 收口为短规范名(全集同角色同词,机检 label_ok,2026-08-27),然后跑宿主 CLI `code/blocking_map_check.py --project --ep` 机检(2026-09-07 起不再渲染动线俯视图 `blocking_maps/grpNNN.png`,人物空间位置与动线由 p6-whitebox 白模参考视频承担;禁复制/改写宿主脚本或自绘);生物两态站位(2026-08-27):creatures_union 每个生物或作独立态条目(id CRE-*)或由骑手 mounted,两态皆无 = creature_blocking_ok 违规** | storyboard、pacing、narration.md、scenes lighting.json、场景 layout.json | `epNN/shot_list.json`(含 generation_groups、narration_anchors、逐组 audio_plan、dialogue 组 speakers、**逐组 time_of_day + lighting_scheme_id**) | 机检:Σ镜头时长 = 集时长 ±10%;角色/场景 ID 合法;镜号唯一;组:镜号全覆盖不重叠、同场景连续、Σ∈[4,15] 整数秒、组内出场角色 ≤4;**speakers_le_3:dialogue 组画内说话人数 ≤3(§8A,`code/check_generation_groups.py`,os/vo 不计;超限=FAIL 必须拆组或按 D3 转画外)**;**placement_valid / placement_speaker_is_cast / placement_reason_valid / offscreen_fit / post_voice_no_overlap(2026-10-03,§8D,`code/offscreen_lines.py check`,声画分离关闭时 skipped)**;**native_lead_valid(§8D ⑨,P1–P8;`code/sync_native_leads.py check`)**;**blocking_map_present(`blocking_map_check.py --strict`):有角色的组 blocking_map 齐全且角色集合=characters_union、地标引用合法、相邻组动线衔接;每镜 view_tile ∈1–9 或 null(2026-08-19)**;**time_anchor_ok:每组 time_of_day/lighting_scheme_id 必填,scheme 在该场景 lighting.json 存在且 condition.time_of_day 与组一致,同场景同时段各组同 scheme(2026-07-20)**;**旁白:条目 100% 有挂点、镜/组引用合法、窗口 ≥ est_duration_s×1.15;组 audio_plan 100% 必填,ambient_only 组必附 silent_rationale(§7D);对白:dialogue 组 Σ台词估时 ≤ 组时长×0.7(§7D ①;2026-08-30 起 `code/check_dialogue_fit.py` 执行,超限不自查放行,交 p6-dialogue-fit 精简)** |
| dialogue-rewrite(p6-dialogue-fit,每集,shot-planning 定稿后) | **对白时长校验修正环节(§7D ①′,2026-08-30)**:定稿镜头表落盘后跑 `python3 code/check_dialogue_fit.py --project <slug> --ep epNN`——逐组 Σ台词估时 vs 组时长×0.7、逐镜 vs 镜长、单句 vs shot_max×0.7、记录估时 vs 文本+语速重算、shot_list 台词 vs 剧本对白层逐句核对;PASS 即关单(报告 `dialogue_fit.json` 落盘,不改任何稿);有超限组按报告 `trim_targets[]`(需削减秒数、逐句 target_chars,<6 字短句豁免)**逐句精简台词**:只动对白文本层——screenplay.md 对白层(事实源)、dialogue.md、shot_list.json 对应 `dialogue_lines[].text` 镜像同步改,镜/组结构、时长、说话人顺序一字不动;改完 `--write-est` 重算估时并复检至 PASS;精简须保语义与人设(风格命中率不降),删句/合句允许但不得删掉后续镜 blocking/表演触发所依赖的句;3 轮仍装不下上报 orchestrator 回派 shot-planning 调镜时长/拆组(分镜变更),**严禁指望模型压语速消化** | shot_list.json、screenplay.md、dialogue.md、各角色 voice.json(语速)、settings.json(shot_max_s) | `directing/epNN/dialogue_fit.json`;精简时 screenplay.md / dialogue.md / shot_list.json 新版本(仅对白文本层 diff) | 机检:`dialogue_fit_group`(Σ ≤ 组时长×0.7)、`dialogue_fit_shot`(Σ ≤ 镜长;>85% WARN)、`line_le_cap`、`line_est_consistent`、`lines_text_match_source`(脚本退出码 0);精简后 `style_hit_rate_gte_80`、非对白层 diff=0;QA:精简发生时 logic-qa 会签;**未 PASS 不派 p6-blocking、不得发起 H3A 签字** |
| camera-movement(每镜) | 运镜设计(推拉摇移/手持/稳定器,速度曲线) | shot_list、directing_plan | `shots/<id>/camera.json` | 机检:运镜类型在受支持的生成能力清单内 |
| composition(每镜) | 构图设计(九宫格位置、前中后景、视线方向) | storyboard、shot_list | `shots/<id>/composition.json` | QA:visual-qa 预审可执行性 |
| cinematography | 本集镜头语言规范(镜头焦段习惯、色温倾向、景深策略) | directing_plan、style | `epNN/cinematography.json` | QA:art-director 会签 |
| blocking(每镜) | 人物调度(站位、走位、动作节拍;**每入画角色附站位片段 `space_fragment_en`(内容语言随界面语言,2026-08-24;句内地标词逐字取 layout.json `name_en`,其语言亦随界面语言——2026-08-24 二订)——场景地标关系 + 屏侧方位 + 朝向,简短(≤25 英文词或 ≤40 字),下游 prompt 逐字拼入不翻译,2026-07-23**;**本镜站位必须落在所属组 blocking_map 的动线上(组首镜=start、组尾镜=end、中间镜沿 path),地标词逐字取场景 layout.json `name_en`,2026-08-19,仅「人物精确空间位置」开启时**;**对白镜(`is_dialogue=true`)每说话角色附表演意图层节拍 `performance`(2026-08-26):goal / arc_from→arc_to / trigger{line_ref, word=冻结台词原文子串} / forbidden_early[] / end_state(≤40 字可见静止状态,禁 AU 编码与抽象情绪词,下游 prompt 逐字拼入);非对白镜仅情绪峰值场建议填**) | shot_list(含组 blocking_map)、scene、场景 layout.json、relationship | `shots/<id>/blocking.json` | 机检:人物在场合法性(该时间点该人物必须在该地点,查 story_timeline);**space_fragment_present:每角色必含非空 `space_fragment_en`(语言随界面语言,2026-08-24),含地标/屏侧词,无数值坐标与运镜词(2026-07-23)**;**blocking_on_map:与组级 blocking_map 位置一致、地标词在 layout.json 存在(2026-08-19)**;**performance_present:对白镜每说话角色 `performance` 六字段非空、trigger.word 为台词原文子串、end_state 合规(2026-08-26,仅对白镜)** |
| continuity-planning | 跨镜头连续性检查表:轴线、光线方向、服装/道具状态;**group_transitions 镜像 shot_list `transition_in`,可渲染转场边界 anchor 必须 none、match_cut 边界核首尾构图对位(transition_anchor_consistent,2026-08-28)**;组间衔接检查(组边界轴线/光线/服装、尾帧锚链完整;**边界两侧镜角色集合比对标 cast_change,阵容变化边界核首镜与前组尾镜构图显著不同——景别/机位/站位至少一项明显变化,2026-07-23**);**lighting_chain 逐条挂 time_of_day/lighting_scheme_id,核 key_light 与 scheme 昼夜相容、跨组时段跳变有 story_timeline 依据(2026-07-20)** | shot_list + 各镜头设计 + scenes lighting.json | `epNN/continuity_plan.json` | 机检:轴线跳变清单为空或有豁免说明;组衔接表覆盖全部相邻组;**boundary_cast_framing:cast_change 边界首镜与前组尾镜同景别同机位近似构图=FAIL(2026-07-23,前科 grp018→grp019 汤米瞬现)**;**时段链:lighting_chain 时段字段与 shot_list 一致、光照描述与 scheme 昼夜相容、无依据的昼夜跳变=FAIL**;QA:timeline-qa 会签 |
| dialogue-direction(`p6-dialogue-direction`,每集,2026-10-02;**仅项目开启「生成对白语音」或对白配音=后期配音、且本集有对白时派发**——否则不派发、g6 不 HOLD) | **台词演法(§8A「台词演法」)**:对白定稿后逐句写演法(状态 + 怎么演 + 语速 / 音量 / 停顿)、场景与对象、语速档,宿主算目标时长并按镜长收口;对白语音库 / 后期配音按它合成。只走宿主 CLI `code/dialogue_direction.py plan → apply --file → check`,不直接编辑 shot_list、不合成语音、不重写已有有效演法 | 定稿 shot_list(经 `plan`)、screenplay 对应场次、script_breakdown 情绪标注 | `shot_list.json` 的 `dialogue_lines[].delivery`(CLI 写)、`runs/<task_id>/directions.json` | 机检 `dialogue_direction_bound`(每句有说话人编号的对白都有有效演法;目标时长超镜长只 WARN,回执 overflow 由 orchestrator 回派对白精简 / 调镜长) |
| transition-design(`p6-transition-design`,每集,2026-09-26;**仅生效过场模式 ≠ 极简时派发**——极简不派发、g6 不 HOLD) | **过场设计二期(§9C「过场设计」,docs/transition_design.md)**:分镜定稿后逐组边界出过场建议——只跑宿主 CLI `code/transition_design.py`:`propose`(按项目 / 集级「过场模式」直出主设计 + 候选;导演清单已定的非硬切转场记 accepted 不动)→ 逐边界复核:对照导演阐述「转场清单」与剧本场尾「转场:」句核诊断 `class`(换场景 / 跳时间 / 进出叙事块 / 同场景),核字卡 / 叠字文字(推定时间词与剧情不符用 `card --lines` 改,语言随剧本),按本组首镜景别 / 定场素材可用性 / 插入预算在候选间取舍(`design --boundary … --alt N` 或 `--design '<json>' --note 理由`;**只改主设计、状态仍 proposed,不 accept、不 apply**);模式允许生成式过场时定场空镜为 i2v(首帧静帧 `clips --prepare` 先渲出供用户在过场卡预览),不允许时不得硬塞 i2v / bridge;**声桥(2026-10-03,§9C 四期改版)**:电影感换场景 / 跳时段边界的 J(carry bed)主设计与 L 候选按两侧对白事实取舍,`--design '{"sound_bridge": {"kind": "j|l", "s": 0.5, "carry": "bed|line"}, …}'` 改;`carry: line` 只在声画分离 ≠ 关且切点旁有画外句时可写;`check` 全无 FAIL 才交付。已由用户 / 导演清单裁决的边界不改,异议走 `--boundary … feedback` | shot_list.json(generation_groups / transition_in)、directing_plan.md「转场清单」、screenplay.md 场次头 / 转场句、continuity_plan.json、scenes index、全景 / 分镜背景图 / 场景图现货 | `directing/epNN/transition_design.json`(设计表;`shot_list.transition_in` 由用户裁决或 H3A 签字后经宿主 apply 写回) | 机检 `transition_design_ok`(`transition_design.py check`:设计表在、契约合法、换场景/跳时间/叙事块边界 100% 归类且 proposed/none/accepted、已接受与 shot_list 一致、`transition_design_generative_allowed`;proposed = WARN 由 H3A 收口) |
| concept-coverage-audit(art-director,每集) | 汇总 shot_list 本集出场实体(角色/场景/剧情道具/生物 CRE-*)× 所需视图,比对 `concepts/` 与 `props.json` 现货,列缺口清单并回派 character-concept/costume-concept/environment-concept/prop/creature-concept 补齐(§6A) | shot_list、`assets/concepts/`、`bible/props.json`、`bible/creatures/`、appearance/environment/props/creature 设定 | `directing/epNN/concept_coverage.json` | 机检 `concept_coverage_ok`:出场实体 × 所需视图 100% 有现货;补出概念图过 visual-qa + character-consistency-qa 常规打分入库 |

> **§6A 概念图覆盖审计(concept coverage audit,每集,G6 前强制,机检 `concept_coverage_ok`)**:Phase 4 只为 S/A 角色出概念图(场景/道具/生物 2026-09-30 起改由 Phase 6 按集出图节点 p6-env-concept / p6-prop-concept / p6-creature-concept 出本集用到的),而本集**真正出场的实体以 `shot_list` 为准**——B 级角色、次要地点、本集新出场的剧情道具、生物/坐骑及其本集所处阶段的形象变体,其概念图缺口若漏到 p7-image,模型只能凭 appearance/props 文字脑补形象,跨组一致性从源头失守(出图经验见 char-concept / env-concept 笔记)。故 shot-planning 定稿后、H3A 签字前,art-director 执行一次覆盖审计:
> ① **枚举需求**:从 `shot_list` 汇总本集全部出场实体(角色 `CHAR-*`、场景 `SCN-*`、剧情道具、生物 `CRE-*`——取每镜 `creatures[]` / 组 `creatures_union`,2026-08-26)及每个实体所需视图——角色=整版 `sheet.png` + **本集各组 `costumes_by_char` 指到的每套非默认服装的 `sheet_<COS-id>.png`**(经 `assets/concepts/characters/<id>/costume_sheets.json` 台账判定:台账无该套、`file` 不存在或带 `blocked_on` 即缺口,带 `skip_reason` 的按理由所指替代图核对;2026-08-26)+ 剧情所需的关键表情版本;场景=**白模关闭项目(默认):正向图 `main_01.png` + `scene_plates.json` 登记**(反向图由 p6-scene-plates 按 plate_view 出、昼/夜光照变体由 p6-scene-plates 按组 lighting_scheme_id 出,均不算本审计缺口;只有 main_01.png 无登记的旧场景记 legacy 不算缺口,2026-09-30 补明);**白模开启项目:布局包**(`layout_top.png` 俯视空间布局图 + `layout.json`,2026-08-19 起;九宫格 2026-09-09 退役不再计;仅有旧版 `main_*.png` 单视角图算缺口);剧情道具=道具图 `main_01.png` 一张(比例锚图 `scale_ref_01.png` 2026-10-05 停出,不计缺口;`readable_face` 道具的道具图须为正/背双视图 sheet,单面正面图算缺口,2026-08-25 二订)(§Phase 4 prop;无人物入画);生物=整版三视图 `sheet.png` + **本集所在章节对应的阶段变体** `sheet_<stage>.png`(按 `creature.json` forms[] / `mount.json` endurance_state_log 判定该集应取哪一阶段;主目录只有 `sheet.png` 而该集需要另一阶段形象即算缺口;坐骑图无骑手);
> ② **比对现有**:逐一核对 `assets/concepts/{characters,scenes,props,creatures}/` 与 `bible/props.json` 现货,列出缺失清单(实体 × 缺失视图);各 `<id>/candidates/` 子目录为弃用候选留档(§Phase 4 目录卫生),**不计入现货**;
> ③ **补齐派发**:缺口回派对应概念 Agent——角色缺→character-concept、**服装 sheet 缺→costume-concept**(分龄基准缺则先回派 character-concept 出 `sheet_<tag>.png` 再补服装)、场景缺→environment-concept、道具缺→prop(道具须一并补齐 `scale` 三字段与道具图 `main_01.png`,同守道具图无人物红线)、生物缺/阶段变体缺→creature-concept(同守坐骑图无骑手红线);补出的概念图经 visual-qa / character-consistency-qa 常规打分入库,与 Phase 4 同标准;
> ④ **产出清单**:`directing/epNN/concept_coverage.json`(每实体:所需视图、现货路径、缺口状态 `covered | dispatched | filled`),进「分镜设定」预览页供 H3A 审看。
> **机检 `concept_coverage_ok`**:本集 shot_list 出场实体 × 所需视图 100% 有现货(状态全 `covered`/`filled`)方可发起 H3A 签字;**未过不得派发本集任何 p7-image / p7-video 工单**(与 §7D ① 估时级机检并列为 G6 前置硬闸)。新出场 S/A 主角若 Phase 4 遗漏,其新概念图须在 H3A 预览页**显著标注供用户确认**(等同 H2 风格锁定的每集延伸)。

> **§6B NPC 参与构图(2026-10-09,docs/npc_staging.md)**:在画面里加路人、前景物体等无名 NPC 元素补空间,让场景有前中后三层。**开关挂在场次上,剧本判定、故事板落镜、构图/白模/提示词只执行**:项目总开关 `output.npc_staging`(auto 按场次判定,默认 / off 全部关闭)→ p5-breakdown(timeline-story)逐场写 `script_breakdown.json scenes[].npc {on, density sparse|medium|dense, reason}`(机检 npc_judged)→ 用户可在剧本预览页 / 故事板页按场次改「自动 / 开 / 关」与密度(`story/episodes/<ep>/scene_npc.json`,宿主自有,用户值优先)→ **仅生效为开的场次**:storyboard 每镜 `npc: [{layer: fg|mg|bg, what}]` + 场块回执 `npc_applied`(npc_staging_applied)→ shot-planning 照抄到定稿镜(npc_shots_consistent)→ composition 写进 `layers`(npc_layers_bound)→ 白模用 `EXTRA-NPC-xx` 摆位 → prompt 写完跑 `code/npc_staging.py --write` 写 `Background figures (NPC)` 固定段并把身份锁收窄到具名角色(npc_prompt_bound)→ ambience 按密度加人声底。生效值以 `python3 code/npc_staging.py --project <slug> --ep epNN` 为准;背景图不出人(不变);剧本点名群演走 `extras`,不受开关影响;改开关不自动重做下游,故事板页标「分镜未按此设定」由用户决定重出。

**G6 闸门 + H3A 分镜确认(每集)**:shot_list(含 generation_groups)机检/QA 通过后,orchestrator 经 confirm 机制向用户发起**分镜签字**——用户在控制台「分镜设定」预览页审看本集分镜脚本、组划分、旁白挂点(含估时级适配结果)、对白组台词估时适配(p6-dialogue-fit 报告 `dialogue_fit.json`,§7D ①′)、逐组音频形态与无声组判定、**概念图覆盖审计结果(§6A;含本集新出场实体的补图与遗漏主角标注)**(可用「📝 注释」「✏️ 手绘分镜」预先注入导演意图)后签字;**§6A 概念图覆盖机检(`concept_coverage_ok`)与 §7D ① 估时级机检(旁白挂点/对白台词适配 + 组 audio_plan 齐备 + 无声组判定;对白侧 = p6-dialogue-fit 节点 PASS)未过不得发起签字,签字前不得派发本集任何 p7-* 工单**。签字后 shot_list 冻结,进入生成;签字后改分镜=走变更流程并评估重做成本。**签字弹窗同时确认本项目的「视频提示词技能」(§7F,2026-08-28)**:缺省按真正跑视频生成的模型自动解析(Seedance 2.5→sd25-pe / 2.0 系列→sd20-pe / MiniMax H3→h3-pe / Wan 3.0→wan3-pe / HappyWan→happywan-pe),用户可在弹窗、分镜预览页或「视频模型设置」改为手选一项或跳过;签字即把解析结果冻结为快照 `settings.json#prompt_skill.effective`,之后 p7-prompt 工单按快照执行并受 `prompt_skill_applied` 机检约束。

### Phase 7 — 视觉生成(每组流水线,依赖 G6+H3A)

> **§7A 生成组(generation group)范式**:一组同场景相邻镜头一次 Seedance 2.0 多镜头生成。
> 组内一致性由单次生成天然保证;组间续接按项目「时长设置 → 长镜头」开关(2026-09-01,默认关):
> **开启**时用「上一组尾帧(return_last_frame)作下一组参考锚」续接,
> 故 video-generation 按组序串行——**串行范围是续接链而非全集**:场景切换处若组首镜不引用前组
> 尾帧(refs 无尾帧、continuity_from 置 null),链在此断开,**断点两侧的组段可并行生成**
> (各段独立状态文件;判定与操作细则见 video-generation SOUL.md「实战经验」)。
> **关闭(默认)**时组间不挂尾帧参考图(continuity 所有组交界 `anchor: none`、refs 无 `*.last_frame.png`),
> 仅靠换构图文字承接开场句续接,续接链不存在、各组可并行生成;尾帧照常落盘(供预览/转场),
> 本段下述续接措辞/§7C 前向接缝规则仅在开启时适用。取舍依据:低分辨率草稿档下尾帧低清,
> 作参考图会拖累续接组画质与人脸一致性(前科:dzg6 ep01 grp028→grp029 人脸漂移)。**续接措辞规则**:组首镜与前组尾帧人物阵容一致时用
> "opening continues from [Image N]"(延续构图);组首镜含前组尾帧中**不存在的角色**时,
> 改用 "same location and lighting as [Image N], cut to a new <景别>" 并给新角色写入场/走位动作
> ——否则模型会延续上帧构图,新角色凭空出现(前科:ep01 grp007→grp008)。
> **改写句必须显式换构图(2026-07-23)**:新开场景别或机位须与尾帧明显不同(反打/过肩/侧向/景别升降一档),
> 禁止与尾帧同景别同机位的 "cut to a new shot" 弱指令——模型会照抄尾帧构图把新人原地插入,
> 接缝读作人物凭空出现(前科:tothemoon ep01 grp018→grp019 汤米);已在场但不在尾帧的角色换构图切镜即可,
> 真正新到场的角色另须入场动作或 establishing 开场。三种图生模式互斥(首帧/首尾帧/多参考图),组生成走多参考图
> 模式,keyframe 的角色是**参考锚点**(prompt 内 `[Image N]` 软引用),不再逐镜硬锁首尾帧。
> **`[Image N]` 编号铁律(2026-07-13)**:N = refs 数组下标 + 1(1-based,refs[0]=[Image 1],
> 场景概念图/尾帧一律计数)。按 0-based 下标编号是既成事故模式——ep05 整批 57 处错位,
> `角色@Image2` 全部错指前组续接尾帧,凡尾帧是对方角色的组**说话人互换**,十组返工
> (前科:ep01 grp017 同因)。机检 `imageref_bound`(prompt 产出后脚本全批核对 + video-generation
> 开跑前复核):每个 `<角色>@Image N` 的 refs[N-1] 必须含该角色 CHAR id、
> "continues from [Image N]" 的 refs[N-1] 必须是尾帧/锚帧;不符=退回重编号,禁直接开跑。
> **反向也要核(refs_all_referenced,2026-08-27)**:refs/audio_refs 里挂的每份素材正文都必须至少引用一次,
> 道具图以 `<道具名>@Image N` 绑定、尾帧必有开场声明句(tailframe_declared);imageref_bound 只核「写了的引用
> 指向对不对」,挂了不引的图它看不见——polan3 ep01 五张道具比例锚图全部只挂不引、grp014 尾帧无声明句即此漏网。
> 脚本 `code/refs_referenced_check.py` 全批执行;video-generation 开跑前单组复核。
> **产物文件名编号铁律(2026-07-22)**:`grp`/`sh` 编号一律三位零填充(`grp001.mp4`、`sh001.json`),
> 文件名与目录名同 shot_list 的 group_id/shot_id **逐字符一致**——写成两位(`grp01.mp4`)
> 预览与各机检全部对不上号。genmedia image/video 提交前硬校验 `grpsh_id_3digits`:
> 输出路径里 grp/sh 编号非三位直接拒单并给出正名;webui 预览读侧另按 前缀+编号数值
> 容错(grp01 ≙ grp001)兜底存量漂移文件,但容错只保预览可见,新产物一律写正名。
> **预留插入位编号制(2026-09-28)**【仅当运行提示词含「## 编号制:预留插入位」一节时适用(宿主只对 2026-09-28 起新建的项目注入);无此节的项目照旧】:场次 / 分镜组 / 分镜编号末位加 0——
> 场次三位 `S010`、`S020`…,组与镜四位零填充 `grp0010`、`grp0020`…、`sh0010`、`sh0020`…,首次编号按 10 递增;
> 之后在两个已有编号之间插入时取空号(`S011`、`grp0011`、`sh0011`),已有编号永不重排,顺序按编号数值。
> 本文档与各 SOUL 里的 `S01` / `grp001` / `sh001` / `grpNNN` / `shNNN` 均为逐一制示例,此类项目换算后使用;
> genmedia 的 `grpsh_id_3digits` 对此类项目按四位核(项目 `settings.json#numbering.step=10`,`modules/id_scheme.py`)。
> 每镜精确时长不可控(模型按剧情定节奏):组总时长是硬约束(±1s),镜级时长是节奏意图;
> 组 clip 内实际镜头边界由切变检测写入 meta 供剪辑/QA 对位。原生音频(generate_audio)默认开,
> 对白在组 prompt 用 `{台词}`、对白组把**每个说话角色各自的 voiceprint 样本**(项目级
> `voice/refs/`,按年龄形态选 variant 版;≤3 段且**总时长 ≤15.2s**=方舟硬限,机检
> `audioref_total_le_15s`,样本规格 ≤5s/段见 §8A)挂 reference_audio,prompt 逐角色
> 显式绑定 `<角色>@Audio N`(样本仅提供该角色嗓音特点,**非台词朗读**;对白语音与口型由模型
> 原生合成——TTS 严禁用作对白配音,口型问题红线见 §8A),音效/环境声按 cue 文字注入;
> **BGM 与旁白一律后期**(prompt 禁 `（）` 与音乐描述);lip-sync 仅剩不换语音的对齐兜底。音频范式详见 §8A。
> **对白配音方式由项目「输出设置→对白配音」决定(角色提示词「用户输出设定」段注入,权威)**:视频原声
> (默认)=上述原生范式、全流程不做对白 TTS;后期配音=组 clip 交付后每个对白组必派 `p7-dub`,按画面开口
> 时段用角色声线 TTS 替换对白轨(§8C),画面/时长不变,upscale/edit/mix 一律取配音后 clip。
> 单镜首尾帧模式保留为兜底路径(组生成质量不达标时逐镜重做)。
>
> **手绘分镜渲染图的首帧红线(2026-07-09)**:用户手绘分镜经 image-generation 渲染出的
> `anchor_sketch_*.png` 是**动作参考锚**——手绘描绘的是导演要的决定性瞬间,通常在组中段而非开场,
> 默认只作多参考图模式的 `[Image N]` 软引用(prompt 写明该瞬间所在 Shot 段与拍点),
> **严禁默认升级为整组 `--first-frame`**(前科:ep01 grp021/022/028/029 渲染图被硬锁成整组首帧,
> 视频第 0 帧即手绘构图,起手铺垫全丢、与前组尾帧续接断裂)。软引用反复(≥3 次)不达标需硬锁时,
> 走**拆段兜底**(orchestrator 批准):组在手绘瞬间处拆成子段,渲染图作后段首帧或前段尾帧再拼接;
> 仅当手绘就是组首镜开场画面(sketch 标注/用户注释可证,回执 meta 附依据)才允许作整组首帧。

| Agent | 工作指令(要点) | 输入 | 输出 | 校验 |
|---|---|---|---|---|
| prompt(每组) | 组级多镜头视频 prompt(官方 Shot 1:/Shot 2: 结构,**场间衔接句(2026-10-10,`docs/scene_links.md`;仅当 shot_list 有 `transition_in.link` 时):prompt 写完跑 `code/sync_scene_links.py --write`,宿主往前组末 Shot 段 / 本组 Shot 1 段各写一句「【场间衔接】」,两镜正文照登记卡写且每镜只写本镜自己的内容(机检 scene_link_bound)**;**开头内嵌风格锚点 `Overall visual style: ...`、结尾并入 `Global constraints:` 全局负面句**——anchors/negative 字段不会进入生成请求;**正文散文语言跟随用户界面语言、不必英文(2026-07-29);上游逐字拼入片段的内容语言亦由生产方按界面语言产出(2026-08-24:style 注入串 style_fragment_ui、space_fragment_en、lighting prompt_fragment_en、costume visual_en、prop prompt_token、sfx/ambience cue、route_en 与 layout.json name_en 地标词——2026-08-24 二订:原「恒为纯英文」例外取消;route_en 只进 prompt、不上图,无字体限制;存量英文片段照旧逐字拼入不翻译,换语言须回派上游成套重出)——结构锚点(`Overall visual style:`/`Shot N:`/`Global constraints:`/`[Image N]`)、固定英文约束句、台词保持英文不受影响,细则见 prompt SOUL.md**;**凡 refs 含角色图的组(含单人组)正文必写 Identity lock 句(exactly N... must match one of the reference images; no extra or duplicate person),Global constraints 必含 no duplicate or twin characters(2026-07-31 起扩展为官方双胞胎约束完整版长句,见 prompt SOUL.md)——三视图参考天然带复制诱因,防重复句只留 negative=没写(2026-07-23,前科 tothemoon ep01 grp026 双伊娃)**;每镜按运镜/主体动作/空间位置/音频四要素,**一镜一运镜:运镜句只写 camera.json 的单一运镜术语,禁复合/矛盾运镜(2026-07-31 官方)**;**主体定义前置:`Shot 1:` 前逐角色写 `<角色>@Image N:<性别词+2–3 稳定特征>` 定义句,Shot 段内只用裸角色名、禁复述外观串;refs 建议 4–5 张重要性前置(角色图最前),角色图=该角色单张整版三视图 sheet(`<id>/sheet.png`,2026-08-04 二订平台约定,一角色一张;**组 `costumes_by_char` 指到非默认服装时改挂该套服装 sheet `<id>/sheet_<COS-id>.png`(经 `costume_sheets.json` 台账取图,2026-08-26,机检 costume_ref_listed;缺图退回走 §6A 回派 costume-concept,不得只靠 visual_en 文字硬顶)**;整图多视角同框带复制诱因,Identity lock 句+防重复长句因此为硬前提)**;`[Image N]`/`@` 绑定素材,`{}` 对白;音频要素逐字取自 sfx/ambience cue,**cue 用 `<>` 包裹(官方音效符号)**,禁 `（）` 与音乐描述;**剧情道具首现 Shot 段逐字拼入 props.json 的 `scale.prompt_token`,禁写数值尺寸,Global constraints 并入尺度恒定句**;**组含手持可读道具(readable_face)时该 Shot 段写明道具朝向:可读面朝剧中读者、背面朝观众,一句从简即可,且必须落正文——朝向约束若只写在 negative 字段等于没写(不进生成请求),模型就会把文字面/屏幕面转向观众造成穿帮(前科 offer ep01 grp009 合同条款正对镜头,2026-08-25)**;**按组 audio_plan 注入音频形态:voice_over(旧名 narration_over)/ambient_only 组禁 `{}` 台词、Global constraints 必含无对白约束句,voice_over 组开头声明该段配后期人声(旁白或画外对白)、人物不开口,§7D ③**;**画外句(2026-10-03,§8D,仅声画分离 ≠ 关):`dialogue_lines[].placement=os / vo` 的句子不写 `{}`、不给该人挂 audio_ref、正文不提其名,所在 Shot 段写听者行为(listens to a voice from off-screen / from the phone, does not speak);机检 offscreen_not_in_prompt**;**原生先入(§8D ⑨,2026-10-03):带 `native_lead` 的画内句照常把全句写在本镜 `{}`,先入句 / 接续句两句**由宿主 `code/sync_native_leads.py sync --write` 写**,不手写、不自行拆句、不得把全句写进前镜;产出后必跑 sync --write;机检 native_lead_bound**;**光照按组时段锚确定性注入(2026-07-20):逐字拼入组 lighting_scheme_id 所指 scheme 的 prompt_fragment_en,严禁自写昼夜光照散文;grpNNN.json 落盘带 time_of_day/lighting_scheme_id**;**空间布局按组确定性注入(layout_map_bound,2026-08-19 立、2026-09-09 改版,仅项目「输出设置 → 人物精确空间位置」开启时;**关闭时场景锚=正向/反向场景图,由 `code/sync_scene_plates.py --write` 挂图并逐镜点名(scene_plate_bound,2026-09-17),本机检跳过**):refs **不挂**场景俯视图(只供分镜预览)、九宫格(已退役)、动线标注图(已退役),`Spatial layout:`/`Map usage:`/`framed like tile` 句一并退役;主体定义句用 blocking_map `label`(短规范名)`<label>@Image N`,逐角色逐字拼入组 `blocking_map.characters[].route_en`;**分镜背景图按组确定性注入(shot_plate_bound,2026-09-09):白模经用户签字 g6w 并导出后,p6-shot-plates 用 `code/render_shot_plates.py` 按每镜镜首机位(运动镜头分档另出镜尾)出空场景实拍图入库 `assets/concepts/scenes/<sid>/plates/`(按机位指纹跨组跨集复用、同轴宽图裁切复用),`code/sync_shot_plates.py --write` 把本组各镜背景图按镜序插进 refs(角色/生物 sheet 之后)并在 `Shot 1:` 前写固定段 `Shot plates: [Image N] is the empty background plate of Shot k … then add the characters; [Image M] is the end plate of Shot k …`——两张图的镜 start/end 都走 refs、不走首尾帧模式;prompt 工位不手写该段、不手挑背景图,产出后必跑 `--write`(docs/shot_plates.md)**;**白模参考视频按组确定性注入(whitebox_ref_bound,2026-09-07):本组白模已导出时 `video_refs`=camera.mp4(宿主按生效模型参考视频预算取舍;2026-09-08 起白模只有摄影机视角这一路),`Shot 1:` 前固定段 `Whitebox reference:`(视频作用)+ `Whitebox legend:`(颜色↔人物/眼睛鼻尖=朝向/摄像机盒+射线=镜头方向)+ Global constraints 禁白模外观句——全部由 `code/sync_whitebox_refs.py --write` 生成,禁手写图例;**脚本 `code/layout_map_bound_check.py`(refs 不含俯视图/九宫格 + route_en 逐字)与 `code/sync_shot_plates.py`(shot_plate_bound)全批核对**;**空间站位按镜确定性注入(2026-07-23):每镜空间位置句逐字拼入该镜 blocking.json 各入画角色的 space_fragment_en,严禁自写站位散文——门内外/屏侧只有逐字复用才跨镜稳定(前科 ep01 grp007→grp008 门外角色瞬移入画);blocking 缺片段回派补写,不得代写;(原 map_reference_only 俯视图用途限定句随俯视图退出 refs 一并退役,2026-09-09;存量残留由 sync_shot_plates --write 清理)**表演证据层按组条件注入(2026-08-26,仅 `audio_plan == dialogue` 或情绪峰值场组;规范 `agents/08-video-gen/prompt/skills/performance-direction/SKILL.md`,引擎无关、与引擎 skill 并用):每个说话角色的 Shot 段把 blocking `performance` 意图层节拍翻译成可见证据——说话前状态 → 触发点上的面部五区(眉/眼/鼻翼/唇/下巴)+ 目光/身体/声音 → 呼吸停顿 → 结束状态;**触发点用位置说法绑定(「说到后半句时」,短语记 `performance[].trigger_anchor`)、`{}` 之外不引台词原词、一句台词只写一个 `{}` 不拆段(2026-10-05 改订,前科 fengshen3 ep08 sh006 引出的词被多念一遍;存量旧写法机检只 WARN)**、`end_state` 逐字拼入、`forbidden_early` 反应不得出现在触发点之前;shot_list 的 `delivery` 台词演法只供对白语音,不抄进 video_prompt;AU 编码与强度只记 `grpNNN.json#performance[].au_calibration`,严禁进正文(会被渲染成画面文字);blocking 缺 `performance` 回派补写,不得代写导演意图**;**对白组 audio_refs=组内每个说话角色的 voiceprint 样本(≤3 段,按年龄形态选 variant 版),prompt 逐角色写 `<角色>@Audio N` 绑定句(音频锚点写 `[Audio N]`,绑定句含 voice.json 音色特征短语,2026-07-31)——样本仅锚嗓音特点、非台词朗读,§8A;发现说话人 >3 =上游切组违规,退回 shot-planning 拆组(speakers_le_3),不得自行取舍挂锚**);锚点图 image_prompt 仅按锚点缺口出(reuse-first:概念库能覆盖的锚不出 image_prompt,开场锚帧默认不出,2026-07-24) | 组内全部设计文件 + Bible 片段 + continuity 状态表 + audio_cues/ambience_cues + casting.json/voiceprint 样本库 | `assets/prompts/epNN/grpNNN.json`(组)+ `<shot>.json`(锚点图) | 机检:必含要素清单(风格锚点/角色锚点/画幅)全命中且 video_prompt 以 `Overall visual style:` 开头;长度不设固定词数上限(2026-08-16 废止「<1000 词」,官方 skill 均无数字上限;改为去冗余机检:无复述句/风格词约束句不重复;H3 渠道 `detailed_description` 段按 skill 350–500 英文词区间);素材引用与 refs 清单一致;禁写色号/元信息;道具尺度锚命中(prop_scale_token_ok);**对白组 audioref_bound:每个说话角色有 `@Audio N` 绑定且 audio_refs[N-1] 样本文件名含该角色 CHAR id(年龄形态与本组时间线一致)**;**audioref_total_le_15s:audio_refs 实测总时长 ≤15.2s(方舟硬限,超限任务创建即 400;genmedia 提交前同样硬校验)**;**refs_mandatory_le_cap(2026-08-30 改):refs ≤ 本组生效参考图上限(用户在分镜预览「🎛 模型」为该组单独覆盖了视频模型时按该模型硬限,如 Seedance 2.5 ≤30;否则项目「视频模型设置」)——refs 按实际需要挂齐(必挂项+确需的按需项),不为凑上限裁图、不自行拆组;超限照常落盘完整 refs 并标 `status: blocked_refs_cap`,orchestrator 转告用户在分镜预览给该组「🎛 模型」换更高上限模型(渠道不变、只影响该组)或手动删减参考图,拍板后重派本组;video-generation 对超限/blocked 组禁开跑,genmedia 按组级设定自动改用组模型并按实际模型硬校验**;**组内出场剧情道具的道具图 main_01.png 列入 refs 清单(prop_ref_listed;每道具默认仅此一张,比例锚图 scale_ref_01.png 已停出不再挂,2026-10-05——只有文字 token 没有图,道具样式全靠模型脑补;道具尺寸反过来只靠 prompt_token 文字),且在首现 Shot 段以 `<道具名>@Image N:` 绑定句引用、后接逐字 prompt_token(prop_ref_bound,2026-08-27)**;**refs_all_referenced / audioref_all_referenced / tailframe_declared(2026-08-27):refs 每张图正文至少以 `[Image N]`/`<主体>@Image N` 引用一次、audio_refs 每段至少以 `[Audio N]`/`@Audio N` 引用一次,refs 含前组尾帧时必有 `opening continues from [Image N]` 或 `same location and lighting as [Image N]` 开场句——genmedia 把 refs 全部发给模型,正文不点名的图是无说明参考,会被忽略(白占名额)或误用(锚图背景漏进画面);脚本 `code/refs_referenced_check.py` 全批执行(前科 polan3 ep01 五张道具图只挂不引、grp014 尾帧无声明句)**;**`@Image N` 绑定命中(imageref_bound,脚本全批执行,§7A 编号铁律):每个 `<角色>@Image N` 的 refs[N-1] 含该角色 CHAR id、continues from 的 [Image N] 指向尾帧/锚帧——1-based,错位=说话人互换(前科 ep01 grp017、ep05 十组)**;**非对白组无 `{}` 且含无对白约束句(nonspeech_group_prompt_ok,§7D ③;voice_over 组声明句通用版)**;**offscreen_not_in_prompt(2026-10-03,§8D):`{}` 内无 os/vo 句文本、audio_refs 不含只有 os/vo 句的说话人;audioref_bound / refs_all_referenced 只数画内说话人**;**native_lead_bound(§8D ⑨):前镜段有【原生先入】句 + `{先入}`,本镜段有 `{余句}` + 接续句、不再含全句 / 先入文本的 `{}`;`sync_native_leads.py check`**;**lighting_scheme_bound:time_of_day/lighting_scheme_id 与 shot_list 一致、scheme 的 prompt_fragment_en 逐字命中、无与时段昼夜相悖的光照词(2026-07-20;video-generation 开跑前复核,缺失/矛盾禁开跑)**;**blocking_bound:组内每镜每入画角色的 blocking space_fragment_en 在对应 Shot 段逐字命中(忽略大小写/连续空白),脚本 `code/blocking_bound_check.py` 全批执行,禁人眼抽查;video-generation 开跑前单组复核,未命中禁开跑(2026-07-23)**;**shot_plate_bound(2026-09-09,`code/sync_shot_plates.py`):已生成背景图的组 refs 挂齐各镜背景图、正文有 `Shot plates:` 逐镜说明段;背景图机位与当前白模不一致 WARN 过期**;**performance_bound(2026-08-26,仅对白组):每对白镜每说话角色 trigger.word 在本 Shot 段 `{}` 内出现且 `{}` 外再出现一次、end_state 逐字命中、forbidden_early 不在绑定短语之前(WARN)、全文无 `AU\d`(au_not_in_prompt);脚本 `code/performance_bound_check.py` 全批执行;存量 blocking 缺 performance 按 WARN 回派**;**prompt_skill_applied(2026-08-28,§7F):组 json 回执 `skill_applied` 与项目「提示词技能」快照一致——套用时 `{id, sha256(当前 SKILL.md), checklist ≥3 条且无 false}`,不套用时 `{id: null, reason}`;脚本 `code/prompt_skill_check.py` 全批执行;运行时另核 `prompt_skill_read`(工具活动记录里没读 SKILL.md 的运行直接 error 退回,不看自述)** |
| image-generation(每组) | 组参考锚点包:**reuse-first(2026-07-24)——一律优先复用角色三视图/场景空间锚(2026-09-09 起 = 分镜背景图 `assets/concepts/scenes/<sid>/plates/<key>.png`,sync_shot_plates 自动挂;俯视图只供预览、九宫格已退役,都不进 refs)/道具图 `main_01.png`(每道具默认只入包这一张,比例锚图已停出不入包,2026-10-05),概念库全覆盖即零新生成(meta 记 `generation_channel: reuse-only`);**复用锚登记引用不落盘副本(2026-08-24 引用化)**:meta `anchors[]` 记 `file: null` + `source: reuse:<概念库原路径>` + `source_sha256`(溯源指纹),组 prompt refs 与视频请求直接用概念库原路径(实证 offer 全 36 组提交 refs 本就是原路径、包内副本零消费),仅新生成锚落盘包内文件;存量副本式锚点包不回迁,机检按 `file` 有无分支;组开场合成锚帧(anchor_opening)默认禁出**——组生成走多参考图模式且与首帧互斥,合成开场帧进不了视频请求(实证:xiaohongmao ep01 28 组落盘 86 张 anchor_opening,进入 Seedance 请求 0 张,纯沉没成本;tothemoon ep01 全程 reuse-only 质量不降),仅 orchestrator 批准的拆段/首帧兜底(§7A 首帧红线)例外;补生成仅限概念库缺口(特定服装状态/表情/道具细节特写、手绘分镜渲染),新生成锚 meta 必记 `gap_reason`(概念库缺什么、为何非生成不可);**道具锚取道具图 main_01.png(2026-10-05;尺寸由组 prompt 的 prompt_token 文字承担)**;**组内有用户手绘分镜的,先据手绘稿渲染风格化图像(anchor_sketch_*.png)入锚点包——原稿严禁直接进视频 refs;渲染图 meta role 记 `action_ref`(参考锚),严禁标注首帧强锚(首帧红线见 §7A)**;**一切新生成锚帧必带所涉实体概念图 --ref 与 style.json 风格锚(§7E ①②)** | prompt、bible 概念图、style.json、用户参考图、手绘分镜(sketches/) | `assets/keyframes/epNN/<grp>/` | 机检:分辨率/画幅合规(**画幅 16:9/9:16 只是大致比例,近似即合规,禁按严格比例判等;引用式复用锚解引用 source 路径对源文件检查,2026-08-24**);锚点 ≤9 张(建议 4–5);**reuse_first_ok(2026-07-24):概念库已有可用图的锚不得新生成、新生成锚 meta 必记 gap_reason、anchor_opening 无兜底批准记录不得存在**;**imageref_order_bound(2026-08-24):meta anchors[] image_index 连续且与组 prompt refs 逐位路径一致(复用锚取 source 剥 reuse: 前缀)**;**组内出场剧情道具参考图已登记入锚点包(prop_ref_attached:meta 引用或包内文件,目标存在)**;**新生成锚过 repair_ref_anchored(§7E)**。QA:visual-qa ≥80 |
| character-consistency(每组) | 对锚点包做角色一致性校正;**复用锚(meta source=`reuse:`)与在库概念图同源,免校正——仅校新生成锚,reuse-only 组直接放行(2026-07-24)**;角色特写前置、单人照防「双胞胎」;**校正重生成必带在库三视图 --ref 与 style.json 风格锚(prompt 风格段 + 负面清单),严禁凭文字设定重画形象;所涉概念图缺失=停手上报,不自行补画(§7E)** | 锚点包、concepts 三视图、style.json | 校正后锚点包 | 机检:人脸相似度 ≥0.85(与人设参考图;仅新生成锚,复用锚免检);不达标自动重 roll(次数以用户重跑次数设定为准,0=不自动重 roll);**修正重生成过 repair_ref_anchored(§7E)** |
| video-generation(每组,按组序串行) | 组 prompt+锚点包(+前组尾帧)一次生成多镜头组 clip;**组 json `video_refs`(白模 camera.mp4,2026-09-07;2026-09-08 起无 top.mp4)按序传 `--ref-video`,开跑前 `sync_whitebox_refs.py` 复核;方舟/MiniMax 参考视频须公网 URL(对象存储,设置 → 存储与图库)**;开 generate_audio 与 return_last_frame;**手绘渲染图只作 --ref 软引用,`first_frame` 指向 anchor_sketch_*/kf_action_* 而无开场依据/拆段说明=违规配置,开跑前退回(首帧红线见 §7A)**;**开跑前核对 refs 素材完备:组内出场剧情道具无对应参考图=违规配置退回(prop_ref_attached);`@Image N` 绑定复核(imageref_bound,§7A 编号铁律)不符=退回 prompt 重编号,严禁按错位 prompt 开跑;refs/audio_refs 每份素材正文有引用、尾帧有开场声明句(refs_all_referenced / tailframe_declared,`code/refs_referenced_check.py` 单组复核,2026-08-27)未过=退回 prompt 补引用,不得带着无说明的参考图开跑**;**局部穿帮缺陷单(repair_mode: v2v_edit)走 V2V 定向修改**(原 clip 作 --ref-video,§9),不整组重 roll;**整组重 roll 先做前向接缝评估(§7C):后组 refs 含本组尾帧的,追加后组首帧软引用 + "ending continues into"**;**对白组开跑前复核 audioref_bound(每个说话角色的 voiceprint 样本在 audio_refs 且 `@Audio N` 绑定正确,§8A)与 audioref_total_le_15s(实测总时长 ≤15.2s,超长样本先截短 ffmpeg -t 4.9 再跑并记 meta)不符=退回/修正后再开跑**;**原生先入(§8D ⑨,2026-10-03):组有 `native_lead` 句时开跑前 `code/sync_native_leads.py check` 复核 native_lead_bound,未过退回 prompt 跑 sync --write;交付后 `sync_native_leads.py audible --groups grpNNN` 记回执(WARN「先入未生效」只记录,不开缺陷单、不重 roll)** | grpNNN.json、校正锚点包、前组尾帧、说话角色 voiceprint 样本(项目级 voice/refs/,casting.json 索引) | `assets/clips/epNN/grpNNN.mp4` + `grpNNN.meta.json`(含切变边界、尾帧路径、usage) | 机检:组总时长 ±1s、24fps/分辨率合规(**画幅 16:9/9:16 只是大致比例——引擎原生输出近似比例即合规,如 480p 档 864x496;不得因非严格 16:9/9:16 判失败或索要用户豁免,2026-08-03 Thedouble2 前科**)、有音轨、尾帧落盘。QA:visual-qa 组级打分(V2V 修复版按新组复检,对白组(audio_plan=dialogue、对白配音=视频原声且组 prompt 挂了 audio_refs 时)加**逐说话人**声学快检 voice_f0(`code/voice_f0_check.py`)——参照各自 voiceprint 样本,FAIL=整组重 roll(受重跑次数设定限制),WARN 只记回执;**重 roll 组做双向接缝复检,§7C**) |
| voice-generation(p7-dub,**仅项目「对白配音=后期配音」**,每对白组,p7-video 后) | **后期配音(§8C,2026-10-03 改版)**:`python3 code/dub_group.py --project <slug> --ep epNN --group grpNNN` 一站式——原生轨先本机人声分离去人声(bed 底床 + voice stem;模型不可用回落压低法并 WARN),在 voice stem 上按基频找有声段、按镜次时窗(meta boundary_map)把每句定位到所在镜内的开口起点(自动检测不可靠时先 `--detect-only` 目检/听审再 `--segments` 手工给定),按 casting.json 该角色×形态条目(形态按组 audio_refs 样本名推断)TTS 逐句合成**冻结版台词一字不改**,**起点对齐开口起点**、语速 ±25% + atempo ±10% 尽量贴开口时长,bed 底床叠上 TTS,画面流原样封装回 `grpNNN.mp4`(时长/fps/分辨率不变,原生轨备份 `.native_audio.wav`、底床 `.bed.wav`,重跑幂等);**撞到下一句开口 / clip 末尾的句子记 overflow 上报回派 dialogue-rewrite 改短或整组重生成,严禁硬塞/剪画面**;视频原声模式脚本自动拒跑;**画外句 `placement=os / vo` 不在原生人声里,脚本自动跳过(manifest `offscreen_lines_skipped`),归 p8-offscreen(2026-10-03,§8D)** | 组 clip+meta、shot_list dialogue_lines、casting.json、组 prompt audio_refs | `assets/audio/voice/epNN/dub/grpNNN/{lNN_<CHAR>.mp3,.fit.wav,native_voice.wav,dub_manifest.json}` + `assets/clips/epNN/grpNNN.{native_audio,bed}.wav` + 组 clip 新版本(meta 追加 dialogue_voice 段) | 机检:dub_lines_text_match_frozen_script、dub_speaker_casting_bound(缺 casting 条目=FAIL)、dub_fit_ok(无 overflow;fit_ratio 偏离 >10% 只记 loose_fit)、vocal_removal_ok(回落压低法=WARN)、clip_duration_unchanged/video_stream_unchanged、av_offset_lt_80ms;QA:audio-qa 听审音色与 voice.json 相符、开口/闭口与语音起止贴合(明显对不上=开缺陷单,回派重测时段或整组重生成) |
| video-generation(`p7-transition-clips`,每集,2026-09-26;**仅 H3A 定稿的 shot_list 含 i2v 定场 / 桥接插入段时派发**——无则不派发、g7 不 HOLD) | **过场素材(§9C「生成式定场空镜」,docs/transition_design.md)**:`python3 code/transition_design.py clips --project <slug> --ep epNN --prepare` 列出本集需视频生成的插入段(边界 / 种类 / clip 路径 / 首帧静帧 / 提示词 / 需时长),逐段 `modules/genmedia.py video --first-frame <still> --prompt "<提示词,可按场景圣经补细节但保留无人物·无文字·不转场三句>" --duration <请求时长> --resolution <草稿档> --generate-audio off --output assets/transitions/epNN/<B-id>.establishing.mp4`(桥接段用前组尾帧 `--first-frame` + 本组首帧 `--last-frame`);**不挂人物参考图、不传参考视频、不写任何人物**;时长按模型整数秒口径取 ≥ 请求时长,build 只取插入段所需帧数;出片后 `clips --check` 必 PASS 才交付;审核拒收 / 模型不支持图生视频 = 原文上报,不自换模型、不用全景横摇顶替(那是设计层的事) | `transition_design.py clips` 清单、首帧静帧、shot_list 定稿 `transition_in` | `assets/transitions/epNN/<B-id>.establishing.mp4` / `<B-id>.bridge.mp4` | 机检 `transition_clips_ready`(文件在、时长 ≥ 插入段时长、首帧静帧在);QA:visual-qa 抽检空镜无人物 |
| lip-sync(兜底) | 仅做不换语音的音画对齐校正;对白口型/语音缺陷默认走 video-generation 整组重生成(**严禁 TTS 干声换轨重驱口型**,§8A 红线);后期配音模式下对 p7-dub 交付的 clip 做同样的整体时移对齐兜底(仍不重驱口型画面,§8C) | 组 clip、缺陷单 | 更新组 clip | 机检:音画偏移 <80ms;QA:visual-qa 复检 |
| animation | 动作补间/局部重绘修复(按 QA 缺陷单触发;**重绘涉及人物/场景/道具形象的,素材与 prompt 受 §7E 形象红线约束**) | 组 clip、缺陷单 | 修复后组 clip | 复检原缺陷项通过;**涉形象重绘过 repair_ref_anchored(§7E)** |
| upscale | 超分至「输出设置」成片分辨率(像素尺寸按 aspect_ratio.json 画幅矩阵换算);**成片分辨率与草稿档不同时默认派发,无需用户确认(§7B)**;**只准宿主 CLI `modules/genmedia.py upscale`,渠道按「🎨 生成模型 → 超分」设置(2026-09-23)** | 组 clip(样片模式下 meta 含 draft_task) | 终版组 clip(meta 含 `upscale` 段) | 机检:目标分辨率、`code/check_upscale_artifacts.py` 伪影机检(按渠道类型分判据) |
| canvas-motion(按需,不在 DAG;2026-10-21) | 画板动图:用户在「🖌 画板」页(`/preview/canvas`)「动图」标签点「生成动图」(未勾「直接发送」)或「🎲 让语言模型看图写一段」时派单;按工单「生成方式」看图:**参考图**(默认;画板当前版本 = `@Image 1`,用户可再加一张 `@Image 2`;多参考图模式,不是首帧)时开头用 `@Image N` 点名主体与场景、其余只写动态与镜头;**首尾帧**(当前版本作首帧、用户另选的版本作尾帧)时写从首帧到尾帧怎么变过去、不用 `@Image N`。两种都把用户的描述(没写就看图构思)写成**一段视频提示词**,不复述图里已有的外貌,一个连续镜头、节奏与时长相称;语言按工单「提示词语言」。只跑工单里给的那一条宿主命令 `code/canvas_edit.py motion --prompt-file …` 交上去,命令几秒返回、只存提示词:「🎲 写一段」的单填回画板输入框,勾了「发送前先看提示词」的存待确认,其余由宿主在本单结束后起进程出视频(不等视频)。不选模型、不改视频渠道 / 时长 / 分辨率 / 声音、不自己调 genmedia、不改任何项目文件;失败原样报告不重试。出视频、存进这张图的动图列表都是宿主与页面的事(`docs/image_canvas.md`) | 工单里列出的参考图或首尾帧(绝对路径)、视频参数与用户描述 | 画板任务目录下的 `prompt.txt`(仅此一个文件) | 参考图方式每张图都用 `@Image N` 点名、首尾帧方式写清过渡;没有改写图里设定;用户描述的要求都在;提交命令只跑一次 |

**H3V 视频提示词确认(每集,`g7p`,2026-10-05)**:本集**全部**生成组的 `p7-prompt` 关单(validation.auto 全过,各 `sync_*` 机器写入段已落)后,orchestrator 立即经 confirm 机制(`--sign`)向用户发起**视频提示词签字**——用户在「🎦 分镜预览」页逐组审看视频提示词(正文 + 参考图 / 参考视频 / 参考音频清单),集行右侧「✅ 签字确认 / ⏸ 暂缓」与控制台签字卡是同一条。**未签字不派本集任何 `p7-image` / `p7-consistency` / `p7-video`**(锚点包也不提前出:提示词被打回时 refs 清单会变)。
> - **宿主硬闸**:`modules/genmedia.py video` 输出到 `assets/clips/epNN/grpNNN*.mp4` 时,本集 `g7p` 节点在 `runs/dag.json` 里且未放行即拒单(`video_prompt_signed`,`modules/prompt_gate.py`)——拒单原样上报总制片,不得改输出路径绕过;`--dry-run` 不拦。签字前置:本集还有生成组没有 `video_prompt` → 宿主 409 拒签。
> - **暂缓 / 有意见**:用户暂缓并给意见 = 按意见回派对应组的 `p7-prompt`(或用户自己在预览页「✏️ 修改」/「📨 提交注释」发修改师),改完重新建单;不得把「暂缓」当作可继续出视频。
> - **签字放行的是「首次开跑」,不是冻结提示词**:签字记录 `assets/prompts/epNN/prompt_signoff.json` 逐组记提示词指纹(正文 + refs / audio_refs / video_refs);签字后用户自己在分镜预览页改某组提示词重出、修改师或缺陷返工改写个别组,**不重签**(页面只提示「签字后 N 组有改动」)。只有整集提示词被标脏重写(H3A 重签、换提示词技能 / 视频模型后成批重写)才把 `g7p` 退回 pending 重新建单。
> - **存量集**:改版前已展开 DAG 的集,**本集尚未派出任何 `p7-video` 的补插 `g7p-epNN`**(并把本集 `p7-image` / `p7-video` 依赖挂上);已开始视频生成的集不补(硬闸只看节点在不在,不在 = 不拦)。

**G7 闸门 + H3B 视觉生成确认(每集)**:全集生成组 QA 通过率 100%(允许 ≤5% 组人工豁免);**人工抽检每集 10% 组**;机检/抽检通过后,orchestrator 经 confirm 机制(`--sign`)向用户发起**视觉生成签字**——用户在「后期处理」页审看本集各组 clip 后签字,未签字不进 Phase 9 剪辑合成。签字确认的是组内容质量;成片方式(超分路径)仍按 §7B 自动执行,不另设确认。

> **§7B 分辨率与成片方式**:Phase 7 的一切视频生成(首次/重 roll/兜底重做)一律按「📤 输出设置」
> **草稿分辨率**执行(genmedia 层有硬闸门,越档自动压回)。G7 过闸后的终版组 clip 产出**不询问用户,自动按默认路径执行**:
> - 成片分辨率 = 草稿分辨率:草稿档组 clip 直接定为终版,不派 upscale;
> - 成片分辨率 ≠ 草稿分辨率:**默认且仅走 upscale(超分)**——草稿档组 clip 由 upscale 超分至成片分辨率,不花生成费,画面与过审版完全一致;**严禁按成片档重新生成**(生成费用高、耗时长,且 Seedance 2.0 无 seed,画面与过审版有随机差异);
>
> 唯一例外:QA 判定超分不达标的组,按缺陷兜底走成片档重出(video-generation 用同一 prompt+锚点包按成片分辨率重生成,**重出组须 visual-qa 复检**),不需询问用户。
>
> **超分渠道(2026-09-23)**:超分**只准** `python3 modules/genmedia.py upscale`,渠道由「🎨 生成模型 → 超分」的生效渠道(`genconfig.upscale.provider`)决定,**不再跟随视频渠道**:`ffmpeg`(内置插值放大,默认)/ `volcengine`(Seedance 2.5 样片模式:激活后方舟 Seedance 2.5 + 草稿档 480p 的组一律 `draft=true` 生成并把 Draft 任务 ID 记进 `grpNNN.meta.json#draft_task`,超分 = 按该 ID 生成 1080p 原片,ID 7 天有效、成片档须 1080p)/ `minimax`(Regenerate-2K,超分段自有接口区域/Key,仅收 H3 768P 直出规格源片,2K 后缩到成片档)/ `comfyui`(SeedVR2 类工作流,超分段自有连接与 `comfy/scale-*` 模板)/ `videoagents`(2026-09-25,VideoAgents 超分 profile,media_type=Scale,如 `scale-seedvr2`;登录桌面端账号计费,目录与视频段同一份;长任务,中断后 `reclaim --task-id` 续等)。**无降级开关**(用户拍板):所选渠道预检失败/出错即超分工单失败交用户改渠道后重派,不静默换手段;选 ffmpeg 就是明确要插值放大。**Agent 禁止自写 ffmpeg 放大、禁止绕过 CLI 直连各家 API、禁止复用项目 code/ 下旧超分脚本**(与花字「只准宿主 CLI」同款红线)。CLI 成功后把 `upscale{provider, method, params, source, target…}` 合并写进终版 clip 同名 meta.json,成片发布页每组按此显示方法标签;伪影机检只准 `code/check_upscale_artifacts.py`(插值型看往返光晕/涂抹,生成型看时序闪烁 + 下采样回源 SSIM)。MiniMax 超分技能注入已退役(技能文件降为 `agents/08-video-gen/upscale/docs/` 参考文档)。

> **§7C 重 roll 前向接缝规则(2026-07-10)**:尾帧续接链是**单向前向**的——整组重 roll grpN 时,
> grpN+1 已按 grpN 的**旧尾帧**生成,而新尾帧必然不同(无 seed)——grpN→grpN+1 的前向接缝是盲区。
> 开跑前必做**边界影响评估**:核对 grpN+1 的 refs 是否真含 grpN 尾帧(唯一可靠判据;仅
> continuity_from 有值而 refs 无尾帧属元数据冗余,不算续接边界)。不含(硬断点)→ 免处理;含 → 续接边界:
> ① 重 roll 的 refs **追加 grpN+1 首帧**(从现有 grpN+1.mp4 抽 t=0 帧落盘
> `assets/clips/epNN/<next_gid>.first_frame.png`),prompt 尾镜写 "ending continues into [Image N]"
> (与 opening continues from 对称)。目标是**状态对齐**(光线/服装/站位/道具),不是像素复刻——
> 组边界是硬切,像素级同帧反而似跳剪;② 交付后 visual-qa 对重 roll 组做**双向接缝复检**
> (与前组尾帧 + 与后组首帧);③ 复检仍明显跳变:优先剪辑级遮蔽(edit/transition 以既有硬切
> 结构或转场消化),仍不行才经 orchestrator 批准**级联重 roll grpN+1**(以新尾帧作锚,链式成本,最后手段)。
> **例外**:V2V 定向修改(v2v_edit)保留原画面运动,尾帧近似不变,免边界评估(复检顺带确认尾帧未漂移);
> 边界是**同一连续动作跨组**(非切镜)时,软引用不够,走拆段/首尾帧硬锁兜底
> (grpN+1 首帧作重 roll 组尾段的 `--last-frame`,orchestrator 批准)。

> **§7D 旁白/对白适配与组音频形态检查(narration & dialogue fit,2026-07-10;派发 p7-video 前强制)**:旁白是
> 后期轨,但**旁白挤不进画面、无声组无人交代叙事的问题必须在视频生成前发现**——组 clip 生成后
> 再扩镜/调组/补旁白 = 整组重 roll 的钱。**对白同理且更隐蔽:组总时长是生成硬约束(±1s),
> `{}` 台词由模型原生合成——台词超出组时长承载力时,模型会为念完台词强行提速,语速异常、
> 表演赶戏,只能整组重 roll。超长的解法优先级:改短台词(文本层,最便宜)> 调镜/拆组(分镜
> 变更)>> 压语速念完(禁止——那是把缺陷烧进成片)。**检查分两级,另有生成侧联动:
>
> **旁白开关(「📤 输出设置」→ 旁白,`settings.json` `output.narration_enabled`;默认关,2026-09-16 起未配置过的存量项目也视为关;2026-09-01 增)**:
> 关闭 = 用户约定**整个片子没有任何旁白**——p5-narration/p8-narrator 一律不派发、不建卡,闸门不因缺
> narration.md/旁白轨而 HOLD(两工位被派到也只说明开关已关闭并结单);shot-planning 不写 narration_anchors,
> `audio_plan` 禁用 narration_over——无对白组一律 ambient_only,`silent_rationale` 照常逐组核查,但纯画面
> 讲不清叙事时**不再回派补写旁白**,只能上报走剧本变更加对白或交用户裁决;prompt 不写旁白声明句(无对白
> 约束句照写);audio-mixing 只混原生轨 + BGM 两路;subtitle 只做对白字幕;narration 系列机检
> (narration_anchors_cover_all / narration_window_gte_est_x1.15 / narration_fit / narration_anchor_sync)
> 一律跳过(报 `skipped: narration off`)。本节以下条款与 §8B 均以开关开启为前提。
> ① **估时级(H3A 签字前,shot-planning 执行)**:
>   - 定稿 `narration_anchors`(每条旁白 → 具体镜/组区间 + 可用画面窗口秒数,窗口扣除其中
>     对白占时——**2026-10-03 声画分离起:扣除画内句估时 + 同窗画外句(os/vo)估时**,后期人声同一窗口互斥,§8D),
>     机检窗口 ≥ `est_duration_s`×1.15;不满足在签字前解决(优先调镜时长,画面
>     装不下再回派 narration 精简);
>   - **逐组定稿音频形态 `audio_plan ∈ {dialogue, voice_over, ambient_only}`**(有**画内**对白句
>     =dialogue;无画内句但有旁白挂点**或画外句 os/vo**=voice_over——`narration_over` 为其旧名,机检作别名接受;
>     两者皆无=ambient_only;**2026-10-03 起只按画内句 `placement=on` 判,画外句不算对白镜的「开口」**,§8D);
>   - **对白适配(估时级)**:dialogue 组逐组核对台词总估时(取 screenplay 对白层
>     `est_duration_s`,口径已按角色声线语速),机检 `Σ台词估时 ≤ 组总时长×0.7`(留动作/
>     反应/停顿空间);超限**优先回派 dialogue-rewrite 改短台词**,其次调镜时长/拆组,
>     严禁指望模型压语速消化;
>   - **①′ 对白时长校验修正环节(p6-dialogue-fit,2026-08-30)**:对白在 Phase 5 写完、镜头时长到 Phase 6 定稿
>     镜头表才确定,长度必然漂移,靠 shot-planning「自查」放行等于没有闸门(前科:dzg5 ep01 需临时开
>     `p5-dialogue-ep01-trim` 补删压)。改为 **shot_list 定稿后固定一个节点**:`python3 code/check_dialogue_fit.py
>     --project <slug> --ep epNN` 落成上述机检(`dialogue_fit_group` Σ≤组时长×0.7、`dialogue_fit_shot` Σ≤镜长、
>     `line_le_cap` 单句≤shot_max×0.7、`line_est_consistent` 记录估时=文本+语速重算、`lines_text_match_source` shot_list
>     台词与剧本对白层逐句一致),报告 `directing/epNN/dialogue_fit.json` 含每个超限组的 `trim_targets[]`(需削减秒数、
>     逐句 target_chars);PASS 即关单,超限由 dialogue-rewrite **按报告逐句精简**(只动对白文本层:screenplay.md 对白层
>     + dialogue.md + shot_list `dialogue_lines[].text` 镜像,镜/组结构不动),`--write-est` 同步估时后复检至 PASS;3 轮
>     仍装不下才走分镜变更(shot-planning 调镜时长/拆组)。p6-blocking(表演触发词取自台词)与 H3A 签字以该节点
>     PASS 为前置。估时口径统一:有效字符(汉字+英数字)÷(角色 voice.json `speed_cpm` 中点÷60;英文等拉丁文字的句子按词数 ÷ `speed_wpm`,#124),无语速设定的
>     群演信记录值并 WARN。
>   - **①″ 时间尺:台词 + 动作统一估时(2026-10-03,docs/time_cost.md,`modules/time_cost.py`,`python3 code/check_time_budget.py
>     --project <slug> --ep epNN --scope script|shots|blocking|prompt`)**:前科 fengshen3 ep07 grp011(28s/21 镜)——视频丢了一句
>     5 秒台词、后半段乱序,根因是上游三层同时超额分配时间:台词估时只算字数÷语速(语音库实测偏短约三成)、对白镜镜长 = 估时
>     零余量(44 镜 34 镜占比 95–100%)、动作节拍从没人估过秒数(pacing 自上而下分 28s,blocking 1.2s 镜排三拍,prompt 再展开成五个
>     动作)。改法:**一把尺四处用**——
>     (a) 台词估时 = 0.7s 起止余量 + 有效字数 ÷(角色语速 × 语速档倍率 fast 1.19 / medium 1 / slow 0.81)+ 0.4s × 句中停顿数,
>     语速档 `pace` 由 dialogue-rewrite 随 `emotion` 写进对白行元信息(shot_list `dialogue_lines[]` 照抄),台词演法工位的目标
>     时长直接取它,不再被镜长截短;对白镜镜长 ≥ Σ估时 + 开口前 0.4s + 说完后 0.3s(`dialogue_fit_shot` 新集 FAIL);
>     (b) 动作节拍按单价表取最短用时(转头/抬手 0.5、掷出/接住 0.7、转身 0.7、迈步 0.8、撞墙滑倒 1.2、起身 1.5、法宝亮起 1.0、
>     保持 0.3,缺省 0.7;剧本散文里没有动作词的短句按描写 0.25);
>     (c) **pacing 分时长前先算每场需求**(`--scope script`:Σ台词估时含余量 + Σ动作节拍),每场 `alloc_s` ≥ 需求;Σ需求 > 集预算
>     按用户拍板顺序:**① 加长单集**(上限 = 基准预算 ×(1 + 项目设置「视频节奏 → 可加长单集」%,默认 50;pacing 写
>     `duration_budget_s` + `duration_policy{kind: time_budget_extension, base_budget_s, extend_pct, need_s, reason}`,下游以调整后
>     预算为基准)> **② 精简台词**(报告 trim_targets 回派 dialogue-rewrite)> **③ 合并动作短镜**(merge_candidates 交 storyboard);
>     机检 scene_time_budget_ok / episode_time_budget_ok / pacing_budget_adopted / pacing_extension_within_cap / pacing_total_matches_budget;
>     (d) 镜级(`--scope shots`,storyboard 与 shot-planning 都跑):镜长 ≥ 节拍单价 + 台词估时 + 余量(shot_time_budget_ok);**密集组
>     (平均镜长 < 1.5s)总时长 ≤ 15s**(group_density_ok,用户拍板,不随项目组上限放宽;也内置于 check_generation_groups.py),按节拍链拆组;
>     (e) 守门:blocking `beats[]` 单价之和 ≤ 镜长 − 台词估时、同人相邻节拍 ≥ 0.3s(beat_budget_ok / beat_spacing_ok);prompt 只把节拍
>     写细不加顺序动作,顺序连接词数 ≤ 节拍数 + 1(prompt_beats_bound);出片后 `code/check_dialogue_audible.py` 按人声段核对
>     每个对白镜(不转写),最长人声段 / 估时 < 0.3 判疑似整句缺失(dialogue_audible)。
>     存量集(剧本 generated_at / shot_list 日期早于 2026-10-03)上述机检只 WARN、估时沿用旧公式比对。
>   - **无声组核查**:每个 ambient_only 组必须逐组判定「纯画面 + 音效/环境声能否讲清该段叙事」
>     并附理由(`silent_rationale`,如纯动作/氛围/蒙太奇段);讲不清的,**回派三级(2026-10-03,§8D)**:
>     ① 旁白开关开启 → 默认回派 narration **补写旁白**(补写条目必须新版本写回 `narration.md` 并重过其机检与估时——narration.md
>     是旁白唯一事实源,严禁只登记在挂点表);② 旁白关闭(或内容是人物自己的话/心声)且声画分离开启、原著有心理描写 / 信件依据 →
>     上报 orchestrator 回派 dialogue-rewrite **补人物 V.O. 句**(剧本变更只动对白层加 `(V.O.)` 句,不动画面、不吃组时长 0.7 承载、不碰口型,
>     比加画内对白便宜);③ 确需加画内对白的上报 orchestrator 走剧本变更
>     (动 screenplay 冻结版,成本高,须批准)或交用户裁决;
>   - 挂点、audio_plan 与无声组判定一起进「分镜设定」预览页供用户 H3A 审看。
> ② **实测级(p7-video 派发前,narrator 执行)**:narrator 在 p7-video 之前合成正式旁白轨并
> 逐条实测时长(TTS 语速控制不可靠、换模型即漂移,估时不能代替实测),机检 `narration_fit`:
> 逐条实测时长 ≤ 挂点窗口×0.9(留呼吸空隙)且不与窗口内对白重叠;超窗默认回派 narration 精简
> 改稿→重合成复检(文本层修改,锚点不动,不改已冻结 shot_list、不重签 H3A);确需扩镜/调组的
> 走分镜变更流程并重估成本。**对白侧**:自 §8A 2026-07-20 改版起**不再合成组级干声、无干声实测
> 环节**——对白时长闸门就是 ① 的估时级机检(`Σ台词估时 ≤ 组总时长×0.7`,est_duration_s 口径已
> 按角色声线语速);超限回派 dialogue-rewrite 精简台词(文本层修改,不改冻结 shot_list),确需
> 扩镜/拆组的走分镜变更流程,**严禁指望模型压语速消化**。**narration_fit 或 ① 的对白估时机检
> 未通过,orchestrator 不得派发对应组的 p7-video 工单**。
> ③ **生成侧联动(prompt 执行,机检 `nonspeech_group_prompt_ok`)**:`audio_plan` 必须注入组
> prompt——`voice_over`(旧名 `narration_over`)与 `ambient_only` 组**严禁出现 `{}` 台词**,Global constraints 必含
> 无对白约束句(`characters do not speak, no dialogue, no speech`);`voice_over` 组另在
> prompt 开头声明该段成片配后期人声(**2026-10-03 通用版** `This segment is covered by post-production voice
> (narration or off-screen dialogue); characters on screen act silently, no one speaks.`;旧句 `…narration voice-over;
> characters act silently` 仍接受),让模型知道叙事由旁白/画外对白承担、画面纯动作表演
> ——不注明的话模型会自由发挥替人物配台词,出现怪异语言或无法理解的画面。此类组不传
> `--audio-ref`(voiceprint 音色锚仅对白组)。**画外句联动(2026-10-03,仅声画分离开启,§8D)**:dialogue 组里
> `placement=os|vo` 的句子**不写 `{}`、不给该说话人挂 audio_ref、正文不提其名**(白模 hidden 规则不变),该镜 Shot 段只写听者行为
> (`listens to a voice from off-screen / from the phone, does not speak`);`nonspeech_group_prompt_ok` / `audioref_bound` /
> `speakers_le_3` / `refs_all_referenced` 一律**只数画内说话人**;机检 `offscreen_not_in_prompt`(`code/offscreen_lines.py check`):
> 组 prompt `{}` 内出现 os/vo 句文本、或 audio_refs 含只有 os/vo 句的说话人 = 退回。

> **§7E 修正阶段形象红线(repair identity red line,2026-07-12)**:一切**修正/校正/返修类**图像与视频
> 重生成——character-consistency 锚点校正、缺陷单返修、兜底重做、animation 局部重绘、V2V 定向修改
> 的样式参考——只准**复用既有冻结形象,严禁设计新形象**。前科:一致性校正阶段按文字设定裸 prompt
> 重生成人物图,无风格锚出图,新形象混入锚点包后整组设计风格跑偏。三条硬规则:
> ① **必带在库形象锚**:凡修正中调 genmedia 生成含人物/场景/道具的画面,`--ref` 必须包含所涉实体的
>   **在库概念图**(角色=`assets/concepts/characters/<id>/` 三视图、场景=`concepts/scenes/<id>/`、
>   道具=`concepts/props/<id>/main_01.png` 道具图;一律取主目录定稿,严禁取 `candidates/` 弃用候选)及被修产物原图;
>   补生成/重出**道具图**时同守 §Phase 4 道具图无人物红线(画面无人物、`--ref` 不传角色/服装图);无 `--ref` 的裸 prompt 重生成 = 违规配置,
>   开跑前退回;
> ② **必带风格锚**:修正 prompt 必须命中 `bible/style.json` 风格锚——图像 prompt 含风格段且
>   `--negative` 带负面清单;视频 prompt 以 `Overall visual style:` 开头。**参考图不能替代风格锚**
>   (参考图只锚形象,不锚渲染质感/画风),二者缺一即退回;
> ③ **缺概念图 = 停手上报**:所涉实体在 `concepts/` 无现货(B 级角色/次要地点/新道具漏图)时,
>   修正 Agent **严禁凭 appearance/props 文字自行补画形象**——上报 orchestrator 按 §6A 缺口流程
>   改派 06-art 出概念图(过 visual-qa/character-consistency-qa 打分入库,新出场 S/A 主角走 H3A
>   显著标注确认),入库后再执行修正。
> 锚点**补生成**(image-generation 出概念库缺口的新画面,如服装状态/表情/道具特写锚;reuse-first 下仅限缺口,§7A)虽非修正,同受 ①② 约束(其缺概念图的
> 情形已由 §6A 覆盖审计在 H3A 前拦截)。
> **机检 `repair_ref_anchored`**(修正产物入库前强制):产物 meta 必须记录所用 refs 与风格锚命中
> 情况——refs 含所涉实体在库概念图路径、prompt 风格锚命中;不满足则产物不得入库、不得作下游锚。

### 按需音频转写（09-audio/audio-transcription）

`audio-transcription` 是宿主内置的按需服务工位，不固定插入小说→视频主 DAG。任一流程只有音频、
没有可消费文字稿时，由 orchestrator 派单执行 `modules/transcription.py transcribe`，缺失的
faster-whisper 模型自动下载到 `data/models/faster-whisper/` 并复用（识别模型统一取「设置 → 高级 →
语音输入」选中的那个，全站所有语音识别同一个；成员不传 `--model`，除非用户明确要求）；产出 UTF-8 时间轴 TXT 与
包含逐词时间、音频 SHA-256、模型信息的 JSON。数字人插件缺稿时必须自动展开
`dh0-transcribe`：单人物按 cast 名称直接生成连续覆盖母带的标签稿；多人优先使用显式说话人时间
边界，否则用本地 MFCC/音高聚类，并按用户指令映射“不同声纹第一次出现顺序”或“低音/高音”到
cast 人物。严禁逐行交替或从人物图片推断性别；`ready_for_digital_human=false` 时付费生成保持
阻塞。已有用户稿件则跳过转写且不覆盖。

> **语音识别不是自检手段(2026-09-23)**:除本节 audio-transcription、§9A 花字 `render_captions.py speech-align`、数字人 `dh0-transcribe`、混剪 `mashup_align` 这些**固定工序**外,任何工位(含 08-video-gen 各工位、11-qa、调度层)都**禁止自发**调用 faster-whisper/WhisperModel/`modules/transcription.py`/speechalign 等本地 ASR 去「核查对白音轨」「抽检口型/台词」——每次都要下载整套模型权重并做长时推理(前科 fengshen3 p7-video-ep06-grp020:视频生成成员出片后自发 small→medium 两轮转写,单次工单空耗数十分钟,用户手动停止)。产物验收只按 SOUL/工单 acceptance 列出的机检(ffprobe 音轨存在/时长、`code/voice_f0_check.py` 声学快检等);台词疑点写进回执交用户裁决。只有用户**明确要求**转写/听写核对时,调度层才派 audio-transcription(或按宿主 `VIDEOAGENTS_ALLOW_ASR=1` 放行);claude 引擎下 `.claude/hooks/orchestrator_guard.py` 对非转写工位硬拦截(deny),codex/videoagents 等引擎靠本条纪律。

> **§7F 视频提示词技能触发契约(prompt_skill,2026-08-28)**:prompt 工位(08-video-gen/prompt)写组级 video_prompt 时套用的提示词技能(`agents/08-video-gen/prompt/skills/` 下 sd25-pe / sd20-pe / h3-pe / wan3-pe / happywan-pe / kling4-pe / kling45-pe（RunningHub 多图参考）及用户自装技能;happywan-pe 按阿里云指南和 RH Standard / Prime 参数表整理;kling4-pe(2026-10-26,Fal 托管 Kling 4.0 自动匹配)是按可灵官方《Kling 4.0 User Guide》与 Fal 参数表整理的,不是可灵发布的 skill 文件;2026-09-17 起四个官方技能目录统一为 `<模型>-pe` 命名,旧 id sd20-prompt-writing / h3-prompt-writing 在存量项目设置与回执里按新 id 解释)**不再靠系统提示词软提醒,而是项目级显式设定 + 工单契约 + 双重机检**——前科:polan2(2026-08-27)运行时按全局渠道判定注入后,prompt 工位仍未读取 sd20-pe,需用户手动补指令,且没有任何环节能发现。
> ① **设定**:项目 `settings.json#prompt_skill {mode: auto|manual|off, skill_id}`。auto(默认)按「生成模型」页当前生效的视频模型解析;解析不到(ComfyUI 工作流无模型 id、新模型无对应技能)= 无技能并提醒手选。manual = 用户从该工位已安装技能里指定一项(与生效模型不匹配只告警)。off = 本项目不套用。入口:「视频模型设置」弹窗、H3A 签字弹窗、分镜预览页头部,三处同一设定。
> ② **快照**:运行时把解析结果写 `prompt_skill.effective {skill_id, mode, resolved_from, reason, decided_at}`——派 prompt 工单、保存设置、H3A 签字时刷新;机检以快照为基准,用户事后改技能/换模型,已写好的组 json 会因 id/sha256 不符而退回,退回单按新技能重做。
> ③ **工单契约**:runtime 在 prompt 工位系统提示词固定注入「提示词技能契约」段(生效技能与 SKILL.md 路径、必须动笔前 Read、回执字段格式、交付前必跑机检);orchestrator 派 p7-prompt 工单时 instruction 首段复述本项目生效技能(取自快照,无技能时写明原因),acceptance.auto 含 `prompt_skill_applied`。
> ④ **回执**:每个 `assets/prompts/epNN/grpNNN.json` 必带 `skill_applied`:套用时 `{id, sha256: <当前 SKILL.md 的 sha256>, checklist: [{item, pass}, …](≥3 条,对应技能核心要点)}`;不套用时 `{id: null, reason: user_skipped|no_match|disabled|missing}`。
> ⑤ **双重机检**:`prompt_skill_applied`(`code/prompt_skill_check.py --project <slug> --ep epNN [grp…]`,回执与快照/当前 SKILL.md 对账)+ `prompt_skill_read`(运行时在 prompt 工位运行结束时核对本次工具活动记录:没有读取 `skills/<技能目录>/` 的运行状态直接改 error 退回——派单的回给总制片按返工流程重派,用户手动对话的同会话自动追加一次补读工单;codex 引擎不回传文件读取事件,该项免检)。运行面板每个 prompt 运行带「🧰 技能」chip,漏读时红色标注。
> ⑥ **边界**:performance-direction 等引擎无关技能由「项目技能」单独勾选后才按组条件触发,默认关闭,开启后与提示词技能并用;已禁用的技能(state.json#skills_disabled)即使被 auto/manual 选中也按无技能处理(reason=disabled)。
> ⑦ **组级覆盖(2026-08-30)**:用户可在分镜预览每个生成组卡的「🎛 模型」按钮为该组单独指定视频模型(只能选**当前视频渠道**目录内的模型,渠道不可换;典型用途:必挂参考图超过 Seedance 2.0 的 9 张上限时只给这一组换 Seedance 2.5)与提示词技能(默认跟随全局;换了模型但技能仍「跟随全局」时按本组模型自动解析,避免 2.5 组套 2.0 技能)。存 `assets/group_settings/epNN/grpNNN.json {video_model, provider, prompt_skill{mode: global|auto|manual|off, skill_id}, effective}`,用户所有、不随 prompt 重出丢失;运行时同步项目级快照时一并刷新组 effective。消费链:prompt/video-generation 工位系统提示词固定注入「组级覆盖」段列出全部覆盖组;`prompt_skill_applied` 机检按组优先取组 effective;`prompt_skill_read` 对本单读到项目技能或任一覆盖组技能均算命中;genmedia `video` 按 `--output …/epNN/grpNNN.mp4` 推断组号(或显式 `--group`)读组设定改用组模型并按实际模型硬校验参考素材上限,`genmedia info --group` 可核对。组卡 refs 超限按**组生效上限**判并提示用「🎛 模型」处理;手动加参考图不再按项目上限硬拦(极值 30 兜底)。
> ⑧ **集级覆盖(2026-09-11)**:分镜预览顶部「🎬 [渠道] [模型] · 🧰 [技能]」三个下拉可直接为**整集**切换,默认都「跟随全局」。渠道可切到目录内任一**已配 Key** 的渠道(未配 Key 的置灰),换渠道时模型默认取该渠道在「生成模型」页保存的模型;渠道跟随全局时模型只能选全局渠道目录内的;技能同组级四值(跟随全局 / 自动按本集模型 / 手选 / 跳过)。存 `assets/group_settings/epNN/episode.json {provider, provider_override, video_model, prompt_skill{mode, skill_id}, effective}`;层级 **全局 → 本集 → 本组**,组级「🎛 模型」仍压过本集(组弹窗的「跟随」项此时显示「跟随本集:…」,组候选=本集生效渠道的目录,组「跟随」的技能 = 本集解析结果)。项目技能为自动/跟随而本集换了模型时按本集模型重新解析。消费链:`resolve_group_settings` 基准取本集;genmedia `resolve_video_override` 同口径三层解析,集级切了渠道则整份提交配置换成该渠道(Key 取「生成模型」页配置);whitebox_refs / shot_plates 同源;`prompt_skill_applied` 无组文件时对照 `episode.json#effective`;prompt/video-generation 工位系统提示词「集级/组级覆盖」段列出整集覆盖行(含渠道)。
> ⑧ **Seedance 2.5 结构硬约束(2026-09-09)**:生效技能为 `sd25-pe` 时,正文必须按 2.5 官方结构写——`【人物】`/`【动作与声音】`逐份素材职责、`【主体设定】`、每个 Shot 段头「使用：/不采用：」两张清单、`【未采用素材】`、`【保持一致】`;背景图的`【场景】`槽位与逐镜「场景激活：」句由 `code/sync_shot_plates.py --write` 机器写入。非中文界面正文散文按界面语言写时用固定英文标签(`【Characters】`/`【Action & sound】`/「Use:」「Not used:」/`【Unused assets】`/`【Consistency】`,2026-09-23),机检两套等价。机检 `sd25_prompt_structure`(`code/prompt_skill_check.py` 内自动执行)——前科 dzg6 grp010:读了 skill、checklist 全 pass 仍按 2.0 自由文本写,两张场景图被合成一个环境;按结构重写后逐镜切换成功。团队英文锚点与三个固定段照旧保留,两套并存。
> ⑨ **MiniMax H3 结构硬约束(2026-09-09)**:期望技能为 `h3-pe` 时,正文必须按 Ref2VA 六段依序写——`subject_definitions:`(每张角色/生物图 `<Subject N> … <Picture i>`,与 `[Image i]` 并列)、`summary:`、`retention_analysis:`(逐份)、`detailed_description:`(`Shot k:` 段;台词 `<d>[语种]…</d>`;`<Audio N>` 绑 `(Sx)`)、`overall_soundscape:`、`non_diegetic_music:`;背景图的 `<Picture N>` 构图锚(「composition anchor of [Shot k]」,官方 §2.2 图片作镜头关键帧/构图锚用法)与逐镜 `Plate anchor:` 句由 `code/sync_shot_plates.py --write` 机器写入。机检 `h3_prompt_structure`(同脚本)。前科 10days007 ep01:六段各一句套话过了自述 checklist。
> ⑩ **镜次时长契约(shot_timing_bound,2026-09-23)**:此前组 prompt 的各 `Shot N:` 段从不带时长,只有组 `total_duration_s` 以 `--duration` 传给 genmedia,组内节奏全由模型自分。现在 shot_list 每镜 `duration_s` 按生效视频模型的官方写法进正文,由宿主 `code/sync_shot_timing.py --project <slug> --ep epNN [grp…] --write` 机器写入(幂等,原 prompt 首次备份到 `directing/epNN/whitebox/prompt_backups/`),prompt 工位写完必跑,机检 `shot_timing_bound`(同脚本不带 --write):**Seedance 2.5 / Wan 3.0 / HappyWan / Kling 4.0 / Kling 4.5** = 连续整数秒时间段(官方 `0-5秒：…`/`镜头N xx-xx秒`口径,Kling 4.0 官方事件序列 `0–X s: …`,时间段是事件预算、官方明说不能精确到 0.5 秒),按累计边界四舍五入切段、亚秒快切相邻镜并段,标签写在该段第一镜段头后(中文界面 `Shot 1: 0-2秒：`、合并段 `Shot 5: 8-10秒（Shot 5–Shot 8）：`;非中文界面 `0-2s:` / `8-10s (Shot 5–Shot 8):`),自 0 起、首尾相接、末段止于 round(total_duration_s),每段长度与覆盖各镜 duration_s 之和相差 ≤1s;**MiniMax H3** = 官方切点 `At MM:SS.mmm,`(Shot k≥2 段头后,= 前 k-1 镜累计时长,首镜不写);**Seedance 2.0** = 官方指南「精确时间段支持不稳定」,不写、存量标签剔除;其他/未知模型 skipped。组 `total_duration_s` 与 Σ `duration_s` 相差 >0.5s 判 shot-planning 数据违规。组总时长仍只由 `--duration` 传参,正文不写「生成 N 秒视频」。存量项目换模型后重跑 `--write` 即按新写法改写。

### Phase 8 — 音频(每集;cue 设计、音色样本与旁白轨先于 Phase 7 组生成,混音在其后)

> **§8A 音频范式(2026-07-20 改版:人物 Voice 样本范式——逐角色 voiceprint 挂锚 + prompt 显式绑定)**:
> 音效/环境声由 Seedance 2.0 原生随组视频生成——sound-effect 与 ambience 只产**文字 cue**。
> **红线(不变):TTS 严禁用于对白配音**——把 TTS 音轨当成片对白语音(生成期『原样使用参考
> 音频人声+口型同步』强绑,或后期换轨/贴片重驱口型)会导致**严重口型问题**(2026-07-09
> 实证);reference_audio 一律只作**嗓音特点参考**,对白语音与口型由模型原生合成。
> **红线的适用范围=项目「输出设置→对白配音=视频原声」(默认)**。用户把该项设为**后期配音**时,
> 即明确选择用 TTS 后期配对白并接受口型只能尽量贴合的取舍——此时红线由用户设置显式解除,
> 对白轨按 §8C 由 p7-dub 替换;但**仍禁止用 TTS 干声重驱/重绘口型画面**(只换音轨、以时段贴合)。
> 当前项目取哪种方式以角色提示词「用户输出设定→对白配音」注入为准,任何 Agent 不得自行切换。
> **红线只约束画内口型(2026-10-03,声画分离,§8D)**:`placement=os|vo` 的画外句**画内无嘴可对**,红线不适用——
> 这类句子在**视频原声模式下同样**由宿主 `code/offscreen_lines.py synth` 按人物选角 TTS 后期合成、作独立「画外对白」轨混入成片;
> 组 prompt 不写其 `{}`、不挂该人 audio_ref(仅声画分离 ≠ 关时适用)。
> **人物 Voice 前置到人物设定阶段(Phase 3)**:每个有台词角色在人物设定时就完成
> ① `voice.json` 声纹设定(03-characters/voiceprint,含年龄形态分版)→ ② 选角登记
> `casting.json` → ③ **voiceprint 样本合成**(09-audio/voice-generation,每角色×年龄形态一段
> **3–5s** 平静中性内容纯人声干声,落项目级 `assets/audio/voice/refs/<CHAR>[_<variant>]_voiceprint.mp3`)。
> **样本时长红线 ≤5s/段(2026-07-20 实证)**:方舟 r2v 的 reference_audio **总时长硬限 15.2s**,
> 超限任务创建即 400 InvalidParameter(不计费)——早期 10–15s 规格两段配对必超
> (tothemoon 实测 12.3s+11.8s=24.1s 被拒);≤5s/段则 3 段满配 ≤15s 恒过,嗓音特点 5s 足够锚定。
> genmedia 提交前做 audioref_total_le_15s 硬校验(§7A),超限直接报错不发请求。
> **语音模式(2026-10-02,`modules/voice_library.py`)——②③ 怎么做先看模式**:「🎨 生成模型」页 TTS
> 每个渠道先选模式,`python3 modules/genmedia.py info` 的 tts 行回显「模式=音色设计 / 音色库 / 音色库(本地)」。
> **以回显为准,不按渠道名猜;本段与下文各渠道分述冲突处以本段为准。**
> - **音色设计**(VideoAgents / ComfyUI / 火山可选):不选音色。Voice Design 模型按 voice.json 声学字段出
>   voiceprint 样本,Voice Clone 模型拿样本当参考出对白/旁白。合成一律
>   `genmedia tts --character <CHAR> [--variant <形态>]`,禁传 `--voice`;casting 条目 `tts_voice` 留空、
>   登记 `voice_desc`。VideoAgents / ComfyUI 下人物还没有样本就合成对白会报错(先出样本,不再回退本地音色库);
>   火山两格都是 Doubao-音频生成 1.0,没样本也能按描述出声(但逐句会漂,样本先行)。
> - **音色库**(所有渠道可选;OpenRouter / ElevenLabs / MiniMax 只有这个模式):② 先取候选
>   `python3 modules/genmedia.py voices --character <CHAR> [--variant <形态>] [--top 8]`——宿主自动拉取
>   该渠道音色库,按声纹卡做性别硬过滤、年龄 / 语言 / 声线词打分,已分给别的人物的排在最后;旁白不传
>   `--character`。选定(无特别理由取第一名;理由栏标「性别未知,须听辨」的先试合成一句听辨,条目备注
>   `gender_verified: true`)后登记 casting `tts_voice`,③ 再
>   `genmedia tts --character <CHAR> --voice <tts_voice>` 出样本。**VideoAgents / ComfyUI 的音色库是本地音色库**
>   (data/TimbreModel 的参考音频,配 Voice Clone 模型):`tts_voice` 登记条目文件名,`--voice` 只可传登记的
>   文件名,不传时宿主按人物自动选。**ElevenLabs** 只在账号内已有音色里选;公共音色库只搜索推荐
>   (`voices --scope library --search <关键词>`),把公共音色加入账号
>   (`voices --add <voice_id> --owner <public_owner_id>`)会占账号音色位,**仅工单明确要求时执行**。
> - 设置页没有「默认音色」:不带人物也没给音色的调用(无声线卡的旁白)由宿主从音色库自动取一个旁白型音色。
> **嗓音模板可由 Doubao-音频生成 1.0 描述定制(2026-08-31)**:「🎨 生成模型」页 TTS 火山渠道
> 选「音色设计」模式(Voice Design / Voice Clone 两格各选 Doubao-音频生成 1.0 或 1.5;2026-12-03 起可选 1.5,写法同 1.0)时,②③ 不再从「音色库」挑 speaker——
> **按 voice.json 声学字段(gender/presented_gender、pitch、timbre、accent;age_variants 逐
> 形态覆盖)拼文字描述直接生成定制嗓音**(`genmedia tts --character` 自动拼装,禁传 --voice,
> speaker 名会被忽略;reference_style 等剧情性文字不进描述)。casting.json 条目登记
> `tts_model`(`genmedia.py info` tts 行的 `model=`:seed-audio-1.0 或 doubao-seed-audio-1-5-261128)与 genmedia 日志回显的 `voice_desc`,`tts_voice` 留空;
> voice_collision 按「同组说话人 timbre/pitch 描述雷同」判,雷同=调声纹卡后重出样本。
> **同一描述两次生成音色不同**:样本一次冻结全片复用,重出=受控变更;genmedia 在项目已有
> 冻结样本时自动把它挂为 seed-audio 的 @音频1 参考锚(形态样本重出锚定基础样本=同一副
> 嗓子按描述变龄;§8C 逐句 dub、旁白逐段合成同理不漂音色,旁白按旁白声线卡冻结样本
> `refs/NARRATOR_voiceprint.mp3` 作锚——2026-09-01 起卡与样本由 voice-generation 预先设计冻结)。
> **同一角色不同年龄阶段嗓音不同**:voice.json 的 age_variants 有分版的,逐 variant 出样本;
> 组生成挂锚时按该组时间线选对应形态的样本。
> **形态判定唯一口径(2026-10-02,`modules/voice_variants.py`;对白语音库与 `dub_group.py` 共用)**:
> 仅对声纹卡有 age_variants 的多形态人物起作用,单形态人物恒为 default。顺序=① 本组 prompt
> audio_refs 挂的该人物样本名 → ② 声纹卡 `age_variants[].chapter_range` 与本集章节
> (`story/episode_plan.json`)相交的形态恰好一个 → ③ 本集其它组 prompt 挂的形态恰好一种 →
> ④ 唯一已登记形态 → ⑤ default。判不出、或判出的形态既无样本/选角条目又无基础样本可回退 →
> 该句不合成并告警(对白语音库记 unbound、`dub_group.py` 退出并要求 `--variant`)。拿不准某组该挂
> 哪个形态样本时先查 `python3 code/dialogue_tts.py --project <slug> --ep <ep> --variants`
> (各组说话人形态+依据+问题,不合成)。①与②不一致只告警(闪回组合法)。
> **对白组挂逐角色 Voice 锚(2026-07-20,废止组级干声)**:~~每组一条台词干声轨
> `lines/grpNNN_dialogue.mp3`~~ 不再产出——单干声只含一个人的嗓音,多说话人组第二人音色
> 失控(手测实证:tothemoon ep01 grp012)。现行做法:组 audio_refs = **组内每个说话角色各自的
> voiceprint 样本**(≤3 段=Seedance 2.0 reference_audio 上限——**因此分镜组设计层就约束
> 组内说话人 ≤3**:shot-planning 硬机检 speakers_le_3(2026-10-03 起落成代码 `code/check_generation_groups.py`,
> **只数画内句 `placement=on` 的说话人,os/vo 画外句不计**——第四人起的插话可按 §8D D3 转画外免拆组),说话人多的群戏按说话回合拆组;
> 漏网到 prompt/video-generation 层的 >3 组=上游违规,退回 shot-planning 拆组,**不得自行
> 取舍挂锚**);prompt **逐角色显式绑定**
> `<角色>@Audio N`,指令句写明『[Audio N] 是<角色>的嗓音特点参考(<音色特征短语,取自 voice.json,2026-07-31>;仅音色,非本段台词的朗读);
> <角色>开口时用与 [Audio N] 一致的音色说台词』。台词本身仍以 `{}` 文本注入,由模型原生合成。
> **选角事实源=项目级 `assets/audio/voice/casting.json`**(2026-07-12 改版,继续有效):角色×形态
> (variant)→ tts_model 与音色信息全片唯一登记。音色设计登记 voice_desc，tts_voice 留空。ComfyUI 音色库模式的 tts_voice 是选定的 TimbreModel 文件名。合成任何角色语音**前必查表**,表中无条目=先登记
> 再合成,多形态角色 variant 必填。音色复用豁免(collision_waivers)显式登记依据(同场互斥分析);
> **同组两说话人严禁共用同一 tts_voice 出样本**(同场互斥是 waiver 前提)。
> **换 TTS 模型=全员重选角受控变更**(音色名跨模型不可移植):整表更新+重出全部样本+评估已
> 成片漂移,严禁下一集悄悄沿用旧音色名。
> **已知风险与对策(历史实测,2026-07-09 thedoor)**:早期曾实测两条声纹样本齐传时模型只稳定
> 模仿第一段、第二说话人漂移(当时 prompt 未做逐角色 `@Audio N` 显式绑定)——因此本范式
> **强制**:①逐角色绑定句缺一即机检退回(audioref_bound);②交付后**逐说话人**声学快检 voice_f0
> (#148,2026-10-22;**仅当**本组 `audio_plan == dialogue`、对白配音 = 视频原声、且组 prompt 挂了 `audio_refs`;
> 宿主 `python3 code/voice_f0_check.py --project <slug> --ep epNN --group grpNNN`,参照各角色自己的 voiceprint
> 样本,条件不满足时脚本 SKIP):基频中位数偏离 ≤20% PASS;20–70% WARN 只记回执;>70% 或两人互相更接近
> 对方样本(疑似对调)FAIL = 开缺陷单**整组重生成**(调整 audio_refs 顺序/绑定措辞后重 roll,计入重跑次数设定,
> 为 0 或额度用尽上报用户裁决),不做 TTS 贴片/换轨精修(见红线);
> ③多说话人组反复(≥3 次)错配的,上报 orchestrator 回退「按说话回合拆组、一组一说话人」的
> 保守切法(shot-planning 仍保留该偏好)。方舟不逐字嵌入参考音频(波形互相关≈0,模型重演绎),
> 样本内容说什么无所谓,嗓音特点才是锚的对象。
> **无对白组严禁模型自编台词**:`audio_plan` 为 narration_over/ambient_only 的组(§7D),组
> prompt 不写 `{}`、不传 reference_audio,且必含无对白约束句;narration_over 组明示「该段配
> 后期旁白,人物不开口」——不明示时模型会替人物自由配音,出现怪异语言或与叙事无关的画面。
> **BGM 与旁白一律后期**:组 prompt 严禁 `（）` 音乐符号与音乐描述,负面词必含
> "no background music"。旁白不进组视频生成,但其 TTS 合成与逐条时长实测**提前到 p7-video
> 之前**完成(供 §7D 旁白适配检查;进成片仍由 audio-mixing 后期混入)。
> 音效 wav / 环境床音降为缺陷兜底贴片(patches/,仅音效/环境,不含对白)。

> **§8C 对白后期配音(dubbing,2026-08-15;项目「输出设置→对白配音=后期配音」时生效)**:
> **前置不变**:分镜/prompt/组生成与视频原声模式完全一致——对白组照写 `{}` 台词、照挂逐角色
> voiceprint 音色锚、人物开口表演由模型原生生成(原生对白语音就是**开口时段的时间依据**,也是
> 说话人对位的参照);§7D 对白估时闸门、speakers_le_3、audioref_bound 等全部照旧。
> **台词演法(2026-10-02,`modules/dialogue_direction.py`;仅「生成对白语音」开启或对白配音=后期配音时)**:对白语音只带一个情绪
>   标签逐句孤立合成,语气平、时长靠事后变速去贴镜长。对白定稿(`p6-dialogue-fit`)后由 `07-directing/dialogue-direction`
>   (`p6-dialogue-direction`,每集)逐句写**演法**存进 `shot_list.json` 的 `dialogue_lines[].delivery`:`direction`
>   (状态 + 怎么演 + 语速 / 音量 / 停顿,点出重音字、句尾怎么收)、`scene`(在哪、对谁说、刚发生了什么;转述不引整句话)、
>   `pace`(fast / medium / slow)。只走宿主 CLI:`python3 code/dialogue_direction.py plan|apply|set|clear|check --project <slug> --ep epNN`
>   ——`plan` 给逐句上下文(剧本情绪、画面、动作、上一句、镜长、各档秒数),`apply --file` 批量写入并由宿主按字数算
>   `target_s`、按本镜可用时长收口,同时把分镜表里缺的 `emotion` 按剧本补回;机检 `dialogue_direction_bound`。
>   台词之后再改,该句演法按台词指纹作废(机检 FAIL,重跑节点)。**合成**:带有效演法的句子,火山 Doubao-音频生成 1.0 走
>   「导演式提示词」(音色只取声纹卡一句话 + 演法 + 场景 + 目标时长,样本只取音色)并按目标时长出声;其余渠道只把演法
>   当语气指令(支持指令的才生效),场景与目标时长用不上。没写演法的句子照旧。用户可在分镜预览页「对白语音」面板
>   逐句试听、改演法 / 语速档 / 目标时长,保存后刷新对白语音重出该句。
> **对白语音库(2026-09-13,输出设置「生成对白语音」)**:开启时 `dub_group.py` 先惰性同步本组各镜的库(`assets/audio/voice/epNN/tts/`,
>   自然语速、同一套 casting/声纹卡/voiceprint 嗓音模板),首轮直接取库音频、只在贴合需要改语速时才重新合成(重出仍落 dub 目录不回写库);
>   关闭时行为不变(逐句自行合成)。
> **p7-dub(09-audio/voice-generation,每个 audio_plan=dialogue 的组,p7-video 交付后必派;2026-10-03 改版)**:
> ⓪ **去人声**=原生轨先过本机人声分离模型(`modules/audio_separation.py`,同后期页「去人声」,MDX-Net ONNX)
>   拆成 bed(音效 / 环境声 / 配乐)+ voice(模型原生人声);成片底床只用 bed,原生人声默认完全去掉
>   (`--keep-native-voice-db`,默认 -60);模型不可用(缺 onnxruntime / 下载失败)自动回落旧做法=原生轨在
>   TTS 时段压低 -26dB,manifest `vocal_removal.status=fallback_duck`、机检 `vocal_removal_ok` WARN;
> ① 台词事实源=`shot_list.json` 组内各镜 `dialogue_lines`(speaker/text,冻结版一字不改;
>   `dialogue_tail_from` 反打镜不重复挂);② **开口位置**=在 voice stem 上按自相关基频找有声段
>   (`modules/voice_activity.py`,与 dialogue_audible 同口径;`--detector silence` 退回 silencedetect),
>   再按**镜次时窗**对位:先用 meta `boundary_map`(无则按 shot_list 时长累计)把每句限定到它所在镜的时窗
>   ±`--pad`(默认 1 s)内,镜内再按台词顺序对位(区间多则合并、少则按台词字数比例拆);某镜窗内无有声段
>   → 整组退回全局顺序对位并记 `segment_notes`;自动检测不可靠时 `--detect-only` 目检/听审后
>   `--segments` 手工给定;③ 逐句 TTS 按 `casting.json` 该角色×形态条目(形态按 §8A「形态判定
>   唯一口径」:组 audio_refs 样本名 `<CHAR>_<variant>_voiceprint` → 声纹卡章节范围 → 唯一已登记
>   形态,可 `--variant` 覆盖;缺条目=先登记再
>   合成,dub_speaker_casting_bound),ComfyUI 渠道传 `--character/--variant` 自动选型、云渠道传
>   casting 的 voice;④ **贴合=起点优先**:每句 TTS 起点对齐该句开口起点;时长用语速 ±25% 重合成 + atempo
>   ±10% 微调尽量贴开口时长,但**只有撞到下一句开口起点 / clip 末尾才算 overflow**(manifest `segment.room_s`
>   = 可占用时长;没撞上但比开口长 / 短超 10% 只记 `loose_fit`,不 FAIL);**overflow 的句子上报**
>   (回派 dialogue-rewrite 改短→重配,或整组重生成),严禁硬塞、拉长画面或剪画面;⑤ 混轨=bed 底床
>   (回落时为压低后的原生轨)叠 TTS(电平对齐原生开口段),画面流 `-c:v copy` 封装回 `grpNNN.mp4`
>   (时长/fps/分辨率不变),原生轨首次替换前备份 `grpNNN.native_audio.wav`、bed 另存 `grpNNN.bed.wav`
>   (后期页「原声」轨单独播它,`<video>` 静音,配音轨播逐句 TTS,两轨不叠两遍),重跑以备份为源、
>   分离结果复用(幂等,`--resplit` 重做)。统一走 `code/dub_group.py`,产物 `assets/audio/voice/epNN/dub/grpNNN/`
>   (`dub_manifest.json`、`native_voice.wav`;`--dry-run` 另写 `dub_manifest.dryrun.json` 不覆盖正式清单),
>   meta.json 追加 `dialogue_voice` 段。
> **下游**:p7-lipsync(仅整体时移对齐兜底,不重驱口型)、p7-upscale、H3B 审看、p9-edit、
> p8-mix 一律取配音后 clip;p8-mix 不再另铺对白;**混音盖章含配音指纹**(`mix_basis.py sources` 每组 `dub_fp`,
> 重配音 / 改时段 / 改去人声后未重混 = `mix_basis_current` FAIL;当前采纳的后期版本建于配音之前 = 文件里没有配音,
> FAIL,先回滚到母本或重做该版本——`dub_group.py` 跑完也会把这类版本记 `post_versions_predate_dub` 并 WARN);
> audio-qa 听审音色与 voice.json 相符、开口/闭口与语音起止贴合,明显对不上=开缺陷单回派 p7-dub 重测时段(手工 segments)或整组重生成。
> **视频原声模式(默认)不派 p7-dub、`dub_group.py` 自动拒跑**,§8A 红线全额生效。
> **画外句不归 p7-dub(2026-10-03,声画分离,§8D)**:`placement=os|vo` 的句子不在组 clip 原生人声里(模型没让它开口),`dub_group.py`
> 对位 / 贴合 / 混轨一律跳过它们(manifest 记 `offscreen_lines_skipped: ["shNNN/lNN", …]`,`idx` 序号仍按全部有台词句计数不变),
> 由集级 p8-offscreen 出的画外对白轨承担;一组只有画外句 = 非对白组口径,不派 p7-dub。

> **§8D 声画分离(sound split,2026-10-03;项目「📤 输出设置 → 声画分离」`output.sound_split` ∈ 关(默认,存量项目缺键亦视为关)/ 仅剧本标记 / 自动;
> 规则细节 `docs/sound_split.md`;本节所有条款**仅当声画分离 ≠ 关时适用**,关闭 = 全部台词画内开口的存量口径、offscreen 系列机检报
> `skipped: sound_split off`)**:人物台词可以不在画内开口——**O.S.**(说话人在本场但不入画:隔门 / 电话另一端 / 出画后仍说 / 只拍听者)
> 与 **V.O.**(非本时空声源:内心独白 / 读信 / 回忆中的话 / 幻听传音)。一个字段解耦声与画:
> ① **契约**:shot_list `dialogue_lines[]` 每句 `placement ∈ on|os|vo`(缺省 on);os/vo 句必填 `heard_in`(听见的镜,**必须与本句所在镜同一
>   生成组**,缺省本镜),可填 `source_fx ∈ plain|phone|door|distance|inner|memory`(缺省 os→plain、vo→inner)、`offset_s ≥0`(缺省 0.4,
>   相对 heard_in 首镜起点)、`placement_reason {trigger, evidence}`、`placement_source ∈ script|directing|user`。组 `audio_plan` 四值
>   (§7D ①):dialogue(有 on 句)/ voice_over(无 on 句但有旁白挂点或 os/vo 句;旧名 narration_over)/ ambient_only。
> ② **触发白名单(条件式,不命中一律 on)**。**剧本层**(screenplay 写、dialogue-rewrite 保留括注;`placement_source=script`,下游不得改回画内):
>   只在声源**客观不在画内**时在说话人括注写 `(O.S.)` / `(V.O.)`——`S-phone` 电话 / 传音另一端、`S-door` 隔门隔墙 / 楼上楼下喊话、
>   `S-exit` 人已出画仍在说、`S-remote` 远处看不见的人喊话 → O.S.;`S-inner` 原著心理描写改成的台词、`S-letter` 读信 / 书信 / 卷轴内容、
>   `S-memory` 回忆里响起的话 / 幻听 / 托梦 → V.O.。写法 `- **名(CHAR-0001)**(O.S.):「…」 {emotion, pace}`(英文
>   `- **Name (CHAR-0001)** (O.S.): "…"`),`script_breakdown` 把它们留在 dialogue 条目并带 `placement`。剧本层**不做剪辑风格决策**。
>   **分镜层**(storyboard 提议、shot-planning 定稿写 placement;`placement_source=directing`;**仅 sound_split=auto**,script_only 不启用)
>   对本是画内的句子只在命中之一时改 os,并写 `placement_reason`:`D1` 反应镜承接——句长 ≥12 字且戏剧重点在听者(听者有 emotion 标注 /
>   performance trigger 挂在听者),前半 on 后半 os 压听者反应镜;`D2` 时间尺超限——dialogue_fit / time_budget 报超限且组内有反应镜 / 空镜可承载,
>   **不改台词文本**(解法位次:改短台词 > **转画外** > 调镜 / 拆组);`D3` 群戏第四人起的插话且该人非本镜视觉焦点(免拆组);`D4` 边走边说出画
>   后的句子(blocking route 在本镜内出画 / presence 转 remote);`D5` 场首定场镜且首句说话人不在镜内(组内声先入)。**硬保护**:说话人本人承担
>   本镜表演证据层(performance 节拍挂在他脸上)或情绪峰值句不得转画外;已冻结 shot_list 的存量集不动。用户在分镜预览页「对白语音」面板改的
>   `placement_source=user`、trigger `U`,改动走变更流程(标脏重跑 prompt / p8-offscreen / p8-mix)。
> ③ **生成侧**:os/vo 句一律后期合成——组 prompt **不写其 `{}`、不给该人挂 audio_ref、正文不提其名**(白模 hidden 规则不变),Shot 段写听者行为
>   (§7D ③);`speakers_le_3` / audioref_bound / nonspeech_group_prompt_ok / refs_all_referenced 只数画内说话人;performance_bound 对无 on 句的人物
>   免除 `{}` 规则,听者 trigger 可指向 os 句(触发词须在 Shot 段正文出现一次,缺=WARN)。
> ④ **合成与机检(宿主 CLI,Agent 只准调用)**:`python3 code/offscreen_lines.py plan|synth|check --project <slug> --ep epNN [--groups grpNNN…]
>   [--force] [--json]`——`plan` 逐句窗口 / 估时 / 问题;`synth` 按 casting 该角色×形态 TTS(同 §8C 口径,带 `delivery` 演法;对白语音库开着时
>   复用库文件)→ `source_fx` 声处理 → 实测时长 → 按 heard_in 窗口收口,产物 `assets/audio/voice/epNN/offscreen/{<shot>_lNN_<CHAR>.mp3, .fx.wav,
>   offscreen_manifest.json}`;`check` 机检:`placement_valid`(枚举 / heard_in 非空且同组 / 关闭模式下不得有 os/vo / script_only 下不得有
>   directing 来源)、`placement_speaker_is_cast`(os/vo 的 speaker 必须是本集 cast 的人物编号)、`placement_reason_valid`(directing 来源须带
>   白名单 trigger)、`placement_matches_source`(剧本标 os/vo 的句分镜不得改回 on;`check_dialogue_fit.py`)、`offscreen_fit`(实测或估时 ≤
>   窗口可用 ×0.9,窗口 = heard_in 镜总长 − 画内句估时 − 同窗旁白估时 − offset)、`post_voice_no_overlap`(同一窗口旁白与 os/vo 装不下 = FAIL,
>   shot-planning 挪旁白挂点或 heard_in)、`offscreen_not_in_prompt`、`offscreen_synced`(manifest 指纹 = 当前 shot_list 画外句集合)。
>   超窗 = 回派 dialogue-rewrite 精简或 shot-planning 改 heard_in,**严禁拉长画面、严禁压语速硬塞**。估时 / 对白适配(`check_dialogue_fit.py`
>   dialogue_fit_shot / dialogue_fit_group、时间尺 shot_time_budget_ok)只算画内句,os/vo 句不占说话人嘴时间、只占窗口。
> ⑤ **DAG**:`p8-offscreen`(09-audio/voice-generation,每集;`condition: offscreen_lines_present` = 声画分离 ≠ 关且本集 shot_list 有 os/vo 句;
>   依赖 p6-shots、p6-dialogue-fit、p6-dialogue-direction(实例化时)、p8-voiceprints;p8-mix 依赖它),只跑 CLI plan → synth → check,
>   **不得手摆音频、不得自写脚本拼轨**。混音第四路画外对白轨与 `offscreen_fingerprint` 见 §8B ⑤;后期配音模式 dub 跳过画外句见 §8C。
> ⑥ **字幕与界面**:os/vo 句照出对白字幕,前缀 `(画外)` / `(V.O.)`(非中文界面 `(O.S.)` / `(V.O.)`);后期页「配音」轨画外条目带 👻;
>   分镜预览页「对白语音」面板逐句可改 声源 / 效果 / 偏移(走 `/dialogue-direction` POST);H3A 分镜预览展示每句 placement 与 reason 供审看。
> ⑦ **与旁白开关正交**:旁白开关只管旁白者声线(narration.md → narration_anchors → narrator);人物 V.O. 归本节——vo 的 speaker 必须是本集
>   cast 的人物编号、文本须是人物口吻,**不得借人物 V.O. 伪装旁白绕开旁白关闭**(logic-qa 审叙述体);叙述性信息(时间地点 / 省略交代 / 全知评价)归
>   旁白,人物自己的话 / 心声 / 读的信 / 回忆里别人的话归人物 V.O.。四种开关组合都合法、无联动禁用;无声组核查三级回派见 §7D ①;旁白窗口
>   `window_s` 扣除画内句 + 同窗 os/vo 句;audio-mixing 不再按开关硬编码路数,按 `sources` 列出的轨道混(原生 + BGM + 旁白(开关开)+ 画外对白(有则列))。
> ⑧ **边界**:组边界 J-cut / L-cut 声桥 **二期已落地(2026-10-03,§9C 四期改版 `sound_bridge`,替代 `audio_lead_s`;`carry: line` 用本节的 os/vo 句跨切点,
>   offscreen_lines 窗口随之放宽:J 下组首镜画外句 offset_s 可为负 ≥ −s,L 前组末镜画外句窗口 end + s)**;组内原生跨镜声画分离见 ⑨(三期,只开放 J)。
> ⑨ **三期 原生先入 `native_lead`(2026-10-03;组内 J-cut 交给多镜头模型原生做,`modules/native_lead.py`;docs/sound_split.md「三期」)**:
>   **实验结论(fengshen3 ep07 grp008,Seedance 2.5,2026-10-03)**:J 型 1/1 通过(先入 1.075 s、不重说、不画出说话人、嗓音一致);L 型 0/2——模型把
>   台词**前置**并在说话人镜内收尾,不肯拖过切点。**故三期只开放 J**;L 需求继续走一期(整句转画外后期合成)/ 二期(底床延续)。模型倾向把起声点
>   往前推,提示词只写「从本镜起即进声」,不指望按秒卡点。
>   **契约**:画内句 `dialogue_lines[].native_lead {shot: 同组前一镜, s ∈ (0,1.0], reason {trigger N1|N2|N3|U, evidence}, source directing|user}`
>   ——这句**仍是画内句**(照写 `{}`、照挂 audio_ref、照数 speakers_le_3、估时照旧),只是说话人在前一镜就在画外开口、切过来后接着说完。先入文本 =
>   第一个可用句读前的分句(lead,≤ 全句 60% 字数),余句 rest。句读含逗号 / 顿号 / 分号、句末标点(`。！？` 直接认;英文 `. ! ?` 须后接空白,
>   省略号与 Mr. / Dr. 等缩写不算)与破折号(`—` / `--`);没有可用句读时按 s / 估时比例切,英文等按词计的句子取整到词边界、不切在词中间。自动建议只给
>   能在句读处切的句子。组 prompt 已有 `native_leads[]` 记录、且整句与 s 都未变时,宿主沿用记录里的先入 / 余句(切分规则改了也不漂移)。
>   **硬前提(机检 `native_lead_valid`,`native_lead.validate`,已接进 `check_generation_groups.py`)**:P1 sound_split=auto;P2 对白配音=视频原声;
>   P3 本组生效视频模型 = Seedance 2.5;P4 前一镜与本镜同组(本镜非组首镜;组边界先入走二期声桥);P5 前一镜说话人不在画内且无任何台词 / 画外句 /
>   旁白挂点;P6 本句是本镜第一句、说话人在本镜画内;P7 前镜 ≥0.6 s,s = min(前镜时长, 1.0, 估时×40%);P8 先入文本不含 blocking performance 触发词。
>   **触发白名单(仅 auto;shot-planning 自动标,写 reason;不命中一律不加)**:`N1` 插入镜 / 主观镜起声(前镜无人物)、`N2` 听者先行(前镜只有听者)、
>   `N3` 定场起声(前镜是组首定场 / 远景);`U` 用户在「对白语音」面板手标。
>   **宿主 CLI(Agent 只准调用)** `python3 code/sync_native_leads.py plan|set|clear|apply|check|sync|audible --project <slug> --ep epNN [--groups grp…] [--write]`:
>   `plan` 列已标 + 自动建议;`apply` 把建议写进 shot_list(source=directing);`sync --write` 把 native_lead 写进组 prompt 两句**固定标记句**——前一镜段末
>   「【原生先入】本镜起即由<说话人>在画外开口:{<先入>}——说话人不在画内,画面不出现任何多出的人物,话未说完即切到下一镜。」,本镜 `{全句}`→`{余句}`
>   (prompt 工位已按句读拆成 {先入}{余句} 的只摘掉 {先入})+ 段末「【原生先入】本镜开场时<说话人>正说到一半,上一镜画外已说出的「…」不再重说,接着说完。」
>   (非中文界面 `Native lead:` 英文句);幂等、可清理(组 prompt 记 `native_leads[]` 还原信息,原 prompt 首次备份 prompt_backups/)。**prompt 工位不手写
>   这两句、不自行拆句、不得把全句写在前镜**。机检 `native_lead_bound`(p7-prompt 验收项):两句都在、余句在、全句 / 先入文本不再出现在本镜 `{}`。
>   **出片后** `audible`:组 clip 人声起点落在前一镜窗口(先入 ≥0.3 s)= PASS,否则 WARN「先入未生效」——画面仍成立,**不阻断、不开缺陷单,QA 记录**;
>   `check_dialogue_audible` 对带 native_lead 的镜把窗口向前并入前一镜。白模 hidden 机检:标记句含「不在画内」属否定句,豁免。
>   **分工**:同组内切点 J → 本节原生;L 或说话人全程不入画 → 一期画外句后期合成(D1 后半句压听者仍是一期);组边界 → 二期声桥。
>   **界面**:分镜预览「对白语音」面板每句「原生先入」勾选(U);分镜页 🎧 先入 角标;H3A 预览可见。

| Agent | 工作指令(要点) | 输入 | 输出 | 校验 |
|---|---|---|---|---|
| sound-effect(先于 p7-prompt) | 音效 cue 设计:按事件点位写逐镜音频描述(打斗/门/脚步…;语言随界面语言,2026-08-24) | shot_list、blocking | `assets/audio/sfx/epNN/audio_cues.json` | 机检:关键动作 cue 覆盖率 ≥90%;无音乐字样 |
| ambience(先于 p7-prompt) | 环境声 cue:逐场景描述(语言随界面语言,2026-08-24),同场景跨组一字不差 | scene、environment、generation_groups | `assets/audio/ambience/epNN/ambience_cues.json` | 机检:每场景有 cue;跨组文本一致 |
| voice-generation(样本随 Phase 3 人物设定完成;集级 p8-voiceprints 只查漏补缺,先于 p7-video) | **每个有台词角色×年龄形态出 voiceprint 样本**(**3–5s** 平静中性内容纯人声干声——≤5s/段是方舟 audio_ref 总时长 15.2s 硬限的配额(3 段满配 ≤15s,§8A 2026-07-20 实证),按 voice.json 声纹选型,**人物设定阶段即完成**;新角色/新形态入库时随人物设定补出)——**仅作组生成 reference_audio 嗓音特点锚(逐角色挂锚,§8A 2026-07-20),严禁进成片对白**(§8A 红线);~~组级台词干声轨 lines/grpNNN_dialogue.mp3~~ **废止(2026-07-20)**;**合成前必查项目级选角注册表 `assets/audio/voice/casting.json`**(角色×形态→tts_model+tts_voice,全片唯一事实源;缺条目=先登记再合成,variant 必填,复用须 waiver 且**同组说话人不得共用音色**,§8A)并维护之;ComfyUI 渠道调用 `genmedia tts --character <CHAR-ID> [--variant ...]` 自动选型、禁止手填 `--voice`,casting 记录自动选中的 TimbreModel 文件;集级派单时核对本集说话角色样本覆盖 100%,缺则补;**旁白声线卡(2026-09-01,仅「📤 输出设置」旁白开关开启)**:项目级另出旁白声线卡 `assets/audio/voice/narrator.json` + 冻结样本 `refs/NARRATOR_voiceprint.mp3`——按项目基调(brief.md/题材)设计旁白声线描述,描述定制渠道(seed-audio-1.0)按描述直接合成,音色列表渠道按描述从渠道音色库自动选一个合适参考音色(性别硬过滤+气质就近,选型理由入卡,不得与任何角色 tts_voice 相同),genmedia 此后自动按卡固定旁白声线、**不随 TTS 设置变**(人物预览页「🎙 旁白」条目展示/试听;重定卡=受控变更) | **casting.json**、voice.json(含 age_variants)、generation_groups(集级查漏用)、brief.md(旁白声线设计) | 项目级 `assets/audio/voice/refs/<CHAR>[_<variant>]_voiceprint.mp3` + `refs/manifest.json`(角色×形态↔样本↔casting 条目)+ 更新 `voice/casting.json` + 旁白声线卡 `voice/narrator.json` 与 `refs/NARRATOR_voiceprint.mp3`(旁白开关开启时) | 机检:**voiceprint_coverage_main_100**:本集说话角色(×出场形态)样本覆盖 100%(龙套 tier=minor 可在 manifest 标记、由 prompt 文字声线描述代替);**sample_duration_3_5s**:样本时长 ∈[3,5]s、纯人声(**超 5s=FAIL:两段配对即撞方舟 15.2s 总时长硬限,§8A**);**casting_bound:每段样本的(角色,variant,tts_model,tts_voice)与 casting.json 条目一致,缺条目即 FAIL**;**voice_collision:同 tts_voice 分给两个有台词角色而无 collision_waiver 登记、或同组说话人共用音色即 FAIL**;QA:audio-qa 抽检样本与 voice.json 相符(音色/语速/年龄感) |
| narrator(先于 p7-video) | **仅「📤 输出设置」旁白开关开启时派发(新建项目默认关、存量项目缺省=开;关=全片无旁白,§7D)**;旁白配音(**声线唯一事实源=旁白声线卡 `assets/audio/voice/narrator.json` + 冻结样本 `refs/NARRATOR_voiceprint.mp3`,由 voice-generation 设计冻结、genmedia 自动按卡固定声线,不随「生成模型」页 TTS 设置变,合成一律不传 --voice(2026-09-01);渠道与卡不一致的告警=停手上报回派 voice-generation 重定卡;无卡(存量项目)提醒补卡后按旧口径:云渠道用渠道「默认音色」、seed-audio-1.0 用 --instructions 声线描述(首段验收后冻结样本自动挂锚)、ComfyUI 结合 instructions 从 TimbreModel narrator 候选自动选型**;后期轨,**在 p7-video 前合成并逐条实测时长,供 §7D 旁白适配检查**;超窗只上报回派 narration 改稿,不自行删句);**交付前跑 `code/check_narration_sync.py --stamp` 把当前 narration_anchors 指纹盖进 manifest(§8B)** | narration.md、shot_list.narration_anchors | `assets/audio/narration/epNN/`(逐条音频 + manifest:挂点/实测时长/**anchor_sync 指纹**) | 机检:语速在设定区间;**narration_fit:逐条实测时长 ≤ 挂点窗口×0.9、不与窗口内对白重叠(§7D ②)**;**narration_anchor_sync:逐段挂点组=shot_list 定稿、manifest 指纹与当前 narration_anchors 一致(§8B)**;QA:audio-qa |
| music | 配乐:按 color_script 情绪曲线**在需要烘托的位置**选/生成 BGM(开场定调/情绪转折/高潮/收束;对白密集与日常过渡段默认留白,**不从头铺到尾**),标注入出点(后期轨);**选曲顺序(2026-09-27;两层库 + 配额 2026-10-07):用户音乐 `refs/music/` → 项目音乐库(`code/music_library.py list/search/theme`):主题曲(`theme_id` 非空)按配额用 `use` 原样复用、要动机但原曲不贴的用 `variant` 看基曲后 `genmedia music` 出主题变奏(cue 写 `variant_of`)、一次性 cue 不跨集 → 没有合适动机的新生成;主题表为空时先把贯穿全季的动机 `theme --add` + `annotate --theme` 提名;cue sheet 写完后 `music_library.py sync --ep epNN --write` 把本集新增曲目入库并登记使用记录** | pacing、color_script、项目音乐库 `assets/audio/library/music/` | `assets/audio/bgm/epNN/` + 音乐库条目 | 机检:BGM 覆盖率 30%–60%(越界须 notes 说明);**music_library_synced(`code/music_library.py check`:本集曲目已入库、使用记录与 cue sheet 一致、库里先于本集已有别集曲目时 cue sheet 带 `music_library_report` 且复用 / 变奏 / 新生成的 cue 都给了 reason;复用配额:原样复用 ≤40% 配乐点、新生成 + 变奏 ≥30%、同曲同集 ≤1 次、一曲 ≤3 集、只复用主题曲、复用 cue 时长 ≥曲目 60%、强度差 ≤0.25)**;QA:audio-qa 审情绪匹配与留白合理性;copyright 审版权(`license.source: library` 的曲目按其 `original` 原始授权链核验) |
| voice-generation(p8-offscreen,每集,2026-10-03;**仅项目「声画分离」≠ 关且本集 shot_list 有 `placement=os / vo` 句时派发**,先于 p8-mix) | **画外对白轨(§8D)**:只跑宿主 CLI `python3 code/offscreen_lines.py plan → synth → check --project <slug> --ep epNN`——按 casting 该角色×形态 TTS 逐句合成画外 / V.O. 句(同 §8C 口径,带 `delivery` 演法;对白语音库开着时复用库文件)→ `source_fx` 声处理(电话 / 隔门 / 远处 / 内心 / 回忆)→ 实测时长 → 按 `heard_in` 窗口收口;超窗上报回派 dialogue-rewrite 精简或 shot-planning 改 heard_in,**不得手摆音频、不拉长画面、不压语速硬塞**;视频原声模式同样派发(画外无嘴,§8A 红线不适用) | shot_list(dialogue_lines placement/heard_in/source_fx/offset_s/delivery)、casting.json、voiceprint 样本、对白语音库(若开) | `assets/audio/voice/epNN/offscreen/{<shot>_lNN_<CHAR>.mp3, .fx.wav, offscreen_manifest.json}` | 机检:placement_valid、placement_speaker_is_cast、placement_reason_valid、**offscreen_fit(实测 ≤ 窗口可用 ×0.9)**、post_voice_no_overlap、dub_speaker_casting_bound(缺 casting 条目 = FAIL)、**offscreen_synced(manifest 指纹 = 当前 shot_list 画外句集合)**;QA:audio-qa 听审音色与 voice.json 相符、声处理与声源位置相符 |
| audio-mixing(依赖全组 p7-video) | 三路混音:组 clip 原生轨(按组序拼接+接缝淡化)+ BGM + 旁白,响度对齐;**第四路画外对白轨(2026-10-03,§8B ⑤ / §8D):按 `mix_basis.py sources` 顶层 `offscreen_lines[]` 的绝对时刻 `t0` 逐句铺,电平对齐相邻原生对白、BGM ducking 同对白;sources 报 manifest 过期 = 停手回派 p8-offscreen**;**声桥(2026-10-03,§9C 四期改版):`sources` 之后、铺轨之前必跑 `python3 code/sound_bridge.py build --project <slug> --ep epNN`,按 `boundaries[].sound_bridge` J/L × bed/line 摆位,本组原生轨一律从 `cum_start_s` 同步起、严禁整轨提前**;缺陷贴片嵌入;**铺旁白前必跑 `code/check_narration_sync.py`,指纹失配=停手上报(§8B),旁白摆位逐条按当前 shot_list.narration_anchors,严禁按场景人工连续铺排**;**原生轨取源按后期页当前采纳版本(§8B ④,2026-09-23):只准 `code/mix_basis.py sources` 列出的每组 `src` 与 `cum_start_s`,交付前 `code/mix_basis.py stamp --task-id` 盖章写 `epNN.mix.json`** | 组 clips+meta(采纳的后期版本优先)、post_plan 指针(经 mix_basis)、bgm、narration(**manifest 含 anchor_sync**)、画外对白 manifest(经 mix_basis `offscreen_lines[]`)、声桥底床 `edit/epNN/sound_bridges/`(经 `code/sound_bridge.py build`)、patches | `assets/audio/final/epNN.wav` + `epNN.mix.json` | 机检:**narration_anchor_sync(铺轨前置,§8B)**;**mix_basis_current(盖章 = 当前采纳指针 + 边界指纹(含声桥)+ 配音指纹 + 画外对白指纹 + 声桥构建指纹,§8B ④⑤)、sound_bridge_built**;响度 -14 LUFS ±1(平台标准)、真峰值 ≤-1dBTP、无削波。QA:audio-qa 终审 |

> **§8B 旁白挂点同步(narration anchor sync,2026-07-17;前科 DEF-ep05-audio-0005)**:旁白挂点的
> **唯一事实源是 `directing/epNN/shot_list.json` 的 `narration_anchors`**;narrator 的 manifest
> (`narration_track.json`)只是它的下游快照——两者一旦脱钩,混音会按旧挂点/旧组号铺轨,成片
> 音频总时长看似对齐、逐条旁白却全部错位(ep05 实际发生:shot_list 挂点改版后,混音仍读旧
> narration_track,把 N-03 起人工连续铺排、后段保留旧组号)。防线三条,机检统一为
> `narration_anchor_sync`(`code/check_narration_sync.py`):
> ① **产出侧盖章**:narrator 交付 manifest 前跑 `--stamp --task-id <id>`,把当前
>   `narration_anchors` 规范化 JSON 的 sha256 指纹写入 `anchor_sync` 块(逐段挂点组/编号/窗口
>   核对全过才盖得上),再 vc register 登记;**无指纹的旁白轨一律视为过期产物**。逐段 anchor
>   必须含可机读的 `grpNNN` 引用且与定稿 `anchor_group` 一致——只写场景名的自由文本挂点不可
>   用于铺轨,机检直接 FAIL。
> ② **消费侧重验**:audio-mixing 铺轨前、10-editing/edit 封装前**必跑只检模式**;指纹失配说明
>   shot_list 已改版,**停手上报 orchestrator 回派 narrator 重签(挂点未变仅需 --stamp 重盖+
>   窗口重验)或重合成,严禁按旧轨继续**。混音脚本的旁白摆位必须逐条取自「当前 shot_list 挂点
>   × manifest 实测时长」,不得内嵌手抄的挂点表。
> ③ **变更即失效**:shot_list 冻结后凡走变更流程产生新版本且触及 `narration_anchors` 或
>   `generation_groups`,orchestrator 必须将本集 p8-narrator(重签/重合成)、p8-mix、p9-edit
>   标脏重跑(§7 缺陷路由同款「只重跑受影响链路」);指纹机制保证即使漏标,下游开工自检也会
>   拦住。
> ④ **混音基准 = 后期采纳版本(2026-09-23,机检 `mix_basis_current`,`code/mix_basis.py`)**:以前 p8-mix 只读
>   v0 母本,后期页采纳的删段 / 慢动作 / 插黑定格只能在出成片时把混好的整条轨按 timemap 硬切——BGM 在剪点
>   跳拍、跨剪点旁白被腰斩、慢动作把音乐一起拉慢。现改为**混音读各组当前采纳版本**:开混前
>   `mix_basis.py sources` 给出每组取源文件(`assets/post/epNN/<grp>/v{n}.mp4`,未采纳的组取母本)、实测时长、
>   剪后起点 `cum_start_s` 与相对母本的 `time_ops`;交付前 `mix_basis.py stamp --task-id` 把基准指纹(各组本地
>   time_ops,与 timeline 是否存在无关)、版本号、wav 指纹盖进 `assets/audio/final/epNN.mix.json`。消费侧
>   (`post_apply.py check` 的 post_ok、`finalize_episode.py` 的 timemap 装载)比对清单与台账:**一致 → final_audio /
>   subtitles 本身已是后期基准,post_versions 层不再重映射(组边界垫片层照旧)**;版本号变而时轴未变 → WARN;
>   **过期且混音带后期时轴 → FAIL,H3P 拒签、finalize 拒封装,须重跑 p8-mix 或在后期页回滚采纳**;无清单 /
>   纯 v0 盖章 → 旧口径 timemap 重映射兜底并 WARN。**组边界层也进混音基准(2026-09-24,过场设计;前科 fengshen3 ep06 字卡处
>   BGM 断 2.5 s)**:shot_list `transition_in` 的定格 / 黑场停留 / 插入段(字卡、定场空镜、时光流转、桥接)在组边界插入时长,
>   `mix_basis.py sources` 按帧量化直接给出 `boundaries[]`(from/to/占时/原生轨留白策略)且各组 `cum_start_s` 已含前面的边界层——
>   audio-mixing **把 BGM / 旁白铺在带过场的最终时间线上**(跨越插入段的 cue 连续播、不切),原生轨在边界处按 `boundaries[].audio`
>   留白(mute 静音 / sustain 延续前段房间声);**声桥边界(§9C 四期改版,2026-10-03)**:`boundaries[]` 也列出 total_s=0 但带 `sound_bridge {kind, s, carry, file, status}` 的边界,
>   audio-mixing 铺轨前先跑 `code/sound_bridge.py build` 出底床片段,再按 J/L × bed/line 四种摆位铺(J 不得把本组原生轨提前——那是旧 audio_lead_s 的口型错位来源);
>   stamp 把边界指纹(from/to/占时 ms + 声桥 kind/s/carry,与 `transitions_render.json#timemap` 同口径)与 sound_bridge 构建指纹一并盖章,
>   wav 总长 = Σ组 + Σ边界(声桥不占时)。finalize:正片边界层指纹 = 盖章指纹 → **外挂声轨不再套边界层重映射**(字幕仍按全表平移);
>   边界层改了(改过场后没重混)→ `mix_basis_current` FAIL、finalize 拒封装;旧清单无边界层而当前有字卡/定场插入 → FAIL 须重跑 p8-mix
>   (仅定格/黑场 → WARN 旧口径切开可接受);混音含边界层而正片没经 render_transitions → FAIL。混音按后期基准时 `cut_v1`(母本组序)与 final_audio 相差
>   delta_s 属预期,edit 不得裁切 / 变速硬对,`assemble --cut cut_v1` 直接拒绝。采纳变更不自动回派 p8-mix
>   (用户裁定 2026-09-23),靠机检拦住。
> ⑤ **画外对白轨也进混音基准(2026-10-03,声画分离,§8D;仅声画分离 ≠ 关且本集有 os/vo 句时)**:`mix_basis.py sources` 顶层另给
>   `offscreen_lines[]`(逐句 `t0` 绝对时刻 / `duration_s` / `file` / `gain_db` / speaker / placement / source_fx,**t0 已含组
>   `cum_start_s`、组边界层与该组 `time_ops` 换算**,取自 `assets/audio/voice/epNN/offscreen/offscreen_manifest.json`)
>   与 `offscreen_fingerprint`;audio-mixing 把它作为**第四路「画外对白」轨**逐句按 `t0` 铺(电平对齐相邻原生对白,BGM 对它 ducking 同对白;
>   与旁白同窗互斥已由 `post_voice_no_overlap` 机检在 H3A 前保证),**视频原声模式同样混入**(§8A 红线只约束画内口型);stamp 把
>   `offscreen_fingerprint` 盖进 mix.json;画外句新增 / 改位 / 重合成后未重混 = `mix_basis_current` FAIL(detail「画外对白轨已变…须重跑 p8-mix」)。
>   `sources` 报 manifest 过期(指纹 ≠ 当前 shot_list 画外句集合)= 停手回派 p8-offscreen 重合成,不得按旧轨铺。
> ※ 旁白开关(`output.narration_enabled`)关闭的项目本节 ①–④ 的旁白部分不适用:无旁白轨可同步,
>   `check_narration_sync.py` 自动报 `skipped: narration off` 并 PASS(§7D);⑤ 画外对白轨与旁白开关正交,照常生效。

**G8 闸门**:final_audio 通过 audio-qa(含:**narration_anchor_sync 通过(§8B)**、跨组音色一致**且与 casting.json 选角一致(跨集维度)**、关键动作音效实际出声率 ≥90%、原生轨无 BGM 违禁)。

### Phase 9 — 剪辑合成(每集,依赖 G7+G8)

| Agent | 工作指令(要点) | 输入 | 输出 | 校验 |
|---|---|---|---|---|
| edit | 按 generation_groups 组序粗剪(组 clip 为剪辑单元,组内对位用 meta 切变边界)→ 按 pacing 精剪(裁切、变速);**剪辑期发现局部穿帮(服饰/道具/元素级)开 `repair_mode: v2v_edit` 缺陷单**(附时间窗+对照证据+修改指令草稿),由 video-generation 走 V2V 定向修改低成本修复(§9),不整组重 roll;**封装前重验 narration_anchor_sync(§8B ②)——final_audio 所据旁白轨与当前 shot_list 挂点失配即停手上报,不封装**;**终版封装(G9)接入片头后,正片 0 秒基准上的声轨与字幕都要整体后移一个片头实测时长——只准走宿主 CLI `code/finalize_episode.py assemble`(拼接时声轨随正片段一起进 concat,偏移天然产生)+ `shift`(产成片基准字幕 `subtitles_final.srt`)+ `check`(§9B),禁止手算 -itsoffset/adelay,烧录/发布一律用 final 版,严禁正片基准 SRT/声轨直接配 final.mp4(2026-07-18 前科:thedoor ep01–06 发布包字幕整体偏早一个片头时长)** | 组 clips+meta、final_audio、pacing | `edit/epNN/timeline.json` + `cut_v1.mp4` | 机检:**narration_anchor_sync(封装前置,§8B)**;成片时长 = 预算 ±5%;无黑帧/跳帧;fps 统一 24;**intro_offset_ok(终版封装时,`finalize_episode.py check`):成片时长 = Σ各段实测;字幕逐条 = 正片基准 + intro 实测(±200ms);成片声轨 vs final_audio 互相关滞后 = intro 实测(±80ms)**。评分 edit_v1 |
| transition | **只按 shot_list `transition_in` 实施组间转场,只准宿主 CLI `code/render_transitions.py` plan → build → render → check(§9C,2026-08-28;2026-09-24 增 build:字卡 / 定场空镜 / 时光流转插入段与叠字幕按指纹渲染到 `edit/epNN/transitions/<B-id>/`,render 内自动调用;桥接 clip 缺失 = FAIL 上报)**:cut_v1 → cut_v2,pad 补偿(两侧各克隆半个转场时长的定格帧再 xfade,成片总长 ±1 帧不变,声轨流拷贝);硬切为默认;导演意图未进 shot_list 的转场不得自加,走变更流程回派 shot-planning;**节奏垫片(2026-09-17)**:`transition_in.hold_s / freeze_s / hold_audio` 在组边界插入定格 + 黑场,成片按 Σ垫片变长,台账 `timemap.ops` 供 finalize 平移声轨/字幕(§9B) | shot_list、cut_v1、timeline | `edit/epNN/cut_v2.mp4`、timeline `transitions[]`、`edit/epNN/transitions_render.json`(含黑帧白名单、pads、timemap) | 机检 **transition_render_ok**(覆盖全部组边界、非硬切与 shot_list 一致、时长不变 / 有垫片时 = 源 + Σ垫片、声轨完整、抽帧核对含黑场与定格);QA:visual-qa 抽检转场突兀度 |
| subtitle | 对白/旁白字幕(时轴对齐,**正片 0 秒基准,不含片头**;成片基准版由 edit 终版封装时用 `finalize_episode.py shift` 平移生成);**画外句(2026-10-03,§8D,仅声画分离 ≠ 关):`placement=os / vo` 的句照出对白字幕,时轴按画外对白轨实际落点(`offscreen_manifest.json`),文本前缀 `(画外)` / `(V.O.)`(非中文界面 `(O.S.)` / `(V.O.)`),不受旁白开关影响**;**烧录样式权威:小字号贴底、最小化遮挡**(字高 ≤4% 画面高、底部居中、下边距 2%–4%、≤2 行、白字黑描边禁大面积底板) | final_audio、剧本文本 | `epNN/subtitles.srt` | 机检:时轴偏差 <200ms、错别字检查、每行字数 ≤ 平台上限、烧录样式合规(subtitle_style_ok) |
| caption | 花字设计(schema v3:用途类型取 `modules/caption_catalog.json` 目录 + 字号档 tier,含模版、动画、配套音效;**仅花字开关开启时派发,策略 auto/manual 见 §9A**)+ 逐组烧录(caption-render 工单,只准宿主 CLI) | shot_list、dictionary、timeline、`data/fonts\|sfx/manifest.json`、用户字体 `refs/fonts/`(§2 规则 9,优先) | `epNN/captions.json` + `assets/clips_caption/epNN/` | 机检:术语与 dictionary 100% 一致 + `code/check_captions.py` design/render 段(schema v3/双写对账/入出点=语音逐字起止/资产命中/副本齐备且规格不变) |
| grade-planner(`p9-grade-plan`,每集,2026-09-17;**仅本集 shot_list 有 `narrative_block` 时派发——无叙事块不派发、H3P 不 HOLD**) | **叙事块调色规划(§9D)**:把色彩脚本(`flashback_variant`、逐拍 `flashback_note` 等)与剧本调色约定写给闪回 / 梦境 / 想象段的调色意图,翻成 `block` 作用域的 ffmpeg 类调色处方(`basic`/`scene_palette`/`soften`/`atmos`/`lut`);**只准宿主 CLI**:`post_apply.py blocks` 读叙事块 → `propose --block … --by 10-editing/grade-planner` 开处方(幂等)→ `apply`(同块处方一次串链)出片 → `blocks --stats` 核明度台阶;**出到「已出片」为止,不采纳**(采纳归用户 H3P);找不到调色意图的块跳过并上报,不自拟风格;不自写 ffmpeg、不直接改台账 | shot_list(narrative_block)、color_script.json、screenplay 调色约定、post_plan.json | `edit/epNN/post_plan.json#recipes[]`(`created_by=10-editing/grade-planner`)、`assets/post/epNN/<grp>/v{n}.mp4` | 机检 **grade_plan_proposed**(`post_apply.py blocks --verify --by 10-editing/grade-planner`:本工位处方全部已出片、块内有母本的组都出过版本;未开处方 = PASS) |
| post-finishing(按处方派发;`p9-post` 出成片,2026-09-11) | **执行「🎚️ 后期处理」页(/preview/post)台账 `edit/epNN/post_plan.json` 的后期处方(§9D)**:agent 类(超分/局部重绘/插帧/慢动作/重打光/生成特效)逐组在**当前版本**上出片写 `assets/post/epNN/<grp>/`,`post_apply.py register` 登记版本(**agent 处方可以改时长,2026-09-23**:慢动作走宿主 `post_apply.py slowmo` 变速拼接,变长量登记为版本 `time_ops`;其他做法改了时长须 `register --time-ops`,否则按整段等比记 `retime_auto`),用户 A|B 后采纳;ffmpeg 类(基础校正/LUT/场次色板/参考帧匹配/氛围光感/去闪烁/遮标/叠加素材/水印)由宿主直出不派 agent;记录类(字幕样式/花字/转场/环境声/BGM 段落/电平/混音目标)只记台账由对应工位落地;出成片只准 `code/post_apply.py finalize` | post_plan.json、组当前版本、参考帧/蒙版/素材、组 prompt | `assets/post/epNN/<grp>/v{n}.mp4`、`edit/epNN/cut_post*.mp4`、`final.mp4`、`post_check.json` | 机检 **post_ok**(已采纳产物齐全指纹一致、无派单中、同场相邻组色差、音效点位落地、转场与 shot_list 一致)+ intro_offset_ok + transition_render_ok;人工点 H3P |
| title | 片头/片尾(含下集预告位);**下集预告默认不配旁白**——钩子文案以字卡/花字呈现,声轨仅画面原声+BGM,需配音须工单显式指定(2026-07-10) | style、hooks、episode_plan | `epNN/intro_outro/` | 机检:预告无旁白轨(工单显式要求除外,teaser_no_narration);QA:art-director 会签 |
| thumbnail | 封面(每平台画幅各一,A/B 两版);**先盘点 refs/thumbnail/ 用户封面参考,优先借鉴其构图/版式/文字风格并落痕迹**(§2 规则 7) | 本集高光帧、style、seo 关键词、refs/thumbnail/ | `epNN/thumbnail_*.png` | 机检:画幅/安全区合规;QA:人工挑选 |

**G9 闸门 + H4**:第 1 集成片用户全片审看签字;后续集按抽检放行。**总装产物命名固定**:成片必须落盘为 `edit/epNN/final.mp4`(或含 `final` 的变体名,如 `epNN_final.mp4`)、成片基准字幕为 `edit/epNN/subtitles_final.srt`——Web 成片发布页与 platform-adapter 均按 `final` 名索引,orchestrator 开总装工单时 outputs 必须写此规范名,严禁 `master.mp4` 等别名(前科 2026-07-18:tothemoon p9-master-ep01 产出 master.mp4,成片发布页索引不到 ep01 成片)。

> **§9B 片头接入的时间轴平移(2026-08-26 增,归 `10-editing/edit`,总装工单必写)**
>
> - **问题**:片头(intro)接在正片之前后,正片 0 秒基准上的一切都要整体后移一个片头时长——外挂声轨 `assets/audio/final/epNN.wav` 与字幕 `subtitles.srt`/`.ass` 都是正片基准,直接配 `final.mp4` 就整体偏早。能力弱的模型常忘掉这一步、或只挪字幕不挪声轨(2026-07-18 thedoor 前科),所以**不再靠模型手算**。
> - **唯一工序**:宿主 CLI `code/finalize_episode.py`——`assemble`(intro + 正片画面 + final_audio + outro + teaser 一次 concat 成 `final.mp4`,声轨随正片段拼接、偏移天然正确;片头无音轨自动补静音,画面短于声轨用末帧补齐,**严禁 `-shortest`**,分辨率/fps 归一到正片口径)→ 自动 `shift`(字幕整体 +intro 实测时长,产 `subtitles_final.srt`/`.ass`;无片头 = 原样拷贝)→ 自动 `check`。成片由别的路径产出(花字版、外部返修)时至少 `shift` + `check` 必跑。**禁止 Agent 自写 concat 后再 `-itsoffset`/`adelay` 手算声轨偏移**;禁止用 `placement.json` 声明时长代替 `ffprobe` 实测(不一致以实测为准并上报 title)。
> - **机检 `intro_offset_ok`**(`finalize_episode.py check --project <slug> --ep epNN`,封装后、发布前必跑,FAIL 即不交付/不烧录/不发布;不带 `--cut` 时正片与 `render_captions.py` 同口径自动解析——台账 `final_layout.json` 记录的正片优先,台账过期时取后期拼片 `cut_post_v2`/`cut_post`,否则最新 `cut_v*`,后期出片的集无需手传 `--cut`):`final_duration_layout` 成片时长 = Σ各段实测(±0.25s);`subtitles_final_present` 有 subtitles.srt 就必须有 subtitles_final.srt;`subtitle_offset_all_cues` 逐条 cue = 正片基准 + intro 实测(±200ms,条数一致;`.ass` 同);`audio_offset_measured` 成片声轨 vs final_audio 互相关实测滞后 = intro 实测(±80ms,首/中/尾三窗一致 = 无累计漂移);`placement_declared_match` 声明 vs 实测(WARN)。台账 `edit/epNN/final_layout.json`(`cut_offset_s` = 片头偏移,各段起点/实测时长,check 结果)。
> - **正片时长编辑与时间映射表 timemap(2026-09-17 增)**:后期页的「插黑 / 定格」「删段」与组间黑场停留(§9C 节奏垫片)会**改变正片时长**,外挂声轨/字幕的正片 0 秒基准随之失效。宿主把这类编辑记成确定性映射表(`modules/timemap.py`,一条 op = 源区间 `[src_t0,src_t1)` → `out_len` 秒输出):`post_apply.py sync-timeline` 写 `edit/epNN/timemap.json`(各组后期版本的组内插黑/定格/删段,原粗剪基准);`render_transitions.py render` 把组边界垫片写进 `transitions_render.json#timemap`(其 src_cut 基准)。`finalize_episode.py` 在正片为转场产物或后期拼片时把两层复合成一张总表:外挂声轨按表重映射为 `edit/epNN/final_audio_timemapped.wav`(黑场声音按 `hold_audio`:sustain 循环前一秒 / fade 两侧 150ms 淡化 / mute 静音)再进 concat,字幕逐条按表平移再 +片头;`subtitle_offset_all_cues` / `audio_offset_measured` 按表对位(期望滞后仍 = 片头)。**禁止 Agent 手算偏移或自写 adelay**;无表时行为与以前完全一致。**混音基准(2026-09-23,§8B ④)**:`assets/audio/final/epNN.mix.json` 盖章与当前采纳指针一致时,post_versions 层对声轨 / 字幕**不再套用**(混音与字幕本身已按后期版本出),只剩组边界垫片层——**字幕仍是原粗剪基准时**(未减后期删段)声明 `edit/epNN/subtitles.basis.json` basis=original(`finalize_episode.py shift|assemble --subs-basis original`),字幕照套 post_versions 层、声轨不变;未声明而字幕末条超出正片 >0.5s 时 shift/assemble 直接报 `subtitle_basis` FAIL 并提示该参数(2026-10-09,issue #114;以前静默原样拷贝);无混音盖章而字幕已按后期版本出时声明 post;清单过期且混音带后期时轴 = FAIL 须重跑 p8-mix;无清单 = 旧口径全表重映射。**组边界层(2026-09-24)**:混音盖章的边界指纹与正片 `transitions_render.json#timemap` 一致时,边界层对**声轨**也不再套用(BGM 跨字卡/定场连续),只对字幕平移;不一致 = FAIL 重混。
> - **段序与开关**:默认 intro → cut → outro → teaser;`settings.json#packaging` 禁用的段与缺失文件自动跳过,片头禁用时偏移 = 0,字幕原样拷贝。av(音频锁定)插件项目要求母带零重编码,与片头接入互斥(CLI 拒绝 assemble)。
> - **下游**:platform-adapter 打包前重跑 `check`(只读),字幕只取 `subtitles_final.*`;烧录字幕(**仅当** `output.subtitle_burn_in` 开启)只准走宿主 CLI `code/burn_subtitles.py burn`(2026-10-09,issue #133:PIL 字幕带 + overlay,不依赖 ffmpeg libass;只烧 `subtitles_final.*`,附加语言 `--lang <code>` 读 `subtitles_final.<lang>.srt`;产成片副本 `final_sub[.<lang>].mp4`,干净版 final.mp4 不动、音轨流拷贝;内置机检 `subtitle_style_ok`:字高 ≤4%、下边距 2–4%、≤2 行、字幕区 ≤12%、时长逐帧一致、首句抽帧;台账 `edit/epNN/subtitles_burn.json`),禁止自写 subtitles / ass / drawtext 滤镜;烧录开启时 platform-adapter 以 `final_sub.mp4` 为母版。
> - **上下黑边(2026-10-06 增,后期处理页「包装 › 上下黑边」,`settings.json#output.letterbox_enabled / letterbox_aspect`,默认关)**:只在用户开启时生效。开启后 `assemble` 把成片画布改成「最终输出画幅」(画布短边 = 正片短边,例:21:9 的 2520×1080 → 16:9 的 1920×1080;16:9 的 1920×1080 → 9:16 的 1080×1920),各段画面等比缩放后居中补黑边;生产画幅不变,组 clip / 粗剪 / 正片都不带黑边,不得把黑边画进画面,不得自写 ffmpeg pad。版式写进 `final_layout.json#letterbox`(canvas / picture),`check` 多一项 `letterbox_applied`(成片分辨率 ≠ 版式画布 = FAIL,重新 assemble);花字版成片 `render_captions.py final` 按 picture 区域算字号与锚点,不落进黑边;字幕烧录在加完黑边的成片上进行;platform-adapter 以加完黑边的 `final.mp4` 为母版,画幅不同的平台裁切时以 picture 区域为准。

> **§9D 后期处方与后期处理页(2026-09-11 增,归 `10-editing/post-finishing`,页面 `/preview/post`)**
>
> - **问题**:H3B 签字后的调色 / 特效 / 光感 / 细节修补 / 包装 / 音效没有入口,用户只能在编辑弹窗里写一段话等 agent;调色 / 特效 / 光感在流水线里只有创作意图(color_script、lighting)没有执行工序。
> - **模型**:三层(画面 / 包装 / 声音)、一张处方表、五级作用域(整集 → 场次 → **叙事块 `block`**(`narrative_block.id`:闪回 / 梦境 / 蒙太奇 / 想象段,2026-09-17;同一场景常被现实段与闪回段共用,按场次开处方会误伤现实段,故单列一级)→ 分镜组 → 组内时间段,下级覆盖上级)。每项调整 = 一条处方 `{id, scope, section, kind, exec, params, refs, note, status, output}`,五个分区(画面修补 / 调色与光感 / 特效 / 包装 / 音效与声音)共用状态机 `草稿 → 已派单 → 已出片 → 已采纳 | 已弃用`(记录类采纳即生效)。**说明 `note` 必填**:执行侧能力不足时退化为给 agent 的自然语言指令,不允许静默跳过。
> - **母本永不覆盖**:`assets/clips/epNN/grpNNN.mp4` 是 v0;产物按版本另存 `assets/post/epNN/grpNNN/v{n}.mp4`,台账 `edit/epNN/post_plan.json` 记版本链与当前指针,回滚只挪指针;H3P 签字时按保留规则清理(母本 + 最近两个已采纳版本 + 当前指针,更早的删文件留记录)。
> - **唯一工序**:宿主 CLI `code/post_apply.py`——`apply`(ffmpeg 类出片 / `--preview` 4 秒 480p 低清预览)、`register`(agent 类登记产物)、`adopt/discard/rollback`、`check`(机检 `post_ok`)、`finalize`(出成片:各组当前版本归一化拼 `cut_post.mp4` → `sync-timeline` 把 timeline `tracks.video[].src` 指向归一化段文件、原值存 `src_orig`,首次备份 `timeline.pre_post.json`,**并同步重算每条目成片占时 `duration_s`、累计 `timeline_in/timeline_out`、段帧数与顶层 `duration_s`、`transitions[].cut_time_s`(2026-09-24,DEF-ep06-edit-0003:此前只改 `in/out`,render_transitions 按 `timeline_in/out` 定占帧,删短的版本被按原粗剪占时末帧补回)**,并把各组当前版本的时长编辑(插黑 / 定格 / 删段,版本条目 `time_ops`)按原始组序累计起点写成 `edit/epNN/timemap.json`(§9B,2026-09-17) → `render_transitions.py render --src cut_post.mp4 --out cut_post_v2.mp4` → `finalize_episode.py assemble --cut …` → `check`;原 `final.mp4` 首次备份为 `final.pre_post.mp4`)。`check` 含 **mix_basis_current**(§8B ④):混音盖章 vs 当前采纳指针,过期且混音带后期时轴 = FAIL(H3P 409),须重跑 p8-mix。**禁止 Agent 自写 ffmpeg 改母本、禁止复制 / 改写脚本到项目 `code/`**。快速预览只给 ffmpeg 类处方;V2V 类没有便宜预览,只有派单。
> - **机检 `post_ok`**(`post_apply.py check`,出成片前必跑;台账 `edit/epNN/post_check.json` 记台账指纹,指纹不符 = 结果过期):`post_plan_applied` 已采纳产物存在且指纹一致(FAIL);`post_no_pending` 无派单中处方(FAIL)、草稿 / 未裁决 WARN;`color_consistency` 同场次相邻组均值色差(WARN);`sfx_cues_resolved` 音效点位表逐条已选来源或显式略过(WARN);`flashback_graded` 闪回块每组的当前版本带已采纳的调色处方(WARN,无闪回块 PASS,2026-09-17);`transitions_synced` 已采纳转场处方与 shot_list 一致(类型 / 时长 / 垫片 hold_s·freeze_s·hold_audio,FAIL)。
> - **分镜剪辑(2026-09-14 起,右栏「✂ 分镜剪辑」折叠区块)**:① 删段(选中时间段直接删除,版本条目记 `time_ops` 删除区间);② **插段(2026-09-30 取代原「换段」)**:导入的本组另一版本整段插到基准 A 的最前面 / 最后面 / 当前时刻,生成本组新版本(`POST …/post/<ep>/insert-clip`,版本条目记 `insert` + `time_ops`,插入块处外挂声轨缺省淡出,可选静音 / 延续;选好插入源即预检两版本分辨率 / 帧率(`GET …/insert-probe`),宽高比不同时选填充方式 `fit`=pad 补黑边(默认)/ crop 放大裁切 / blur 模糊背景,插入源需放大 >1.1 倍时提示先超分;时长变长,由 timemap 统一平移声轨/字幕);③ **插黑 / 定格(2026-09-17)**——位置 = 当前时刻:在 A 的播放时刻插入「前一帧定格 freeze + 黑场 hold」生成本组新版本(`POST …/post/<ep>/insert-hold`,版本条目记 `time_ops` + `pad`);位置 = 本组开头 / 结尾:写成目标组的「组间转场(入)」处方(入场 hard_cut / dip_black / fade_black + 时长 + freeze_s / hold_s / hold_audio,可立即提交 → 回写 `transition_in`,出成片时 `render_transitions` 插帧);黑场声音 sustain(延续:插入点前 1 s 内有对白 / 旁白时宿主自动改 fade 并提示)/ fade / mute;整集连播时页内按 `transition_in` 预览定格与黑屏(声音近似静音)。成片变长的部分由 timemap 统一处理,用户不必同步声轨/字幕;④ 派单剪辑师。
> - **叙事块自动调色(2026-09-17,`p9-grade-plan` → `10-editing/grade-planner`)**:调色意图此前只停在 color_script / 剧本文字里,闪回段要用户逐场手开处方。现由调色规划工位在 `p9-transition` 后自动把意图翻成 `block` 作用域的 ffmpeg 类处方并出片:`post_apply.py blocks [--stats]`(列叙事块 / 实测块与前后现实组的明度台阶)→ `propose`(工位开处方的唯一入口:参数按目录收敛、`note` 必填、同一 (工位, 做法, 作用域) 幂等——未裁决的就地更新退回草稿,不堆重复;`created_by` 记工位 id,页面打「🤖 自动」标)→ `apply`。**工位只出到「已出片」,采纳 / 弃用仍是用户在 H3P 的决定**;新增做法 `soften`(柔化:高斯模糊与原片按强度混合,承担「高频细节软化」)。条件 `narrative_blocks_present` 不成立 = 不派发,H3P 不 HOLD。
> - **去人声 / 去环境声(2026-10-01,「音效与声音」分区,立即出片类)**:做法 `remove_vocals` / `remove_ambience`,作用域 整集 → 场次 → 叙事块 → 分镜组 → 组内时间段,参数 `keep_db`(被去掉那部分的保留电平,≤ -60 = 完全去掉)。组视频原生声轨近似单声道,ffmpeg 消中置不可用,由宿主 `post_apply.py apply` 调本机 MDX-Net ONNX 分离模型(`modules/audio_separation.py`,只依赖 onnxruntime + numpy + ffmpeg;模型约 64 MB,首次使用下载到 `data/models/audio-separation/`,sha256 校验)把原生轨拆成「人声」与「音效 / 环境声 / 配乐」后重组:画面流拷贝不重编码、时长不变、声轨还原成源的采样率与声道数;时间段作用域只改段内(两端 30 ms 渐变);`--preview` 同样只出 4 秒。版本条目标 `sound: true`,`mix_basis.py sources` 每组多给 `sound_v`(原生声轨内容所在版本)并盖进混音清单——**原生声轨内容在混音后变了(提交或弃用这类处方)= `mix_basis_current` FAIL,须重跑 p8-mix**(时轴没变,但不重混成片仍是旧声音);页面在已提交的这类处方上给「派单重混」(发 `09-audio/audio-mixing`,指令 = 按 `sources` 重新取各组当前版本原生轨重混并 stamp)。Agent 不得自己做人声分离或自写 ffmpeg 改声轨。
> - **人工点 H3P**(`g9p`,每集,`p9-subtitle` 与 `p9-grade-plan` 后):用户在后期处理页签字,宿主拦阻:派单中处方未清 / `post_ok` FAIL → 409;签字记台账指纹,台账再变即过期。`p9-post`(条件 `post_recipes_adopted`)在签字后跑 `finalize`;无处方的集不派发,G9 不 HOLD。
> - **导航**:控制台顶栏独立图标(成片发布之前)、各预览页下拉「🎚️ 后期处理」;页内只有页面切换与刷新在顶栏,操作区在集行(显示层开关 / 导出时间线 / 出成片 / H3P 状态)。声音层记录类处方由 `09-audio/*` 落地(`level/mix_target/ambience → audio-mixing`,`bgm_segment → music`),花字 → caption,音效点位表 `assets/post/epNN/sfx_cues.json` → sound-effect。
>
> **§9C 组间转场:Phase 6 设计、Phase 9 实施(2026-08-28 增)**
>
> - **问题**:transition 工位以前按 directing_plan 自由文本猜转场、自写 ffmpeg xfade,一项目一格式无法机检,且常忘记补偿 xfade 吃掉的重叠时长(成片缩短 → 外挂声轨/字幕/旁白挂点整体偏早);上游没有任何结构化转场字段,dzg5 等项目只能自造 `flashback_block`/`sub_block` 临时标记。
> - **设计链(Phase 6)**:director 阐述固定小节「转场清单」(位置/类型/时长/意图/理由,无则「全片硬切」)→ storyboard `groups_draft[].transition_in` + `narrative_block` → shot-planning 定稿 `generation_groups[].transition_in`(拆并组按新边界重挂)→ continuity-planning 镜像并核「可渲染转场边界 anchor=none」。**转场只挂在进入该段的组的入口一侧**(`transition_in`),缺省 = 硬切;首组只能 hard_cut / fade_black / fade_white(集首淡入)。闪回/梦境/蒙太奇/想象段以 `narrative_block {id, kind, role}` 成块,块入口组与块尾下一组都必须有 `transition_in`(有意硬切也显式写 `hard_cut` + reason)。机检 `transition_ok`(`code/check_generation_groups.py` 内置,默认开启):类型枚举、时长范围(dissolve 0.25–1.0s,fade/dip 0.3–1.5s)、非硬切必填 intent/reason、Σ可渲染 ≤ 集预算 1%、块成对连续。
> - **剧本场间衔接(2026-10-10 一期 + 二期,`docs/scene_links.md`)**:转场清单多了一个上游——编剧在场尾转场行起稿的 `{衔接, 出, 入}`(`modules/scene_links.py` 是剧本转场行的唯一解析口,剧本预览页 / `check_screenplay_events.py` / 过场设计诊断共用)。① **处置**:director 在转场清单逐条写 `剧本衔接 Sxx→Syy:采纳 | 修改 | 弃用`(机检 script_links_disposed;采纳 / 修改只能落 hard_cut / match_cut / smash_cut / dissolve,隔黑隔白衔接就断)。② **落表**:storyboard / shot-planning 把采纳行落到后一场第一组的 `transition_in`(只写 type / intent / reason / source;运动 / 声音 / 台词接力落显式 `hard_cut`),并让前场末镜 / 后场首镜的内容落在该行写的落点 / 起点上(机检 script_links_landed,`check_scene_links.py`)。③ **登记**(二期,宿主):过场设计 `propose` 在这条边界上加登记卡 `transition_in.link {kind, out, in, out_shot, in_shot, note(导演的对位要求), trial?, device?}`,边界记 `accepted / source=script_link` 并当场写回 shot_list——它是导演定的,模式建议(字卡 / 定场)只进候选;分镜工位没落的由宿主按导演写的类型补建;剧本或导演撤了的衔接,登记卡一并撤;用户在过场卡上改过的边界以用户为准。极简模式不派过场设计节点,由 H3A 签字钩子兜底登记(`land_script_links`)。随衔接带的手段守模式口径:电影感下运动接力自动带 `motion_pair`(白模开启时不自动带)、声音 / 台词接力自动带 `sound_bridge` J;经典 / 自定义只放候选,极简不出。契约机检 `transition_link_valid`(并入 transition_ok)。④ **进提示词**(二期,宿主):`code/sync_scene_links.py --write` 往前组末 Shot 段 / 本组 Shot 1 段各写一句「【场间衔接】」(每句只写本镜自己的内容;形状匹配两侧写同一个固定摆位),机检 scene_link_bound 入 p7-prompt 验收。三期(白模按屏幕位置核对、后组首帧拿前组尾帧作构图参考、剪辑时在切点附近找最对得上的一对)未做。
> - **类型枚举**:可渲染 5 种——`dissolve`(叠化)、`dip_black` / `dip_white`(淡出再淡入的黑/白场)、`fade_black` / `fade_white`(前组尾淡出、本组硬入;集首 = 淡入);标注型 2 种——`smash_cut` / `match_cut`(不渲染 = 硬切,只供 continuity/QA 核构图对位)。风格化转场(划像/圈入等)暂不开放。
> - **生成侧(Phase 7)**:组间转场**不进 video_prompt**(fade in from black / white flash / dissolves in 之类一律禁写,机检 `no_intergroup_transition_in_prompt`);`transition_in` 非硬切的组不挂前组尾帧、不写 opening continues from。组内镜间的叠化/连续动作节奏不受此限。转场不占组时长,shot-planning 定稿时长不必留余量。
> - **实施(Phase 9,唯一工序)**:宿主 CLI `code/render_transitions.py`——`plan`(按 timeline `tracks.video` 推每个组边界时刻,写 `timeline.transitions[]`:每边界恰一条、硬切也登记、非硬切只能来自 shot_list)→ `render`(`cut_v1.mp4` → `cut_v2.mp4`,**pad 补偿**:叠化/dip 两侧各 tpad 克隆半个转场时长的尾帧/首帧再 xfade,fade 类以 enable 窗口限定;一切按帧量化;成片总长 = cut_v1 ±1 帧,边界之外一切时刻不动,声轨流拷贝;**组占帧以 timeline 为准(2026-09-24)**:每条 `tracks.video` 条目占帧 = round(占时×fps),从组片段取 `in` 起的帧、不足以尾帧克隆补齐(edit 为对齐组 clip 原生声轨常补 1 帧,timeline 记 `tail_pad_frames`),整文件原样的组才流拷贝,带补帧/修剪的组单独重编码)→ `check`(机检 `transition_render_ok`:覆盖全部边界、非硬切与 shot_list 一致、时长不变、声轨完整、逐处抽帧核对叠化中点/黑白帧、硬切位无漂移)。台账 `edit/epNN/transitions_render.json` 含 `black_frame_whitelist`,edit 的 no_black_frames 与 visual-qa 据此豁免有意黑场。**禁止 Agent 自写 xfade/tpad、禁止 trim 式真重叠**(会缩短成片、打破 final_audio 外挂基准);全片硬切时不产出 cut_v2,cut_v1 即定稿。`finalize_episode.py` 不带 `--cut` 时按 `timemap_layers.resolve_cut` 取正片(台账 `final_layout.json` 记录的正片优先;有后期拼片时取 `cut_post_v2`/`cut_post`;否则版本号最高的 `cut_v*`)。
> - **变更**:成片阶段想改转场 = 改 shot_list `transition_in`(新版本,走变更流程回派 shot-planning)后重跑 render;transition 工位不得就地改类型/时长。
> - **过场设计(2026-09-24 增,docs/transition_design.md;用户拍板)**:「组边界」升为一等对象。每集一张**过场设计表** `directing/epNN/transition_design.json`(逐边界:变化诊断 换场景/跳时段/阵容/光线/叙事块进出 + 剧本「转场:」句 + 设计 + 候选 + 状态 proposed/accepted/rejected/none + 反馈),`shot_list.transition_in` 仍是唯一定稿字段,只由宿主 CLI `code/transition_design.py apply` 从设计表投影写回(json 保真,Agent 不得 JS 整写)。`transition_in` 扩:`join.style`(dissolve 的受控 xfade 风格族 wipe/blur_through/zoom_through/iris/pixelize/fadegrays)、`inserts[]`(组边界**插入段**:`title_card` 字幕卡 / `establishing` 定场空镜(全景扫动 pano_sweep / 母图推进 plate_kenburns)/ `timelapse` 时光流转 / `bridge` 生成式桥接(三期);单段 0.5–4 s、单边界 Σ ≤ 6 s、每段 `join_out` 接缝、`audio` mute/sustain/bed;首组不得)、`overlay_card`(叠字幕,不变长,≤ 6 s)、`sound_bridge`(四期声桥 J/L,2026-10-03 改版替代 `audio_lead_s`)。插入段沿节奏垫片路径在组边界插入、成片按 Σ 变长、同表 timemap(`kind: boundary_insert`)。机检 `transition_join_valid` / `transition_insert_valid` / `transition_insert_budget`(Σ插入 ≤ 集预算 × 项目「过场模式」预算%)入 transition_ok;成片侧 `render_transitions.py plan → build → render → check` 增 `insert_budget_ok` / `inserts_built` / `insert_frames_verified`(段中点帧对段文件、黑底字卡文字在、叠字窗口内外、桥接首末帧贴合)。**字卡 / 叠字字体**:宿主 build 按 §2 规则 9 自动取项目字体——`settings.json#transitions.card_font`(项目内相对路径如 `refs/fonts/huiwen.ttf`,或花字 id `proj:<family>`)> `refs/fonts/` 首个文件 > 全局 `data/fonts/` > 系统字体;字体文件进构建指纹,换字体后下次 build / render 自动重建相关字卡,不必 `--force`;Agent 不得自写脚本换字体。
> - **过场模式(设置项,🎵 视频节奏弹窗 + 新建向导第二步;`settings.json#transitions`)**:`minimal`(现状,硬切为主)/ `classic`(字卡、全景扫动定场、叠字幕、定格、风格接缝)/ `cinematic`(定场+叠字、闪回生成式桥接、成对运镜)/ `custom`(六类边界逐项选)。说明性字卡 / 插入预算 % / 生成式过场 / 新场景首镜定场 四附属项**仅 custom 显示**,预设模式固定值:极简 禁止·0%·关·关,经典 允许·8%·关·关,电影感 允许·10%·开·开。**新项目默认 classic,存量 settings.json 无此段 = minimal**;集级覆盖 `assets/group_settings/<ep>/episode.json#transitions_mode`(分镜预览页顶部「⟿ 过场」下拉,改模式即重出建议、不自动接受)。**过场模式优先于导演/编剧散文里的「无字幕板」声明**——director 包装小节不得再自行声明禁用字卡,存量声明只在过场卡上作灰色提示。字卡时间词允许推导(「次日」「数日前」),每行带 `sources`(screenplay / continuity / scenes_index / derived / user),推导行页面打「推定」标,用户可直接改字。
> - **分镜预览页「过场卡」**:每两组之间一张(有变化展开、无变化且硬切折叠成细线):诊断标签 → 设计链缩略图(前组尾帧 → 接缝 → 插入段 → 接缝 → 本组首帧)→ ▶ 出预览(宿主 `render_transitions.py preview`,前组尾 2 s + 过场 + 本组首 2 s,与成片同滤镜链)→ ✔ 接受 / 候选下拉 / ⏭ 保持硬切 / ✎ 改字 / ✏️ 反馈(REVISION_KIND `transition` → shot-planning + transition 代行)。裁决即 apply 到 shot_list;已有成片时须重跑 p9-transition(render 内自动 build)。
> - **二期工位 `07-directing/transition-design`(2026-09-26 落地;`p6-transition-design`,每集,条件 `transition_design_enabled` = 生效过场模式 ≠ minimal;依赖 p6-shots / p6-continuity / p6-shot-plates / p6-scene-plates,进 g6 依赖)**:分镜定稿后、H3A 前,工位先跑宿主 `transition_design.py propose`(按模式表直出主设计 + 候选),再逐边界复核——对照导演转场清单与剧本「转场:」句核 `class`、核字卡 / 叠字文字(推定的时间词错了用 `card` 改字)、按首镜构图 / 素材可用性在候选间取舍(`design --alt N | --design '<json>' --note 理由`,状态仍 proposed,**工位不接受、不 apply**),换场景 / 跳时间 / 叙事块边界 100% 有建议或 none(机检 `transition_design_ok`,proposed 只 WARN);已由导演清单 / 用户裁决的边界工位不得改,只能 `feedback`。用户在过场卡裁决(✔ / ⏭ / ✎),**H3A 签字即接受剩余 proposed 并写回 shot_list**(签字卡自动带待裁决数;同 H3W 待决项「签字即接受默认」先例);签字后再改设计 = 走变更流程。分镜预览页工位定的主设计打「🤖 工位建议」标。
> - **生成式定场空镜(i2v)与 `p7-transition-clips`(2026-09-26)**:生效模式**允许生成式过场**(`allow_generative`:电影感 / 自定义勾选)时,`establishing` 插入段的 `source.mode` 由 propose 直接出成 `i2v`——定场空镜是一段**视频模型图生视频**的空镜 clip,而不是全景横摇 / 母图推进的 ffmpeg 合成:首帧静帧 `assets/transitions/epNN/<B-id>.establishing.still.jpg` 由宿主从该场景全景锚点视窗(或首镜母图)渲出(`transition_design.py clips --prepare`),提示词由宿主按场景名 / 时段 / 内外景生成(固定含「无人物、无文字、不转场」),clip 落 `assets/transitions/epNN/<B-id>.establishing.mp4`。**因为涉及视频生成,clip 的生成放在 Phase 7 视觉生成期**:节点 `p7-transition-clips`(08-video-gen/video-generation,每集,条件 `transition_clips_requested` = H3A 定稿的 shot_list 含 i2v 定场 / 桥接插入段,依赖 g6、进 g7 依赖)按 `transition_design.py clips` 清单逐段 `genmedia video --first-frame <still> --prompt … --duration <请求时长(≥4 s,取 ceil(插入段时长))> --output <file>`(不挂人物参考图、不传参考视频、不开原生音频、草稿档分辩率;组级模型覆盖不适用,按全局视频模型),`clips --check` 机检 `transition_clips_ready`(文件在、时长 ≥ 插入段时长)。Phase 9 `render_transitions build` 对 `i2v` 只消费文件(裁到插入段帧数、叠字照常合成);**缺文件 = 记 missing、`inserts_built` FAIL,不得退回全景横摇顶替**,transition 工位上报 orchestrator 补派 p7-transition-clips。模式不允许生成式过场(极简 / 经典 / 自定义未勾)= 定场仍走 `pano_sweep` / `plate_kenburns`,不派该节点、不花视频生成费;机检 `transition_design_generative_allowed` 拦住模式不允许却出了 i2v / bridge 的设计。
> - **三期 生成式桥接 `bridge` 与成对运镜 `motion_pair`(2026-09-26)**:① **桥接**——进闪回 / 梦境 / 想象块的边界,在允许生成式过场的模式下 propose 直接出 `inserts:[{kind: bridge, duration_s 2.0, file: assets/transitions/epNN/<B-id>.bridge.mp4, first_frame: <B-id>.bridge.first.jpg, last_frame: <B-id>.bridge.last.jpg, prompt}]`(白场 + 定格退作候选;出块边界给「桥接回到当下」候选;自定义模式 `bridge` 选项同);首帧 = 前组尾帧(`assets/clips/epNN/<from>.last_frame.png`,无则从前组 clip 抽末帧)、尾帧 = 本组 clip 首帧,**都由宿主 `transition_design.py clips --prepare` 抽出**,故 `p7-transition-clips` 依赖全组 `p7-video`;video-generation 用首尾帧模式 `genmedia video --first-frame … --last-frame … --prompt <宿主桥接提示词:从首帧连续形变到尾帧、按块种类给记忆/梦境质感、无新增人物/文字>` 出 clip;`render_transitions build` 消费文件,`insert_frames_verified` 核桥接首末帧贴合前组尾 / 本组首。契约:bridge 须给 `file`、与 `motion_pair` 互斥。② **成对运镜**——`transition_in.motion_pair {out, in, speed}`:前组尾镜以 `out` 运镜带出画面、本组首镜以 `in` 运镜接入,合法配对固定为 `MOTION_PAIRS`(横摇 / 俯仰 / 甩镜 / 横移同向延续,推进 ↔ 拉出互补;`code/check_generation_groups.py`,机检 `motion_pair_valid`:type 只能 hard_cut / dissolve、与 inserts 互斥、首组不得、须写 reason);它不是插入段而是**两侧组 prompt 的一句话**:宿主 `code/sync_motion_pairs.py --project <slug> --ep epNN [grp…] --write` 把「【运镜对接】本镜结尾以中速向右横摇带出画面…」写进前组最后一个 `Shot N:` 段末、「【运镜对接】本镜开头延续上一组的…接入…」写进本组 `Shot 1:` 段末(非中文界面 `Motion pair:` 英文句;幂等、先剔旧句;设计撤了只剔除),prompt 工位写完必跑,机检 `motion_pair_bound`(p7-prompt 验收项:两侧句子在、落在正确 Shot 段、无残留过期句;无 motion_pair 的集 PASS)。电影感模式下换场景 / 跳时间边界给「成对运镜 + 声先入(声桥 J,四期改版)」候选(默认 pan_right→pan_right medium,工位按两侧构图用 `design --design` 改方向),自定义模式有 `motion_pair` 选项;经典 / 极简不出。
> - **四期 声桥 `sound_bridge`(J-cut / L-cut,2026-09-26 立「音先入 audio_lead_s」,2026-10-03 改版重定义;docs/transition_design.md 四期、docs/sound_split.md 二期)**:**旧语义作废**——原规约「本组原生轨从 cum_start_s − lead 起铺」= 整条原生轨提前 lead 秒,对白组整组口型错位,不是 J-cut。新契约 `transition_in.sound_bridge = {kind: j|l, s ∈ (0,1.5], carry: bed|line}`:`j` 声先入 = 下组声音压在本组尾画面上;`l` 声延续 = 本组声音拖过切点压在下组首画面上;`carry: bed` = 底床(去人声的环境声)预滚 / 延续,`carry: line` = 让一句画外台词跨切点(**仅声画分离 ≠ 关且切点旁有画外句**:J 要下组首镜 heard_in 含首镜的 os/vo 句,L 要前组末镜 heard_in 含末镜的 os/vo 句;不满足退 bed)。存量 `audio_lead_s` 由宿主 `transition_of()` 自动归一为 `{kind: j, s, carry: bed}`(字段消失),边界指纹变 → `mix_basis_current` 报 stale、重混一次即可,**不加兼容开关**。机检 `transition_sound_bridge_valid`(替代 transition_audio_lead_valid):s ∈ (0,1.5]、只配无 inserts / 无 hold_s 的 hard_cut / dissolve、首组不得、须写 reason、carry line 的画外句存在性。**设置**:`settings.json#transitions.sound_bridge_s`(0.1–1.5,默认 0.5)与 `sound_bridge_carry`(bed 默认 / line),所有模式都存;生效:极简 / 经典不出声桥候选;电影感换场景 / 跳时段边界自动给 J(carry bed)主设计,前组尾镜无画内对白 + 下组首镜定场 / 远景或无对白时另给 L 候选;自定义 `custom_map` 选项 `j_cut`(声先入)/ `l_cut`(声延续)。过场卡新「声桥」行(无 / J / L + 秒数 + 承载)经 `decide {action: design}` 写回。**画面与 timemap 都不动**(`render_transitions` 不处理);落地在混音,分两步:① audio-mixing 在 `mix_basis.py sources` 之后、铺轨之前必跑宿主 `python3 code/sound_bridge.py build --project <slug> --ep epNN`——按各组取源文件(当前采纳版本)出底床片段 `edit/epNN/sound_bridges/<B-id>.j.wav|.l.wav` + `manifest.json`(J bed = 下组取源音频开头 s 秒去人声、s 秒渐强;L bed = 前组取源音频结尾 ≤1 s 去人声循环延续到 s 秒、两端 40 ms 淡化、s 秒渐弱;去人声走 modules/audio_separation,模型不可用回落低通 4 kHz + −6 dB 并 WARN;carry line 不出文件;幂等,指纹 = 取源文件 + kind/s/carry);② 摆位:`sources.boundaries[]` 每条带 `sound_bridge {kind, s, carry, file, status}`——**J bed**:file 从 `cum_start_s(B) − s` 起铺(渐强),**前组原生轨不变、本组原生轨仍从 cum_start_s 同步起**(不提前、不错位);**J line**:无文件,下组首句画外句由 `offscreen_lines[]` 的 t0(可 < cum_start_s)承担;**L bed**:file 从 `cum_start_s(B)` 起铺 s 秒(渐弱),本组原生轨前 s 秒从 −12 dB 渐强到 0;**L line**:前组末句画外句 t0 + duration 越过切点(offscreen_lines 窗口 end + s),本组原生轨同样前 s 秒渐强。BGM / 旁白摆位不变、wav 总长不变、不进 timemap。stamp 盖 `boundaries` 指纹(含 sound_bridge)+ sound_bridge 构建指纹;改了声桥或未 build = `mix_basis_current` FAIL / `sound_bridge_built` FAIL,须重跑 p8-mix。**与声画分离联动**:`carry: line` 时 offscreen_lines 窗口放宽——J:下组首镜 heard_in 的画外句 `offset_s` 可为负(≥ −s,缺省 −s);L:前组末镜 heard_in 的画外句窗口 end + s。
> - **节奏垫片(2026-09-17 增,后期页「插黑 / 定格」写入)**:`transition_in` 可选 `hold_s`(本组前黑场停留)、`freeze_s`(前组尾帧定格)、`hold_audio`(黑场声音 sustain / fade / mute)。与 pad 补偿不同,垫片是在组边界**插入**帧:前组尾(定格 freeze_s)→ 黑场 hold_s → 本组首;`hard_cut`+hold = 切黑停留再硬入,`dip_black`+hold = 前组尾淡出半个 duration 到黑、本组首自黑淡入半个 duration,`fade_black`+hold = 前组尾淡出整段、本组硬入;`hold_s` 只配这三种「到黑」类型,`freeze_s` 可配任意类型(叠化前先定格)。机检 `transition_pad_valid`(`check_generation_groups.py`):各 ∈ [0,3]s、首组不得、带垫片必填 reason、Σ(hold+freeze) ≤ 集预算 5%。渲染:`render_transitions.py` 走分段式路径,成片按 Σ垫片变长,`check` 以 `duration_as_planned`(= 源 + Σ垫片 ±1 帧)替代 `duration_unchanged`,黑场中点近黑、定格帧 = 前组末帧,`black_frame_whitelist` 含垫片窗口,台账 `pads[]` + `timemap.ops`;外挂声轨/字幕由 `finalize_episode.py` 按同一张表平移(§9B)。后期页(§9D)「分镜剪辑 › 插黑 / 定格」:位置 = 本组开头 / 结尾时写成目标组的「组间转场(入)」处方(提交即回写 `transition_in`),位置 = 当前时刻时在组内插帧生成本组新版本(版本条目 `time_ops`)。设计侧(Phase 6)也可以直接在 shot_list 写这三个字段,含义相同。
> - **慢动作(2026-09-23 增,画面修补分区 `slow_motion`,agent 类,作用域 组 / 组内时间段)**:参数 倍率(1.5 / 2 / 3 / 4)+ 声音(stretch 保音高拉伸,默认 / sustain / fade / mute)。这是唯一会改组时长的画面处方:agent 用 RIFE 类插帧工作流只对时间段补出高帧率片段,交宿主 `code/post_apply.py slowmo --recipe … --group … --interp <片段>` 变速回放(setpts ×倍率)、段前段后原样拼回、声轨按同一策略重映射、产物登记为版本并写 `time_ops`(区间 [t0,t1) → out_len = 区间长 × 倍率);没有插帧工作流时宿主用 ffmpeg minterpolate 光流补帧兜底。`register` 对改时长类处方核对产物 = 源 + Σ变长 ±1 帧,不符拒登记;`build-cut` 把组入出点经版本 `time_ops` 映射后再归一(变长版本不再被截回原长),`sync-timeline` 汇进 `timemap.json`(拉长区间内字幕按比例映射),`finalize_episode` 平移声轨/字幕(§9B)。

> - **集尾收束(2026-09-25 增)**:以前正片在最后一组末帧硬结束(画面定住、声音戛然)。现在成片末尾按 `episode_close` 收束:shot_list 顶层可选字段 `episode_close {type: fade_black | fade_white | cut_black | cut_white | hard_cut, duration_s(淡出类 0.3–3 s), hold_s(黑/白场停留 0–3 s;切黑类须 >0), hold_audio(fade 随画面淡出 / mute 到黑即静音)}`,**未写 = 按项目设置** `settings.json#transitions.episode_close`(🎵 视频节奏弹窗 / 新建向导「集尾收束」行,所有过场模式都有;默认淡出到黑 1.0 s + 停留 0.5 s;`hard_cut` = 显式不处理,即旧行为);集级覆盖由分镜预览页过场汇总条「⏹ 集尾」下拉写回 shot_list 顶层(宿主 `modules.transition_design.set_episode_close`,`POST /transitions/<ep>/close`),导演转场清单也可点名(shot-planning 落到该字段)。**切黑**(`cut_black`,突然黑屏)不淡出、末帧直接切到黑场停留、声音默认同刻切断,用于悬念收束。机检 `transition_close_valid` 入 transition_ok。实施:`render_transitions.py plan` 在 `timeline.transitions[]` 末尾追加一条 `to_group=null` 的条目(`at_shot` 末镜->episode_close),`render` 走分段路径给末组尾加 fade=out(切黑类无淡出)再 tpad 补停留帧(源 cut 自带声轨同刻 afade/切断 + 补静音),`check` 把停留计入 `duration_as_planned`/`audio_stream_intact`、核末帧/停留中点近黑(切黑类另核末内容帧未被改动)、窗口进 `black_frame_whitelist`,台账 `transitions_render.json#episode_close {fade_end_s, end_s, …}`;`preview --boundary episode_close` 出小片。**停留在片尾之后不平移任何时刻:不进 timemap、不进混音边界层**(`mix_basis.py sources` 的 boundaries 不含它,混音 wav 不必为它留空档);`finalize_episode.py assemble` 读该台账,在 `fade_end_s` 前 `duration_s` 内 afade 淡出外挂声轨(切黑 / mute = 20 ms 防爆音硬切),停留段 apad 补静音,画面/声轨长度差的告警扣除停留。全片硬切且集尾不处理时才不产出 cut_v2。

> **§9A 花字与花字音效(2026-08-08 增,项目级开关,默认关)**
>
> - **开关**:「🎚️ 后期处理」页「花字」板块(2026-09-24 起与「片头片尾」并列)→ 启用花字(`settings.json` `output.caption_enabled`;2026-09-13 起输出设置弹窗与新建向导不再提供)。关闭 = caption 相关节点(主流程 p9-caption/p9-caption-render/p9-caption-final;av 插件 av2-caption/av4-caption-render/av4-caption-final)一律不派发、不建卡,闸门不因未派发而 HOLD(同 §7B p7-upscale/g7 先例);开启后 orchestrator 按 DAG condition 正常排产。
> - **策略(2026-09-24)**:同板块「模式」`output.caption_mode`:**auto(默认)**= caption Agent 按题材从用途目录 `modules/caption_catalog.json`(35 个用途 / 四类,唯一源:弹窗、type 枚举、机检、派单注入共用)自选类型;**manual** = 用户弹窗按分类勾选 `output.caption_types`(至少一项,服务端 400 拦),captions.json 每条 `type` 必在勾选集合内(机检 `caption_types_allowed`);勾选类型本集有对应对象即默认要出,不出须在 captions.json 顶层 `type_skips` 逐类写原因,缺模版不算理由(机检 `caption_types_covered`,2026-09-30)。弹窗按项目灰显不可选类型:av 项目文案须来自母带并按语音对齐,目录 `av_ok:false` 的类型不可选;`requires` 数据(cultivation/props/creatures/dictionary/world)缺失也不可选。目录 `excluded`(剧名角标/水印=跨组常驻、预告钩子与鸣谢=title、过场字卡=transition)一期不进。captions.json 顶层盖章 `caption_policy: {mode, types}`(`render_captions.py policy --stamp`),机检 `caption_policy_fresh`:改了勾选集合而设计未重跑即 FAIL,须重派 p9-caption。
> - **设计**(`10-editing/caption`):产 `edit/epNN/captions.json` **schema v3**(HTML 引擎,2026-08-14 起;v2/libass 已退役)——样式与动画封装在项目内 HTML 模版 `edit/caption_templates/`(协议 captpl.v1,动画按内容逐条创作,全集模版数 ≤20),每条 `template_ref` + `em_pct` + `params`;`type` 取目录用途、`tier` 字号档(headline 12–26 / keyword 9–22 / label 5–18,缺省按类型推导);字体 `font://<font_id>`(用户上传到 `refs/fonts/` 的项目字体自动并入,id 为 `proj:<family>`,有则优先,§2 规则 9)、每条花字必填 group_id + 组内 local_start/local_end(**母本 v0 clip 坐标**,与 shot_list 同基准)与集级 start/end 双写对账(**集级 = cut 基准**:正片 = 后期采纳版本 + 组边界层定格/黑场/字卡,不含片头;由宿主花字时间轴 `modules/caption_timeline.py` 换算——`render_captions.py speech-lookup/speech-snap` 给的就是这把尺,Agent 不手算后期删段 / 过场偏移;机检 `caption_time_consistent`,2026-09-25)、`sfx_id` 引用 `data/sfx/manifest.json`(**音效只选库内素材,不逐次生成**)。**入出点 = 语音里这段花字文字被念出的起止(2026-08-18 用户裁定,±0.15s,机检 `caption_speech_aligned`)**:依据集级逐字语音时间轴 `edit/epNN/word_track.json`(`render_captions.py speech-align` 由 av beat_track / 主流程 subtitles.srt + 声轨生成;`speech-lookup` 查时间、`speech-snap` 一键吸附);语音里没念的画面标注型文字须标 `speech_free:true`(av 项目不允许)。密度按 caption SOUL(2026-08-10 综艺花字口径:平均 8–12 秒一条、同屏 ≤2 条且错位、不入字幕安全区)。av 项目无词典时文案必须逐片段命中母带原文(`caption_text_from_source`)。
> - **烧录**(caption-render 工单):在各组**当前采纳的后期版本**(`post_plan` 指针;未采纳 = 超分后的终版母本)上逐组烧录**副本** `assets/clips_caption/epNN/grpNNN.mp4`(源文件永不改动;local 时间由宿主按版本 `time_ops` 换算,落在后期删段内的花字不烧并 WARN;回执记源版本与时间轴指纹,采纳指针变了即过期重渲;单组返工只重渲该组;2026-09-25 前只认 v0 母本,前科 fengshen3 ep06 DEF-ep06-caption-0001);**只准宿主 CLI `code/render_captions.py`,禁止 Agent 自写花字 ffmpeg 滤镜**。旧宿主无该 CLI 时由首项机检 `caption_toolchain_verified` 明确拦截。
> - **花字版成片**(caption-final 工单,归 `10-editing/edit`):`edit/epNN/final_caption.mp4` 由宿主 `python3 code/render_captions.py final` **一步产出**(2026-09-25):在干净版 `final.mp4` 上按**成片时间轴**(cut 基准 + 片头,`caption_timeline.final_time`)把全部花字一次叠上——干净版本身就是同一 EDL,后期版本 / 过场字卡 / 片头天然一致,不再重拼、不再替换副本;SFX 轨同轴落点、时长 = 干净版;回执 `edit/epNN/final_caption.json`(源成片 / 花字 / 声轨 / 时间轴指纹,机检 `caption_final_fresh`);干净版未产出或 timeline 与采纳版本不一致 = FAIL 先出干净版;**音轨布局:a:0 = 声轨权威 + SFX 预混(AAC,播放器开箱即听;MP4 多音轨是互斥备选流,绝不能指望播放器叠加混播),a:1 = 声轨权威原样流拷贝(存档轨,av 项目零重编码机检 `final_caption_master_frames_intact` 对 a:1 逐帧校验)**。严禁 -shortest。干净版 `final.mp4` 照常产出,与花字版并列(文件名都含 `final`,成片发布页双双收录);干净版既有机检口径不变。
> - **资产(2026-08-11 改远端仓库制)**:字体/音效的**唯一事实源是独立 GitHub 素材仓库**(配置 `modules/caption_assets.json` 的 `repo`,结构约定顶层 `fonts/` + `sfx/`,用户动态维护),caption 工单第 0 步执行 `render_captions.py assets-sync` 按需拉取到本地缓存 `data/fonts|sfx/remote/`(gitignored,远端删除本地同步移除)并自动重扫 manifest;仓库未配置时降级用本地素材(兜底 `scripts/fetch_sfx.py --synth`);题材→风格包映射见 `agents/10-editing/caption/skills/caption-styling/SKILL.md`;license 由 11-qa/copyright 终审核对。
> - **机检**:`code/check_captions.py --require design|render|final` 三阶段(final 段含 `caption_final_fresh`);发布物料(platform-adapter)默认基于花字版转码(a:0 已含音效,直接转);零重编码承诺仍只对干净版 `final.mp4` 成立。

### Phase 10 — 终审(每集,8 个 QA 并行)

| Agent | 审什么 | 输出 | 通过标准 |
|---|---|---|---|
| logic-qa | 成片剧情逻辑、与原著关键情节偏差 | `qa/reports/epNN/logic.json` | 0 个 blocker 级缺陷 |
| character-consistency-qa | 全片人脸/服装/声音一致性 | `.../consistency.json` | 一致性分 ≥85,无认不出主角的镜头 |
| timeline-qa | 时间线/季节/年龄自洽 | `.../timeline.json` | 冲突数 = 0 |
| world-consistency-qa | 画面与 Bible 设定一致(建筑/服饰/体系) | `.../world.json` | blocker = 0 |
| visual-qa | 画质:畸变、闪烁、伪影、分辨率 | `.../visual.json` | 缺陷镜头 ≤2%,且均非关键镜头 |
| audio-qa | 音质:响度、爆音、口型偏移;**原生先入核验(§8D ⑨,2026-10-03):`sync_native_leads.py audible` 的 PASS / WARN 逐条记入报告,WARN(先入未生效)是记录项不是缺陷** | `.../audio.json` | 全部指标达标 |
| content-safety | 平台内容红线(暴力/血腥分级等) | `.../safety.json` | 无平台违禁项;分级标签明确 |
| copyright | 素材/音乐/字体版权链 | `.../copyright.json` | 每项素材有授权来源记录 |

任一 QA 出 blocker → 生成缺陷单(见 §7)→ orchestrator 回派责任 Agent 修复 → 仅重跑受影响链路 → 复审。

**G10 闸门 + H5**:8 份报告全绿,用户签发布字。

### Phase 11 — 发布

| Agent | 工作指令(要点) | 输入 | 输出 | 校验 |
|---|---|---|---|---|
| platform-adapter | 按平台矩阵转码(画幅/码率/时长切条);**发布目标平台取自「🎞️ 成片发布」页发布渠道勾选(`output.platforms`,提示词注入),仅面向所选平台产包(用户一个渠道都没勾时不派本工位与 publisher,seo / metadata 只出不分平台的一份);与主画幅不同画幅的平台从单母版裁/补适配,不重新生成;字幕一律取成片基准 `subtitles_final.srt`,严禁用正片基准 subtitles.srt 随 final.mp4 打包;打包前重跑 `code/finalize_episode.py check`(§9B,只读)** | final.mp4、subtitles_final.srt、final_layout.json、aspect_ratio.json、「🎞️ 成片发布」页发布渠道 | `publish/<platform>/package/<ep>/` | 机检:平台规格 lint 全过;产包平台集 = 成片发布页所勾渠道;**intro_offset_ok 复检(`finalize_episode.py check` 全 PASS,字幕逐条与声轨互相关均对齐)** |
| seo | 标题(3 备选)/tag/简介,按平台调性;**简介只写给观众看的内容(剧情钩子 / 看点 / 观看信息 / 追更引导 / tag),项目定位、设定方向、成片形式、镜头与制作说明不进简介** | 剧本、hooks、平台 | `publish/seo.json` | 机检:长度/敏感词合规、简介逐句自查(description_public_only);QA:人工挑标题 |
| metadata | 元数据(合集归属、集数、分级、封面绑定) | episode_plan、safety 报告 | `publish/metadata.json` | 机检:schema + 必填齐 |
| publisher | 定时/立即发布,回收平台回执;**成片发布页每渠道「发布到 X」按钮直接派单(2026-10-07):只处理该渠道,按渠道技能在本机 Chrome 填草稿,用户亲手点发布;回执固定 `publish/receipts/<ep>_<platform>_receipt.json`** | 以上全部 | `publish/receipts/` | 机检:回执状态 = 成功;失败自动重试 2 次后报人工 |

---

## 5. 调度层的运行规则(贯穿全程)

| Agent | 何时被调用 | 职责要点 |
|---|---|---|
| workflow-orchestrator | 始终在线 | 按 DAG 解锁任务、派发工单、跟踪状态、失败重试、闸门判定(含缺陷清零机检与 waiver 记录,§7)、缺陷单路由;episode_plan 过 G5 后**按集展开 DAG**(§3.1,强制);**收尾钩子**:每个任务关单时校验运行记录三件套、同步更新 `<项目目录>/runs/dag.json` 节点状态(§6.1) |
| memory-bible | 任何设定**写入**与冲突上报 | Bible 唯一写入口;冲突仲裁;变更走 changelog 并通知受影响下游。**读取受控版免仲裁**:任何 Agent 直读 `bible/` 当前受控版无需经过本 Agent |
| evaluation | 每个产物提交时 | 按 rubric 打分(0–100),<80 附具体修改意见退回(合格线以项目「审核设置·质量评委」为准,默认 60;设 0 则全程不派 evaluation 单、免验收评分);3 次不过升级人工 |
| reviser(00-orchestration) | 用户在预览页点「✏️ 修改/反馈/编辑」时(hook: on_user_revision) | **修改师**:无状态可并发、非调度层;一单一进程,在用户指定对象范围内**代行**主责工位(宿主按对象类型把该工位 SOUL 附进提示词,映射表 core.py `REVISION_KIND_AGENTS`),自己改产物/重出/跑该工位机检/写 `runs/rev-<run_id>/result.json`;用户意见即用户裁决,**不派 evaluation/QA**;bible 可直接写但必须追加 `bible/changelog.md`;关单时宿主解析回执末尾「## 变更记录」写 `runs/revisions/<run_id>.json`——`rerun_downstream=是` 立即投递总制片,否 则随下一条自动运行状态检查消息附带;总制片对修改记录**只标脏/重建签字单,不重做**。工作流页「调整 dag.json」与已直发专门工位的按钮(草图重绘、全景锚点、白模面板、剧本各板块)不经修改师。**「📨 提交注释」(2026-09-26,故事板页 / 分镜预览页分集行右侧)**:宿主把本集全部注释(故事板 `storyboard_notes.json` 整集/场次/镜三级,各组 `assets/notes/epNN/<grp>.json` 组注释,或剧本预览页 `story/episodes/epNN/script_notes.json` 剧本注释——2026-09-27 起剧本预览每个「✏️ 反馈」后都有「🗒 注释」,键 = 页面对象 + 定位文本)连同对象定位信息拼成一张修改单发修改师(kind=storyboard / group / script),派单成功即清空注释(组注释同「清空保存」,Director's note 句从 video_prompt 移除),修改师按单内清单逐条落实、逐条汇报 |

**子任务「手动停止」不是错误**:用户可在运行面板对排队/运行中的子任务点「⏹」手动停止。此类运行的 `status` 仍为 `error`,但 `dispatch.py --status/--runs/--wait/--wait-all` 输出会附「⏹已被用户手动停止(非错误,无需追查原因)」标记(API 字段 `stopped: "user"`,该 Agent 对话记录里也以「⏹ 已被用户手动停止…」开头)。调度层见到此标记**不得**当作程序错误去追查失败原因、翻日志或试探性重跑:只把节点记为 `failed`(note 写明「用户手动停止」),是否重派、跳过或改指令一律由用户决定——用户当轮没有明说时,以 `--confirm` 询问,不要自行重派。

**子任务「网络中断快速失败」不计 attempt**:claude CLI 遇 `API Error: Connection dropped (ECONNRESET)`/连接超时这类连接层错误(没拿到任何 HTTP 响应)时,宿主不再让它在「等待重试」里干耗(CLI 默认指数退避重试 10 次,多个并发 Agent 会一起卡死),而是**立刻终止进程并报错**:`status: error`,API 字段 `net_error: true`,`dispatch.py --status/--runs/--wait/--wait-all` 输出附「🔌网络中断快速失败」标记,该 Agent 对话记录以「🔌 网络中断…」开头(HTTP 状态类错误 429/529/5xx 仍由 CLI 自行重试,不在此列)。调度层见到此标记:不追查程序原因、不计入 `max_retries` 的 attempt;可用**原指令原引擎直接重派一次**(等片刻确认网络恢复后),重派仍是网络中断则停止自动重派,节点记 `failed`(note 写明「网络中断」),以 `--confirm` 升级用户修好代理/VPN 后再继续。总制片自身运行若因此中断,由用户重新发起。

**「NSFW 模式」下的两类切换不计 attempt(2026-09-25)**【仅当运行提示词含「## NSFW 模式:开启」一节时适用(宿主只在「设置→高级→NSFW 模式」开启时注入);关闭时不存在任何路由,本条不适用】:① genmedia 图像/视频调用被渠道内容审核拒收(方舟 `InputText/InputImage/OutputVideo/OutputImageSensitiveContentDetected`、MiniMax 1026、Fal/OpenRouter content_policy 等)且「审核拒收后自动切换」开着时,宿主在**同一次调用内**改用备用渠道重提**一次**——这是路由变更不是重 roll,**不计入用户设定的重跑次数,也不算 attempt**;成功后回写 `assets/group_settings/epNN/grpNNN.json` `nsfw: true, nsfw_reason: "failover"`(粘性,该组后续重 roll/重出直走备用渠道)。② 语言模型的审核拒绝**不在进程内切换**:run 最终正文像审核拒绝时宿主标 `nsfw_suspect`(`dispatch.py --status/--runs/--wait/--wait-all` 输出附「🔞疑似被主语言模型审核拒绝」),task_id 记入 `<项目目录>/runs/nsfw_suspect.json`;调度层照常按重跑次数**用同一 task_id 重派**(正常返工),宿主自动改用备用语言模型(「第二次尝试才换」),重派工单同时带 `nsfw: true` 并以 `--nsfw` 派发(§6)。

**任务进程寿命 = 本轮回复(2026-09-14)**:每个 Agent 运行都是宿主起的一个独立进程,Agent 给出最终回复的那一刻宿主运行结束、进程退出,它启动的全部子进程一并被杀——包括被工具因单次超时**自动**转到后台的命令(Claude Code Bash 工具默认 2 分钟超时即转后台;前科 2026-09-14 p6-shot-plates:成员称「工具超时自动转后台,不是我主动丢的,我会等退出码」后结单,出图脚本随之被杀)。因此「有在飞子进程」是不可结单状态:回复里出现「后台等待 / 完成后通知 / 稍后汇报 / 等它退出码返回再继续」等措辞等同于任务未做,验收按机检不过退回,是否「主动」丢后台不影响判定。命令被转到后台后唯一合规动作:立刻阻塞等待它退出(Claude Code 用 TaskOutput 阻塞等待该任务 ID;子任务用 `dispatch.py --wait-all`)拿到退出码再继续。预防:耗时命令必须显式给工具足够大的 timeout(宿主已把 claude 引擎 Bash 默认超时提到 1 小时、上限 2 小时,环境变量 `BASH_DEFAULT_TIMEOUT_MS`/`BASH_MAX_TIMEOUT_MS`),并按每批能在超时内跑完的粒度分批(如 `--max-new 3`)。**宿主兜底**:CLI 退出后其进程组里仍有存活子进程时,宿主不立即结单,代等其排空(受运行超时约束,用户手动停止即杀组)后再收尾,`dispatch.py --status/--wait-all` 输出附「⚠️成员提前结单」标记(API `orphaned_children: true`、`orphan_wait` 秒数,对话记录以 ⚠️ 开头);调度层见此标记不采信回执自述、只认机检定验收。**总制片同理**:派出子任务后必须 `--wait-all` 等到回执,不得带着在飞子任务结束本轮(仅已发起 `--confirm/--sign` 例外,签字后宿主唤醒)。

## 6. 工单(Work Order)统一格式

Orchestrator 发给每个 Agent 的指令统一为:

```yaml
task_id: p7-ep01-grp005-videogen       # 阶段-集-组-工种
agent: 08-video-gen/video-generation
project: data/projects/<slug>
depends_on: [p7-ep01-grp005-imagegen, p7-ep01-grp004-videogen]  # 前组尾帧续接,按组序串行
attempt: 1            # 第几次尝试(重做时递增,并附上次失败原因)
instruction: |
  为第 1 集生成组 grp005(sh006–sh008,Σ15s)生成多镜头组视频。
  组 prompt 见 grp005.json(Shot 1:/Shot 2:/Shot 3: 结构),锚点包用已校正版,
  前组尾帧 grp004.last_frame.png 作续接锚;开 generate_audio 与 return_last_frame;
  禁止出现 style.json 负面清单中的元素。
inputs:
  - assets/prompts/ep01/grp005.json
  - assets/keyframes/ep01/grp005/meta.json   # 锚点包清单;引用式复用锚的实体图按 grp005.json refs 原路径取,新生成锚图在包内
  - assets/clips/ep01/grp004.last_frame.png
expected_output:
  path: assets/clips/ep01/grp005.mp4
  spec: { duration: "15s ±1", resolution: "1920x1080", fps: 24, audio: true }
acceptance:
  auto: [duration_check, resolution_check, fps_check, audio_track_check, last_frame_saved]
  eval_rubric: visual_gen_v1     # 阈值 80
  qa: [visual-qa]
max_retries: 3
on_fail: escalate_human
```

Agent 完成后必须回执:`<项目目录>/runs/<task_id>/result.json`(产物路径、自检结果、遇到的设定冲突上报)。

**可选字段 `nsfw: true`(NSFW 模式,2026-09-25)**【仅当运行提示词含「## NSFW 模式:开启」一节时适用;关闭时不写此字段,宿主也不做任何路由】:被派对象已标记敏感时——组 `directing/epNN/shot_list.json#generation_groups[].nsfw: true`,或 `assets/group_settings/epNN/grpNNN.json#nsfw: true`(用户在分镜预览页组卡点 🔞 写入,`nsfw_reason: "manual"`;手标优先于推导值,手标 false 压制推导 true),或资产/剧本/故事板段落所对应事件卡 `script_breakdown.json#events[].content_flags` 非空——orchestrator 给该组/资产的 prompt、锚点/概念图、视频生成以及含明确敏感内容的剧本/故事板工单加 `nsfw: true`,并以 `python3 services/runtime/dispatch.py … --nsfw` 派发。宿主据此把该成员运行在备用语言模型上(**宿主级路由**,不是成员自己换引擎,不违反 §9「报错/返工禁止切换执行引擎」),并给子进程设 `VIDEOAGENTS_NSFW=1`,成员的 genmedia 图像/视频调用随之走备用渠道。`nsfw_suspect` 的同 task_id 重派(§5)同样带此字段。严禁为触发备用模型编造标记;本字段只决定用哪个模型,不放松任何审查。

**交付方式纪律(执行 Agent)**:工单要的是产物文件本身——JSON/MD 类设计产物直接逐份写出终稿,不写「生成脚本」再跑(§2「静态数据产物直接落盘」);
批处理工单一次做完不拆批;确需脚本(计算/媒体处理/机检)才写,落项目 `code/`,`runs/<task_id>/` 只放运行记录。
orchestrator 派 for_each 批处理单时在 `instruction` 末尾明写一句「直接逐份落 JSON,不要写生成脚本、不要分批」。

**工单的上下文约定**:执行 Agent 以工单本体的 `instruction`/`inputs` 为完整上下文(§1 原则 5),不得以「缺上下文包」拒单,也不得自行读全库补料(缺料照旧走回执上报);各 Agent SOUL 输入表中的「工单(orchestrator 内联)」行即指工单本体,无需另有文件。

### 6.1 运行记录统一 schema(每个任务必备三件套)

`<项目目录>/runs/<task_id>/` 在任务置为 done/passed 前必须齐备以下三个文件,**缺一不得关单**(上下文记录即工单本体的 `instruction`/`inputs`,不另落 `context.md`):

| 文件 | 写入方 | 内容要求 |
|---|---|---|
| `result.json` | 责任 Agent | 产物路径、自检结果、冲突上报;`status` 只允许 `completed / failed / escalated`,禁止 `completed_with_*` 之类带病状态——有残留问题必须开缺陷单并在 result 里引用缺陷 ID |
| `eval.json` | evaluation | **所有产出型任务必须有评分**(含 p3 及以后各阶段);逐维度得分 + verdict;无 eval 的产物不得登记进受控版本(项目「审核设置·质量评委」设 0 时全程免评分,本行不适用) |
| `meta.json` | orchestrator(收单钩子) | `run_id`(仅 12 位 hex,禁止自由文本)、`attempt`、`agent`、`model`(实际模型名)、`tokens`(实际输入/输出,非估算)、`started_at`/`finished_at`(ISO 8601,时区统一 `+08:00`)、`inputs[]`(路径 + sha256)、`outputs[]`(路径 + 登记版本 `@vN`) |

**任务收尾钩子(on_task_complete,orchestrator 执行)**:任务回执后必须依次 (a) 校验三件套齐备;(b) 更新 `<项目目录>/runs/dag.json` 对应节点的 `state` 与 `run_id`。两步未完成,节点 state 不得变更为 done/passed;dag.json 与 gate 文件、runs/ 产物三者不一致视为调度缺陷。

**自研工具与提交(2026-12-10,取代 2026-09-21 的「Issue 反馈」;由运行提示词「自研工具」一节按开关注入,默认开)**。整理好的条目列在 Web 客户端左下角「待提交工具」,由用户看过后决定是否提交到 GitHub Issues(工具条目的正文带源码,由客户端复制到剪贴板、用户粘贴;见 `modules/issue_feedback.py`)。三种情形,没遇到就什么都不做,不得为提交专门排查或每单例行提交:
① **自研的新工具**:不用成员提交——当前版本在 3 次不同的运行里都通过后,宿主自动登记。
② **仅当成员写了宿主普通脚本的改好版本并已用它完成本单时**:`python3 code/submit_tool.py fix <工具名> --body-file <说明.md>`(说明写「复现命令与参数 / 原脚本的问题 / 改了什么」)。
③ **仅当成员已定位确认问题出在自研工具解决不了的地方**(内核、`modules/` 共享库、SOUL / WORKFLOW 规约自相矛盾),而不是项目数据、用法、渠道 / 网络 / 额度、模型生成质量、内容性返工时:`python3 code/submit_tool.py report --type bug|feature --title … --component … --body-file …`(旧写法 `code/report_issue.py` 等同),并照常上报 orchestrator。
说明与正文只写机制,**禁止出现剧情、人物名、台词、提示词原文、项目名、绝对路径与 API Key**;宿主脱敏、签名去重后登记;退出码恒 0;回执里注明已登记的条目。提示词中没有「自研工具」里的提交段(开关关闭)就不提交。存量 `runs/*/lesson.md` 不再读取、不再产出。

**提交闸(2026-12-10)**。每次运行结束,宿主把项目文件与运行开始时的状态对比:逐条记录改动,按该成员 `agent.json` 的可写路径判越界,对改动命中的产物跑宿主机检,结果落 `runs/commit_gate/<run_id>.json`(宿主文件,成员不写);之后可用 `python3 services/runtime/commit_gate.py undo <run_id> --project <slug>` 按运行还原(只供用户与宿主,成员进程调用会被拒绝)。模式在「设置→高级→Agent 高级设置→提交闸」:只记录(默认,不影响任何判定)/ 记录并拦截 / 不启用。**仅当**某次运行的状态输出带「⛔提交闸未过」时(只在「记录并拦截」下出现),orchestrator 按验收未过处理:把输出里列的越界文件与未过机检写进返工意见退回原成员,或 `--confirm` 交用户裁决;该运行对应的节点在提交闸记录未过、未豁免、未撤销前不得置 done(`dagcheck.py` 机检)。没有这个标记就没有这一步。

**中英文与格式纪律**:记录字段名一律英文 snake_case;时间戳一律完整 ISO 8601(禁止只写日期);同一 gate/eval 不得复制粘贴时间戳。

## 7. 质量体系:评分、缺陷单、返工

**Rubric 家族**(evaluation Agent 维护,存 `agents/00-orchestration/evaluation/rubrics/`):

| rubric | 适用 | 维度示例(权重) |
|---|---|---|
| extraction_v1 | 设定/事件抽取类 | 忠实原文 40 / 出处可溯 20 / 完整性 25 / 格式 15 |
| analysis_v1 | 结构/性格分析类 | 证据充分 35 / 洞察深度 25 / 自洽 25 / 格式 15 |
| writing_v1 | 剧本/旁白类 | 忠实原著 15 / 戏剧性 35 / 对白自然 20 / 可拍性 15 / 格式 10(2026-09-12 调权,§5A:只罚改错不罚改少,平铺覆盖式改编在戏剧性扣分) |
| creative_v1 | 风格/钩子/导演阐述 | 契合原著气质 30 / 独特性 25 / 可执行 30 / 格式 15 |
| visual_plan_v1 | 分镜/构图类 | 叙事清晰 30 / 视觉多样性 20 / 可生成性 30 / 规范 20 |
| visual_gen_v1 | 图像/视频产物 | 与设计稿匹配 35 / 技术质量 30 / 角色一致 25 / 无违禁 10 |
| edit_v1 | 剪辑产物 | 节奏 35 / 音画配合 30 / 技术规范 20 / 完成度 15 |

**缺陷单格式**(`qa/defects/<id>.json`):

命名强制 `DEF-<phase|epNN>-<domain>-<seq>.json`(如 `DEF-p2-worldqa-0001.json`、`DEF-ep01-visual-0042.json`),**禁止自由命名与 .md 缺陷单**;字段名一律英文,以下字段必填:

```json
{
  "defect_id": "DEF-ep01-visual-0042",
  "severity": "blocker | major | minor",
  "found_by": "11-qa/visual-qa",
  "task_id": "qa-ep01-visual",
  "date": "2026-07-04T18:07:00+08:00",
  "artifact": "assets/clips/ep01/sh014.mp4 @v2",
  "violated": "人脸相似度 0.71 < 0.85",
  "evidence": "qa/evidence/DEF-ep01-visual-0042.png",
  "assigned_to": "08-video-gen/character-consistency",
  "status": "open | fixing | verify | closed | waived",
  "resolution": null,
  "verified_by": null
}
```

生命周期规则:每张缺陷单必须有 `assigned_to`(orchestrator 路由时补齐);`closed` 必须填 `resolution` 与 `verified_by`(修复者不得自证关闭);`waived` 必须挂对应闸门 waiver 记录(见下)。QA 报告中的放行条件(如「某缺陷须在下一阶段前闭环」)由 orchestrator 转为该缺陷单的 `due_gate` 字段并在对应闸门机检强制。

**返工规则**:
1. 评分 <80 或 QA 缺陷 → 自动退回 + 意见,`attempt+1`,次数以用户「Agent 高级设置→重跑次数」为准(默认 0=不自动重跑,首次不过直接走第 2 条升级人工);
2. 达到重跑次数上限仍不过 → 升级人工,附全部尝试与意见;
3. 缺陷根因在上游(如设定本身错)→ 不许下游打补丁,缺陷单改派上游,orchestrator 按 DAG 标脏并只重跑受影响链路;
4. **返修中的一切重生成受 §7E 形象红线约束**:只准复用在库概念图作形象锚、prompt 必带 style.json 风格锚,所涉概念图缺失时停手上报补齐——严禁修正环节新造人物/场景/道具形象(机检 repair_ref_anchored);
5. 通过闸门的产物视为已签字定稿,后续修改必须走变更流程(标脏重跑 / 重建签字单),不得静默覆盖。
6. **用户修改通道(2026-09-11)**:预览页「✏️ 修改」默认发给修改师 `00-orchestration/reviser`(§5),不经总制片派单;修改师改完只落 `runs/revisions/<run_id>.json` 变更记录,总制片据记录把受影响节点标脏(`state` 回 pending、note 写记录 id),`rerun_downstream=是` 才重派、否 只标脏不派;改动使 H3S/H3A/H3B 等签字过期的,按 §8 重新建签字单(H3V 例外:签字后个别组提示词改写不算过期,见 Phase 7「H3V」)。修改师的重生成同受 §7E 形象红线与 §7B 分辨率闸门约束。

**闸门放行硬约束(G0–G10 通用,含 H1–H5)**:
1. **缺陷清零机检**:闸门判定前 orchestrator 必须机检本闸门范围内的缺陷单——`status=open|fixing|verify` 的 blocker/major = 0,且所有 `due_gate` 到期缺陷已闭环;否则闸门只能给出 `verdict: PASS_WITH_WAIVER` 或 `HOLD`,不存在「带 open major 直接 PASS」。
2. **waiver 显式化**:`PASS_WITH_WAIVER` 时 gate JSON 必须逐条列出 `waivers[]`:`{defect_id, reason, signed_by, follow_up}`(follow_up = 后续闭环安排或永久豁免声明);被豁免的缺陷单状态改为 `waived` 并回链该 gate 文件。
3. **QA 建议不可静默推翻**:任一会签 QA 报告 `recommendation` 为暂缓/hold 时,闸门不得直接 signed;人工坚持放行的,按 waiver 流程记录推翻理由与签字人。
4. **人工检查项不可自我豁免**:gate 定义中的人工 QA 项未执行时闸门不得 PASS;确需跳过的走 waiver 记录。
5. **升级裁决与闸门分离**:单任务的人工升级裁决(如三次不过后选择接受)只解锁该任务,不等同于闸门/H 点签字;其接受的残留问题必须转成缺陷单进入闸门机检范围。
6. **禁止事后补票**:阶段任务与评分必须在闸门判定前完成;`eval_mode: retroactive` 仅限一次性历史修复,常态流程出现即为调度缺陷。
7. **gate JSON 统一 schema**:`{phase, gate, checkpoint, decided_by, decided_at(完整 ISO 8601 +08:00,取实际决策时刻), verdict: PASS|PASS_WITH_WAIVER|HOLD, status, waivers[], qa_reports[], inputs, note}`。
8. **人工签字必须先建单**:`human:true` 节点依赖全部完成后,orchestrator 必须立即执行 `python3 services/runtime/dispatch.py --confirm "【<checkpoint>】<审阅要点与放行影响>" --sign --project <slug>`；未收到明确「签字」不得把节点写成 `passed`(命令 stdout 由服务端归一为中文原键:界面英文等语言下用户点 Sign off / Hold 回来的仍是「签字」/「暂缓」;不要用 `--options` 传译文,只有恰好「签字」才算通过,2026-09-23)。每次总制片运行结束前必须检查 DAG 前沿，有已解锁人工节点却没有签字单时不得仅以文字汇报后关单。运行时会为漏单补建相同语义的永久签字单作为兜底，但只建单、不自动放行；用户签字后仍由 orchestrator 重做本节机检、落 gate JSON。

## 8. 人工确认点汇总

| 点位 | 时机 | 用户确认什么 |
|---|---|---|
| H1 | G2 后 | 世界圣经摘要(设定理解对不对) |
| H1A | G3 后 | 角色与资产设定:角色形象/性格/关系/声音、生物、场景环境(进美术与剧本前锁定) |
| H2 | G4 后 | 美术风格 + 主角人设图(风格锁定) |
| H3 | G5 后 | 第 1 集剧本(「剧本预览」页审看剧本拆解表:场次/人物/对白/旁白/节奏/情绪/钩子,逐块提修改意见直发负责工位) |
| H3S(每集) | p6-storyboard 后、shot-planning 前 | 本集分镜草案(「📋 故事板」页审看逐场逐镜表:编号/内容(含台词、旁白正文与挂点镜,2026-09-15)/铅笔草图 + 导演计划;草图按需出、不是签字前置;意见发总制片改分镜后重新建单;签字后 storyboard.json 再改动即视为签字过期,orchestrator 重新建单,2026-09-11) |
| H3A(每集) | G6 后、Phase 7 前 | 本集分镜设定:分镜脚本/生成组划分/旁白挂点及估时适配/逐组音频形态与无声组判定/概念图覆盖审计结果(§6A,新出场实体补图与遗漏主角标注;2026-09-30 起含本集按集新出的场景/道具/生物图)(「分镜设定」预览页审看;签字前不生成视频,签字后另有旁白实测适配机检拦在 p7-video 前,§7D);**同时确认本项目「视频提示词技能」:自动(按生效视频模型)/手选/跳过,签字即冻结快照(§7F)**;**过场设计(§9C,2026-09-26):签字卡带本集待裁决过场建议数,签字即接受剩余建议写回 shot_list(想保留硬切的边界先在过场卡点「⏭ 保持硬切」)** |
| H3V(每集) | 本集全部组 p7-prompt 后、p7-image / p7-video 前 | 本集各组视频提示词(「🎦 分镜预览」页逐组审看正文与参考图 / 参考视频 / 参考音频清单;签字前不出锚点包、不生成组视频,genmedia video 另有 `video_prompt_signed` 硬校验;缺提示词的组未清宿主拒签;签字后个别组改写不重签,整集重写才重新建单,§Phase 7「H3V」,2026-10-05) |
| H3B(每集) | G7 后、Phase 9 前 | 本集全部生成组终版 clip(「后期处理」页审看组画面/原生音频质量;签字前不进剪辑合成) |
| H3P(每集) | p9-subtitle 后、p9-post / G9 前 | 本集后期处方(「🎚️ 后期处理」页:分镜组母本上的特效/包装/画面修补/光感/调色/音效处方,A|B 比对后采纳,拼装预检通过;派单中处方未清或 post_ok FAIL 宿主拒签;签字后台账再改动即视为签字过期,orchestrator 重新建单;签字时清理旧版本文件,§9D,2026-09-11) |
| H4 | G9 后 | 第 1 集成片(试点集全片审看) |
| H5 | G10 后 | 发布签字 |

**全自动模式(2026-10-22,工作流预览页「全自动模式」勾选,按项目,默认关)**:**仅当**运行提示词注入了「全自动模式」段时适用,细则以注入段为准——上表签字点照常用 `--sign` 建单,宿主建卡即代签(stdout「签字」,签字人记 `full-auto`);各签字前置机检照常拦,被拦时 stdout 为「自动签字未通过:<原因>」,总制片自行修复后重新发起同一签字;其余 `--confirm` 按默认项代答;规约中等用户裁决 / 选择处由 Agent 按保证出片的标准自行决定并在汇报中写明。未注入该段时一律按本节人工签字执行。

> 成片方式**不设人工确认点**:G7/H3B 后终版组 clip 自动走默认路径(成片分辨率与草稿档不同时仅 upscale 超分,严禁成片档重生成;见 §7B)——H3B 签的是组内容质量,不是成片方式。

**集间推进(2026-10-09,用户设置「Agent 高级设置→多集并行」,默认关)**:
- **多集并行关闭(默认)= 按集顺序**:同一时刻只推进一集。当前集 = 集号最小、仍有节点未到终态(done/passed/passed_human_override/skipped/cancelled/waived)的那一集,发布环节 `p11-*` 不计;带集号的节点(含 Phase 5 剧本类分集节点)只派当前集的,集内各组/镜/场景照常按依赖并行扇出;当前集全部节点结束才派下一集。当前集停在签字点、暂缓或 blocker 时不改推后续集(总制片守则「blocker 挂起 ≠ 停机」在此只指项目级节点与当前集内节点);已完成的集被标脏回到未结束时它即成为当前集,先补完再继续。不带集号的项目级节点不受限。
- **多集并行开启 = 试点集策略**:第 1 集全流程走通并经 H4 签字后,后续集才批量并行,以免风格/质量问题被放大到全季。
- 宿主口径:`python3 services/runtime/dagcheck.py --project <slug> --frontier` 实时读该设置,列当前集、可派节点与「按集顺序暂缓」的后续集节点;空转看门狗唤醒与闸门补建签字单同口径剔除暂缓节点,当前集卡住(无可派、无待签)时按小时提醒用户。

## 9. 生成模型调用(genmedia 统一模块)

图像/视频生成的**渠道与模型由用户在 Web 客户端「生成服务」页配置**(落盘 `data/.videoagents/genconfig.json`),
生成类 Agent 一律通过统一模块调用,**不自行挑选模型、不直连各家 API**:

> **Agent 级模型配置**:每个 Agent 可在控制台(对话页「模型」按钮)单独配置执行引擎/文字模型,
> 落盘 `data/.videoagents/agentmodels.json`,优先级高于全局设置;未单独配置时按分类默认。
> 图像/视频渠道**只有**「生成模型」页这一处全局配置,不按 Agent 覆盖(曾支持,因易被遗忘已移除)
> (机械活→claude·sonnet;分析/评分→codex·gpt-5.5;创作核心→claude·opus)。
> 派单时该配置自动生效。**报错/返工禁止切换执行引擎**;总制片不得用 `--engine` 覆盖成员引擎
> (服务端会忽略换引擎请求)。同引擎内如需指定模型可用 `--model`。
> **赛马(改派多 Agent 并行重做同一任务、择优交付)仅限用户明确下令,严禁自行发起**,且赛马同样不换引擎。

> **NSFW 模式的路由由宿主/genmedia 完成,成员不参与(2026-09-25;仅当运行提示词含「## NSFW 模式:开启」一节时存在,关闭时无此路由)**:备用语言/图像/视频模型在「设置→高级→NSFW 模式」配置,按工单 `nsfw: true`(§6)、组标记(shot_list / group_settings)与审核拒收兜底(§5)自动生效;成员**不得**为此传 `--engine/--model`、自选渠道或改 genconfig。
> `python3 modules/genmedia.py info --group epNN/grpNNN` 显示「🔞 NSFW 路由(…)」即该组已路由;调用中 stderr 出现 `[genmedia] NSFW 兜底: …` 或产物 `<output>.meta.json#nsfw_route {reason, provider, model, error, at}` 时,原文抄进 result.json 回执。
> 备用渠道配了但不可用(无 Key)= genmedia 直接报错、不回落主模型,照常上报;该模态未配备用则只 WARN 并按主渠道继续。本模式只决定用哪个模型,不放松 11-qa/content-safety 与平台分级审查。

```bash
# 查看当前生效渠道与模型(接工单后先跑一次,把结果记入产物 meta)
python3 modules/genmedia.py info

# 生成图像(关键帧/概念图/参考图)
python3 modules/genmedia.py image \
  --prompt "<英文正向 prompt>" --negative "<负面词>" \
  --output assets/keyframes/ep01/sh014/first_01.png \
  --aspect 16:9 \                       # 或 --size 2560x1440 精确尺寸
  --ref assets/concepts/characters/CHAR-0003/sheet.png \  # 参考图可多张(角色整版三视图 sheet/分镜背景图 plates/<key>.png;俯视图不进视频 refs)
  --n 4                                 # 候选张数,>1 时自动加 _01.._04 后缀

# 生成视频(组 clip;Seedance 2.0 多镜头多参考图模式,默认路径)
python3 modules/genmedia.py video \
  --prompt "<组级多镜头 prompt:Shot 1:.../Shot 2:...,素材按 [Image N] 引用,{对白}>" \
  --output assets/clips/ep01/grp005.mp4 \
  --ref assets/concepts/characters/CHAR-0001/sheet.png \      # 角色整版三视图(复用锚直接用概念库原路径,2026-08-24 引用化;新生成锚才用 keyframes/ 包内路径)
        assets/concepts/scenes/SCN-0012/plates/LGT-0012-01_b090_h2_x-4_z5_f27.png \   # 分镜背景图(每镜镜首/镜尾空场景图,2026-09-09;俯视图/九宫格不进 refs)
        assets/clips/ep01/grp004.last_frame.png \  # 前组尾帧续接锚(首组无此项)
  --ref-video assets/whitebox/ep01/grp005/camera.mp4 \   # 白模画面视角参考视频 [Video 1](2026-09-07,「人物精确空间位置」开启且组 json 有 video_refs 时按序传;2026-09-08 起白模只有这一路,不再有俯视 top.mp4)
  --audio-ref assets/audio/voice/refs/CHAR-0001_voiceprint.mp3 \
              assets/audio/voice/refs/CHAR-0002_voiceprint.mp3 \  # 对白组=每个说话角色各自的 voiceprint 样本(≤3 段且总时长 ≤15.2s=方舟硬限,audioref_total_le_15s,样本 ≤5s/段;按年龄形态选 variant 版;prompt 逐角色 @Audio N 绑定,仅锚嗓音特点,§8A:严禁写"原样使用人声/口型同步"类指令)
  --generate-audio on \
  --return-last-frame assets/clips/ep01/grp005.last_frame.png \
  --duration 15 --aspect 16:9 --resolution <按「输出设置」草稿/成片档>
# 注意:--ref(≤9 张,建议 4–5)与 --first-frame/--last-frame 互斥;
#      参考图/首尾帧无最小像素门槛(旧「≥3,686,400 像素火山硬限」2026-09-01 实测已不存在,废止;
#      新生成锚点图仍按平台统一出图规格 2560x1440 / 1440x2560 / 2968x1272(21:9)出图,复用图/尾帧原样可挂);
#      含人脸参考图被 PrivacyInformation 拒收=该图未入虚拟人像资产库(asset:// 提交即过审),上报后入库重提,
#      不改图、不彩铅化、不回派 character-concept 改画风(2026-10-07,照片级写实面孔照常用);
#      长镜头续接素材(前组尾帧图/尾段视频)在资产库启用时由 genmedia 提交前自动入库(2026-10-09);
#      Seedance 2.0 时长须 [4,15] 整数秒或 -1(模型自定),不支持 --seed。
#      【仅当视频模型为 Seedance 2.5(doubao-seedance-2-5-260628 / dreamina-seedance-2-5-260628)时】:
#      时长放宽为 [4,30] 整数秒或 -1(单段 30s 直出);参考上限 30图/10视频/10音频,
#      参考音频与参考视频总时长各 ≤30s;支持纯音频参考(无需搭配图/视频);分辨率
#      480p/720p/1080p/4k(1080p/4k 为 10bit H.265,genmedia 下载后自动转 H.264,无需处理;
#      2k 落到 1080p,360p 升到 480p);首帧/首尾帧任务 ratio 仅 adaptive
#      (genmedia 自动改写,输出与首帧图同比)。组时长与参考数量的**取用上限仍以项目
#      「视频模型设置」为准**,不得因模型能力放宽而超出该设置。
#      【仅当视频模型为 Seedance 2.5 Flash(doubao-seedance-2-5-flash-261115 / dreamina-seedance-2-5-flash-261115)时】:
#      除参考上限收窄为 10图/5视频/5音频、分辨率仅 480p/720p(更高档 genmedia 自动压 720p)、
#      且不支持样片模式外,其余同上条 Seedance 2.5。

# 生成视频(单镜首尾帧图生视频;兜底路径,组生成不达标时逐镜重做)
python3 modules/genmedia.py video \
  --prompt "<视频 prompt,含运镜描述>" \
  --output assets/clips/ep01/sh014.mp4 \
  --first-frame assets/keyframes/ep01/sh014/first_01.png \
  --last-frame  assets/keyframes/ep01/sh014/last_01.png \
  --duration 4 --aspect 16:9 --resolution <按「输出设置」草稿/成片档>

# V2V 定向修改(局部穿帮修复;Seedance 2.0 编辑能力,video-generation 按 repair_mode:
# v2v_edit 缺陷单执行——服饰/道具/元素级穿帮优先走此路,成本远低于整组重 roll)
python3 modules/genmedia.py video \
  --prompt "将视频1中<穿帮对象与改法>,其余画面、人物动作、运镜、节奏与声音保持完全不变" \
  --output assets/clips/ep01/grp012.mp4 \
  --ref-video assets/clips/ep01/archive/grp012_<时间戳>/grp012.mp4 \
  --ref <正确样式参考图,可选;涉人物/场景/道具形象时必须取 assets/concepts/ 在库概念图,严禁临时新生成样式图(§7E)> \
  --generate-audio on --duration <与原组一致> --aspect 16:9 --resolution <草稿档>
# 注意:--ref-video ≤3 个、单个 2-15s 且总时长 ≤15s、单文件 ≤45MB,与首尾帧互斥
#      (仅当视频模型为 Seedance 2.5 时放宽:≤10 个、单个 2-30s 且总时长 ≤30s;且 2.5 的
#      视频编辑任务 ratio 仅支持 adaptive、duration 仅支持 -1(自动与输入视频等长),
#      视频延长任务 ratio 仅支持 adaptive,违规将异步报错 InvalidParameter.TaskTypeConstraint);
#      方舟要求 reference_video 为公网 URL:参考视频自动上传对象存储换预签名链接,
#      需先在 Web 控制台「设置 → 存储与图库」配好存储渠道(火山 TOS/阿里 OSS/腾讯 COS/
#      S3 兼容,生效=选中标签页;SDK 按需装 tos/oss2/cos-python-sdk-v5/boto3);
#      素材引用一律「视频n/图片n」序号;输入视频秒数计费(含视频输入档);
#      输出是整段重渲染——visual-qa 复检必做,对白组(满足 §8A voice_f0 适用条件时)另跑
#      code/voice_f0_check.py 声学快检(FAIL 即回退整组重 roll)。

# 生成音乐(BGM;music Agent 后期专用,严禁在组视频 prompt 里生成音乐)
python3 modules/genmedia.py music \
  --prompt "<英文音乐描述:曲风/情绪/乐器/节奏,Lyria 3 Pro 可含歌词>" \
  --output assets/audio/bgm/ep01/ep01_bgm_02.mp3 \
  [--duration <秒>]                     # elevenlabs(Eleven Music):3–600s,可按 cue 时长精确出段;comfyui(ACE-Step):1–240s;openrouter 忽略;省略=模型自定
# openrouter 时长由模型决定:Lyria 3 Pro 完整歌曲、Lyria 3 Clip 30s 片段/Loop;格式按扩展名
# (openrouter:mp3/wav/flac/opus;elevenlabs:仅 mp3/opus,force_instrumental 由「生成模型」页配置,默认纯音乐)。

# 音效 / 环境床音兜底贴片(2026-10-06;仅 sound-effect / ambience 接到缺陷单要求补做贴片时用,平时不跑——
#          组视频的音效与环境声由视频模型随片生成,这条不是默认产出)
python3 modules/genmedia.py sfx \
  --prompt "<英文声音描述:声源/材质/空间感,不写音乐与人声>" \
  --query "<2–3 个英文关键词,如 sword clash>" \
  --output assets/audio/sfx/ep01/patches/sh014_sword_clash.wav \
  [--duration <秒>]                     # Openverse 0.5–120(素材更长时截到该长度)、直连 0.5–30、Fal 托管 0.5–22;省略=模型自定 / 素材原长
  [--loop]                              # 环境床音:出可无缝循环的一段(写到 assets/audio/ambience/epNN/patches/)
  [--count <1-4>]                       # 候选条数;生成渠道每条单独计费,缺陷单没要求多条就用默认 1
# 渠道 = 「生成模型」页音效段(2026-10-20;genmedia.py info 的 sfx 行回显):
#   code(代码音效,新装默认)不检索不生成:为这条补做写 Python 合成脚本(按 CODE_AUDIO_OUT 写 wav,CODE_AUDIO_LOOP=1 = 要循环),
#     加 --script <脚本.py>、不加 --query;脚本契约见 agents/workflows/codevideo.md
#   openverse 检索 Openverse 收录的现成音效(CC0 / 公有领域,设置页可加 CC BY),不生成、不计费;检索词取 --query,
#     接口要求所有词都命中,长句搜不到,省略 --query 时从 --prompt 提取并逐个减词重搜;没搜到合用素材时换一两组关键词,
#     仍没有就如实上报,不得自行加 --provider 改走付费生成渠道。--loop 时从素材截一段、首尾交叉淡化成循环并峰值归一。
#   elevenlabs / fal:ElevenLabs Sound Effects v2 按 --prompt 生成(忽略 --query);Key 留空沿用音乐 / TTS、图像 / 视频段已填的。
# 非循环音自动裁首尾静音并把峰值归一到 -3 dBFS(成片电平仍由 audio-mixing 定);生成的循环音不裁不调。
# 同名 .meta.json 的 sfx 段记来源(license_source;Openverse 素材另有 sfx.openverse 作者 / 许可 / 原链接 / 署名文字,
# attribution_required=true 的须片尾署名)、提示词与实测时长 / 电平,copyright 终审按此核对。

# TTS 干声(narrator 旁白后期轨、voice-generation 角色 voiceprint 样本——样本仅作 reference_audio 嗓音特点锚,严禁进成片对白,§8A 红线;
#          角色音色先查项目级选角注册表 assets/audio/voice/casting.json,缺条目先登记,§8A;
#          项目「对白配音=后期配音」时的对白逐句 TTS 不直接调本命令,统一走 code/dub_group.py(内部调 generate_tts 并按开口时段贴合,§8C))
python3 modules/genmedia.py tts \
  --text "<旁白/台词文本>" \
  --output assets/audio/narration/ep01/ep01_narr_003.mp3 \
  [--character <CHAR-ID;ComfyUI 角色音色样本必传,旁白不传>] [--variant <年龄形态>] \
  [--voice <音色;仅音色库模式:角色配音按 casting 登记的传(OpenRouter=音色名、火山=speaker 名、MiniMax / ElevenLabs=voice_id、本地音色库=条目文件名),候选见 voices 子命令;旁白不传(按旁白声线卡,无卡时宿主自动取旁白型音色);音色设计模式禁传>] \
  [--speed 1.0] [--instructions "<语气/情绪指令;OpenAI 系模型生效,火山注入情绪指令,ComfyUI 参与音色匹配>"]
# 音色库候选(仅音色库模式;宿主自动拉取音色库并按人物声纹卡打分,输出 JSON;音色设计模式下只返回说明):
#   python3 modules/genmedia.py voices --character <CHAR-ID> [--variant <形态>] [--search <关键词>] [--top 8] [--refresh]
#   ElevenLabs 另有 --scope library --search <词>(搜公共音色库,只推荐)与 --add <voice_id> --owner <public_owner_id>(加入账号,占音色位,仅工单明确要求时用)
# 本地音色库(VideoAgents / ComfyUI 的音色库模式):读取项目角色设定并按内置音色目录 modules/timbre_catalog.json(索引远端 ComfyUI-Index-TTS/TimbreModel 音频库,首次使用自动下载缓存到 data/TimbreModel/)自动选取、上传参考音频;--voice 只可传 casting 登记的条目文件名；项目目录内没有 WAV/MP3 不构成阻塞。旧云渠道 casting 的 eve/ara 等音色名不能传给 ComfyUI,切换渠道后须自动重选并更新 casting。
# **仅当** VideoAgents / ComfyUI TTS 渠道是音色设计模式时(`genmedia.py info` 回显「模式=音色设计」;音色库模式按上一行):输出文件名以 `_voiceprint` 结尾(出角色/旁白嗓音样本)= 宿主自动走 Voice Design,按 voice.json 声学字段(旁白按声线卡/--instructions)拼嗓音文字描述出声,不用参考音频;其余合成(对白/旁白)= 自动走 Voice Clone,参考音频取项目冻结样本 `assets/audio/voice/refs/<CHAR>[_<variant>]_voiceprint.mp3`(旁白 NARRATOR_voiceprint.mp3);人物样本缺失直接报错(先出样本),旁白样本缺失则按声线描述直接出声并在 stderr 提醒。调用方式不变(照传 --character/--variant,禁手填 --voice);casting 的 tts_voice 此时留空，登记 voice_desc，冻结样本按角色和形态自动定位。
# **仅当** TTS 生效渠道为 VideoAgents 时(「生成模型」页 TTS › VideoAgents 分 Voice Design 模型 / Voice Clone 模型两个下拉,默认 qwen3tts-voicedesign / qwen3tts-clone):同上一条口径——输出文件名以 `_voiceprint` 结尾 = 宿主自动用 Voice Design 模型按嗓音文字描述出样本(描述来源同上);其余合成 = 自动用 Voice Clone 模型,参考音频优先取项目冻结样本,样本缺失才回退 TimbreModel 选型。Voice Design 模型在服务端未声明嗓音描述参数(`instruction`,后端 TTS 契约正式名;兼容 `instruct` 等旧名)时,宿主在 stderr 提醒并改按 Voice Clone 处理。调用方式不变。
# 火山渠道模型为 seed-audio-1.0(Doubao-音频生成 1.0,描述定制嗓音)时同 ComfyUI 纪律:角色传 --character、旁白靠 --instructions 描述声线,禁传 --voice;声线描述由 voice.json 声学字段自动拼装,项目已有冻结 voiceprint 样本时自动作 @音频1 参考锚(逐句/逐段合成不漂音色,§8A)。
```

Python 内调用(批量循环时省进程开销):`from modules.genmedia import generate_image, generate_video, generate_music, generate_tts`。

| 渠道(按配置自动路由) | 图像 | 视频 | 音乐 | TTS | 说明 |
|---|---|---|---|---|---|
| OpenRouter | ✓ | ✓ | ✓ | ✓ | 云端;视频异步轮询;Seedance 2.0/2.5(bytedance/seedance-2.0、bytedance/seedance-2.5)与 MiniMax H3(minimax/hailuo-3,仅 2K、5-15s、无 seed)支持多参考图/参考视频/参考音频(input_references,上限同各自直连,参考视频需配置对象存储(设置 → 存储与图库)),其它视频模型仅首尾帧;音乐流式返回(Lyria 3 Pro 整曲 / Clip 30s);TTS 走 /audio/speech 字节流 |
| 火山引擎(方舟) | ✓ | ✓ | — | — | 云端;图像 Seedream 系列同步返回,视频异步任务自动轮询 |
| BytePlus(海外 ModelArk) | ✓ | ✓ | — | — | 云端;与方舟同构 API(ap-southeast-1),Seedream/Seedance 模型 ID 无 doubao- 前缀(Seedance 2.0/2.5 为 dreamina-seedance-2-*) |
| Fal | ✓ | ✓ | — | — | 云端;queue.fal.run 异步队列。图像:托管 Seedream 5.0 Lite/Pro/Flash/4.5、Nano Banana 2.1/Pro/2、GPT Image 2.5 Sunburst/Flare(即 ChatGPT Images 2.5)、GPT Image 2、FLUX.3、FLUX.2 Pro/Max、FLUX Kontext Max、Qwen Image 3、HunyuanImage 3.0、Ideogram V4.5(带 `--ref` 时第一张是被编辑的底图,其余 ≤4 张才是参考图),模型 ID 填家族前缀(fal-ai/bytedance/seedream/v5/lite、google/nano-banana-2.1…),无参考图走文生图端点、有参考图自动切 edit/multi;Key 图像/视频段共用。视频:托管 Seedance 2.0/2.5、MiniMax H3、Kling 3.0/4.0、Wan 3.0 等端点;模型 ID 填家族前缀(bytedance/seedance-2.0、minimax/h3、fal-ai/kling-video/v3/pro、kling/v4、alibaba/wan-3.0),genmedia 按输入自动补 text-/image-/reference-to-video 任务段;Seedance/Kling 无 seed 入参;Wan 3.0 单段 2-30s、参考 10 图/5 视频/5 音频(视频、音频各合计 ≤15s);Kling 4.0 单段 3-30s、720p/1080p、参考 10 图/5 视频(每段 3-30s、合计 ≤30s),不收参考音频,提示词里的 [Image N] / [Video N] 由 genmedia 换成 Kling 的 @Image1 / @Video1,宽高 <700px 的参考视频(白模 camera.mp4)提交前自动放大;Kling 3.0 仍只有首尾帧。**清单以外的 Fal 模型(2026-10-06)**:用户在「🎨 生成模型」页 Fal 标签页「搜索 Fal 模型」选来的模型(如 Veo、Kling 其它版本),genmedia 按 Fal 模型目录里该端点的参数表组请求体——时长 / 分辨率 / 画幅取该端点可选值里最接近的并在日志里说明,端点收不下的输入(尾帧、参考图 / 视频 / 音频)直接报错;遇到这类报错如实上报,不要改命令硬凑。**中断续接(2026-10-06,仅 Fal 渠道)**:任务一建成 genmedia 就把 request_id 记进在途任务台账(`data/.videoagents/pending_tasks/`);命令中途被掐(工具超时等)后,**同一条命令原样重跑**会接着等原任务,不重新提交、不重复计费(日志出现「续接未完成的 Fal 任务」即是);改了提示词或参考素材 = 另一个请求,会重新提交。只想取回、确保不提交时用 `python3 modules/genmedia.py reclaim --output <原路径>`(Fal 不必给 --task-id) |
| ComfyUI | ✓ | ✓ | — | — | 本地;视频必须在设置页配好 API 格式工作流 JSON,占位符见模块头注释 |

**生成类 Agent 的纪律**:
1. 每次生成把「渠道/模型(`info` 输出)、seed、prompt、参考图」写入产物 `meta.json`,保证可复现;
2. 换 seed 重 roll 用 `--seed`;候选批量用 `--n`,不要自己写循环脚本拼文件名;
3. 生成失败(未配 Key、渠道超时、内容拦截)**如实写入回执并上报,严禁伪造或占位产物**;
4. 模型能力不满足工单要求(如运镜类型不支持)→ 上报 orchestrator,不擅自降级替换。
5. **仅当工单要求改动一张已有图片(镜像 / 旋转 / 裁切 / 缩放)时**:用宿主 `python code/image_edit.py <图片> --flip-h|--flip-v|--rotate N|--crop x0,y0,x1,y1|--resize WxH`,它按**原编码**写回并自动备份原件;不要自己用 PIL `im.save('x.png')`。原因:本库图像资产按契约一律叫 `*.png`,但图像模型返回的是 JPEG 字节、genmedia 原样落盘——`.png` 只是名字,内容以文件头为准;按扩展名另存会变成 4–5 MB 的真 PNG,作为参考图内联时请求体过大被接口拒绝(HTTP 400 `Error when parsing request`,2026-09-20 fengshen3 SCN-0036 镜像改图后全景出不了图)。确需自己写图时(叠标注、合成等)无透明通道的一律 `im.convert('RGB').save(path, 'JPEG', quality=92)`(文件名照契约不变),带透明通道的才存 PNG。不改图的工单不适用本条,不要为此巡检或批量转码存量图片。

## 10. Agent 插件机制(团队扩展)

内置 Agent 覆盖「小说→视频」主流程与音频配画 / 数字人 / 混剪三种项目类型(§11);其余衍生业务(如基于世界圣经的衍生小说创作)
通过**声明式插件**扩展团队,不改内核。插件不含任何可执行代码——SOUL.md 即身份、YAML 即流程,
与内置 Agent 享受完全相同的派单/评审/闸门待遇。编写规范详见 `plugins/README.md`。

### 10.1 插件包格式

```
plugins/<plugin-name>/
├── plugin.json            # manifest(JSON,服务端零 yaml 依赖;字段见下)
├── README.md              # 插件说明(建议)
├── agents/
│   └── <NN-category>/<name>/SOUL.md   # 沿用 agents/_TEMPLATE.md 骨架,零新约定
└── workflows/<name>.yaml  # 可选:插件独立流程 DAG(与 agents/workflow.yaml 同构)
```

`plugin.json` 核心字段:`name`(须与目录名一致)、`version`、`description`、
`categories`(新类别注册:`{"13-derivative-fiction": "衍生创作"}`,编号沿用 13+ 段避让内置 00–12)、
`agents`(成员清单:`[{"id": "13-derivative-fiction/prose-writer", "stateless": false, "dispatcher": false}]`;
也可把成员放进内置类别如 `11-qa/`,前缀规则照常生效)、
`workflows`(流程 DAG 文件相对路径)、`outputs_ns`(产物命名空间,如 `derivative`——插件产物一律写
`data/projects/<slug>/<outputs_ns>/` 内,runs/、qa/defects/ 等通用记录不受限)、
`requires.artifacts`(前置产物声明,如需正史 `bible/` 冻结)。

### 10.2 发现、启停与生效

- **复制目录进 `plugins/` 即安装**(或 Web 控制台 ⚙️ 设置 →「插件」页上传 zip);**默认停用**,
  须在「插件」页手动启用。manifest 校验不过(id 撞名/缺 SOUL.md/JSON 损坏)的插件整体不注册,错误在「插件」页可见。
- 启用后:成员出现在控制台左侧列表(按类别编号归组),可对话、可被 orchestrator 派单;
  系统提示词自动注入其插件身份(所属插件、流程文件、产物命名空间);
  orchestrator 的系统提示词自动获得「已启用插件」清单与调度纪律。
- **agent id 全局唯一**:与内置团队或其他插件撞名的成员会被拒绝注册(错误可见),先到先得。

### 10.3 插件流程的调度纪律

1. 插件 `workflows/*.yaml` 与主 `workflow.yaml` **同等地位**:机器可读 DAG,约定(for_each 扇出、
   validation 三道闸、gate/human)完全一致;节点 id 用插件自己的前缀(如 `nv0-premise`),不与主流程冲突。
2. orchestrator 接到插件业务后,把插件 DAG 节点**并入项目 `runs/dag.json` 统一跟踪**
   (可与主流程共存),改完照常 `dagcheck.py --strict`。
3. 工单格式 §6、运行记录三件套 §6.1、评分与缺陷单 §7、文件名 ASCII 红线(§1 原则 9)对插件任务同等生效;
   人工签字点用 `--sign`,与 H1–H5 同规格。
4. `requires.artifacts` 未满足时先补主流程对应阶段,不得硬跑。
5. 插件若产生新设定,**不得写入正史 `bible/`**——写自己命名空间下的 `bible-delta/`,
   升格进正史必须走 memory-bible 仲裁 + 用户签字(见 memory-bible SOUL.md「衍生分支圣经」)。
6. **主流程分支联动跳过(`main_dag_on_start.skip`,可选声明)**:插件流程 YAML 可声明顶层
   `main_dag_on_start.skip`——与本插件业务无关的主流程节点清单(`p4-*` 为前缀通配,匹配含按集
   展开后的一切以 `p4-` 开头的节点;闸门 `g4` 等为精确 id)。orchestrator 在把插件 DAG 节点并入
   `runs/dag.json` 的**同一次改动**中执行,条件白名单:
   - **仅当清单内主流程节点全部处于未开工状态(pending/template/blocked)** 才执行:命中节点
     state 置 `skipped`,并写 `skip_reason`(注明插件名与「可恢复」);
   - 清单内**存在任一已开工节点**(dispatched/running/failed/done/passed/passed_human_override/expanded)
     即视为该分支业务进行中,**一个也不跳**,仅在汇报中说明;
   - 用户在同一指令中明确要求同时推进被跳分支(如「小说和视频都做」)时,不执行跳过。
   `skipped` 是挂起不是放弃:用户其后要求推进对应业务(如视频成片)时,orchestrator 把这些节点
   恢复 `pending` 重新排产。依赖为 `skipped` / `waived` 的视为已满足(`cancelled` 不算),闸门判定与宿主待办前沿同口径
   (`dagcheck.py --frontier`、空转看门狗、闸门补建签字单都按此算;如 g3 不因 p3-voice/p3-lighting
   被跳过而阻塞签字);仅当人工闸门(`human`)的依赖全部是 `skipped` / `waived`、没有一个真正完成时,宿主不把它算作
   已解锁、不发签字单——这种闸门在本流程里无判定对象,应随所属分支一并列入清单。清单须覆盖本流程不适用的全部主流程节点
   (含 g0 与 g6s/g6w/g7p/g9p 这类阶段内闸门;`p0-parse-*` 只匹配按批展开的 `p0-parse-bNN`,模板节点 `p0-parse` 另列),
   漏列的节点在上游被跳过后会出现在待办前沿上(看门狗据此反复唤醒总制片)。每次改动照常 `dagcheck.py --strict`。首个使用方:derivative-fiction
   (小说只依赖正史 bible/,跳过 p3-voice/p3-lighting 与 p4–p11 全部视听制作节点);
   fusion-fiction 直改正史喂回视频主流程,**不适用**本机制。

### 10.4 安全红线

- SOUL.md 会**逐字注入模型系统提示词**,插件即提示词注入面——**安装第三方插件前必须人工审阅全部内容**。
- 插件是纯声明式的(plugin.json + SOUL.md + workflows YAML),**不允许包含可执行代码**;
  Agent 运行期为完成任务写的一次性脚本照常落项目 `code/`,与内置成员同规。
- 产物越出 `outputs_ns` 命名空间写入(尤其改写正史 bible/、其他插件命名空间)按调度缺陷处理。


### 白模参考视频扩展流程（2026-09-07）

项目「输出设置 → 人物精确空间位置」开启时（默认开；2026-09-07 起该开关的含义即「用白模摄影机视角视频给视频生成定位人物」，用户工单单独要求白模预演时同此），orchestrator 在本集布局包完成后为**本集用到且尚未建模的场景**派 `05-scenes/scene-modeling`(p6-scene-model,2026-09-30 起按集建模,已建模场景跨集复用)，产出带米制尺度与几何体的 `bible/scenes/<sid>/whitebox.json`（2026-09-09 起：`dimensions_m` X:Z 必须与 `layout_top.png` 图幅同比、室内墙体/门洞按图量出而非按文字猜、图上没有的墙不加，交付前过宿主机检 `python code/whitebox_layout_check.py --project <slug> --scene <SCN-ID>`（机检 `whitebox_layout_ok`：比例偏差 >2% 或几何越出图幅 FAIL，并出 `assets/concepts/scenes/<sid>/whitebox_overlay.png` 叠图供逐段目视核对））；在分镜定稿、blocking、camera-movement、continuity-planning 完成后，逐集派 `07-directing/whitebox-staging`，写各组数值时间线并调用宿主 `code/render_whitebox.py --project <slug> --ep <ep> --compile-only [grp…]` 只编译落盘供预览页 3D 审看，交付前另跑 `code/concat_whitebox.py` 出整集白模样片供用户签字前连续审看（2026-10-10：预览版组视频落 `directing/<ep>/whitebox/preview/`，本机渲染、不写 `assets/whitebox` 正式 manifest、不接线，不算导出；签字后导出时白模没再改的组直接转正，docs/whitebox.md「签字前出样片」）；**2026-09-09 起正式导出须先经用户签字**：人工闸门 `g6w`「H3W-白模确认」签字后再派 `07-directing/whitebox-staging` 导出工单（`p6-whitebox-export`；2026-09-10 起原 whitebox-export 工位并入白模调度）运行 `render_whitebox.py`（不带 --compile-only）保存摄影机视角视频（白模只导出 camera.mp4，不再导出俯视 top.mp4），机检 `whitebox_videos_exported`（`--verify-export`）；导出完成后派 `08-video-gen/shot-plates` 生成分镜背景图（见下节），再进 H3A。两页空间预览默认俯视，手动导出按钮已移除。规约目录为 `assets/whitebox/<ep>/<grp>/`，含 camera.mp4 和 manifest.json。源数据、画幅/帧率或渲染器变更时重出，文件缺失补齐，完整且匹配的已有视频可复用。场景建模 Agent 修改几何后，对引用此场景的每个已有分镜集执行同命令 `--scene <sid>`，刷新所有受影响组；首次场景建模尚无分镜时记录并交接白模调度工位。--check-only 仅检查，不能替代交付；编码失败非零退出、保留旧视频并报告失败，不得宣称新视频已保存。两个工单在对应分镜确认前完成，已有非空间流程不强制补派。基础数据、比例、姿态、继承/切换和导出验收统一遵循 `docs/whitebox.md`，不得复制渲染器到项目。整集白模样片（2026-09-08，原名白模合辑）：用户在成片发布页或分镜预览页顶部「🧊 白模样片」板块点「重新生成白模样片」即派单本工位，用宿主 `code/concat_whitebox.py --project <slug> --ep <ep>` 把本集各组 camera.mp4 按组序拼成 `assets/whitebox/<ep>/<ep>-camera.mp4`（缺组先补出，不得自写拼接；2026-09-11 起 CLI 自动烧入对白/旁白字幕，不得自写字幕）。**白模待决项（2026-09-09）**：调度时拿不准的取舍写计划 `issues[]`（按默认取舍照常编译），用户在预览页组卡「⚠ 待决项」按钮或聊天裁决→宿主写 `directing/<ep>/whitebox/decisions.json`（CLI `code/whitebox_issues.py`）→回派 whitebox-staging 套用并回写源文件；H3W 签字卡自动带摘要，阻断级未清拒签，建议级签字即接受默认取舍（docs/whitebox.md「待决项与用户裁决」）。

**白模视频 → 视频生成参考视频（2026-09-07）**：开关开启时，`render_whitebox.py` 导出后自动执行 `code/sync_whitebox_refs.py --write`，把该组 `camera.mp4`（画面视角，`[Video 1]`）写进组 prompt `video_refs`（2026-09-08 起白模只导出这一路，不再有俯视 `top.mp4`，原 `output.whitebox_top_video` 键废止）并在 `Shot 1:` 前插入固定段 `Whitebox reference: …`（camera-view 视频作用）+ `Whitebox legend: <color> figure = <label> (<CHAR id>); …; eyes/nose tip = facing`（颜色↔人物取自 `directing/<ep>/whitebox/episode.json` actors，含骑乘生物同色与群演；2026-09-09 起只列在摄影机视频里实际出现者）+ `Whitebox facing: … shot k of n (shNNN) <label> facing the camera | in side profile, facing screen-left/right | with back to the camera …`（2026-09-09 起：按计划每镜机位与人物 yaw(+torso_yaw+head_yaw) 推导的**开场**相对镜头朝向，front/三分正/侧面/三分背/back，遮挡/画幅外/摄影机在身体里的不列；只写每镜开场那一刻，镜内转头/转身/运镜的变化由 prompt 工位在 Shot 段正文写；背影靠白模视频传不到模型——白模背影=无眼鼻标记——只能靠这句与 Shot 段文字；机检：缺=WARN、过期=FAIL、背影镜正文无背影字样=WARN）+ 禁白模外观句，`Global constraints:` 并入 `No whitebox look …`。预算按本组生效视频模型：Seedance 2.0 参考视频 ≤3 个、总时长 ≤15s；2.5 ≤10 个、≤30s；comfyui/runninghub 不支持参考视频则不挂，场景锚由分镜背景图承担(俯视图/九宫格不进 refs)。prompt 工位产出 prompt 后必跑一次 `--write`，机检 `whitebox_ref_bound`（同脚本不带 `--write`）；video-generation 按 `video_refs` 顺序传 `--ref-video`（方舟/MiniMax 参考视频须公网 URL，须先配置「设置 → 存储与图库」）。**参考视频由用户管理与超限处理（2026-09-07）**：分镜预览组卡「🎬 视频」弹窗列出本组全部 `video_refs`（`[Video N]` 编号与正文同号，可播放），支持本地上传（落 `assets/uploads/<ep>/<grp>/`，prompt 重出时须补写该编号说明句）与二次确认删除（流水线注入的白模/尾段视频强确认后可删，正文引用自动重排、固定说明段回滚；流水线重跑同步脚本会按预算重新挂回）；弹窗与组卡按本组生效模型硬限（2.0：≤3 个/≤15s；2.5：≤10 个/≤30s；H3 按 ≤3 个/≤15s）汇总总时长并黄条标出超限——**超限只提示不代删，由用户决定删参考视频或「🎛 模型」换上限更高的模型**；prompt/video-generation 工位遇超限一律上报、不得自行删减（genmedia 提交前同口径硬校验兜底）。

**分镜背景图（shot plates，2026-09-09）**：白模导出完成后由 `08-video-gen/shot-plates` 运行宿主 `code/render_shot_plates.py --project <slug> --ep <ep>`：每镜按白模镜首机位出一张「空场景实拍感背景图」作组视频参考图（运镜分档：静态/推拉变焦/摇俯仰只出镜首；横移跟拍位移 < 机位到主体距离 10% 按静态、否则镜首 + 镜尾；复杂轨迹镜首 + 镜尾；镜尾图以镜尾白模帧为第一参考图、镜首成图为第二参考图、同 seed）。先查场景母图库 `assets/concepts/scenes/<sid>/plates/index.json`（**母图制，2026-09-14**：每个机位只出一张广角母图——同场景同方案、同一机位范围（水平距 ≤ 2 m 且 ≤ 主体距离 80%、机高差 ≤ 0.5 m）且本镜视锥落在母图画幅内的镜，直接引用该广角母图整图作背景参考（不按本镜焦距裁窄——裁窄后画面信息太少，视频模型会自行发挥不存在的元素），不出图；反打/换时段/跨机高档不派生；此前「朝向 ±20°/机位 6 m/fov ±15° 容差复用 + 中心裁切」与逐镜按本镜焦距直出已废止：窄焦距的全景重投影只剩一块纹理，模型会把整间屋重造），缺母图的机位才用场景全景按母图机位重投影 + 场景描述 + 光照方案 prompt_fragment_en + 机位事实（罗盘朝向/画左画右/机高/焦距与视场/画内清单/画外清单）出一张广角母图（垂直视场 ≥55°、长边 2880 且面积 ≤ 4.6 MP，控制台默认图像模型）。集索引 `directing/<ep>/shot_plates.json` 只记指纹与文件；`code/sync_shot_plates.py --write` 把本组各镜背景图按镜序插进组 prompt refs（角色/生物 sheet 之后）并写 `Shot plates:` 固定段，同时剔除残留的俯视图/九宫格 refs 与 `Spatial layout:`/`Map usage:` 句并重排 `[Image N]`；机检 `shot_plate_bound`（同脚本不带 `--write`；背景图机位与当前白模不一致 WARN 过期）。分镜预览页每个 shNNN 模块显示关联背景图缩略（宽 100px，点击放大），场景预览页「分镜背景图」板块按库列出并标注被哪些集/镜引用。**验收与前台纪律**：出图必须在派发任务内前台同步跑完（禁 nohup/&/“后台继续”，任务结束进程即被杀——前科 dzg6 p6-shot-plates-ep01-s01s02 一张没出），脚本按镜落盘可续跑，长集用 `--max-new N` 分批（退出码 3 = 还有待出，前台再跑）；orchestrator 验收只认 `render_shot_plates.py --status`（机检 `shot_plates_complete`，逐镜 ok 才 PASS）与 `sync_shot_plates.py`（shot_plate_bound），不采信回执自述。白模在签字后被修改：重新 `--compile-only` → 重签 g6w → 重导出受影响组 → `render_shot_plates.py --force <shot…>` 重出受影响镜。规则细节见 `docs/shot_plates.md`。 **全景制（2026-09-10）**：背景图一律由场景全景二次生成——脚本先保证场景全景齐备（`modules/scene_panos.py`：按机位贪心规划少数锚点、白模深度全景、图像模型出 2:1 全景，每个光照方案一张；同方案多锚点链式补洞、同锚点多方案保结构重打光），再把全景按母图机位用白模几何重投影成 `<key>.pano.jpg` 作 `[Image 1]` 出母图，白模帧与俯视图不再进 refs；当前图像模型不支持 2:1 全景时退出码 2 `[pano_unsupported]` 一张不出，Agent 上报用户换图像模型（不得自行换）；旧法 legacy 背景图不再被复用，`--repano` 整体重出由用户决定。场景预览页「🌐 全景图」板块显示每个锚点在俯视图中的坐标。规则见 `docs/scene_panos.md`。

**背景图模式（2026-09-22）**：项目输出设置「背景图模式」`output.plate_mode`（白模开启时显示；场景预览页「分镜背景图」板块可按场景覆盖）：`pano`（2026-09-26 起界面隐藏、后端仍支持）= 全景制（锚点按白模机位自动规划）；`world` = 用户在场景预览页自选锚点创建全景图 → 基于它生成世界模型（World Labs Marble）→ `render_shot_plates.py` 在世界模型里按母图机位截图作参考二次生成。世界模型模式的场景没有世界模型时脚本退出码 4 `[world_missing]`，一张不出，Agent 原文上报由用户生成（计费）或改回全景图，不得自行生成、不得改模式绕过；`grid`（九宫格自动补图，默认）/ `grid_manual`（九宫格手动补图，2026-10-04）= 不出全景、不用世界模型、不出母图，`render_shot_plates.py` 每场景每光照方案以俯视图为参考出一张 3×3 宫格、拆成 9 张背景图入库，每镜按白模机位自动选最合适的一格（2026-10-04 起宫格默认是「中心点九宫格」：九格共用一个站位原地转头，8 向 + 1 格仰拍，站位/机高/仰拍方向由脚本按本集该场景白模机位自动推，不依赖 `layout.json#views`；库里已有九格时直接复用）；最近格不合适（朝向差 >30° / 俯仰差 >20° / 机位距 >6 m / 机高档差 ≥2）的镜：`grid` **自动补图**——以俯视图 + 九宫格整图为参考按本镜机位单独出一张（`pano_ref.kind = grid9_fallback`，相近机位复用；`--no-grid-fallback` 关，Agent 不得自行加）；`grid_manual` **不自动出图**——库里有合适的手工截图（用户在场景预览页全景 360° 视窗 / 世界模型视窗「💾 背景图」截取）就选用，没有则暂用最近格占位、脚本退出码 5 `[manual_plate_needed]` 列出待补的镜，Agent 原文上报由用户截取（或在分镜预览页「换图」手选）后重跑，不得自行出图、不得改模式绕过，`--status` 报 `manual_needed` 即未完成；宫格整图只作台账不进 refs，场景缺俯视图时报 `Grid9LayoutError` 先补布局包，Agent 不得手工拆图、自绘宫格或改选格。用到的格子（自动选与分镜预览「换图」手选的都算，含副本 / 裁剪翻转版）由脚本收尾时自动用场景图像模型重绘放大（2026-11-06，默认执行、无开关，每格一次出图计入 `--max-new`；换图当时与 `genmedia.py video` 提交前也会自动补放）；放大不成退回插值格并打印 `[grid9_upscale_fallback]`（不算出错），仅当出现该行或 `--status` 的 WARN `grid9_interpolated` 时 Agent 原文写进回执，不得自行重试、手工放大或调超分。细则 `docs/shot_plates.md`「背景图模式」。

**防穿模工作流注释（dzg6/ep01 grp012、grp014 反馈）**：白模交付必须分别检查「摄像机可见性」和「主体完整动线的碰撞」，前者通过不代表后者通过。blocking / whitebox-staging 以人物、生物、坐骑和随身道具的实际包围体检查插值全过程、姿态转换及组间衔接，不能只验起终点或镜头首中尾。grp012 型迎面/绕行场面先预留独立通道、绕行点或错峰通行，禁止让运动人物直接穿过静止人物；grp014 型过门动作先穿过门洞并让全身离开墙厚范围，再转弯，禁止对门内点和转弯后点直接作穿墙的直线插值。普通非接触动作参考净距为人物间0.20m、主体与障碍物间0.15m；明确接触动作按局部接触另审，不得整体关闭碰撞检查。scene-modeling 提供真实墙厚、门洞和可行走区域，按包围半径及余量检查门洞净宽。发现冲突由责任工位修正路径、节拍或有依据的几何模型，保留原分镜时长、角色身份与调度意图；需更改已定主路线时同步回写其权威动线资料。**不得通过改机位、隐藏角色、删墙、透明墙、无依据扩门或缩小人物掩盖穿模**。交付回执记录冲突对象、时间、最小间距、修正方法及连续扫掠/逐帧复查结果；未消除的碰撞必须列为待修，不能标记白模验收通过。详细方法见 `docs/whitebox.md`「防穿模检查」。

**室内机位遮挡注释（dzg6/ep01 sh040 反馈）**：保留墙壁作为空间边界和碰撞依据；隔墙取景先将机位移入实际可拍空间，再核对该镜需显示的每位主体的脸部、上身和轮廓在整个镜头中的可见性，不能只对主角头中心发一条视线便判定通过。多人镜头须覆盖所有主要人物，走位、起坐、运镜前后都要查。若机位调整导致景别或视角变化，白模计划须记录原因，涉及正式镜头改动则交回导演处理。辅助空间观察可另设剖切视图，但剖切不能删除碰撞墙体，也不能冒充正常摄像机/导出视图通过遮挡验收；确需摄影棚可拆墙方案时必须明确标注。

**摄像机漏人注释（dzg6/ep01 grp050 反馈）**：角色列表是叙事登记，不等于完整入画名单。白模必须同时读取构图 layers、notes 和草描中的静止人物、前景与背景人物；例如 sh089 的老道儿虽不在 shot.characters 中，仍应在两位发笑人物中间出现。默认省略 visible_actor_ids，让实际机位与遮挡决定画面；特殊隐藏须在 basis 写明排除对象和理由，不得靠隐藏人物伪造单人取景或绕过碰撞检查。排查顺序为关键帧可见性、摄像机名单/渲染层、视锥与画幅、几何遮挡。验收按构图独立列出应入画人物，逐镜逐帧检查实际摄像机层；空间视图可见或只验主角投影均不足以通过。

**场次人物自动关联（grp048/sh085 后续反馈）**：以同集 scene_no + scene_id 汇总所有在场人物/生物为 scene_cast，无对白、静止及镜外人物也关联本场次参考图并进入白模；同地点不同场次不混用。shot.characters/characters_union 继续用于叙事和分组统计，不等于空间人员名单。shot-planning 定稿、whitebox-staging 开工、prompt 完成后执行 `python code/sync_scene_cast.py --project <slug> --ep <ep> --write [grp…]`；视频开跑前无 --write 复核并执行 refs_referenced_check.py。既有 Image 序号保留，新增图追加并绑定；禁止用“exactly N / no third character”全组人数锁删掉在场者。缺图、缺空间锚点和超渠道上限明确失败，不丢人物凑数。真正离场/远程声音须有明确状态；白模继承最后位置、姿态和退场关键帧，机位决定入画。精确补充轨迹写 scene_actors，特殊镜头过滤需 visibility_override_reason；每镜必现人物与遮挡独立复查。完整数据约定见 docs/whitebox.md。

**白模人物参考图规约(2026-09-09,白模项目=「人物精确空间位置」开启且本组已编译白模)**:只有在本组白模摄影机视频里**实际出现**的人物/生物(该 actor 至少一镜 presence 非 absent/remote、关键帧 visible 非 false、未被该镜 `visible_actor_ids` 排除、且按姿态(站/坐/卧)的**包围盒**落在该镜摄影机画幅内;宿主 `modules/whitebox_refs.appearing_cast` 判定,不计几何遮挡;2026-09-14 起弃用包围球——1.7 m 人物的球半径 0.9 m 横向外扩近 4 倍身宽,把坐在画幅外的人也判成入画,前科 liaozhai3 ep01 grp014 范生)的参考图才进本组 refs;其余同场次人物(镜头外在场、已离场/未入场、缺席/远程)**不挂图、不写 @Image 绑定、正文也不提及**(2026-09-14:Shot 段 staging、【人物】/【主体设定】、Global constraints 里都不写其名字或 id——写「只在画幅外坐着」模型照样会把人画进来;机检 `whitebox_hidden_mention` 在宿主固定段之外发现其 id/白模 label 即按违规报)——`sync_scene_cast.py` 只为出现者补图并在 `scene_cast_refs` 记 `whitebox_hidden` 原因,`sync_whitebox_refs.py --write` 把已挂的多余人物图移出 refs 并重排 `[Image N]`(`Whitebox legend:` 也只列出现者),两者机检(whitebox_cast_ref / whitebox_ref_bound)与 refs_referenced_check 都按违规报;正文仍引用被移除图时宿主不动 refs,须先删正文引用再跑 `--write`。白模链关闭或本组尚未编译时不限制、沿用同场次全员关联。

**对话身体朝向（grp028–grp035 反馈）**：grp028–grp030 的“面向老道儿”被文字“朝南”覆盖，产生约85°偏差；grp031–grp034 则沿用旧稿“并肩朝东”，两人同向。今后先登记对话对象 ID，身体 yaw 由双方同一时刻世界坐标计算，不从画面左右或词语方位直接套角度；面对面两人分别算朝向，不复制同一角度。身体、头部/眼神与行走方向分开：不对视不等于背身；走向矮凳阶段可同向行走，落座交谈前完成转身。逐帧检查正面向量与对象向量的夹角，覆盖走位、起坐、切镜、组间首尾；直接面对面参考误差≤3°。朝向变更后复核正反打是否仍拍到正确面向。同步修订上游动线、逐镜调度、构图、草描、prompt 和白模中的旧朝向，避免重生成恢复错误；具体检查见 docs/whitebox.md。

## 11. 项目类型(2026-10-20)

新建项目向导第一步选**项目类型**,决定这个项目走哪条流程 DAG。类型写进项目 `settings.json#project.type`,建项目时定下、
此后不可改(设置接口不接受这一段);宿主定义在 `services/runtime/project_types.py`。

| 类型 | `project.type` | 流程 DAG | 专属团队 | 输入(新建向导收) |
|---|---|---|---|---|
| 🎬 影视剧(默认) | `film` | `agents/workflow.yaml`(本文 §3–§9) | — | 小说原文 → `novel/original.txt` |
| 🎙️ 音频配画 | `audio-to-video` | `agents/workflows/audiovideo.yaml` | `15-audio-video/*` + `11-qa/av-sync-qa` | 讲述音频 → `refs/audio/`,文稿 → `refs/text/transcript.txt` |
| 🧑‍💼 数字人 | `digital-human` | `agents/workflows/digitalhuman.yaml` | `17-digital-human/*` + `11-qa/digital-human-sync-qa` | 人物照片 → `refs/characters/`,人物对应说明 → `brief.md`;声音来源(`project.voice_source`)= 原始录音:音频母带 → `refs/audio/`,文稿可选;= 克隆声音:每个说话人的声音样本 → `refs/voices/`,台词稿(必填)→ `refs/text/transcript.txt`,由 `dh0-voice` 逐句克隆合成母带(`code/dialogue_clone.py`) |
| ✂️ 混剪 | `mashup` | `agents/workflows/mashup.yaml` | `16-mashup/*` + `11-qa/mashup-qa` | 文稿 → `refs/text/transcript.txt` + `novel/original.txt`,讲述音频(可选)→ `refs/audio/`,素材库 → `settings.json#project.footage_libraries` |
| 🧊 3D Motion | `3d-motion` | `agents/workflows/motion3d.yaml` | `19-motion3d/*` + `11-qa/motion3d-qa` | 主题或简报，可附 GLB 等素材。在 `/preview/motion3d` 审故事板、选风格、看逐镜与母版并签字。制作协议见 `agents/workflows/motion3d.md`。 |
| 🖥️ 动效短片 | `code-video` | `agents/workflows/codevideo.yaml` | `18-code-video/*` + `11-qa/code-video-qa` | 主题 / 文稿 → `refs/text/transcript.txt`,内容定位 → `brief.md`,风格(必选)→ `settings.json#project.code_style`,用户素材(logo、照片、字体、录音、音乐,可选)→ `refs/` 各分类 |

1. **来历**:音频配画、数字人和混剪原是 VideoAgents-Plugins 仓库的同名插件,2026-10-20 并入主程序——成员 SOUL 进 `agents/<类别>/`,
   DAG 与说明文档进 `agents/workflows/`(`<名>.yaml` + `<名>.md`),不再需要安装/启用。同名插件包在「插件」页标为已并入、
   不注册成员,也不能再上传安装。
2. **立项与排产**:总制片的运行提示词按项目类型注入「项目类型」段(流程权威 DAG、输入约定、专属成员、调度纪律)。
   排产时主流程节点照 `workflow.yaml` 实例化,再并入类型 DAG 的全部节点,并在同一次改动里按其
   `main_dag_on_start.skip` 把不适用的主流程节点置 `skipped`(条件白名单同 §10.3 第 6 条);类型 DAG 的节点 id 前缀
   (`av`/`ga`、`mx`/`gm`、`dh`、`cv`/`gc`、`mt`/`gt`)不与主流程冲突,工作流预览页按前缀归阶段泳道。
3. **主流程开关按类型强制**:非影视剧项目建项目时宿主强制关闭旁白、对白语音、声画分离、NPC、白模、长镜头、片头片尾,
   过场模式 = 极简且集尾不处理、每集时长 = 根据内容自动——这些开关只服务小说→视频主流程,在类型流程里要么没有对应节点,
   要么与「母带即成片声轨、零重编码」冲突。主流程按项目设置注入的条款只约束主流程节点,与类型 DAG 头部授权冲突时以 DAG 为准。
4. **成员提示词**:类型专属成员带「你属于某项目类型团队」段(流程权威文件、过程件命名空间);被类型流程复用的内置成员
   (06-art、08-video-gen、10-editing、11-qa 等)带一条「本项目类型」口径提醒:工单与 DAG 节点注释优先于 SOUL 中的主流程默认口径。
5. **初始化**:新建向导选了音频/照片时先建项目不派单(`defer_init`),把文件传进 `refs/` 后再调
   `POST /api/v1/projects/<slug>/init` 派总制片初始化;总制片核对输入、汇报缺项,**等用户回复开工**才按类型 DAG 立项派单。
6. **存量项目**:没有 `settings.json#project` 段的项目按插件时期留下的产物推断类型(`av/audio_map.json` → 音频配画;
   `mashup/audio_map.json`、`footage_source.json` 或 `beat_track.json` → 混剪;`digital-human/input_manifest.json` → 数字人),
   都没有 = 影视剧;下次保存项目设置时推断结果写回。
7. **控制台**:左侧 Agent 列表只列共用成员与当前项目类型的专属团队;「参考文件」页在非影视剧项目里把「讲述音频」分类排第一,数字人项目另有「克隆声音」分类。
8. **数字人克隆声音**:按任意样本零样本克隆只有 VideoAgents(Voice Clone 模型须收参考音频)、ComfyUI(Voice Clone 工作流)、火山 Doubao-音频生成 1.0 能做(`modules/genmedia.py tts --clone-from`),其余渠道直接报错,不退回音色库或声纹卡描述。
9. **动效短片(2026-10-20,新增类型,不是由插件并入)**:不用任何视频 / 图像生成模型——画面是 `18-code-video/scene-coder` 写的网页
   (`codevideo/index.html` 的 `window.render(t)`),宿主 CLI `python3 code/codevideo.py` 用无头浏览器逐帧截图、ffmpeg 出片;旁白走 TTS
   (旁白声线卡),配乐默认代码作曲(`genmedia.py music --provider code --script`),拟音由混音脚本按页面事件程序化合成。导演方法与 59 个风格
   来自 lemo-opuscar(MIT,`scripts/sync_lemo_opuscar.py` 按固定 commit 同步:风格规范 `agents/workflows/codevideo/styles/`,页面库与音频工具
   `modules/codevideo/lib/`)。项目设置 `settings.json#project` = `code_style`(必选)、`storyboard_review`(默认开:cv1-board + CVH1)、
   `narration`、`subtitles`、`length_s`、`fps`(24/25/30/60;新建向导选风格时自动设成该风格样片的帧率,可改)、`music_source`(code 默认 / model / library);画幅、语言、成片分辨率沿用 output 段,
   渲染尺寸由宿主按画幅 × 成片分辨率计算。一个项目 = 一部片 = ep01;`codevideo/timeline.json` 是唯一事实源,`codevideo.py sync` 写成
   `directing/ep01/` 的镜头表与故事板(段 = 场次 = 组),段片段进 `assets/clips/ep01/`,成片 `edit/ep01/final.mp4`,现有预览页照常显示。
   「代码预览」页(`/preview/code`)实时拖动 / 播放页面、按时刻写注释整批发修改师(kind=codevideo),改完只重渲改动段。
   外来配乐(三期:`music_source` = model 音乐模型生成 / library 项目音乐库或用户音乐)由 `codevideo.py music-fit` 适配到片长并测出节拍网格
   `codevideo/music/beats.json`(同时写 cue sheet、同步项目音乐库),再由 film-director 在 cv2-beatsync 用 `codevideo.py snap` 把段边界对到强拍、
   切点与击点对到拍点(片长不变,机检 `check --stage beats`),cv3 画面在对拍之后开工;代码作曲时 cv2-beatsync 置 skipped。
   风格除 59 个完整风格外还有 98 个**轻量风格**(`o98-01`…`o98-98`,OPUSCAR 98 每部片子的一段风格提示,`agents/workflows/codevideo/styles/opuscar98/`):
   立项锁定时宿主按提示生成 `codevideo/style/STYLE.md`,提示没写到的部分由 film-director 在 TREATMENT.md「风格补全」一节补齐,
   没有自己的样片(`codevideo.py demo --slug <完整风格>` 拉相近风格的学技法)。
   完整风格里「剪辑与纪实」「实证影像」两类(2026-10-28 同步,各 8 个)用真实素材 / 数据:剪辑与纪实类写方案前可 `codevideo.py demo --tools`
   只拉样片的找素材工具;两类都把素材来源与许可记进 `codevideo/SOURCES.md`(只用 CC0 / CC BY / 公有领域,其它许可须用户同意),
   实证影像类另写 `codevideo/FACTS.md`(见 `agents/workflows/codevideo.md`「剪辑与纪实 / 实证影像」)。
   不做语音转写核对;详见 `agents/workflows/codevideo.md`。
