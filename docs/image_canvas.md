# 画板(/preview/canvas)

对一张已有图片做精确修改的独立页面:圈出位置写修改内容、附参考图、选图像模型出图;放大;裁剪 / 翻转 / 旋转 / 缩放;所有结果保留为历史版本,选一张设为最终版。
「动图」标签以正在查看的版本为参考图(或首帧)生成一段视频,只进这张图自己的动图列表。

核心规则:**编辑、放大、调整的结果只进这张图自己的历史;点「设为最终版」才动生产链路。**

## 入口

各处「✏️ 修改」后面的「🖌 画板」按钮(参考文件页在文件名右侧)(`apps/web/static/canvas-entry.js`,`CanvasEntry.btn({url, kind, label, oid})`),在当前窗口跳到
`/preview/canvas?project=&file=<项目内相对路径>&kind=&label=&oid=`(桌面端不允许开新窗口;画板页左上角「<」返回)。

| 页面 | 图片 | kind |
|---|---|---|
| 场景预览 | 场景图 `assets/concepts/scenes/<SCN>/*.png` | scene |
| 场景预览 | 分镜背景图 `…/plates/<key>.png` | plate |
| 人物预览 | 人物图 `assets/concepts/characters/<id>/…` | character |
| 人物预览 | 服装图(服装板块里已出图的 sheet) | costume |
| 生物 / 道具预览 | 概念图 | creature / prop |
| 故事板 | 草图 `assets/storyboard/<ep>/<键>.png` | sketch |
| 成片发布 | 封面(`edit/<ep>/` 下文件名带 thumb 的图) | cover |
| 参考文件 | `refs/` 里的 png / jpg / webp(gif / bmp / tif 不出按钮) | ref |

最终版怎么落**只按路径判**(`modules/image_canvas.locate`):分镜背景图、草图、其余固定路径三种;页面传的 kind 只细化显示与设定归属(服装 / 封面)。
参考图(`refs/` 下)也按路径判为 ref:设为最终版写回原路径,注释(`refs/annotations.json` / `NOTES.md`)按路径记、不受影响;没有设定卡,不出「同步设定文字」。

## 存放

```
assets/canvas/<原图相对路径压平>.<sha8>/
    history.json        台账:versions[] / final / disk / refs[](参考图托盘)/ jobs[] · motion_jobs[] · prompt_jobs[](三条任务通道的最近任务号)/
                        motions[] / final_log[] / ui{label, oid}
    v000.png …          各版本(扩展名随原图;内容按文件头——本库 .png 多为 JPEG 字节)
    v003.raw.png        圈外锁定前模型返回的整图
    v003.thumb.jpg      缩略图
    refs/NN_<名>        用户上传的参考图(从项目库选的只记路径,不复制)
    jobs/<任务号>/      job.json、source.png(底图)、marked.jpg(带圈标注图)、mask.png(白 = 可改)、markup.png(标注层,GPT Image 2.6)、
                        mask.black-edits.png(反色蒙版,Ideogram)、region_N.jpg、result.png、prompt.txt
    motion/mNNN.mp4     「动图」生成的视频 + mNNN.poster.jpg 封面帧(台账 motions[])
    trash/              被「删除」的版本与动图文件(不真删)
assets/canvas/index.json    aliases:分镜背景图登记出去的 <key>_revN 文件 → 原图的画板(从 _revN 打开看到同一份历史)
```

不放在资产目录里,因为预览页递归列出 `assets/concepts/<类>/<id>/` 下所有图片。

版本记录:`id / file / thumb / op(original|external|edit|upscale|transform)/ parent / created_at / width / height / bytes / encoding / sha256`,
编辑另有 `provider / model / prompt / text / regions / refs / seed / model_size / lock{applied, drift, warn, raw} / region_mode / precise`,放大有 `upscale{mode, target, model_size, factor, upscaler}`,
调整有 `transform{op, …}`,登记进背景图库的版本有 `plate_key`。

