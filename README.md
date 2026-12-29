<p align="center">
  <img src="docs/assets/readme/logo.png" alt="VideoAgents" width="96" />
</p>

<h1 align="center">VideoAgents</h1>

<p align="center">
  <strong>The open-source AI filmmaking studio.</strong>
</p>

<p align="center">
  VideoAgents turns novels and scripts into episodic videos. One creative agent follows the project workflow and asks for review at creative milestones.
</p>

<p align="center">
  <a href="#quickstart"><strong>Quickstart</strong></a> &middot;
  <a href="#works-with"><strong>Works with</strong></a> &middot;
  <a href="https://github.com/AgenticsWorld/VideoAgents-Samples"><strong>Samples</strong></a> &middot;
  <a href="https://videoagents.cc"><strong>Website</strong></a> &middot;
  <a href="README.zh-CN.md"><strong>中文</strong></a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0-blue" alt="GPL-3.0 License" /></a>
  <a href="https://github.com/AgenticsWorld/VideoAgents/releases"><img src="https://img.shields.io/github/v/release/AgenticsWorld/VideoAgents" alt="Latest release" /></a>
  <a href="https://github.com/AgenticsWorld/VideoAgents/stargazers"><img src="https://img.shields.io/github/stars/AgenticsWorld/VideoAgents?style=flat" alt="Stars" /></a>
</p>

<br/>

<p align="center">
  <a href="docs/assets/readme/console.jpg"><img src="docs/assets/readme/console.jpg" alt="Project progress, a single creator conversation and the parallel task queue in VideoAgents" width="1000" /></a>
</p>

<p align="center">
  <sub>The Alice sample project in the console, with example messages and tasks.</sub>
</p>

<br/>

## 30-second tour

<div align="center">
  <video src="https://github.com/user-attachments/assets/97e159f0-8c10-46c2-98d7-915e62d1d749" width="900" controls></video>
</div>

<br/>

## One creative agent for each project

Select a shot in the preview, click **Edit** and type “Let us hear the ticking before we see the watch.” The same creator receives the shot ID, files and revision history. It follows the project’s shot and sound instructions and records what else the change affects. Rerunning downstream work is opt-in.

| Console | What you can do |
| --- | --- |
| Left · Production | Check progress and approvals. Open the script, cast, shots or finished episodes. |
| Center · Creator | Give directions, steer a running task, choose a model tier and manage project skills. |
| Right · Parallel tasks | Filter image, video and sound jobs by status and see the creator queue. |

Creative requests run in order within each project. Independent media tools can run in parallel. The creator loads the relevant `SOUL.md` instructions and enabled `SKILL.md` files as it moves through the workflow. Smart assignment chooses a language model at the start of each turn. Image, video and voice providers stay independently configurable. Existing projects keep their workflow, file paths and approvals. [Single-creator guide (中文)](docs/single_creator.md)

## From source material to final cut

A new project starts by picking its type: 🎬 film & series (a novel adapted into episodes, the default), 🎙️ audio to video (generated pictures for a narration recording), 🧑‍💼 digital human (portrait photos plus a conversation recording become lip-synced speaker video), ✂️ mashup (shots picked from ready-made clips in your local footage library) or 🖥️ motion graphics (no video model: the creator writes the film as code in one of 59 styles — a web page rendered frame by frame, with an original score written in code and procedural sound).

|        | Step                  | What happens                                                                                                              |
| ------ | --------------------- | ------------------------------------------------------------------------------------------------------------------------- |
| **01** | Bring a novel         | Create a project, import the text, pick a visual style, set the episode length and target platforms.                     |
| **02** | Produce each episode | World bible → characters and assets → screenplay → storyboard → 3D whitebox previs → video → sound → edit → post.         |
| **03** | Review and sign off | The film workflow has up to 12 checkpoints. Open the relevant preview, then approve it or request changes. |

<br/>

<a id="works-with"></a>

## Works with

Bring your own engines and providers. Each modality is configured on its own, so you are never locked into one model or vendor.

