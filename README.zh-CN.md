<p align="center">
  <img src="docs/assets/readme/logo.png" alt="VideoAgents" width="96" />
</p>

<h1 align="center">VideoAgents</h1>

<p align="center">
  <strong>开源 AI 制片厂。</strong>
</p>

<p align="center">
  VideoAgents 是一个开源 AI 制片厂，由一个项目主创按工作流把小说和剧本制作成连续剧。你可以在关键节点审阅和签字。
</p>

<p align="center">
  <a href="#quickstart"><strong>快速开始</strong></a> &middot;
  <a href="#works-with"><strong>支持的渠道</strong></a> &middot;
  <a href="https://github.com/AgenticsWorld/VideoAgents-Samples"><strong>示例项目</strong></a> &middot;
  <a href="https://videoagents.cc"><strong>官网</strong></a> &middot;
  <a href="README.md"><strong>English</strong></a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0-blue" alt="GPL-3.0 License" /></a>
  <a href="https://github.com/AgenticsWorld/VideoAgents/releases"><img src="https://img.shields.io/github/v/release/AgenticsWorld/VideoAgents" alt="Latest release" /></a>
  <a href="https://github.com/AgenticsWorld/VideoAgents/stargazers"><img src="https://img.shields.io/github/stars/AgenticsWorld/VideoAgents?style=flat" alt="Stars" /></a>
</p>

<br/>

<p align="center">
  <a href="docs/assets/readme/console.zh-CN.jpg"><img src="docs/assets/readme/console.zh-CN.jpg" alt="单主创控制台，左侧为制作阶段，中间是项目对话，右侧为并行任务" width="1000" /></a>
</p>

<p align="center">
  <sub>《爱丽丝梦游仙境》项目的控制台。对话和任务列表为演示数据。</sub>
</p>

<br/>

## 30 秒了解 VideoAgents

<div align="center">
  <video src="https://github.com/user-attachments/assets/97e159f0-8c10-46c2-98d7-915e62d1d749" width="900" controls></video>
</div>

<br/>

## 一个项目，一位 AI 主创

在预览里选中一个镜头，点「修改」，写下「先听到滴答声，再切到怀表」。主创会收到镜头编号、相关文件和修改历史，按当前项目的分镜和声音规范处理。默认只记录下游影响，勾选重跑后才会继续处理受影响的任务。

| 控制台 | 在这里做什么 |
| --- | --- |
| 左侧 · 制作进度 | 查看各阶段、待签字节点和预览，直接打开剧本、角色、分镜或成片。 |
| 中间 · 项目主创 | 提交制作要求、追加意见、选择本轮语言模型档位，管理项目技能。 |
| 右侧 · 并行任务 | 查看出图、视频、音频等任务的状态，按状态筛选，跟踪主创队列。 |

同一项目的创作请求按顺序处理，独立的媒体工具可以同时运行。主创按节点读取专业规范 `SOUL.md`，结合项目启用的 `SKILL.md` 执行。智能分档在每轮开始时选择语言模型，图像、视频和语音渠道仍单独配置。已有项目沿用原来的工作流、文件路径和签字记录。详见[单主创执行说明](docs/single_creator.md)。

## 从原作到成片

新建项目时先选项目类型：🎬 影视剧（小说改编成分集视频，默认）、🎙️ 音频配画（给一段讲述音频配上生成的画面）、🧑‍💼 数字人（人物照片加对话音频，生成口型同步的说话人视频）、✂️ 混剪（从本地素材库的现成镜头里挑片配画）、🖥️ 动效短片（不用视频模型：从 59 种风格里选一个，由主创 把片子写成网页逐帧渲染，配乐也用代码写，音效程序化合成）。

|        | 步骤           | 做什么                                                                                       |
| ------ | -------------- | -------------------------------------------------------------------------------------------- |
| **01** | 带来一部小说   | 新建项目、导入文本、选定画面风格，设好单集时长和发布平台。                                   |
| **02** | 按节点制作       | 世界圣经 → 角色与资产 → 剧本 → 故事板 → 3D 白模预演 → 视频 → 声音 → 剪辑 → 后期。            |
| **03** | 审阅与签字 | 从世界设定到发布，影视剧工作流最多设有 12 个确认节点。打开对应预览，确认或提出修改。 |

<br/>

<a id="works-with"></a>

## 支持的引擎与渠道

执行引擎和生成渠道都由你自己选。每类生成服务单独配置，不绑定某一个模型或厂商。