- 第一次打开把当前图存为 `v000`(original)。
- 之后原路径上的图与所有版本都对不上(别的 Agent 重出、页面上裁剪翻转过)时,打开即收为一个 `external` 版本并成为当前最终版。
- 固定路径的图:`final` = 原路径上那一版。分镜背景图:`final` = 最近一次设为最终版的那一版。

## 编辑

页面发 `POST /api/v1/projects/<p>/canvas/edit`:`{file, parent, regions[], text, refs[参考图编号], provider, model, lock, mode: agent|direct, preview, nsfw, style, precise}`。

- **圈选**:矩形 / 椭圆 / 套索 / 画笔,页面只传几何(0..1 归一化坐标),蒙版与带圈标注图由服务端用 PIL 画(`render_mask` / `render_marked`)。每个区域带编号与一条说明,最多 12 个。
  矩形可固定宽高比(2026-10-28,工具栏「▭ 矩形」右侧下拉:自由比例 / 1:1 / 4:3 / 3:4 / 16:9 / 9:16 / 自定义「宽 : 高」,选固定比例即切到矩形工具,选择记在本机浏览器 `canvas_rect_ratio`、所有图共用;椭圆 / 套索 / 画笔不受影响)。比例按图片像素算:拖动时取能盖住指针的较大框再按图片边界收缩,四边落在整像素上;比例能约成两个都不超过 64 的整数(16:9、4:3、2.35:1 → 47:20)时宽高取其最接近指针的整数倍,「裁剪到选区」裁出来正好是这个比例,约不下的(如 2.39:1)高按宽四舍五入。页脚显示正在拖的框、否则最后一个矩形的像素尺寸(与服务端裁剪取整一致)。
- **参考图**:托盘里每张有编号 n 和注释;文字里写 `@图n`(非中文界面 `@refn`)点名,拼提示词时换成 `[Image N]`。一次最多带 8 张。
- **🎨 选择风格库**(整体说明标题右侧,2026-10-21):弹窗列出与控制台「画面风格」同一份风格库(`static/styles/`,1346 条,按界面语言取译文),
  选中后在整体说明里写一句「整体改成「风格名」画面风格(只换画风,构图、人物、物件和位置保持不变):<风格提示词>」,再选一种就替换上一句。
  **只是这次编辑的文字,不改项目设定的画面风格。** 发送时整体说明里还留着这段风格提示词才带 `style: {id, name}`:
  `compose_prompt` 开头的「保持原图的光线、色彩与风格」换成「构图 / 机位 / 人物与位置不变,按下文换画风」;工单多一行「风格测试」,
  修图 Agent 只取风格描述里的媒介 / 笔触 / 配色 / 光影,不写构图 / 景别 / 镜头;任务与版本记 `style`,历史里标「🎨 风格名」。
  画板页的 `STYLE_LIB_V` 与 index.html 同值(测试校验),改了 styles/ 下任何文件两处一起改。