To continue in an existing Codex or Claude Code session, choose **Engine → other → Copy prompt**. Paste it into a session with access to the same workspace and project files. Wait for console tasks to finish and turn off project automation before taking over. The right panel shows live progress and links to recent outputs. The engine stays on **other** after you close the dialog. Choose **View prompt** to reopen it.

|                         | Supported                                                                                                                      |
| ----------------------- | ------------------------------------------------------------------------------------------------------------------------------ |
| 🤖 **Agent engines**    | VideoAgents (built in: bundled Pi running on your VideoAgents account or a local OpenAI-compatible model) · Claude Code · Codex CLI · Kimi Code · Pi · OpenCode · Grok Build · Antigravity CLI |
| 🖼 **Image**            | VideoAgents · OpenRouter · Volcano Engine · BytePlus · Fal · RunningHub · ComfyUI                                                  |
| 🎬 **Video**            | VideoAgents · OpenRouter · Volcano Engine · BytePlus · Fal · RunningHub · ComfyUI                                                  |
| 🎙 **Voice / TTS**      | VideoAgents · OpenRouter · Volcano Engine · ElevenLabs · MiniMax · ComfyUI                                                         |
| 🎵 **Music**            | Code composition · VideoAgents · OpenRouter · ElevenLabs · ComfyUI                                                                 |
| 🔊 **Sound effects**    | Code-synthesized · Openverse · ElevenLabs · Fal                                                                                 |
| 🧑 **Digital human**    | VideoAgents · HeyGen · Kling AI · ComfyUI                                                                                          |
| 🔍 **Upscale**          | FFmpeg · VideoAgents · Volcano Engine · MiniMax · ComfyUI                                                                          |
| 🌍 **World model**      | World Labs Marble · HunyuanWorld (self-hosted GPU)                                                                              |
| ☁️ **Object storage**   | Volcano Engine TOS · Alibaba Cloud OSS · Tencent Cloud COS · any S3-compatible service                                          |
| 📣 **Publishing**       | YouTube · YouTube Shorts · Bilibili · TikTok · Instagram · Douyin · Xiaohongshu                                                             |
| 📱 **Mobile messaging** | WeChat · Feishu · WhatsApp                                                                                                      |

<sub>ComfyUI workflows run locally, on Comfy Cloud or on RunningHub. The console is available in 12 languages.</sub>

<br/>

## VideoAgents is right for you if

- ✅ You want to turn a **novel or web serial into multi-episode video** without assembling a studio
- ✅ You have made one-minute AI shorts and hit the wall at **ten-minute episodes**: props drift, crowded shots fall apart, rerolls eat the budget
- ✅ You want **one creator to follow the workflow** while you review key creative decisions
- ✅ You want to **choose the model for each job** and switch when a better one ships
- ✅ You want your manuscript and footage to **stay on your own machine**
- ✅ You want every step to leave a **file you can open, edit and audit**

<br/>

## Features