要在已有的 Codex 或 Claude Code 会话里接着制作，选 **引擎 → other → 复制提示词**，粘贴到能读写同一项目目录的会话中。交接前等控制台任务结束，关闭这个项目的自动运行和全自动模式。关闭弹窗后，引擎保持选中 **other**，点「查看提示词」可再次打开。右栏自动显示外部任务进度和最新产物。[交接说明](docs/single_creator.md#other)

|                     | 支持                                                                                                              |
| ------------------- | ----------------------------------------------------------------------------------------------------------------- |
| 🤖 **执行引擎**     | VideoAgents（内置：随程序打包的 Pi，使用 VideoAgents 账号或本地 OpenAI 兼容模型）· Claude Code · Codex CLI · Kimi Code · Pi · OpenCode · Grok Build · Antigravity CLI |
| 🖼 **图像**         | VideoAgents · OpenRouter · 火山引擎 · BytePlus · Fal · RunningHub · ComfyUI                                           |
| 🎬 **视频**         | VideoAgents · OpenRouter · 火山引擎 · BytePlus · Fal · RunningHub · ComfyUI                                           |
| 🎙 **语音 / TTS**   | VideoAgents · OpenRouter · 火山引擎 · ElevenLabs · MiniMax · ComfyUI                                                  |
| 🎵 **音乐**         | 代码作曲 · VideoAgents · OpenRouter · ElevenLabs · ComfyUI                                                            |
| 🔊 **音效**         | 代码音效 · Openverse · ElevenLabs · Fal                                                                            |
| 🧑 **数字人**       | VideoAgents · HeyGen · Kling AI · ComfyUI                                                                             |
| 🔍 **超分**         | FFmpeg · VideoAgents · 火山引擎 · MiniMax · ComfyUI                                                                   |
| 🌍 **世界模型**     | World Labs Marble · HunyuanWorld（自有 GPU 部署）                                                                  |
| ☁️ **对象存储**     | 火山引擎 TOS · 阿里云 OSS · 腾讯云 COS · 任意 S3 兼容服务                                                          |
| 📣 **发布平台**     | YouTube · YouTube Shorts · Bilibili · TikTok · Instagram · 抖音 · 小红书                                                       |
| 📱 **手机消息**     | 微信 · 飞书 · WhatsApp                                                                                             |

<sub>ComfyUI 工作流可在本地、Comfy Cloud 或 RunningHub 上运行。控制台界面支持 12 种语言。</sub>

<br/>

## 如果你符合下面的情况，VideoAgents 适合你

- ✅ 想把**小说或网文拍成多集视频**，但没有一整个剧组
- ✅ 做过一分钟的 AI 短片，到**十分钟级的中长剧**就卡住了：道具服装跳变、人多了镜头失控、反复重抽把预算烧光
- ✅ 希望**主创按流程推进制作**，你来审阅关键创作决定
- ✅ 想**为每类任务自己选模型**，有更好的模型时随时切换
- ✅ 希望小说原文和生成素材**留在自己的电脑上**
- ✅ 希望每一步都留下**可以打开、修改和追溯的文件**

<br/>

## 功能

<table>
<tr>
<td align="center" width="33%">
<h3>📖 剧情与世界观改编</h3>
把长篇小说拆成事件、时间线和世界圣经，作为后续所有环节的事实依据。
</td>
<td align="center" width="33%">
<h3>🧑‍🎨 角色与资产</h3>
角色、服装、生物、场景、道具各自建卡，配参考图和声音样本，全片每件资产只认一个形象锚点。
</td>
<td align="center" width="33%">
<h3>📜 剧本预览</h3>
剧本与时长、情绪、节奏和钩子分析并排显示。选中段落就能把修改意见和原文位置一起发给项目主创。
</td>
</tr>
<tr>
<td align="center">
<h3>✏️ 故事板与动态样片</h3>
逐镜分镜表配铅笔草图，可用便宜的图像模型批量出，也可以在手机上手绘，再串成不花生成费的动态样片。
</td>
<td align="center">
<h3>🧊 3D 白模预演</h3>
按米制尺度搭场景，人物、道具和摄影机带关键帧调度。导出的机位白模视频就是视频生成的参考视频。
</td>
<td align="center">
<h3>🎥 导演台</h3>
点选任意人物、道具或机位写修改意见，也可以自己拖动。每次修改自动存版本，可 A|B 对比。
</td>
</tr>
<tr>
<td align="center">
<h3>🎬 图像与视频生成</h3>
提示词按镜头表逐镜写出，每个生成组都带着它必须对齐的定妆图、背景图和道具图。
</td>
<td align="center">
<h3>🎙 配音、音乐与声音</h3>
视频模型原生对白、音色设计与克隆、项目音乐库、音效，以及最终混音。
</td>
<td align="center">
<h3>🎚 后期处理</h3>
调色、修补、特效、包装和声音都按「处方」管理，作用范围从整集到组内时间段，母本永不覆盖。
</td>
</tr>
<tr>
<td align="center">
<h3>🛡 人工确认闸门</h3>
世界圣经、角色与资产、美术风格、剧本、故事板、白模、分镜、视频提示词、视觉生成、后期、首集成片、发布。
</td>
<td align="center">
<h3>✅ 八个复核维度</h3>
主创按项目设置复核逻辑、角色一致性、时间线、世界观、画面、音频、内容安全和版权。宿主运行文件与规则检查。
</td>
<td align="center">
<h3>💰 成本控制</h3>
先用不花钱的预演把戏排好，付费步骤排在签字之后，优先复用，草稿分辨率加超分交付，简单任务用便宜模型。
</td>
</tr>
<tr>
<td align="center">
<h3>🔌 插件与技能</h3>
插件扩展工作流和专业规范。在项目中启用技能，主创处理对应任务时再加载。两者都支持 zip 安装。
</td>
<td align="center">
<h3>🗂 全程文件化</h3>
每张设定卡、每条提示词、每份镜头表和审核报告都是项目里的文件，每次生成都记下所用的模型、渠道和参考图。
</td>
<td align="center">
<h3>🏠 本地优先</h3>
在你的电脑上运行，默认只监听 <code>127.0.0.1</code>，并提供版本化 API、OpenAPI 文档和实时事件，便于集成。
</td>
</tr>
</table>

<br/>

## 界面一览

下方为英文预览页面，点击截图可查看大图。

<table>
<tr>
<td align="center" width="33%"><a href="docs/assets/readme/storyboard-preview.jpg"><img src="docs/assets/readme/storyboard-preview.jpg" alt="Shot references and preview" /></a><br/><sub><strong>分镜预览</strong> · 同组参考图和生成视频</sub></td>
<td align="center" width="33%"><a href="docs/assets/readme/workflow.jpg"><img src="docs/assets/readme/workflow.jpg" alt="工作流预览" /></a><br/><sub><strong>工作流预览</strong>：流水线 DAG、任务状态、耗时与 token 用量</sub></td>
<td align="center" width="33%"><a href="docs/assets/readme/script.jpg"><img src="docs/assets/readme/script.jpg" alt="剧本预览" /></a><br/><sub><strong>剧本预览</strong>：剧本分块及对应的时长、事件与钩子</sub></td>
</tr>
<tr>
<td align="center"><a href="docs/assets/readme/characters.jpg"><img src="docs/assets/readme/characters.jpg" alt="人物预览" /></a><br/><sub><strong>人物预览</strong>：定妆图、音色与服装</sub></td>
<td align="center"><a href="docs/assets/readme/scenes.jpg"><img src="docs/assets/readme/scenes.jpg" alt="场景预览" /></a><br/><sub><strong>场景预览</strong>：俯视布局图、场景图与 3D 白模</sub></td>
<td align="center"><a href="docs/assets/readme/props.jpg"><img src="docs/assets/readme/props.jpg" alt="道具预览" /></a><br/><sub><strong>道具预览</strong>：道具卡，含材质与尺寸定义</sub></td>
</tr>
<tr>
<td align="center"><a href="docs/assets/readme/storyboard.jpg"><img src="docs/assets/readme/storyboard.jpg" alt="故事板" /></a><br/><sub><strong>故事板</strong>：分镜表、铅笔草图与动态样片</sub></td>
<td align="center"><a href="docs/assets/readme/director.jpg"><img src="docs/assets/readme/director.jpg" alt="导演台" /></a><br/><sub><strong>导演台</strong>：在 3D 白模现场里做调度</sub></td>
<td align="center"><a href="docs/assets/readme/post.jpg"><img src="docs/assets/readme/post.jpg" alt="后期处理" /></a><br/><sub><strong>后期处理</strong>：A|B 监视器、处方与整集时间轴</sub></td>
</tr>
</table>

<br/>

## VideoAgents 解决什么问题

| 没有 VideoAgents | 有了 VideoAgents |
| --- | --- |
| ❌ 上一镜桌上的杯子是青花瓷，下一镜变成了白瓷；主角上一场穿的孝服，下一场又换回了干净的常服。 | ✅ 全片资产库：道具卡、按「场合 × 时期」排的服装矩阵，以及每个生成组都要对齐的参考图。 |
| ❌ 一两个人在画面里还好控制。人一多、镜头一长，谁站在哪、看向哪、走到哪，靠文字说不清。 | ✅ 按米制尺度做 3D 白模预演：人物、道具和摄影机带关键帧调度，审看后导出机位白模视频，作为参考视频挂进生成指令。 |
| ❌ 把「这场戏的张力」翻译成模型能执行的指令，靠人工逐镜手搓，慢而且不稳定。 | ✅ 主创 逐镜按「运镜、动作与表情、空间位置、音频」写提示词：一镜只用一种运镜，动作写明幅度和速度，情绪写成看得见的身体细节。 |
| ❌ 角色长相跑偏，不在场的人也被画进画面。 | ✅ 新生成的关键帧与定妆图做人脸相似度比对；提示词带身份锁，画面里的每个人都必须对得上一张参考图。 |
| ❌ 片子都生成完了，才发现剧本或分镜不对。 | ✅ 把审看前移到不花钱的环节：剧本预览、故事板草图和动态样片。上游在签字之后又被改动时，页面会标记签字已过期。 |
| ❌ 预算大多花在最后用不上的废片上：反复重抽、高分辨率直出、每一镜都重新出参考图。 | ✅ 先做不花钱的预演，付费步骤排在签字之后，优先复用，草稿分辨率加超分交付，自动重跑默认关闭：成片成本约每分钟 3 美元。 |
| ❌ 成片里有一处瑕疵，只能整组重抽。 | ✅ 后期处理工作台：调色、修补、特效和声音都是带版本的处方，可 A\|B 对比、随时回滚。 |
| ❌ 换脸有肖像权风险，还容易做出每部剧都一样的「平均脸」。 | ✅ 角色是按文字设定和美术风格生成的原创形象，不拿真人照片做换脸。 |
| ❌ 发布前容易漏查授权和素材来源。 | ✅ 主创逐集核对画面、封面、字幕、配乐和字体，列出待人工确认的内容安全和版权问题。 |
| ❌ 说不清某一版角色或镜头是怎么来的。 | ✅ 每一步都落成项目里的文件，每个生成物都记下所用的模型、渠道和参考图。 |

<br/>

<a id="quickstart"></a>

## 快速开始

开源，本地运行，执行引擎和生成渠道用你自己的账号。

### 直接安装桌面客户端

| 平台                    | 下载                                                                                  |
| ----------------------- | ------------------------------------------------------------------------------------- |
| macOS（Apple 芯片）     | [VideoAgents.zip](https://videoagents.cc/download/mac?from=github&lang=zh) |
| Windows（x64）          | [VideoAgents.zip](https://videoagents.cc/download/windows?from=github&lang=zh) |

1. **下载、解压、打开。** 安装包不含 Python，首次启动时客户端会自动下载运行环境。
2. **在顶栏选一个执行引擎。** 对应的命令行没装或没登录时会弹出引导窗口：用官方脚本一键安装，再弹出终端运行它自己的登录命令；已装好但不是最新版本时会提示「一键更新」（运行该命令行自带的更新命令）或「暂不更新」。
3. **配置生成渠道。** 在 ⚙️ 设置 → 生成模型 里填入要用的图像、视频、音频服务的凭据。
4. **新建项目并导入小说。** 在左侧跟踪进度。到达签字节点时打开预览，确认或向主创提出修改。

媒体检查、音频处理和剪辑需要 FFmpeg。Windows 客户端在本机没有 FFmpeg 时会提示自动下载；macOS 用 `brew install ffmpeg` 安装。

### 或者从源码运行

环境要求：Python 3.10 或更高版本、FFmpeg、至少一种执行引擎。Node.js 22.12 或更高版本只在开发或打包桌面客户端时需要。

```bash
git clone https://github.com/AgenticsWorld/VideoAgents.git
cd VideoAgents
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
python apps/web/check.py
python apps/web/server.py
```

浏览器打开 <http://127.0.0.1:8630>，API 文档位于 <http://127.0.0.1:8630/api/v1/docs>。完成可编辑安装后也可以直接运行 `videoagents-web`；只需要 API 服务时运行 `videoagents-api`。

需要无人值守的全自动流水线时，用 `make run-auto` 启动，`claude` 引擎的 Agent 执行命令时不再弹审批。该模式下 Agent 可以执行任意命令，请只在可信的机器上使用。

桌面端开发、打包、发版和内置 VideoAgents 引擎见 [`docs/DEVELOPMENT.zh-CN.md`](docs/DEVELOPMENT.zh-CN.md)。

<br/>

## 更多

- **插件** — [VideoAgents-Plugins](https://github.com/AgenticsWorld/VideoAgents-Plugins)：扩展专业规范与工作流，如衍生小说、双书融合、有声剧（音频配画、混剪、数字人已并入主程序，新建项目时选项目类型即可）。在 ⚙️ 设置 → 插件 里上传 zip 安装，上传的插件保存在可写的运行时数据目录。
- **技能** — [VideoAgents-Skills](https://github.com/AgenticsWorld/VideoAgents-Skills) 提供按任务加载的 `SKILL.md` 技能包。在控制台「项目技能」中安装并启用。
- **示例项目** — [VideoAgents-Samples](https://github.com/AgenticsWorld/VideoAgents-Samples)：可以直接打开看的完整项目，包括本页截图用的 _alices_。在项目下拉里用「导入项目…」导入 zip。

<br/>

## 仓库结构

```text
agents/           专业规范、任务技能、工作流文档和 DAG
code/             仓库级校验与工具脚本
modules/          媒体与音频适配器
services/api/     可独立运行的 Python API 服务、Schema 和运行状态
services/runtime/ 主创会话、任务队列、专业规范与技能加载、项目服务和渠道
apps/web/         原 WebUI 静态页面、Python 静态服务与同源 API 反向代理
apps/desktop/     Electron 外壳、Python Web 服务生命周期、打包与更新
plugins/          声明式工作流插件（内置衍生小说插件）
tests/            回归测试（pytest）：模块、流水线 CLI 与仓库完整性
data/projects/    视频项目资源、输入与生成产物，默认不入 Git
```

[工作流文档](agents/WORKFLOW.md)说明制作要求。[工作流定义](agents/workflow.yaml)中的 `agent` 字段用于定位专业规范。浏览器与 Electron 共用同一套静态 WebUI，旁边是版本化的 `/api/v1`、OpenAPI、持久运行状态与实时 SSE 通知。完整的组件关系和目录决策见 [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)。

<br/>

## 配置与安全

运行配置和 SQLite 控制状态保存在 `data/.videoagents/`，项目素材始终保存在 `data/projects/`。这些目录可能包含 API Key、运行日志、小说原文和生成媒体，均不会入库。

公开版默认：

- 仅监听 `127.0.0.1`
- Agent 权限模式为 `acceptEdits`
- 不读取 Claude OAuth 凭据进行用量探测

需要局域网手绘分镜或更高自动化权限时，参考 [`.env.example`](.env.example) 显式开启。启用前请阅读 [`SECURITY.md`](SECURITY.md)，不要把控制台直接暴露到公网。

<br/>

## 开发

```bash
python -m pip install -e ".[dev]"
pytest
npm run test:web   # 浏览器端白模 / 导演台代码的 Node 检查
```

CI 跑 `tests/` 全量：模块与流水线 CLI 回归、仓库完整性（JSON/YAML、工作流 Agent 引用、安全默认值）、HTTP 层（路由表、离线 GET 冒烟、Web 控制台页面）。需要 `ffmpeg` 的用例在未安装时自动跳过。

完整的开发指南见 [`docs/DEVELOPMENT.zh-CN.md`](docs/DEVELOPMENT.zh-CN.md)，参与贡献见 [`CONTRIBUTING.md`](CONTRIBUTING.md)。

<br/>

## 社区

- [官网](https://videoagents.cc) — 下载、更新与账号
- [GitHub Issues](https://github.com/AgenticsWorld/VideoAgents/issues) — 报告问题、提功能建议

<br/>

## 许可证

Copyright 2026 AgenticsWorld.

项目采用 [GNU 通用公共许可证第 3 版](LICENSE)（`GPL-3.0-only`）。允许使用、修改、分发和商业使用；分发本项目或其修改版时，必须以同一许可证发布并提供对应的源代码，保留许可证与版权声明（含 [`NOTICE`](NOTICE)），并标明所做修改及修改日期。本软件不附带任何担保。

v1.0.38 及更早的发布版本以 Apache License 2.0 发布，这些版本仍可按该许可证使用。

标准引用信息见 [`CITATION.cff`](CITATION.cff)。

## 商标与服务

文中出现的第三方产品和渠道名称只用于说明可对接的集成，商标和服务权利归各自所有者。VideoAgents 不提供也不再分发任何第三方模型或服务。

<br/>

---

<p align="center">
  <sub>开源 AI 制片厂，采用 GPL-3.0 许可。给想当导演、不想整天盯着模型抽卡的人。</sub>
</p>
