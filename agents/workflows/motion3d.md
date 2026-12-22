# 3D Motion 制作协议

项目类型为 `3d-motion`，一部片对应 ep01。排产以同目录 `motion3d.yaml` 为准。下文路径相对项目目录，命令从仓库根目录执行，所有命令均加 `--project <项目名>`。在「项目资料 → 3D Motion」预览并签字，签字卡关联 gt1、gt2、gt3。主创按 WORKFLOW.md §11 发起永久签字，收到回执后复核，再推进 DAG。暂缓时按意见返工，重新发起签字。宿主写入的三个签字文件禁止成员修改。

## mt0–mt1　从简报到故事板

1. 先运行 `python3 code/codevideo.py doctor` 和 `python3 code/codevideo.py info`。检查 Chromium、WebGL、Three.js、ffmpeg 和 ffprobe。没有 WebGL 时停下，软件渲染须报告预计开销。读取 brief.md、refs/text/transcript.txt、refs/NOTES.md 和 settings.json。只读 refs/，把文件名、用途、来源、许可写入 motion3d/ASSETS.md，未授权的素材不用。如有参考视频，运行 `python3 code/motion3d.py references`，每条按时长均匀抽九张静帧到 motion3d/references/。必要时最多提三个影响创意的问题，每个附一个推荐答案。约束、取舍和改动逐条写 motion3d/DECISIONS.md。
2. 在 motion3d/STORYBOARD.md 写目标、观众、时长、帧率，逐镜列出起止时间、景别、主体、材质与光照、相机轨迹、节拍、切换、音效和哪些元素保持静止。兼顾横竖画幅安全区。写 codevideo/timeline.json，size 取 info 的 size，fps 和目标秒数取 project.fps、project.length_s。每段恰好一镜。示例结构如下，时长、内容与尺寸按本片替换。

```json
{"fps":24,"size":[1920,1080],"dur":5,
 "sections":[{"id":"reveal","title":"轮廓显现","t0":0,"t1":5}],
 "shots":[{"id":"s1","section":"reveal","t0":0,"t1":5,"move":"环绕","content":"侧光扫过主体"}]}
```

3. 运行 `python3 code/codevideo.py sync`，检查 directing/ep01/ 下的 shot_list.json 与 storyboard.json。发起 MTH1，签字后宿主保存 motion3d/board-signoff.json。更改故事板或时间轴必须重做同步并重新签字。

## mt2　先选静帧

用本机 Three.js 在 codevideo/index.html 写静态样片。import map 将 three 指向 /node_modules/three/build/three.module.js，three/addons/ 指向 /node_modules/three/examples/jsm/。GLB 可用 GLTFLoader，获准使用的素材复制进 codevideo/assets/。不依赖外网。画布铺满视口，按 innerWidth、innerHeight 设置相机、渲染器与排版。加载完成后设 window.READY=true、window.DUR=总秒数，先让 window.render(t) 只显示静帧。

实现 window.styleFrame(direction,i)，参数为 A/B/C 与整数 1–3。三种方向分别设计不同的材质、灯光和镜头语言，每组用相同的三个故事节点对比，函数可返回 Promise，绘制完毕才返回。用 `python3 code/motion3d.py styles` 写 motion3d/styles/A1.png 至 C3.png。实际打开九张图核对差异。写 motion3d/STYLES.md 列三种方案及推荐理由，motion3d/recommendation.json 写如 `{"direction":"B"}`。

MTH2 在预览页按方向签字，用户显式开启全自动模式时宿主采用推荐方向。必须读取宿主保存的 motion3d/selection.json，以 direction 为准。九张图或风格说明更新后要重新选。此阶段以前不得制作动画。

## mt3　按镜头拆单

- 先把选定方向的色板、材质、字体、缓动和相机常量集中在 codevideo/tokens.js，时间从 timeline.json 读取。用真实几何、光影和透视，按绝对时间更新矩阵和骨骼。禁止用平面拉伸代替三维运动。保持种子固定，不用系统时间或累积状态。main.js 按段调用 sections/<段 id>.js，先建可加载的占位模块。window.render(t) 可乱序取帧，window.EV 列音效事件。用 `python3 code/codevideo.py check --stage contract,timeline` 核对。
- 每组独立工单，首行写「执行工单 mt3-shot-grp0010」，带本镜目标、组号、codevideo_section、时长、fps、参考帧、禁止改动项、验收帧与交付路径。只写本段模块与独立素材，不改公共文件。运行 `python3 code/motion3d.py shot --section <段 id>`。检查 assets/clips/ep01/<组号>.mp4 和 motion3d/shots/<组号>/ 下 0.png、50.png、100.png，分别是第一帧、中点和实际最后一帧。对照故事板检查后返回文件、简短日志和疑点。
- 全部完成后运行 `python3 code/codevideo.py check --stage contract,clips`，过期镜头重跑 shot。运行 `python3 code/codevideo.py events`，按同目录 codevideo.md 的混音协议写 codevideo/mix.py，使用授权声音或代码合成，按节拍同步，输出到 CODE_AUDIO_OUT。用 `python3 code/codevideo.py mix` 生成 codevideo/out/mix.wav 和项目音轨。

## mt4–mt5　审片与交付

用 `python3 code/motion3d.py master` 按时间轴拼装已通过的镜头和声音，生成 edit/ep01/final.mp4、海报和 motion3d/review/roundN/ 下从零秒开始每 0.5 秒一张的 JPEG。轮次 N 读 motion3d/review.json。运行 `python3 code/codevideo.py check --stage final`。不得用通用 build 或 master 跳过签字和抽帧。

独立审片师逐张对照 STORYBOARD.md 和选定风格，播放切点和音频检查节拍，核对安全区、可读性、跳帧、几何穿插、品牌色。写同轮 REVIEW.md，第一行单独写 PASS（通过）或 HOLD（未通过），再编号列出时间码、预期、实际、证据、严重度（1 阻断，2 主要，3 建议）和结论。仅返修 1–2 级，退回受影响节点，重跑 shot、声音与 master 后复审，保留各轮报告。三轮仍未通过必须阻塞，写 motion3d/HANDOFF.md 说明完成项、遗留问题、文件位置与下一步，禁止报告成功。

通过后发起 MTH3。宿主写 motion3d/master-signoff.json，运行 `python3 code/motion3d.py export`，复用已审声轨并按目标视口重新构图。用 ffprobe 检查 motion3d/exports/16x9.mp4 和 9x16.mp4 的 H.264、帧数、尺寸与音轨，再打开两版核对字幕和安全区。交付保留各镜 MP4、母版、双画幅文件与审片记录。透明通道需单独约定格式，H.264 无透明通道。默认不发布、不推送代码。