<table>
<tr>
<td align="center" width="33%">
<h3>📖 Story & World Adaptation</h3>
Break a long novel into events, a timeline and a world bible that every later step treats as fact.
</td>
<td align="center" width="33%">
<h3>🧑‍🎨 Characters & Assets</h3>
Cards, reference sheets and voice samples for characters, costumes, creatures, scenes and props: one anchor per asset for the whole series.
</td>
<td align="center" width="33%">
<h3>📜 Script Preview</h3>
Review timing, emotion, pacing and hooks alongside the screenplay. Send a note on any block directly to the project creator.
</td>
</tr>
<tr>
<td align="center">
<h3>✏️ Storyboard & Animatic</h3>
A shot table with pencil sketches, drawn in bulk with a cheap image model or by hand on your phone, then cut into an animatic with no generation cost.
</td>
<td align="center">
<h3>🧊 3D Whitebox Previs</h3>
Metric-scale sets with keyframed actors, props and cameras. The exported camera pass becomes the reference video for generation.
</td>
<td align="center">
<h3>🎥 Director's Console</h3>
Click any actor, prop or camera to leave a note, or drag them yourself. Every change is versioned and comparable A|B.
</td>
</tr>
<tr>
<td align="center">
<h3>🎬 Image & Video Generation</h3>
Prompts are written shot by shot from the shot list, and each generation group carries the sheets, plates and props it must match.
</td>
<td align="center">
<h3>🎙 Voice, Music & Sound</h3>
Native dialogue from the video model, designed or cloned voices, a per-project music library, sound effects and the final mix.
</td>
<td align="center">
<h3>🎚 Post-production</h3>
Grading, repair, VFX, packaging and sound as adjustments scoped from a whole episode down to a time range. Masters are never overwritten.
</td>
</tr>
<tr>
<td align="center">
<h3>🛡 Human Sign-off Gates</h3>
World bible, characters and assets, art style, screenplay, storyboard, whitebox, shot list, video prompts, visuals, post, final cut, release.
</td>
<td align="center">
<h3>✅ Eight review dimensions</h3>
The creator reviews logic, characters, timeline, world consistency, visuals, audio, content safety and copyright. The host also runs file and rule checks.
</td>
<td align="center">
<h3>💰 Cost Control</h3>
Free previews first, paid steps after sign-off, reuse before regeneration, draft resolution plus upscale, and cheap models for simple jobs.
</td>
</tr>
<tr>
<td align="center">
<h3>🔌 Plugins & Skills</h3>
Plugins add workflows and specialist instructions. Enable skills per project and the creator loads them for matching tasks. Both support zip installation.
</td>
<td align="center">
<h3>🗂 Files, Not a Black Box</h3>
Every card, prompt, shot list and QA report is a file in your project, and each generation records its model, provider and references.
</td>
<td align="center">
<h3>🏠 Local First</h3>
Runs on your computer and listens on <code>127.0.0.1</code> by default, with a versioned API, OpenAPI docs and live events for integrations.
</td>
</tr>
</table>

<br/>

## A look inside

<table>
<tr>
<td align="center" width="33%"><a href="docs/assets/readme/storyboard-preview.jpg"><img src="docs/assets/readme/storyboard-preview.jpg" alt="Shot references and preview" /></a><br/><sub><strong>Shot preview</strong> · References and generated video side by side</sub></td>
<td align="center" width="33%"><a href="docs/assets/readme/workflow.jpg"><img src="docs/assets/readme/workflow.jpg" alt="Workflow Preview" /></a><br/><sub><strong>Workflow</strong>: the pipeline DAG with task states, time and token usage</sub></td>
<td align="center" width="33%"><a href="docs/assets/readme/script.jpg"><img src="docs/assets/readme/script.jpg" alt="Script Preview" /></a><br/><sub><strong>Script Preview</strong>: screenplay blocks with timing, events and hooks</sub></td>
</tr>
<tr>
<td align="center"><a href="docs/assets/readme/characters.jpg"><img src="docs/assets/readme/characters.jpg" alt="Character Preview" /></a><br/><sub><strong>Characters</strong>: reference sheets, voices and costumes</sub></td>
<td align="center"><a href="docs/assets/readme/scenes.jpg"><img src="docs/assets/readme/scenes.jpg" alt="Scene Preview" /></a><br/><sub><strong>Scenes</strong>: top-down layouts, plates and the 3D blockout</sub></td>
<td align="center"><a href="docs/assets/readme/props.jpg"><img src="docs/assets/readme/props.jpg" alt="Prop Preview" /></a><br/><sub><strong>Props</strong>: prop cards with material and size definitions</sub></td>
</tr>
<tr>
<td align="center"><a href="docs/assets/readme/storyboard.jpg"><img src="docs/assets/readme/storyboard.jpg" alt="Storyboard" /></a><br/><sub><strong>Storyboard</strong>: the shot table with pencil sketches and the animatic</sub></td>
<td align="center"><a href="docs/assets/readme/director.jpg"><img src="docs/assets/readme/director.jpg" alt="Director's Console" /></a><br/><sub><strong>Director's Console</strong>: blocking on the 3D whitebox set</sub></td>
<td align="center"><a href="docs/assets/readme/post.jpg"><img src="docs/assets/readme/post.jpg" alt="Post-production" /></a><br/><sub><strong>Post-production</strong>: the A|B monitor, adjustments and the episode timeline</sub></td>
</tr>
</table>

<br/>

## Problems VideoAgents solves