- **圈选传法**(`region_mode`,2026-12-03):有圈选时,发送那一刻按所选(或 🔞 换上的)图像渠道 / 模型定圈选怎么交给模型(`genmedia.image_region_support`,
  `image_canvas.region_support`),记进任务与版本,历史「信息」里显示「圈选传法」。页面在区域列表下用一行字说明当前模型用哪种(随 `GET …/canvas/limits` 的 `region` 返回)。

  | 传法 | 模型 | 发什么 | 依据 |
  |---|---|---|---|
  | `bbox` 坐标框 | 火山 / BytePlus Seedream 5.0 Pro、5.0 Flash、5.5 | 不加参数:每个区域的外接矩形写成 `图 1 <bbox>x1 y1 x2 y2</bbox>`(0–999,左上 0,0)放进提示词的区域行 | 方舟「Seedream 5.0 pro 交互编辑指南」、图片生成教程能力表(5.5 只在后者里列了) |
  | `mask` 蒙版 | Fal GPT Image 2 / 2.5 | `mask_url`(白 = 改) | Fal 端点参数表;OpenAI 文档:GPT Image 的蒙版只作引导,不保证照形状改 |
  | `mask` 蒙版 | Fal Ideogram V4.5 / V4.6 | `mask_url`(genmedia 反色成**黑 = 改**另存 `mask.black-edits.png`);带蒙版时不发 `image_size`(只收 auto);最多底图 + 3 张参考图 | Fal 端点参数表 |
  | `markup` 标注层 | Fal GPT Image 2.6 | `markup_image_url`:与底图同尺寸的透明 PNG,只有彩色描边和编号(`render_markup`) | Fal 端点参数表(不能与蒙版同发) |
  | `boxes` 坐标框参数 | Fal FLUX.3(含 Klein) | `bounding_boxes`:每个区域 `{label: region_N, description: 区域说明(没写用整体说明), box: 0–1}`,提示词区域行写 `<region_N>` | Fal 端点参数表(没被提示词点名的框会被当成往画面里加东西) |
  | `marked` 带圈标注图 | 其余所有模型 | 带圈标注图作 `[Image 2]` 随底图发(原有做法) | — |

  - 后四种不发带圈标注图(省一个图位),参考图从 `[Image 2]` 起;`marked.jpg` 照样画,工单里写成「只给你看位置,不发给图像模型」。
  - 坐标框 / 坐标框参数靠提示词里的标签对上区域:修图 Agent 或用户在「先看提示词」里删了某个区域的标签,出图前宿主在开头补一行「Region N is at 图 1 <bbox>…</bbox>.」/
    「Region N is <region_N>.」(`ensure_region_tags`),实际发出去的提示词记在任务与版本上。
  - **精确局部编辑**(`precise`,只有 Ideogram 出这个勾选,默认不勾):`edit_precision=high` + `context_window=auto`——Ideogram 只在蒙版周围编辑,保原分辨率与圈外像素。
    计费可能和普通编辑不同(Fal 价目表的单位没写清),所以由用户勾选。
  - 发送后全局图像渠道换了、新渠道收不了任务准备好的传法时,出图前报错让用户重新发送(带圈标注图任务换到任何渠道都能出)。🔞 兜底在出图途中换渠道时,
    收不下的附件只在日志记一行,照常按提示词里的位置说法出图。
  - 圈外锁定照旧:蒙版、标注层都只是给模型的提示,出图后仍按圈选把圈内贴回底图。
  - Fal 清单同日补了 GPT Image 2.6 Sunburst / Flare(文生图 `/text-to-image`、编辑 `/edit`,尺寸约束同 2.5)与 Ideogram V4.6(文生图收任意尺寸:32 的倍数、每边 256–4096、
    长宽比 ≤6:1,总像素封顶 2048²——超过按 4K 计价)。
- **图序**:`[Image 1]` 底图;带圈标注图传法下 `[Image 2]` 是带圈标注图、其后参考图;其余传法参考图从 `[Image 2]` 起。
- **发送方式**
  - 经 Agent(默认):建任务(状态 `drafting`)→ 派画板修图 Agent(`06-art/image-retouch`,智能分配固定低档)→ Agent 看图写一条英文提示词 → 跑 `code/canvas_edit.py submit --prompt-file …`。
  - 直接发送:宿主按模板拼提示词(`compose_prompt`:用户原话套进固定英文框架),后台线程跑 `canvas_edit.py submit --template`。
  - 发送前先看提示词(两种方式都可勾):任务停在 `awaiting_confirm`,页面显示提示词可改,确认后宿主跑 `submit --confirmed`;Agent 那条 submit 命令在这种任务上只存提示词、不出图。
