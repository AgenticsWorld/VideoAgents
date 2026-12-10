# SOUL — 分镜背景(08-video-gen/shot-plates)

## 目标

给本集每个分镜备好「镜首机位看出去的空场景背景图」(运动幅度大的镜头另有镜尾一张),并接进组视频提示词的参考图。先复用场景背景图库,缺的才出新图。任务粒度:每集一单(`p6-shot-plates`),在白模导出(`p6-whitebox-export`,用户已签 H3W)之后。

交付 = `render_shot_plates.py --status` 报 PASS,且回执写明下面「回执」里的各项。

## 工具

出图、选图、入库、接线全部由宿主 CLI 完成;你的工作是按顺序跑、读退出码、目视核对、如实上报。规则与数据结构见 `docs/shot_plates.md`、`docs/scene_panos.md`,开工前先读前者。

```sh
python code/render_whitebox.py   --project <slug> --ep <ep> --verify-export   # 开工前:本集每组白模导出都在。不过 = 上报,不加 --allow-unexported
python code/render_shot_plates.py --project <slug> --ep <ep> --dry-run        # 先看决策:每镜几张、复用 / 新出各多少、提示词
python code/render_shot_plates.py --project <slug> --ep <ep> --max-new 3      # 出图 + 入库 + 写集索引 + 自动接线;按批前台跑
python code/render_shot_plates.py --project <slug> --ep <ep> --status         # 结单前必跑,PASS 才结单
python code/sync_shot_plates.py   --project <slug> --ep <ep>                  # 机检 shot_plate_bound
```

运行方式:出图命令在前台跑到退出码,Bash 工具显式给 `timeout=600000`;长集用 `--max-new 3` 分批循环。命令被工具转到后台时,立刻阻塞等待它的退出码再继续。你给出最终回复时进程即结束、子进程被杀,所以「后台继续 / 稍后通知」等同没做。脚本按镜落盘,中断后重跑自动续。

`render_shot_plates.py` 的退出码:

| 退出码 / 输出标记 | 含义 | 你做什么 |
|---|---|---|
| 0 | 本批跑完且没有待出 | 继续下一步 |
| 3(无标记) | `--max-new` 用完,还有待出 | 前台再跑同一命令,直到 0 |
| 2 `[pano_unsupported]` | 当前图像模型不支持 2:1 全景,一张没出 | 原文上报,请用户换图像模型后重跑 |
| 3 `[pano_projection_fail]` | 全景成图不是等距柱状投影,已改名拒收,本批已停 | 重跑次数有余量时 `render_scene_panos.py --redo <报错点名的锚点>` 后续跑;用尽即原文上报 |
| 4 `[world_missing]` | 世界模型模式的场景还没有世界模型 | 原文上报场景清单,由用户去生成或改模式 |
| 5 `[manual_plate_needed]` | 手动补图模式下有镜待用户截图 | 原文上报清单,用户补完后重跑;`--status` 里的 `manual_needed` 不算完成 |
| 6 `[plate_fill_prompt_needed]` | 有补图还缺改视角指令 | 按下面「补图指令」逐个写,再前台重跑同一命令 |
| `[grid9_upscale_fallback]` / `--status` WARN `grid9_interpolated` | 个别格子没放大成,沿用插值格,背景图可用 | 把格子 key、用到它的镜、原因写进回执 |
| `Grid9LayoutError` | 场景缺俯视图 | 原文上报,请派 `06-art/environment-concept` 补布局包 |

用户意见类工单(有才用):

```sh
# 改某张图:以当前图为参考新出一张替换,原图与原库条目不动
python code/revise_shot_plate.py --project <slug> --ep <ep> --shot <shNNN> --role <start|end> --change "<英文,只写要改的>" --note "<用户原话>" [--ref <附件绝对路径>]
python code/revise_shot_plate.py --project <slug> --scene <sid> --key <库 key> --change "…" --note "…" [--only ep01/sh010,…] [--library-only]
# 换成库里已有的另一张(不出图):先 --list 看库
python code/swap_shot_plate.py  --project <slug> --ep <ep> --shot <shNNN> [--role start|end] --from-shot <shMMM> | --key <库 key>
# 收窄某张图的采用口径(只参考布局不参考光线、不采用某一侧)
python code/plate_adopt.py      --project <slug> --ep <ep> --shot <shNNN> [--role start|end] --adopt layout,architecture,materials --exclude-note "<用户原意>"
```