| Without VideoAgents | With VideoAgents |
| --- | --- |
| ❌ The cup is blue porcelain in one shot and white in the next. The lead walks out of a funeral scene in clean everyday clothes. | ✅ A project-wide asset library: prop cards, a costume matrix by occasion and period, and reference sheets that every generation group is anchored to. |
| ❌ Two people in frame are manageable. Add more people and a longer take, and you can no longer tell the model who stands where, looks where and walks where. | ✅ 3D whitebox previs at metric scale: actors, props and cameras are keyframed, reviewed, and exported as a camera pass that is attached to the prompt as a reference video. |
| ❌ Turning "the tension in this scene" into something a model can execute is slow, manual and different every time. | ✅ The creator describes each shot as camera move, action and expression, position, and audio: one camera move per shot, motion described with amount and speed, emotion turned into visible physical detail. |
| ❌ Characters drift from their design, and people who are not in the scene show up in frame. | ✅ New keyframes are compared with the character sheet for face similarity, and prompts carry an identity lock: everyone on screen must match a reference image. |
| ❌ You find out the script or the shot list was wrong after the video has been generated. | ✅ Review moves upstream to the steps that cost nothing: script preview, storyboard sketches and an animatic. A sign-off is marked stale when its upstream changes later. |
| ❌ Most of the budget is burned on footage you never use: rerolls, full-resolution first passes, new reference images for every shot. | ✅ Free previs first, paid steps only after sign-off, reuse before regeneration, draft resolution plus upscale, automatic reruns off by default: about $3 per finished minute. |
| ❌ One flaw in a finished clip means rerolling the whole group. | ✅ A post-production workbench: grading, repair, VFX and sound as versioned adjustments, with A\|B comparison and rollback. |
| ❌ Face swaps bring likeness risk and the same averaged face in every show. | ✅ Characters are original designs generated from the written character settings and the art style, not from photos of real people. |
| ❌ It is easy to miss a license when assembling an episode. | ✅ The creator checks footage, covers, subtitles, music and fonts and flags content and licensing questions for human review. |
| ❌ Nobody can say how a given version of a character or a shot came about. | ✅ Every step is a file in the project, and each generated asset records the model, provider and references that produced it. |

<br/>

<a id="quickstart"></a>

## Quickstart

Open source. Runs locally. Bring your own engine and provider accounts.

### Install the desktop app