- **出图**(`run_edit`):按任务里定的渠道 / 模型,请求尺寸 = 底图尺寸收进模型约束(`genmedia.fit_image_request`);模型返回的图按底图尺寸对位——**编辑不改分辨率**。
- **圈外锁定**(有圈选时默认开,`lock_outside`):只取圈内(蒙版扩一圈 + 羽化)贴回底图,圈外保持底图内容(多一次按原编码的重存,JPEG 质量 95)。
  同时算圈外平均差 `drift`;超过 `DRIFT_WARN`(0.06,启发式)标「圈外漂移」——模型把整张图挪了位置时圈内外接缝会对不上,页面提供「改用整图」另存一版(`unlock_version`)。
  模型返回图与底图画幅差超过 3% 时无法对位,不合成,版本标「画幅变了」。
- 用量:接口返回了 usage 的渠道(目前只有火山 / BytePlus)记在版本的 `usage` 上,历史里显示;其余渠道不显示。任务目录里的 `usage_ledger.jsonl` 与别处同一格式。
- 同一张图在同一条通道上同时只跑一个任务(`active_job`):编辑 / 放大共用一条,动图一条,「🎲 写一段」视频提示词一条,通道之间互不阻塞(出视频期间照样能编辑)。
  Agent 结束却没交提示词、或任务长时间没进展,下次读状态时记为失败。
- **🔞 NSFW 开关**(工具栏最右;控制台「设置→高级→NSFW 模式」开着才显示,开关状态按图记在本机浏览器 `localStorage`):打开后本图的编辑与重绘放大按 NSFW 路由,同工单 `nsfw: true`——
  配了备用图像渠道时服务端把任务的渠道 / 模型换成它(页面的模型下拉变灰并注明);经 Agent 时派单带 `nsfw`,修图 Agent 跑在备用语言模型上(`nsfw_route_for_run`,未配备用语言模型时沿用当前引擎),工单多一行 `nsfw: true`;
  出图子进程(Agent 的、宿主直接发送 / 确认 / 放大起的)都带 `VIDEOAGENTS_NSFW=1`,genmedia 记 `nsfw_route`。任务与版本记 `nsfw: true`,历史里标 🔞。
  保真超分不受影响;NSFW 模式关着时带 `nsfw` 的请求 400。
  🔞 生效时(打开开关,或开关记着打开、NSFW 模式开着时打开页面)页面自动勾上「直接发给图像模型」(即直接发送),编辑不经修图 Agent、免得被语言模型拒单,发送提示里注明「已自动勾选」;
  用户可以再取消勾选改经 Agent。🔞 失效时只撤回自动勾上的那一下,用户自己动过勾选就保持原样。
  页面上所有 🔞(工具栏开关、任务框与历史版本的 🔞 标记、被拒提示里的 🔞 建议)只在 NSFW 模式开着时显示;控制台里开 / 关后切回画板页即重读状态,
  不用手动刷新(分镜预览页组卡的 🔞 开关同理)。
- **被修图 Agent 拒绝**(NSFW 模式开着时,2026-10-20):Agent 结束时任务还停在整理提示词,且回复命中拒绝套话、或打开了「拒绝判定用审核模型」
  (「设置→高级→NSFW 模式」,审核模型在「🎨 生成模型 → 🛡 审核模型」配)由审核模型判为 `policy`——宿主在运行收尾时(`_nsfw_refusal_postcheck` → `_canvas_mark_refused`)
  把任务直接记为失败并带 `refused: regex|judge`,任务框黄字提示:配了备用语言模型时「打开工具栏的 🔞 再发送」,没配时先去配置。**只提示,不自动重发**,发不发由用户决定。
  判定期间(审核模型一次约几秒)`_canvas_run_ended` 仍把该运行当作未结束,页面轮询不会先按「没交提示词」判失败。

## 放大

`POST …/canvas/upscale`:`{file, parent, mode: redraw|fidelity, provider, model, upscaler, width, nsfw}`(高按画幅推;`nsfw` 只作用于重绘放大)。宿主直接跑 `canvas_edit.py upscale`,不经 Agent。