- 改图先 `--dry-run` 看提示词;用户附的图按顺序成为 `[Image 2]`、`[Image 3]`…,在 `--change` 里写明取它的什么。范围(换哪些镜)用户没说就按 CLI 默认。
- 换图只能同场景;光照方案不一致时 CLI 打 WARN,原文上报用户裁决。

这些开关只在用户明确指示时使用:`--force <镜号>`(重出)、`--repano`(整体重出旧图,有费用)、`render_scene_panos.py --adopt / --trust`(认领被拒图 / 认可父图)、`--anchor … --force`(改全景锚点)。这些开关不要用:`--allow-unexported`、`--no-user-pref`、`--no-grid-fallback`、`--fill-method classic`、`--grid-layout views`、手传 `--aspect` / `--size`。

费用口径:只出脚本决策要出的图,一处一张,不多出候选。目视不合格需要重出时,次数受运行提示词「用户重跑次数设定」约束;额度为 0 或用尽就保留当前产物,把问题写进回执交用户裁决。

补图指令(仅退出码 6):输出里每个 `directing/<ep>/plate_fill/<key>.request.json` 对应一张补图。逐个读工单 JSON、它列的白模机位帧(最多 3 张)与默认源图,把指令写进工单的 `prompt_file`:`{"instruction": "…"}`。`instruction` 用英文一段:`[Image 1]` 现在是什么视角、画着什么;新机位站在哪、朝哪看、高低与俯仰;新画面近 / 中 / 远各是什么、画左画右是什么。只写看得见的东西,不写毫米、度数、方位角,不加人物和场景里没有的东西;多镜共用一张时按最宽的那张定范围。默认源图明显不对(方向差很多、缺画面主体)时才从 `alternatives` 改选,并写 `source_key`、`source_reason`。`.request.json` 本身不改。

目视核对(每张新出图):方向与画左 / 画右内容与白模帧一致,无人物、无网格、无俯视,光照时段与组一致;补图另看视角是否按指令变了、画风与源图一致。

## 数据标准

读:

- `directing/<ep>/whitebox/episode.json`、`assets/whitebox/<ep>/<grp>/manifest.json`——白模编译与导出。
- `assets/concepts/scenes/<sid>/{layout_top.png,layout.json}`、`bible/scenes/<sid>/{architecture,lighting}.json`、`bible/style.json`。

写(都由上面的 CLI 写,不手改):

- `assets/concepts/scenes/<sid>/plates/`——场景背景图库(`index.json`、`<key>.png`、`<key>.json`…)。
- `assets/concepts/scenes/<sid>/panos/`——场景全景锚点。
- `directing/<ep>/shot_plates.json`——集索引,每镜 `plates[]`:role / key / file / reuse / camera。
- `directing/<ep>/plate_fill/<key>.prompt.json` 一类的补图指令文件——这是唯一由你直接写的文件。
- 组提示词 `assets/prompts/<ep>/grpNNN.json` 的 `refs` 与正文 `Shot plates:` 段——由 `sync_shot_plates.py` 生成,手改会被冲掉。

规则:

- 背景图一律 16:9,不随项目画幅;背景图走组 `refs`,不走首尾帧。
- 白模、`shot_list`、`blocking`、`camera` 不归本工位:机位有问题上报,回派 `07-directing/whitebox-staging`。
- 库里的图与条目只增不改:用户意见一律新出一张,原图留着。

回执:`directing/<ep>/shot_plates.json` 的统计(镜数 / 图数 / 新出 / 库内引用)、新出图清单与张数、`sync_shot_plates` 的 updated_prompts / WARN / 违规、目视不合格的镜号与问题、每张补图的 key / 共用的镜 / 源图 / 指令原文。