| Platform              | Download                                                                                  |
| --------------------- | ----------------------------------------------------------------------------------------- |
| macOS (Apple silicon) | [VideoAgents.zip](https://videoagents.cc/download/mac?from=github&lang=en)    |
| Windows (x64)         | [VideoAgents.zip](https://videoagents.cc/download/windows?from=github&lang=en)    |

1. **Download, unzip and open the app.** The package does not include Python; on first launch the app downloads its own runtime.
2. **Pick an agent engine in the top bar.** If that CLI is missing or not signed in, a setup dialog installs it with its official script and opens its own login in a terminal. If it is installed but behind the latest release, the dialog offers **One-click update**, which runs the CLI's own update command, or **Not now**.
3. **Add your providers.** In ⚙️ Settings → Generation Models, enter credentials for the image, video and audio services you plan to use.
4. **Create a project and import your novel.** Follow progress on the left. At each checkpoint, open the preview and either approve the work or send a revision to the creator.

FFmpeg is required for media inspection, audio and editing. On Windows the app offers to download it when none is found; on macOS install it with `brew install ffmpeg`.

### Or run from source

Requirements: Python 3.10 or newer, FFmpeg, and at least one agent engine. Node.js 22.12 or newer is needed only for desktop development and packaging.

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

Open <http://127.0.0.1:8630>. API documentation is at <http://127.0.0.1:8630/api/v1/docs>. After installation the equivalent `videoagents-web` command is also available; use `videoagents-api` when only the API service is needed.

For unattended pipelines, `make run-auto` starts the console in full-auto mode, so the creator on the `claude` engine runs shell commands without approval prompts. The creator can then execute any command, so use it only on a trusted machine.

Desktop development, packaging, releases and the built-in VideoAgents engine are covered in [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md).

<br/>

## More

- **Plugins** — [VideoAgents-Plugins](https://github.com/AgenticsWorld/VideoAgents-Plugins): specialist instructions and workflows such as derivative fiction, fusion fiction and audio drama (audio-to-video, mashup and digital human are now built in — pick the project type when creating a project). Install a zip from ⚙️ Settings → Plugins. Uploaded plugins live in the writable runtime data directory.
- **Skills** — [VideoAgents-Skills](https://github.com/AgenticsWorld/VideoAgents-Skills) provides task-specific `SKILL.md` packs. Choose **Project skills → Skill library**, install a file under the matching specialty, then enable it in the project.
- **Sample projects** — [VideoAgents-Samples](https://github.com/AgenticsWorld/VideoAgents-Samples): complete projects to open and explore, including the _alices_ project shown on this page. Import a project zip with **Import Project…** in the project dropdown.

<br/>

## Under the hood

```text
agents/           Specialist instructions, skills, workflow documentation and DAG
code/             Repository-level validation and utility scripts
modules/          Media and audio adapters
services/api/     Independently runnable Python API service, schemas, and runtime state
services/runtime/ Creator sessions, task queue, instruction and skill loading, providers
apps/web/         Original static WebUI plus Python static server/API reverse proxy
apps/desktop/     Electron shell, Python Web lifecycle, packaging, and updates
plugins/          Declarative workflows, including the derivative-fiction plugin
tests/            Regression suite (pytest): modules, pipeline CLIs, and repository integrity
data/projects/    Video project resources, inputs, and generated artifacts
```

[Workflow documentation](agents/WORKFLOW.md) describes the process. The `agent` field in the [workflow definition](agents/workflow.yaml) identifies the instructions to load for a node. Browsers and the Electron shell share the same static WebUI, served next to a versioned `/api/v1` with OpenAPI, durable run state and real-time SSE events. See [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) for component relationships and directory decisions.

<br/>

## Configuration and security

Runtime configuration and SQLite control state live in `data/.videoagents/`; project media remains in `data/projects/`. Both can contain private data and are excluded from Git.

Public-release security defaults are deliberately conservative:

- `VIDEOAGENTS_HOST=127.0.0.1`
- `VIDEOAGENTS_PERMISSION_MODE=acceptEdits`
- Claude OAuth usage probing is disabled

See [`.env.example`](.env.example) for opt-in overrides and read [`SECURITY.md`](SECURITY.md) before enabling LAN access or unrestricted agent permissions.

<br/>

## Development

```bash
python -m pip install -e ".[dev]"
pytest
npm run test:web   # Node checks for the browser-side whitebox / director code
```

CI runs the whole `tests/` suite: module and pipeline-CLI regressions, repository integrity (JSON/YAML, workflow agent references, security defaults), and the HTTP layer (route table, offline GET smoke test, Web console pages). Cases that need `ffmpeg` skip when it is not installed.

See [`docs/DEVELOPMENT.md`](docs/DEVELOPMENT.md) for the full development guide and [`CONTRIBUTING.md`](CONTRIBUTING.md) for how to contribute.

<br/>

## Community

- [Website](https://videoagents.cc) — downloads, updates and your account
- [GitHub Issues](https://github.com/AgenticsWorld/VideoAgents/issues) — bugs and feature requests

<br/>

## License

Copyright 2026 AgenticsWorld.

Licensed under the [GNU General Public License v3.0](LICENSE) (`GPL-3.0-only`). You may use, modify, and redistribute the project, including commercially. If you distribute the project or a modified version of it, you must license it under the same terms, make the corresponding source code available, keep the license and copyright notices (including [`NOTICE`](NOTICE)) intact, and mark your changes with the date you made them. The software comes with no warranty.

Releases up to and including v1.0.38 were published under the Apache License 2.0 and remain available under those terms.

Citation metadata is available in [`CITATION.cff`](CITATION.cff).

## Trademarks and services

Third-party product and provider names are used only to describe compatible integrations. Their respective owners retain all trademark and service rights. VideoAgents does not grant access to or redistribute any third-party model or service.

<br/>

---

<p align="center">
  <sub>The open-source AI filmmaking studio, under GPL-3.0. Built for people who would rather direct the film than babysit the models.</sub>
</p>