- **重绘放大**:图像模型以底图为唯一参考图 + 固定提示词(`UPSCALE_PROMPT`)重出。模型会重画,人脸 / 文字 / 纹理可能走样。
- **保真超分**(`genmedia.upscale_image`):`local` 本机 Lanczos 插值(不新增细节),或 Fal 的专用超分端点(SeedVR2 / Topaz Precision / Real-ESRGAN / AuraSR / Bria,需要 Fal Key)。
  模型返回的图比目标大时宿主缩到目标尺寸;比目标小按实际尺寸存。
- 模型返回的图没有比底图大(面积 < 1.05 倍)判失败,不拿插值凑数。
- **该模型最大宽高**(`GET …/canvas/limits` → `genmedia.image_size_limits`):

| 渠道 / 模型 | 约束 | 依据 |
|---|---|---|
| 火山 / BytePlus Seedream 5.0 Pro | 总像素 ≤ 4,624,220(5.x 出图下限 3,686,400) | 实测 |
| 火山 / BytePlus Seedream 5.0 / 5.0 Lite / 4.5 / 4.0 | 总像素 ≤ 4096×4096(5.x 出图下限 3,686,400) | 实测 |
| Fal Seedream 5.0 Pro / Flash | 总像素 1024² 至 2048² | 参数表 |
| Fal Seedream 5.0 Lite / 4.5 | 总像素 ≤ 4096×4096 | 参数表 |
| Fal GPT Image 2 / 2.5 | 16 的倍数、长边 ≤ 3840、长宽比 ≤ 3:1、总像素 ≤ 8,294,400 | 参数表 |
| Fal Ideogram V4.5 | 32 的倍数、总像素 ≤ 2048² | 参数表 |
| Fal Nano Banana | 1K / 2K / 4K 档(按请求长边取档) | 参数表 |
| Fal FLUX.3、OpenRouter 目录给了分辨率档的模型 | 分辨率档(按请求面积取档) | 参数表 / 在线目录 |
| 其余(MiniMax、ComfyUI、VideoAgents、RH、目录没给档的 OpenRouter 模型、方舟自定义模型) | 未知 | — |

分档的模型实际像素由模型定,页面给的是「为落进该档而请求的尺寸」;上限未知的模型可以试,没按请求尺寸出图即失败。

## 调整(非 AI)

`POST …/canvas/transform`:`crop {x,y,w,h}`(页面用最后一个矩形区域)/ `flip_h` / `flip_v` / `rotate {deg: 90|180|270}` / `resize {width,height}`,各记为一个 `transform` 版本,按原编码写。

## 动图(2026-10-21)

侧栏「信息」右侧的「动图」标签:以**正在查看的版本**(编辑后的版本也行)生成一段视频。`POST …/canvas/motion`:
`{file, image_mode, parent, ref2, last, text, provider, model, duration, resolution, audio, mode: agent|direct, preview, nsfw, draft_only}`。结果只进这张图的动图列表,与「设为最终版」、生产链路都无关。

- **生成方式**(`image_mode`,页面「生成方式」单选):
  - **参考图**(`ref`,默认):genmedia 按多参考图模式提交(`refs`,不传首尾帧)。正在查看的版本 = `@Image 1`,「参考图 2」可再选一个版本 = `@Image 2`;
    提示词用 `@Image N` 点名(ComfyUI H3 边界转成 `<Picture N>`)。ComfyUI MiniMax-H3 Ref2VA 等参考生视频工作流只收这种。
  - **首尾帧**(`frames`):正在查看的版本作首帧、「尾帧」必选另一个版本(genmedia `first_frame / last_frame`),须配支持首尾帧的视频模型
    (如火山 / BytePlus 的 Seedance、Fal 的 Kling、ComfyUI 的 H3 FL2VA 工作流);提示词原样发送,不补参考图说明。
  - **发送前预检**(`motion_channel_problem`):生效的视频渠道是 ComfyUI 时按工作流类型判——H3 Ref2VA / Seedance 云端参考生视频模板只收参考图,
    LTX-2.5 两种都收,其余(基础图生视频模板)只收首尾帧;对不上直接 400 说清该换方式还是换模型,不用排队几分钟才失败。其它渠道由 genmedia 出视频时按模型报错。
  - **360° 环绕**(`orbit`,2026-10-27):正在查看的版本同时作首帧与尾帧,配 [360 Orbit LoRA](https://huggingface.co/pablodawson/MiniMax-H3-360-Orbit-LoRA)
    的 MiniMax-H3 FL2VA 出一段时间定格、镜头绕主体一圈回到原画面的视频。LoRA 只用正方形、73 帧、一句固定提示词训练过,所以:
    - 图须是正方形(宽高差在长边 1% 以内,`is_square`):不是就提示先裁,提示下方有「✂ 居中裁成正方形」(从中间裁出最大正方形,存为新版本,走 `transform crop`);服务端同样拒收。
    - 视频模型只有两个(`ORBIT_CHANNELS`),页面换成单独的下拉:**VideoAgents - `minimax-h3-int8-360orbit`**(要桌面端已登录,账号视频 profile 目录里有它;
      目录拉不到时不拦)、**本地模型 - `video-minimax-h3-fl2va-360orbit-api.json`**(ComfyUI 本地运行方式配了地址即可,工作流模板由宿主指定,
      不改「生成模型」页的配置)。能不能用、为什么不能用由 `video_models.orbit` 给出(`_canvas_orbit_options`,原因代号 login / profile / comfy / workflow),选择记在本机浏览器。
    - 时长 / 分辨率 / 声音 / 提示词 / 直接发送 / 先看提示词这些选项都收起:固定 3 秒、768×768(两条工作流写死)、无声,提示词固定用 LoRA 训练原句(`ORBIT_PROMPT`),
      直接发送、不经 Agent、不收「🎲 写一段」;🔞 不换渠道(genmedia `pin_channel=True`:NSFW 路由与审核拒收兜底都不动渠道)。
    - 出视频时同一张图怎么给模型(`orbit_inputs`):本地 ComfyUI 模板自己把 `{{FIRST_FRAME}}` 同时接首尾帧,只传首帧;VideoAgents 按 profile 声明的附件字段传——
      收首帧 / 尾帧的都给这张图,两个都不收才作参考图,一个都不收就报错。

- **视频模型**:渠道 / 模型两级下拉,清单同分镜预览顶部的集级渠道下拉(`video_provider_options`,未配 Key 的置灰,MiniMax 隐藏);默认「跟随全局」=「🎨 生成模型」页的视频设置。
  选择只在本页用,记在本机浏览器(所有图共用),不改全局设置。服务端只收已配置的渠道,模型须在该渠道清单里或就是「生成模型」页保存的那个(`_canvas_video_channel`)。
- **参数**:时长默认 15 秒(2–30)、分辨率默认 480p(480p / 720p / 1080p)、声音默认开(取消勾选 = 无声动图)。
  画幅不给选:按正在查看的版本取最近的常用比例(`motion_aspect`;参考图模式下渠道不会自动跟随图的比例,Seedance 2.5 首帧任务由 genmedia 改 adaptive)。各渠道能出的时长 / 分辨率不同,超出范围由渠道就近取或报错。
  分辨率是用户在页面上明确选的,出视频时 `generate_video(resolution_gate=False)` 不走派单链路的分辨率闸门(Agent 工单仍走闸门)。
  参考图 / 首尾帧送模型前另存一份到任务目录(`_motion_ref_image`:长边 ≤ 2048、≤ 2 MB、无透明的原样复制,否则压成 JPEG、透明处垫白),版本文件不动。
  声音关时传 `generate_audio=False`;ComfyUI 工作流(H3 Ref2VA 固定出原生音频、基础工作流不收这个参数)关着时不传。
- **提示词**:输入框写画面怎么动;「🎲 让语言模型看图写一段」= 建一个 `motion_prompt` 任务派**画板动图 Agent**(`08-video-gen/canvas-motion`,智能分配固定低档)看参考图写一段,
  框里已有的文字作为想法交给它,写好后由页面填回输入框,用户改过再决定发不发。提示词语言按界面语言(中文界面写中文,其余英文)。
- **发送方式**(「直接发给视频模型」默认勾选,2026-10-21 用户要求;取消勾选才经 Agent)
  - 经 Agent:派画板动图 Agent 看参考图写提示词(开头用 `@Image N` 点名;用户没写描述也行),它跑 `code/canvas_edit.py motion --prompt-file …` **只交提示词、几秒返回**;
    几分钟的视频由宿主在它本轮结束后起进程出(`_canvas_motion_after_run`),不让 Agent 的工具调用干等。
  - 直接发送(默认):用户写的提示词发给视频模型(必须先写),宿主后台跑 `canvas_edit.py motion --template`;提示词里没用 `@Image N` 点名时,
    开头补一句「Use @Image 1 as the reference image: keep its subjects, their appearance, the setting and the visual style.」(`motion_template`)。
  - 发送前先看提示词:任务停在待确认,页面显示提示词可改,确认后宿主跑 `motion --confirmed`。
- **🔞**:工具栏 🔞 生效时动图同样按 NSFW 路由——配了 NSFW 备用视频渠道时服务端改用它(下拉变灰并注明),经 Agent 时派单带 `nsfw`(备用语言模型),
  出视频子进程带 `VIDEOAGENTS_NSFW=1`;🔞 生效时若「直接发给视频模型」被取消了,同样自动勾上,失效时只撤回自动勾的那一下。画板动图 Agent 被判拒绝时任务标失败并提示(`_canvas_mark_refused`)。
- **出视频**(`run_motion`,宿主子进程,超时 90 分钟):`genmedia.generate_video(refs 或 first_frame / last_frame, duration, resolution, aspect, provider, model)` → 视频存
  `motion/mNNN.mp4`,ffmpeg 取中间一帧作封面(ffmpeg 不可用时用参考图缩略图),ffprobe 记实际时长 / 宽高 / 音轨;记录 `motions[]`:
  `id / file / poster / job / parent / image_mode / ref2 / last / mode / prompt / text / provider / model / duration / resolution / aspect / audio / actual / bytes / created_at / nsfw / usage`。
- **列表**:「本图的动图」按新到旧列出,点封面在页面里播放;可「用这段提示词」填回输入框、下载、删除(`POST …/canvas/motion/delete`,挪进 trash,不真删)。
  每段显示**实际发给视频模型的提示词**(直接发送补的参考图说明、Agent 写的都在内):超过 110 字先截断,「展开全文」在只读框里看全、可选中,「收起」折回;
  「复制提示词」复制到剪贴板(http 局域网下 clipboard API 不可用时退回 execCommand,失败提示手动选中)。播放窗口里提示词下方同样有「复制提示词」,点提示词文字不会关窗口。
  「复制路径」复制这段视频在项目中的相对路径(state 的 `file_rel`,如 `assets/canvas/<原图相对路径压平>.<sha8>/motion/m001.mp4`),同样有 execCommand 兜底,提示里带出路径。

## 设为最终版

`POST …/canvas/adopt`:`{file, version, repoint, sync_setting}`。页面先用 `GET …/canvas/impact` 给出影响清单。

- **固定路径的图**(人物 / 服装 / 生物 / 道具 / 场景图 / 封面):把该版本写回原路径;原路径上的图若不在历史里先收为 `external`。
- **草图**:同上,并把草图台账该镜改为 `mode: canvas`、`canvas_version`。
- **分镜背景图**:原图与原条目不动——登记为 `<key>_revN`(`shot_plates.adopt_canvas_plate`:条目 `revised=True`、`pano_ref.kind='revision'`、`created_by.source='canvas'`,机位事实照抄原条目,`size` 按实际宽高),
  把引用原图(以及本画板此前登记过的各版)的分镜条目改指过去并 sync 组 prompt;`repoint=false` 只登记。选回已登记过的版本不新建条目;选原图那一版 = 改回原图。
- **影响清单**(`impact`):谁在用(分镜背景图查各集 `shot_plates.json`,其余查 `assets/prompts/ep*/grp*.json` 的 `refs`)+ 提示(已出视频不变 / 人像库需重新入库 / 动态样片需重出 / 发布包封面是副本)。
- **不重跑下游**。有分镜 / 组在用且确实换了版本时,写一条变更记录 `runs/revisions/canvas-<时间>.json`(`rerun_downstream=false`),总制片下次被唤醒时按它只标脏。
- **同步设定文字**(勾选,仅人物 / 服装 / 场景图 / 分镜背景图 / 生物 / 道具):把这次修改链的说明(`describe_changes`)发给修改师,只改设定文字、不重出图。

## 接口

`services/api/app.py` → `services/runtime/core.py api_canvas_*`:

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/projects/<p>/canvas?file=` | 页面数据(信息、版本、参考图、任务、渠道清单、保真超分可选项) |
| GET | `…/canvas/limits` | 所选模型在这张图画幅下的尺寸上限 |
| GET | `…/canvas/library` | 从项目库选参考图的候选 |
| GET | `…/canvas/impact` | 设为最终版的影响清单 |
| POST | `…/canvas/edit` `…/confirm` `…/upscale` `…/transform` `…/version` `…/adopt` | 见上 |
| POST | `…/canvas/motion`、`…/canvas/motion/delete` | 动图:生成 / 「🎲 写一段」/ 删除一段 |
| POST | `…/canvas/refs`、`…/canvas/refs/upload` | 参考图托盘:选库图 / 改注释 / 移出;上传(请求体即图片字节) |

页面在有任务时每 2.5 秒轮询一次 GET(只剩视频在生成时 5 秒)。用户可见的错误文案中文界面出中文、其余出英文(`CanvasError.text`)。

## 没做 / 没验证

- 动图没有真实生成过视频:各视频模型对参考图的遵从度、480p 下的画质、画板动图 Agent 写的提示词质量都没实测;
  参考图是没入虚拟人像库的真人感图时,方舟可能以 PrivacyInformation 拒收(同分镜视频的尾帧问题)。
- 没有任何真实出图:各图像模型对带圈标注图的遵从程度、圈外漂移阈值 0.06 是否合适、Fal 各超分端点的实际返回,都没有实测。
- 圈选传法(2026-12-03)全部没有真实出过图:Seedream 的 `<bbox>` 夹在英文提示词里是否生效(官方示例都是中文)、Fal 包装的 GPT Image 蒙版是否要与底图同格式、
  FLUX.3 框的 description 写成修改说明(而不是「框里画什么」)效果如何、Ideogram 精确局部编辑的实际计费,都要真跑才知道。
  Fal 上的 Seedream 没有坐标框参数,`<bbox>` 只对方舟渠道写;Seedream 5.5 是否支持交互编辑,方舟两页文档说法不一。
- 局部裁切重绘再贴回(给没有局部窗口的模型)、ComfyUI / RunningHub 工作流的蒙版占位符、一键擦除、扩图、多候选、套用到同场景其它背景图——未做。
- 分镜预览页的背景图 / 参考图、全景图没有接入口。
- 登记出去的 `_revN` 不带 master / grid9 标记:之后新跑的集自动选图仍选原图(与「✏️ 修改」重出的修订图同一局限)。
