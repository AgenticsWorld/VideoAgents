#!/usr/bin/env python3
"""genmedia.py — 统一图像/视频/音乐生成模块(零第三方依赖;仅 --ref-video 需装所选对象存储的 SDK)。

渠道与模型在 Web 客户端「生成服务」页配置(落盘 data/.videoagents/genconfig.json),
本模块按配置自动路由到对应渠道;Agent 只管出 prompt 与产物路径,不挑模型。
图像:输出落在 assets/concepts/<scenes|characters|creatures|props>/ 下时,自动套用控制台
对应预览页顶部图像模型下拉选的渠道/模型(state.json image_model_prefs,空=跟随全局;场景页分「图像模型」「全景模型」;
参考文件页「✨ 生成」的待选图落 assets/refs_gen/,套用该页的选择);
`image --provider/--model` 显式指定优先。

CLI:
  python3 modules/genmedia.py info
  python3 modules/genmedia.py image --prompt "..." --output out.png \
      [--negative "..."] [--aspect 16:9 | --size 1280x720] [--ref 参考图 ...] \
      [--n 4] [--seed 1234] [--dry-run]
  python3 modules/genmedia.py video --prompt "..." --output out.mp4 \
      [--first-frame a.png] [--last-frame b.png] [--duration 4] \
      [--resolution 1080p] [--aspect 16:9] [--seed 1234] [--dry-run] \
      [--ref 参考图 ...] [--ref-video 视频 ...] [--audio-ref 音频 ...] \
      [--generate-audio on|off] [--return-last-frame tail.png]

  视频三种图生模式互斥(方舟约束):首帧 / 首尾帧 / 多参考图(--ref,≤9 张)。
  多镜头组生成(Seedance 2.0):prompt 用官方 Shot 1:/Shot 2: 分镜结构,素材以
  [Image N]/[Audio N] 按 content 顺序引用;时长 [4,15] 整数秒或 -1;不支持 seed。
  V2V 编辑/延长(Seedance 2.0):--ref-video 传原视频(≤3 个,单个 2-15s 且总时长
  ≤15s,单文件 ≤45MB),prompt 用「视频n/图片n」序号引用素材,指令写清改什么、
  其余保持不变(局部穿帮修复);与首尾帧互斥;输入视频秒数计费(含视频输入档单价)。
  方舟要求 reference_video 为公网 URL:参考视频自动上传对象存储换预签名 URL,
  需先在 Web 控制台「设置 → 存储与图库」配置渠道(火山 TOS/阿里 OSS/腾讯 COS/S3 兼容,
  生效渠道=选中的标签页;各渠道 SDK 按需安装:tos/oss2/cos-python-sdk-v5/boto3)。

  python3 modules/genmedia.py model3d --front front.png [--left l.png] [--back b.png] [--right r.png] \
      --output out.glb [--provider tripo|fal|rhapi|tencent|hunyuan3d] [--model <模型>] [--texture | --no-texture]

  图生 3D(2026-11-25,modules/model3d.py):渠道按「生成模型」页 3D 模型段;多视图 = 正面必填 + 左 / 后 / 右选填,
  所选模型收不下的视角忽略并在日志说明;本地 Hunyuan3D 只收正面一张。

  python3 modules/genmedia.py reclaim [--task-id <UUID|cgt-xxxx>;Fal 任务可省略] --output out.mp4 \
      [--return-last-frame tail.png]

  恢复已建成的视频任务:VideoAgents UUID 或方舟 cgt-… task ID 均可;Fal 任务按 --output 找在途任务台账
  (data/.videoagents/pending_tasks/,任务一建成就落盘),不必给 ID。仅查询状态并
  下载产物,绝不重新提交、不重复计费。Fal 渠道(图像 / 视频 / 音效)另有自动续接:进程中途被掐后,
  同一条命令原样重跑会接着等原任务,不重新提交。适用于提交后被网络/工具超时掐断的场景
  (succeeded 直接取回;排队/运行中继续轮询到完成)。任务 ID 见提交日志的
  「任务已创建」行;方舟任务也可用 code/ark_task_list.py 按创建时间核对。

  python3 modules/genmedia.py upscale --input in.mp4 --output out.mp4 \
      [--prompt "<该组原始 video_prompt>"] [--source-task-id <任务id>] \
      [--resolution 1080p] [--aspect 16:9] [--seed 1234] [--dry-run]

  超分(2026-09-23 起唯一路由源 =「生成模型」页超分段 genconfig.upscale,不看视频渠道):
    ffmpeg     内置非 AI 插值放大(默认):scale=W:H:flags=<filter> + libx264 crf/preset,音轨流拷贝
    volcengine Seedance 2.5 样片(Draft)模式:源 clip meta.json 的 draft_task.id(样片模式生成时
               自动记录;或 --source-task-id)→ 方舟按该 ID 生成 1080p / 4k 原片(成片档须为 1080p 或 4k,ID 7 天有效)
    minimax    Regenerate-2K(POST /v2/video_regeneration,模型固定 MiniMax-H3,输出 2K 后自动缩到
               成片档):凭证取超分段自有的 MiniMax 标签页(接口区域 + Key);源视频须为 H3 768P 直出规格(24fps、含音轨、
               宽高均被 32 整除、面积≤768×1344、107-362 帧≈4-15s;>45MB 走对象存储预签名 URL);
               或 --source-task-id 传 7 天内 succeeded 的 MiniMax 生成任务 id 免传源视频
    comfyui    SeedVR2 类工作流,自有连接配置:本地/Comfy Cloud 用超分段选中的 comfy/scale-* 模板
               (默认 scale-seedvr2-api.json);RunningHub 用超分段自有的云端工作流(无占位符时直绑
               源视频加载节点 + SeedVR2Preprocess 上游缩放节点 + 采样器种子;源视频 ≤30MB)
    videoagents   VideoAgents 超分 profile(media_type=Scale,如 scale-seedvr2;登录桌面端账号计费):
               源视频按 profile 声明的附件位上传,目标档位/宽高/种子按固定字段提交,任务同视频
               为长任务(中断后 reclaim --task-id <UUID> 续等);产物尺寸≠目标时自动缩到成片档
  目标尺寸 = --resolution(缺省项目成片档)短边 × 画幅(--aspect 缺省跟随源视频实测宽高),
  fps、时长和音轨跟随源视频。无降级:所选渠道预检失败/出错直接报错(退出码非 0),不自动改用
  ffmpeg。成功后把 upscale{provider, method, params, source, target…} 合并写进输出同名
  .meta.json(成片发布页按此显示方法标签)。

  python3 modules/genmedia.py music --prompt "<音乐描述>" --output bgm.mp3 [--dry-run]
  python3 modules/genmedia.py tts --text "<旁白文本>" --output narr.mp3 \
      [--character CHAR-0001] [--variant child] [--project demo] \
      [--voice <音色;仅云渠道,旁白缺省用配置页默认音色>] \
      [--speed 1.0] [--instructions "<语气/情绪指令>"] [--dry-run]

  python3 modules/genmedia.py sfx --prompt "<英文声音描述>" --output hit.wav \
      [--query "<英文关键词;Openverse 检索用>"] [--duration 1.5] [--loop] [--count 1-4] \
      [--provider openverse|elevenlabs|fal] [--dry-run]

Python:
  from modules.genmedia import generate_image, generate_video, generate_upscale, \
      generate_music, generate_sfx, generate_tts, get_config

渠道:
  图像: videoagents(登录账号 + 后端 profile) / openrouter(图像 API POST /images:画幅、分辨率档按在线目录里
        该模型支持的取;目录没收录的模型走 chat completions, modalities=image)
        / volcengine(方舟 images/generations,Seedream 系列)
        / byteplus(海外 ModelArk,与方舟同构 API)
        / minimax(POST /v1/image_generation,Image-01;参考图仅 1 张 subject_reference)
        / fal(queue.fal.run 异步队列,托管 Seedream 5.0 Lite/Pro/Flash/4.5、Nano Banana 2.1/Pro/2、
        GPT Image 2.5 Sunburst/Flare、GPT Image 2、FLUX.3、FLUX.2 Pro/Max、FLUX Kontext Max、Qwen Image 3、
        HunyuanImage 3.0、Ideogram V4.5 等端点;模型 ID 填家族前缀
        (fal-ai/bytedance/seedream/v5/lite、google/nano-banana-2.1、openai/gpt-image-2.5/sunburst…),
        无参考图走文生图端点、有 --ref 自动切 edit/multi 端点,填完整端点 ID 则原样使用;
        尺寸/画幅/参考图上限/seed/负面提示词按家族映射;Key 与视频段 Fal 共用,环境变量兜底 FAL_KEY;
        清单以外的模型(设置页「搜索 Fal 模型」选来的)按 Fal 模型目录里该端点的参数表组请求体,见 modules/fal_models.py)
        / comfyui(本地 / Comfy Cloud / RunningHub 云托管)
  视频: videoagents(登录账号 + 后端 profile) / openrouter(POST /v1/videos 异步任务;Seedance 2.0/2.5 与
        MiniMax H3(minimax/hailuo-3)支持多参考图/参考视频/参考音频 input_references,上限同各自直连,
        其它模型仅首尾帧)
        / volcengine(方舟 contents/generations/tasks)
        / byteplus(海外 ModelArk,与方舟同构 API)
        / minimax(POST /v2/video_generation 异步任务,MiniMax-H3;分辨率仅 768P/2K
        两档,--resolution 项目档位自动就近映射;时长 [4,15] 整数秒;支持首尾帧/
        多参考图(≤9)/参考音视频;原生音画同生,不支持 --seed 与 --generate-audio off)
        / fal(queue.fal.run 异步队列,托管 Seedance 2.0/2.5、MiniMax H3、Kling 3.0/4.0、Wan 3.0 等端点;
        模型 ID 填家族前缀(bytedance/seedance-2.0、minimax/h3、fal-ai/kling-video/v3/pro、kling/v4、
        alibaba/wan-3.0),按输入自动补 text-to-video / image-to-video / reference-to-video 任务段,
        填完整端点 ID 则原样使用;分辨率/时长/参考素材上限随家族与官方渠道同口径,
        Seedance/Kling 无 seed 入参;Wan 3.0 时长 [2,30] 整数秒、参考 10 图/5 视频/5 音频
        (视频与音频各合计 ≤15s);Kling 4.0 时长 [3,30] 整数秒、720p/1080p、参考 10 图/5 视频
        (合计 ≤30s,不收音频);环境变量兜底 FAL_KEY;清单以外的模型按 Fal 模型目录里该端点的参数表
        组请求体:只发它收的字段,时长/分辨率/画幅取它可选值里最接近的,同模型的端点按本次输入挑)
        / comfyui(本地/Comfy Cloud/RunningHub,需配置 API 格式工作流 JSON;
        RunningHub 用工作区保存的云端工作流,占位符约定与本地一致)
  超分: ffmpeg(内置插值放大,默认)/ volcengine(Seedance 2.5 样片模式按 Draft 任务 ID 出 1080p / 4k 原片)
        / minimax(POST /v2/video_regeneration Regenerate-2K;模型固定 MiniMax-H3,2K 后缩到成片档)
        / comfyui(SeedVR2 类工作流,超分段自有连接;本地/Cloud 用 comfy/scale-* 模板,RunningHub 用
        自有云端工作流)——渠道只看「生成模型」页超分段,失败即报错不降级
  音乐: videoagents(登录账号 + 后端 profile) / openrouter(chat completions 流式, modalities=audio;Lyria 3 Pro 完整歌曲 /
        Lyria 3 Clip 30s 片段;输出格式按扩展名 mp3/wav/flac/opus)
        / elevenlabs(POST /v1/music,Eleven Music v1/v2;--duration 指定时长 3–600s,
        省略=模型自定;force_instrumental 由「生成模型」页配置,默认纯音乐;仅 .mp3/.opus)
        / minimax(POST /v1/music_generation,Music 3.0/2.6;仅 .mp3/.wav,--duration 忽略;
        force_instrumental 由「生成模型」页配置,默认纯音乐,关闭时按 prompt 自动写词演唱)
        / comfyui(本地/云端,需配置 API 格式工作流 JSON;推荐 ACE-Step,见 comfy/music-ace-step-v1-api.md)
  音效: 渠道看「生成模型」页音效段 genconfig.sfx(2026-10-20;缺段 = code)——
        code(代码音效,新装默认:不检索不生成,--script 给 Agent 写的音效脚本,宿主程序合成;见 modules/codevideo/audio.py)
        / openverse(不生成:按关键词检索 Openverse 收录的 CC0 / 公有领域〔可选加 CC BY〕音效,主要来自 Freesound,
        下载原文件后处理;免费,匿名每分钟 20 次 / 每天 200 次,见 modules/openverse.py;时长 0.5–120s,
        --query 给 2–3 个英文关键词,省略则从 --prompt 提取;--loop 截一段并首尾交叉淡化成无缝循环,再峰值归一)
        / elevenlabs(AI 生成,ElevenLabs Sound Effects v2 直连 POST /v1/sound-generation;时长 0.5–30s)
        / fal(AI 生成,托管端点 fal-ai/elevenlabs/sound-effects/v2;时长 0.5–22s、描述 ≤450 字符);
        ElevenLabs / Fal 的 Key 先取音效段自填的,留空沿用音乐 / TTS 段的 ElevenLabs Key、图像 / 视频段的 Fal Key。
        非循环音自动裁首尾静音并峰值归一到 -3 dBFS;--loop 的生成床音不裁不调(均需 ffmpeg)
  TTS : 每个渠道有语音模式(2026-10-02,modules/voice_library.py):音色设计=Voice Design 模型按声纹卡描述出嗓音样本、
        Voice Clone 模型拿样本当参考出对白/旁白;音色库=从音色库给每个人物选音色(登记 casting.json)再合成。音色库不在
        界面设置,宿主自动拉取,候选见 `voices` 子命令;不带人物也没给音色的调用自动取旁白型音色。
        videoagents(登录账号 + 后端 profile;音色设计=design/clone 两个 profile,音色库=clone profile + 本地音色库
        data/TimbreModel)/ openrouter(仅音色库;POST /api/v1/audio/speech,原始字节流;.mp3 或 pcm 裸流;
        Grok Voice / MAI-Voice-2 / Voxtral / Kokoro 等,音色名因模型而异,取自模型目录 supported_voices)
        / volcengine(豆包语音;凭证=新版语音技术控制台「API Key 管理」的 API Key,
        非方舟 ARK Key。音色库模式:模型 seed-tts-2.0/1.0 走 openspeech v3 单向流式,音色为
        speaker 名(OpenAPI ListSpeakers 拉取,要账号 Access Key / Secret Key),S_ 开头的复刻音色自动切
        seed-icl-2.0 资源;音色设计模式:Voice Design / Voice Clone 两格各选 Doubao-音频生成 1.0(seed-audio-1.0,
        同一 X-Api-Key 走非流式 /api/v3/tts/create)或 1.5(doubao-seed-audio-1-5-261128,火山方舟
        /api/v3/contents/generations,方舟 API Key)——出嗓音样本用 Voice Design 格,对白 / 旁白用 Voice Clone 格,
        **描述定制嗓音**:不选音色,角色按项目声纹卡 voice.json 声学字段拼装声线
        描述,旁白用 --instructions 描述(缺省内置旁白声线),--voice 传入的音色库
        speaker 名会被忽略)
        / minimax(仅音色库;POST /v1/t2a_v2,Speech 2.8 系列;音色为 voice_id,get_voice 拉取)
        / elevenlabs(仅音色库;POST /v1/text-to-speech/{voice_id};音色为账号内 voice_id,公共 Voice Library
        只搜索推荐,加入账号须显式 voices --add)
        / comfyui(本地/云端,需配置 API 格式工作流 JSON;推荐 IndexTTS-2;
        根据角色设定从内置音色目录自动选择参考音频,远端音频按需下载缓存)

  minimax 各能力共用「接口区域」配置(api_base):海外版 api.minimax.io 与
  国内版 api.minimaxi.com 账号与 Key 不互通,须与 Key 来源平台一致。

ComfyUI 自定义工作流占位符(文本替换):
  字符串位: "{{PROMPT}}" "{{NEGATIVE}}" "{{CHECKPOINT}}" "{{FIRST_FRAME}}" "{{LAST_FRAME}}"
            "{{TEXT}}" "{{LYRICS}}" "{{VOICE}}" "{{REF_AUDIO}}"
  数值位: "{{WIDTH}}" "{{HEIGHT}}" "{{GEN_WIDTH}}" "{{GEN_HEIGHT}}" "{{SEED}}" "{{DURATION}}" "{{FRAMES}}"
          "{{LTX_FRAMES}}" "{{SPEED}}"
  Seedance 云工作流(ByteDance2ReferenceNode,专用分支注入):"{{RESOLUTION}}"
          "{{RATIO}}" "{{GENERATE_AUDIO}}";参考图不走占位符,动态挂
          model.reference_images.image_N(1 起编号)
  占位符独占整个字符串时会保留注入值的类型；旧版不加引号的数值模板仍兼容。
  FRAMES 按 16fps 将 DURATION 换算为 Wan 视频所需的 4n+1 帧数。
  LTX_FRAMES 按 24fps 换算为 LTX 视频所需的 8n+1 帧数。
  音乐/TTS 以 SaveAudio/SaveAudioMP3 落盘;DURATION 为秒,TEXT 为 TTS 文本,
  REF_AUDIO 为已上传到 ComfyUI input 的参考音频文件名。
"""
import argparse
import base64
import contextlib
import gzip
import http.client
import hashlib
import json
import mimetypes
import os
import random
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

if __name__ == "__main__":
    # 成员 python3 缺依赖 / 依赖加载不了时换宿主解释器重跑(modules/host_python.py);代码作曲 / 代码音效脚本随本进程解释器跑。
    # 须在下面的模块级代码之前:其中有 3.10+ 写法,macOS 自带 3.9 跑到 __main__ 之前就报 TypeError
    # 本模块不开无头浏览器,只缺 Playwright 不算不健康(#160)
    try:
        from modules.host_python import NO_BROWSER_MODULES, ensure_host_python
    except ModuleNotFoundError:  # python modules/genmedia.py ...
        from host_python import NO_BROWSER_MODULES, ensure_host_python
    ensure_host_python(modules=NO_BROWSER_MODULES)

try:
    from modules.timbre_selector import select_timbre, find_timbre
    from modules import voice_library
except ModuleNotFoundError:  # python modules/genmedia.py ...
    from timbre_selector import select_timbre, find_timbre
    import voice_library

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # direct CLI also uses package-based continuation helpers
    sys.path.insert(0, str(ROOT))
from modules.studio_tasks import track as _studio_track
from modules import engine_compat

DATA_DIR = Path(os.environ.get("VIDEOAGENTS_DATA_DIR", ROOT / "data")).expanduser().resolve()
RUNTIME_DIR = Path(os.environ.get(
    "VIDEOAGENTS_RUNTIME_DIR", DATA_DIR / ".videoagents"
)).expanduser().resolve()
CONFIG_PATH = Path(os.environ.get(
    "VIDEOAGENTS_CONFIG_PATH", RUNTIME_DIR / "genconfig.json"
)).expanduser().resolve()

# 配置里 Key 为空时的环境变量兜底
ENV_KEYS = {"openrouter": "OPENROUTER_API_KEY",
            "volcengine": "ARK_API_KEY", "byteplus": "BYTEPLUS_API_KEY",
            "elevenlabs": "ELEVENLABS_API_KEY", "minimax": "MINIMAX_API_KEY",
            "fal": "FAL_KEY"}
OPENROUTER_DIRECT_BASE = "https://openrouter.ai/api/v1"
VIDEOAGENTS_SERVICE_ORIGINS = {
    "https://api.agentics.world",
    "https://devapi.agentics.world",
    "https://api.shumati.cn",
}
# VideoAgents 媒体 profile 的 media_type 枚举(与 services/runtime/core.py 同步)。
# digital_human(2026-09-18)=数字人:人物图 + 对白音频出说话片段,现有 profile
# infiniteTalk-1char / infiniteTalk-2char;数值按服务端枚举顺序取 5
# upscale(2026-09-25)=超分:源视频出高分辨率版,现有 profile scale-seedvr2;数值按服务端枚举顺序取 6
# (媒体类型 Scale;本机无 JWT 未实测,若目录里 scale-* profile 归不进超分段即此值须订正)
VIDEOAGENTS_MEDIA_TYPES = {"video": 1, "image": 2, "music": 3, "tts": 4, "digital_human": 5,
                        "upscale": 6}
# 长任务类别:等待上限同视频,超时不自动取消服务端任务(可 reclaim 继续等)
VIDEOAGENTS_LONG_KINDS = {"video", "digital_human", "upscale"}

ASPECT_SIZES = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (1024, 1024),
                "4:3": (1152, 864), "3:4": (864, 1152), "21:9": (1680, 720)}

H3_DEFAULTS = {
    "unet": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
    "text_encoder": "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
    "video_vae": "minimax_h3_video_vae_fp16.safetensors",
    "audio_vae": "minimax_h3_audio_vae_fp32.safetensors",
    "weight_dtype": "default", "clip_device": "default",
    "sampler": "res_multistep", "scheduler": "simple", "steps": 20,
    # ref_image_size 默认 match(参考图压到与输出同像素面积,速度/成本优先);
    # 单次请求可用 --ref-image-size max 改为短边 ≤2048 不压缩直进模型(480p 草稿档
    # 下 match 会把人脸参考压到只剩几十像素,是脸部不一致的主因之一;但参考 token
    # 全程陪跑采样,max 更慢更贵,按组按需取舍)
    "ref_image_size": "match", "fps": 24,
}
H3_REFERENCE_NODE = "MiniMaxH3ReferenceToVideo"
# 官方 MiniMaxH3ReferenceToVideo 四组动态输入上限(ComfyUI comfy_extras/nodes_minimax_h3.py
# 的 Autogrow max,2026-09-15 核对):ref_images ≤9、ref_videos ≤3(24fps 帧序列,每段 2-15s)、
# ref_video_audios ≤3(按编号与同号参考视频配对的音轨)、ref_audios ≤3(独立参考音频)。
# 本地 ComfyUI 与 RunningHub(.cn/.ai)同一节点、同一口径。
COMFY_H3_MAX_IMAGE_REFS = 9
COMFY_H3_MAX_VIDEO_REFS = 3
COMFY_H3_MAX_VIDEO_AUDIO_REFS = 3
COMFY_H3_MAX_AUDIO_REFS = 3
COMFY_H3_REF_VIDEO_FPS = 24
COMFY_H3_REF_VIDEO_MIN_S = 2.0
COMFY_H3_REF_VIDEO_MAX_S = 15.0
COMFY_H3_REF_VIDEO_MAX_EDGE = 1344   # 预处理时长边压到 H3 768P 画幅上限,节点内还会按输出画幅再缩
H3_REF_VIDEO_CACHE_DIR = RUNTIME_DIR / "h3_ref_videos"
# Comfy Cloud 的 Seedance 2.x 付费 API 节点(r2v);model 输入选版本("Seedance 2.0/2.5")
SEEDANCE_REFERENCE_NODE = "ByteDance2ReferenceNode"
LTX25_DEFAULTS = {
    "unet": "ltx-2.5-22b-distilled-transformer-bf16.safetensors",
    "text_encoder": "gemma4-12b-with-proj-ltx-2.5-bf16.safetensors",
    "video_vae": "ltx-2.5-video-vae-conv-bf16.safetensors",
    "audio_vae": "ltx-2.5-audio-vae-bf16.safetensors",
    "weight_dtype": "default", "clip_device": "default", "fps": 24,
    "cfg": 1.0, "sampler": "euler_ancestral",
    "sigmas": "1.0, 0.99375, 0.9875, 0.98125, 0.975, 0.909375, 0.725, 0.421875, 0.0",
    "tile_size": 512, "tile_overlap": 64, "temporal_size": 64,
    "temporal_overlap": 8, "first_strength": 0.85, "last_strength": 0.85,
    "ref_strength": 0.75,
}

VIDEO_POLL_INTERVAL = 10
VIDEO_TIMEOUT = 1800
VIDEOAGENTS_VIDEO_TIMEOUT = 7200
# 图像生成单次请求/等待上限(秒),各云端图像渠道共用;与视频、ComfyUI 同口径 1800s。
# 原 600s:VideoAgents 转发的 FLUX.2 多参考链实测 10 张参考约 706s(2026-10-09),会在出图前被主动取消
IMAGE_TIMEOUT = 1800
VIDEOAGENTS_HEARTBEAT_INTERVAL = 60
COMFY_TIMEOUT = 1800
COMFY_QUEUE_SUBMIT_GRACE = 30
COMFY_QUEUE_DISAPPEAR_GRACE = 15


# ---------------- 配置 ----------------

def _forbid_dispatch_layer(kind: str) -> None:
    """调度层守卫:00-orchestration 各 Agent(总制片/context/evaluation 等)只派单
    不生成,禁止直接调用生成能力(SOUL.md 边界)。VIDEOAGENTS_AGENT 由 runtime 注入运行
    环境并传递到全部子进程,所以总制片自己写 driver 脚本绕道也拦得住;对 codex /
    videoagents(内置 pi)等引擎(没有 PreToolUse hook)这里是唯一的机制级硬拦截。"""
    agent = os.environ.get("VIDEOAGENTS_AGENT", "")
    # 修改师(00-orchestration/reviser)归入调度层分组但亲手代行专业工位重出产物,放行
    if agent.startswith("00-orchestration/") and agent != "00-orchestration/reviser":
        raise SystemExit(
            f"[genmedia] 拒绝执行:{agent} 属调度层,只派单不生成,禁止直接生成{kind}。"
            "正确做法:生成工单并通过 services/runtime/dispatch.py 派发给对应执行 Agent"
            "(图像=06-art、视频=08-video-gen、旁白/对白/BGM=09-audio)。")


def _openrouter_connection(api_key: str = "") -> tuple[str, str, bool]:
    """Return the explicit user-owned OpenRouter connection."""
    configured = str(api_key or os.environ.get("OPENROUTER_API_KEY") or "").strip()
    return OPENROUTER_DIRECT_BASE, configured, False


def _videoagents_connection() -> tuple[str, str]:
    """Return the trusted service origin and signed-in desktop JWT."""
    jwt = str(os.environ.get("VIDEOAGENTS_USER_JWT") or "").strip()
    origin = str(os.environ.get("VIDEOAGENTS_SERVICE_API_ORIGIN") or "").strip().rstrip("/")
    if not origin:
        wrapper = str(os.environ.get("VIDEOAGENTS_OPENROUTER_WRAPPER_URL") or "").strip().rstrip("/")
        if wrapper.endswith("/wrapper/openrouter"):
            origin = wrapper[:-len("/wrapper/openrouter")]
    if not jwt:
        raise RuntimeError("VideoAgents 仅支持已登录的桌面端账号；请先在生成模型页登录")
    if origin not in VIDEOAGENTS_SERVICE_ORIGINS:
        raise RuntimeError("VideoAgents 服务域未配置或不受信任")
    return origin, jwt


_GROUP_RE = re.compile(r"(?:^|/)(ep[\w-]+)/(grp[\w-]+?)(?:\.[\w.]+)?$")


def _group_from_output(output: str) -> str:
    """从 --output 路径推断组号:…/clips/epNN/grpNNN[.xxx].mp4 → "epNN/grpNNN";推不出返回 ""。"""
    m = _GROUP_RE.search(str(output or "").replace("\\", "/"))
    return f"{m.group(1)}/{m.group(2)}" if m else ""


def _read_override_json(path: Path) -> dict:
    try:
        d = json.loads(path.read_text())
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def resolve_video_override(settings_dir: Path, grp: str, global_provider: str, global_model: str) -> dict:
    """层级解析本组生效的视频渠道/模型:全局 → 本集 settings_dir/episode.json → 本组 settings_dir/<grp>.json。
    集级(分镜预览顶部三下拉,2026-09-11)可切换渠道(provider_override=true,须该渠道已配 Key)或只换模型;
    渠道为 comfyui 时 video_model 槽存的是运行方式(COMFY_MODES,2026-09-13),集级/组级均可切;
    组级(组卡「🎛 模型」)同集级:provider_override=true 时切到该渠道(须已配 Key,2026-11-08),
    否则只换模型,其 provider 须与本集生效渠道一致,不一致视为失效。
    返回 {provider, video_model, source(global|episode|group), notes[]}(与 services.runtime.core.group_video_candidates 同口径)。"""
    out = {"provider": global_provider, "video_model": global_model, "source": "global", "notes": []}
    es = _read_override_json(settings_dir / "episode.json")
    ov, eprov = str(es.get("video_model") or ""), engine_compat.provider_id(str(es.get("provider") or ""))
    if ov and es.get("provider_override") and eprov and eprov != global_provider:
        try:
            get_config("video", provider_override=eprov, model_override=ov)
            out.update(provider=eprov, video_model=ov, source="episode")
        except RuntimeError as e:
            out["notes"].append(f"集级视频渠道 {eprov} 不可用({e}),集级设定未生效,按全局执行")
    elif ov:
        if global_provider == "comfyui" and ov in COMFY_MODES:
            # 集级切换 ComfyUI 运行方式(2026-09-13):model 槽存的是 local/cloud/rh_cn/rh_ai
            try:
                get_config("video", provider_override="comfyui", model_override=ov)
                out.update(video_model=ov, source="episode")
            except RuntimeError as e:
                out["notes"].append(f"集级 ComfyUI 运行方式 {ov} 不可用({e}),集级设定未生效,按全局执行")
        elif global_provider == "comfyui" or not global_model:
            out["notes"].append(f"集级模型 {ov} 未生效:当前渠道 {global_provider} 按工作流运行,无模型 id")
        elif eprov and eprov != global_provider:
            out["notes"].append(f"集级模型 {ov} 属渠道 {eprov},当前视频渠道为 {global_provider},该覆盖未生效")
        else:
            out.update(video_model=ov, source="episode")
    gs = _read_override_json(settings_dir / f"{grp}.json")
    gov, gprov = str(gs.get("video_model") or ""), engine_compat.provider_id(str(gs.get("provider") or ""))
    base = "本集" if out["source"] == "episode" else "全局"
    if gov and gs.get("provider_override") and gprov and gprov != out["provider"]:
        # 组级切换渠道(2026-11-08):同集级,按该渠道取整份配置,不可用则按本集/全局执行
        try:
            get_config("video", provider_override=gprov, model_override=gov)
            out.update(provider=gprov, video_model=gov, source="group")
        except RuntimeError as e:
            out["notes"].append(f"组级视频渠道 {gprov} 不可用({e}),组级设定未生效,按{base}执行")
    elif gov:
        if out["provider"] == "comfyui":
            if gov in COMFY_MODES:
                try:
                    get_config("video", provider_override="comfyui", model_override=gov)
                    out.update(video_model=gov, source="group")
                except RuntimeError as e:
                    out["notes"].append(f"组级 ComfyUI 运行方式 {gov} 不可用({e}),组级设定未生效,按{base}执行")
            else:
                out["notes"].append(f"组级模型 {gov} 未生效:当前渠道 comfyui 按工作流运行,该值不是运行方式")
        elif not out["video_model"]:
            out["notes"].append(f"组级模型 {gov} 未生效:当前渠道 {out['provider']} 按工作流运行,无模型 id")
        elif gprov and gprov != out["provider"]:
            out["notes"].append(f"组级模型 {gov} 属渠道 {gprov},本组生效渠道为 {out['provider']},该覆盖未生效")
        else:
            out.update(video_model=gov, source="group")
    return out


def video_cfg_for(cfg: dict, r: dict) -> dict:
    """按 resolve_video_override 的解析结果取本组真正生效的整份视频配置(渠道 Key、ComfyUI 运行方式与工作流)。
    集级可把渠道整个换掉,只改 cfg["model"] 会让下游继续按全局渠道的字段判断能力
    (2026-09-16 DEF-p7-video-011:全局 volcengine + 集级 comfyui 时参考视频被误判为「本渠道不支持」)。
    渠道不可用时按 get_config 抛 RuntimeError,调用方自行回落。"""
    if r["source"] == "global":
        return cfg
    if r["provider"] == "comfyui":
        # ComfyUI:video_model 槽存的是运行方式,整份配置按该运行方式重取(mode/站点工作流随之改写)
        return get_config("video", provider_override="comfyui", model_override=r["video_model"])
    if r["provider"] != cfg.get("provider"):
        return get_config("video", provider_override=r["provider"], model_override=r["video_model"])
    return dict(cfg, model=r["video_model"])


def apply_group_video_override(cfg: dict, group: str) -> dict:
    """按集级/组级设定改写 video 生效渠道与模型(用户在分镜预览顶部三下拉 / 组卡「🎛 模型」指定):
    集级/组级都可切渠道(整份配置换成该渠道的)或只换模型;失效的覆盖 stderr 提示并按上一层执行。
    非派单环境(无项目)或无设定原样返回。返回改写后的 cfg(可能是新 dict,调用方须用返回值)。"""
    proj = os.environ.get("VIDEOAGENTS_PROJECT") or os.environ.get("WEBUI_PROJECT") or ""
    if not proj or not group or "/" not in group:
        return cfg
    ep, grp = group.split("/", 1)
    r = resolve_video_override(DATA_DIR / "projects" / proj / "assets" / "group_settings" / ep, grp,
                               str(cfg.get("provider") or ""), str(cfg.get("model") or ""))
    for n in r["notes"]:
        print(f"[genmedia] 组 {group}:{n}", file=sys.stderr)
    if r["source"] == "global":
        return cfg
    scope = "集级" if r["source"] == "episode" else "组级"
    if r["provider"] == "comfyui":
        print(f"[genmedia] 组 {group} 按{scope}设定使用 ComfyUI 运行方式 "
              f"{COMFY_MODE_LABELS.get(r['video_model'], r['video_model'])}", file=sys.stderr)
    elif r["provider"] != cfg.get("provider"):
        print(f"[genmedia] 组 {group} 按{scope}设定切换视频渠道 {r['provider']} / 模型 {r['video_model']}",
              file=sys.stderr)
    elif r["video_model"] != cfg.get("model"):
        print(f"[genmedia] 组 {group} 按{scope}设定使用视频模型 {r['video_model']}(全局 {cfg.get('model')},渠道 {cfg.get('provider')} 不变)",
              file=sys.stderr)
    cfg = video_cfg_for(cfg, r)
    cfg["_group_override"] = group
    cfg["_override_scope"] = scope
    return cfg


# ---------------- NSFW 模式(设置→高级→NSFW 模式,2026-09-25) ----------------
# 控制台 state.json#nsfw = {enabled, failover, text{engine,model}, image{provider,model}, video{provider,model}}。
# 路由(显式标记优先):① 宿主派单时工单带 nsfw → 子进程 VIDEOAGENTS_NSFW=1;② 组标记 group_settings/<ep>/<grp>.json
# `nsfw`(手动 🔞 / 兜底回写)> shot_list 组 `nsfw`(shot-planning 按事件 content_flags 推导)。命中即把图像/视频改到
# 备用渠道(Key 仍取该渠道在 genconfig 的配置);备用渠道不可用时**不回落主模型**,报错交用户裁决。
# 兜底:主渠道返回内容审核拒收(is_moderation_error)且 failover 开 → 同一调用内改备用渠道重提一次(不计重跑次数),
# 成功后回写组 `nsfw: true, nsfw_reason: failover`(粘性,后续直接走备用),并写 <output>.meta.json#nsfw_route 留痕。
_NSFW_MODERATION_RE = re.compile(
    r"SensitiveContentDetected|sensitive (?:content|information|material)|"
    r"content[_ \-]?(?:policy|filter|moderation|safety)|moderation|\bnsfw\b|not[_ ]safe[_ ]for[_ ]work|"
    r"unsafe[_ ](?:content|image|prompt)|safety[_ ](?:filter|check|checker|violation|system|guideline)|"
    r"inappropriate (?:content|request)|violat\w* (?:our|the|its|of) (?:content |usage |safety )?(?:policy|policies|guidelines|terms)|"
    r"risk[_ ]control|flagged (?:as|by)|"
    r"审核(?:不通过|未通过|拒绝|失败|拦截)|敏感(?:内容|信息|词|图像)|涉黄|色情|不合规|内容(?:安全|违规|存在风险)|违规(?:内容|词|图)",
    re.IGNORECASE)
_NSFW_MODERATION_CODE_RE = re.compile(r"(?:status_code|\"code\"|code)\W{0,3}\b1026\b")   # MiniMax 1026=输入内容敏感
_NSFW_STATE_CACHE: dict | None = None


def nsfw_settings() -> dict:
    """读 state.json#nsfw(与 core.nsfw_settings 同口径;读不到=关)。"""
    out = {"enabled": False, "failover": True, "text": {"engine": "", "model": ""},
           "image": {"provider": "", "model": ""}, "video": {"provider": "", "model": ""}}
    try:
        saved = (json.loads(STATE_PATH.read_text()) or {}).get("nsfw")
    except Exception:
        return out
    if not isinstance(saved, dict):
        return out
    out["enabled"] = bool(saved.get("enabled", False))
    out["failover"] = bool(saved.get("failover", True))
    for k, fields in (("text", ("engine", "model")), ("image", ("provider", "model")), ("video", ("provider", "model"))):
        sub = saved.get(k) if isinstance(saved.get(k), dict) else {}
        out[k] = engine_compat.migrate_selection({f: str(sub.get(f) or "").strip() for f in fields})
    return out


def _nsfw_project_dir() -> Path | None:
    proj = os.environ.get("VIDEOAGENTS_PROJECT") or os.environ.get("WEBUI_PROJECT") or ""
    return (DATA_DIR / "projects" / proj) if proj else None


def _nsfw_group_file(group: str) -> Path | None:
    base = _nsfw_project_dir()
    if not base or not group or "/" not in group:
        return None
    ep, grp = group.split("/", 1)
    return base / "assets" / "group_settings" / ep / f"{grp}.json"


def nsfw_group_flag(group: str) -> str:
    """组的 NSFW 标记来源:'' | manual | failover | shot_list(group_settings 手动/兜底 > shot_list 推导;手动 false 压掉推导)。"""
    gf = _nsfw_group_file(group)
    if gf is None:
        return ""
    gs = _read_override_json(gf)
    if isinstance(gs.get("nsfw"), bool):
        return (str(gs.get("nsfw_reason") or "manual") if gs["nsfw"] else "")
    ep, grp = group.split("/", 1)
    sl = _read_override_json(_nsfw_project_dir() / "directing" / ep / "shot_list.json")
    for g in sl.get("generation_groups") or []:
        if isinstance(g, dict) and str(g.get("group_id") or "") == grp:
            return "shot_list" if g.get("nsfw") is True else ""
    return ""


def nsfw_route_reason(group: str = "") -> str:
    """本次调用是否按 NSFW 路由:'' | workorder(宿主派单 VIDEOAGENTS_NSFW=1)| group:<manual|failover|shot_list>。"""
    if not nsfw_settings()["enabled"]:
        return ""
    if os.environ.get("VIDEOAGENTS_NSFW") == "1":
        return "workorder"
    src = nsfw_group_flag(group)
    return f"group:{src}" if src else ""


def _nsfw_fb_desc(kind: str, fb: dict) -> str:
    if fb["provider"] == "comfyui":
        return f"{fb['provider']} 运行方式 {COMFY_MODE_LABELS.get(fb['model'], fb['model']) or '(生成模型页所选)'}"
    return f"{fb['provider']} / {fb['model'] or '(该渠道默认模型)'}"


def _nsfw_same_as(cfg: dict, fb: dict) -> bool:
    if str(cfg.get("provider") or "") != fb["provider"]:
        return False
    if not fb["model"]:
        return True
    cur = cfg.get("mode") if fb["provider"] == "comfyui" else cfg.get("model")
    return str(cur or "") == fb["model"]


def apply_nsfw_route(kind: str, cfg: dict, group: str = "") -> dict:
    """显式标记路由:命中 NSFW 标记时把 image/video 配置换成备用渠道(cfg['_nsfw_route']=来源)。
    未配置该类备用渠道 → stderr 提示后按当前渠道执行;备用渠道不可用 → 抛错,不偷跑主模型。"""
    reason = nsfw_route_reason(group)
    if not reason:
        return cfg
    fb = nsfw_settings()[kind]
    if not fb["provider"]:
        print(f"[genmedia] NSFW 标记({reason})但未配置备用{kind}渠道(设置→高级→NSFW 模式),"
              f"本次按当前渠道 {cfg.get('provider')} 执行", file=sys.stderr, flush=True)
        return cfg
    if _nsfw_same_as(cfg, fb):
        cfg = dict(cfg, _nsfw_route=reason)
        return cfg
    try:
        ncfg = get_config(kind, provider_override=fb["provider"], model_override=fb["model"])
    except RuntimeError as e:
        raise RuntimeError(f"NSFW 备用{kind}渠道 {_nsfw_fb_desc(kind, fb)} 不可用({e});"
                           "按规约不回落主模型——请到「设置→高级→NSFW 模式」修正备用渠道配置,"
                           "或取消本组 🔞 标记后重跑") from e
    ncfg["_nsfw_route"] = reason
    for k in ("_group_override", "_override_scope"):
        if k in cfg:
            ncfg[k] = cfg[k]
    print(f"[genmedia] NSFW 路由({reason}):{kind} 改用备用渠道 {_nsfw_fb_desc(kind, fb)}"
          f"(原渠道 {cfg.get('provider')} {cfg.get('model') or cfg.get('mode') or ''})", file=sys.stderr, flush=True)
    return ncfg


def is_moderation_error(exc: BaseException) -> bool:
    """渠道内容审核拒收(而非网络/鉴权/额度/参数错误)。方舟 *SensitiveContentDetected、MiniMax 1026、
    Fal/OpenRouter content_policy、RunningHub/ComfyUI 审核文案等按错误文本判定;
    PrivacyInformation(含人脸参考图拒收)不算 NSFW,是提交路径问题:走虚拟人像库 asset:// 提交,不改图。"""
    if isinstance(exc, _TransportError):
        return False
    if isinstance(exc, _HTTPStatusError) and exc.status in (401, 402, 404, 408, 429) or \
            (isinstance(exc, _HTTPStatusError) and exc.status >= 500):
        return False
    text = str(exc)
    # 方舟真人拒收的错误码是 Input{Image,Video}SensitiveContentDetected.PrivacyInformation,本身带 "Sensitive"(#112)
    if "PrivacyInformation" in text:
        return False
    return bool(_NSFW_MODERATION_RE.search(text) or _NSFW_MODERATION_CODE_RE.search(text))


_ERROR_CODE_RE = re.compile(r"\"code\"\s*:\s*\"?([\w.\-]+)")


def _error_code(exc: BaseException) -> str:
    """错误正文里的渠道错误码(日志只打首行会把它截掉);取不到返回空串。"""
    m = _ERROR_CODE_RE.search(str(exc))
    return m.group(1) if m else ""


def nsfw_failover_cfg(kind: str, cfg: dict, exc: BaseException, group: str = "") -> dict | None:
    """审核拒收兜底:NSFW 模式开 + failover 开 + 当前不在备用渠道 + 错误属内容审核 + 已配备用渠道 → 返回备用配置;
    其它情况返回 None(调用方原样抛出)。成功切换即回写组 `nsfw: true`(粘性)。"""
    st = nsfw_settings()
    if not (st["enabled"] and st["failover"]) or cfg.get("_nsfw_route"):
        return None
    if not is_moderation_error(exc):
        return None
    fb = st[kind]
    if not fb["provider"]:
        print(f"[genmedia] NSFW 兜底:{kind} 被内容审核拒收,但未配置备用{kind}渠道(设置→高级→NSFW 模式),照常报错",
              file=sys.stderr, flush=True)
        return None
    if _nsfw_same_as(cfg, fb):
        return None
    try:
        ncfg = get_config(kind, provider_override=fb["provider"], model_override=fb["model"])
    except RuntimeError as e:
        print(f"[genmedia] NSFW 兜底:备用{kind}渠道 {_nsfw_fb_desc(kind, fb)} 不可用({e}),照常报错", file=sys.stderr, flush=True)
        return None
    ncfg["_nsfw_route"] = "failover"
    ncfg["_nsfw_error"] = str(exc)[:300]
    code = _error_code(exc)
    print(f"[genmedia] NSFW 兜底:{kind} 被渠道 {cfg.get('provider')} 内容审核拒收({f'错误码 {code};' if code else ''}{str(exc).splitlines()[0][:160]}),"
          f"改用备用渠道 {_nsfw_fb_desc(kind, fb)} 重提一次(不计重跑次数)", file=sys.stderr, flush=True)
    _nsfw_write_group_flag(group, str(exc))
    return ncfg


def _nsfw_write_group_flag(group: str, error: str) -> None:
    """兜底切换成功后的粘性回写:group_settings/<ep>/<grp>.json nsfw=true(reason=failover);已手动标记的不动。"""
    gf = _nsfw_group_file(group)
    if gf is None:
        return
    gs = _read_override_json(gf)
    if isinstance(gs.get("nsfw"), bool):
        return
    gs.update(nsfw=True, nsfw_reason="failover", nsfw_at=time.strftime("%Y-%m-%d %H:%M:%S"),
              nsfw_error=error.splitlines()[0][:200] if error else "")
    try:
        gf.parent.mkdir(parents=True, exist_ok=True)
        gf.write_text(json.dumps(gs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[genmedia] NSFW 兜底:已回写组 {group} nsfw=true(reason=failover),后续重出直接走备用渠道", file=sys.stderr, flush=True)
    except OSError as e:
        print(f"[genmedia] NSFW 兜底:回写组标记失败 {gf}: {e}", file=sys.stderr, flush=True)


def _nsfw_route_record(cfg: dict) -> dict:
    return {"reason": cfg.get("_nsfw_route"), "provider": cfg.get("provider"),
            "model": cfg.get("model") or cfg.get("mode") or "", "error": cfg.get("_nsfw_error") or "",
            "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}


# ---------------- 预览页按资产类别单独选的图像模型(2026-09-11) ----------------
# 场景/人物/生物/道具预览页顶部各有图像模型下拉(同故事板页草图模型;场景页分平面/全景两块),存控制台
# state.json image_model_prefs[<kind>] = {provider, model}(空 = 跟随全局「生成模型」设置)。
# 出图时按 --output 路径所在目录 assets/concepts/<scenes|characters|creatures|props>/ 判定类别,
# 没有显式 --provider/--model(环境变量)时套用该类别的偏好;Key 仍取该渠道在 genconfig 的配置。
# 2026-09-12 场景页拆两块:scenes=「🎨 图像模型」(概念图/分镜背景图/布局图/四方向图,全景除外),panos=「🌐 全景模型」
# (assets/concepts/scenes/<sid>/panos/ 下的 2:1 全景);两者独立、默认都跟随全局,panos 空时不回退到 scenes。
# 2026-10-26 参考文件页顶部也有一块(refs):页内「✨ 生成」出的图先落 assets/refs_gen/ 待用户挑,按它判类。
IMAGE_PREF_KINDS = ("sketch", "scenes", "panos", "characters", "creatures", "props", "refs")
_IMAGE_KIND_RE = re.compile(r"(?:^|/)assets/concepts/(scenes|characters|creatures|props)/")
_IMAGE_PANO_RE = re.compile(r"(?:^|/)assets/concepts/scenes/[^/]+/panos/")
_IMAGE_REFGEN_RE = re.compile(r"(?:^|/)assets/refs_gen/")
STATE_PATH = Path(os.environ.get("VIDEOAGENTS_RUNTIME_DIR", DATA_DIR / ".videoagents")).expanduser().resolve() / "state.json"


def image_kind_of_output(output: str | os.PathLike | None) -> str:
    """按输出路径判定资产类别(scenes|panos|characters|creatures|props|refs),不属于这些目录返回空;
    scenes/<sid>/panos/ 下的场景全景判为 panos(场景预览页「🌐 全景模型」),assets/refs_gen/ 判为 refs(参考文件页)。"""
    if not output:
        return ""
    posix = Path(output).as_posix()
    if _IMAGE_PANO_RE.search(posix):
        return "panos"
    if _IMAGE_REFGEN_RE.search(posix):
        return "refs"
    m = _IMAGE_KIND_RE.search(posix)
    return m.group(1) if m else ""


def image_model_pref(kind: str) -> dict:
    """读取某类别的图像渠道/模型偏好 {provider, model};未设或跟随全局 → 两项皆空。
    sketch 兼容旧字段 state.json sketch_model。"""
    try:
        st = json.loads(STATE_PATH.read_text())
    except Exception:
        return {"provider": "", "model": ""}
    pref = (st.get("image_model_prefs") or {}).get(kind)
    if pref is None and kind == "sketch":
        pref = st.get("sketch_model")
    pref = pref if isinstance(pref, dict) else {}
    provider = engine_compat.provider_id(str(pref.get("provider") or "").strip())
    return {"provider": provider, "model": str(pref.get("model") or "").strip() if provider else ""}


@contextlib.contextmanager
def image_pref_env(kind_or_output: str | os.PathLike | None):
    """在 with 块内按类别偏好设置 VIDEOAGENTS_IMAGE_PROVIDER/MODEL(已由 --provider/--model 显式
    指定时不动);退出时还原,宿主进程内调用不串到别的出图。参数可传类别名或输出路径。"""
    kind = kind_or_output if kind_or_output in IMAGE_PREF_KINDS else image_kind_of_output(kind_or_output)
    if not kind or os.environ.get("VIDEOAGENTS_IMAGE_PROVIDER", "").strip() \
            or os.environ.get("VIDEOAGENTS_IMAGE_MODEL", "").strip():
        yield ""
        return
    pref = image_model_pref(kind)
    if not pref["provider"]:
        yield ""
        return
    try:
        allcfg = engine_compat.migrate_generation(json.loads(CONFIG_PATH.read_text())) if CONFIG_PATH.is_file() else {}
    except Exception:
        allcfg = {}
    if not isinstance((allcfg.get("image") or {}).get(pref["provider"]), dict):
        print(f"[genmedia] 预览页为 {kind} 选的图像渠道 {pref['provider']} 未在「生成模型」页配置过,本次按全局图像渠道出图",
              file=sys.stderr)
        yield ""
        return
    saved = {k: os.environ.get(k) for k in ("VIDEOAGENTS_IMAGE_PROVIDER", "VIDEOAGENTS_IMAGE_MODEL")}
    os.environ["VIDEOAGENTS_IMAGE_PROVIDER"] = pref["provider"]
    if pref["model"]:
        os.environ["VIDEOAGENTS_IMAGE_MODEL"] = pref["model"]
    else:
        os.environ.pop("VIDEOAGENTS_IMAGE_MODEL", None)
    what = "运行方式 " + COMFY_MODE_LABELS.get(pref["model"], pref["model"]) if pref["provider"] == "comfyui" \
        else f"模型 {pref['model'] or '(该渠道默认)'}"
    print(f"[genmedia] {kind} 按预览页设定使用图像渠道 {pref['provider']} {what}", file=sys.stderr)
    try:
        yield kind
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def get_config(kind: str, provider_override: str = "", model_override: str = "") -> dict:
    """读取 kind(image|video|music|tts)的生效渠道配置。
    provider_override/model_override:调用方显式指定渠道/模型(集级切换视频渠道用),Key 仍取该渠道在
    genconfig 里保存的配置;图像另可用环境变量 VIDEOAGENTS_IMAGE_PROVIDER/MODEL 指定。"""
    if not CONFIG_PATH.is_file():
        raise RuntimeError(f"未找到生成模型配置 {CONFIG_PATH};先在 Web 控制台「🎨 生成模型」页保存配置")
    cfg = engine_compat.migrate_generation(json.loads(CONFIG_PATH.read_text()))[kind]
    provider = cfg["provider"]
    # 调用方指定渠道/模型(2026-09-11,仅图像):故事板草图等轻量出图链路按页面单独选的
    # 便宜模型出图,不动全局「生成模型」设置;Key 仍取该渠道在 genconfig 里保存的配置。
    # 环境变量由 `genmedia image --provider/--model` 或宿主后台任务设置,只作用于当前进程。
    ov_provider = (provider_override or "").strip() or (os.environ.get("VIDEOAGENTS_IMAGE_PROVIDER", "").strip() if kind == "image" else "")
    ov_model = (model_override or "").strip() or (os.environ.get("VIDEOAGENTS_IMAGE_MODEL", "").strip() if kind == "image" else "")
    if ov_provider:
        ov_provider = engine_compat.provider_id(ov_provider)
        if ov_provider not in cfg or not isinstance(cfg.get(ov_provider), dict):
            raise RuntimeError(f"{kind} 渠道 {ov_provider} 未在「生成模型」页配置过,无法按指定渠道生成")
        provider = ov_provider
    # Upgrade the historical desktop default: an empty OpenRouter key used to
    # mean "bill the signed-in VideoAgents account". That behavior now has its own
    # explicit provider and OpenRouter always means a user-owned key.
    if (provider == "openrouter" and os.environ.get("VIDEOAGENTS_USER_JWT")
            and not str((cfg.get("openrouter") or {}).get("api_key")
                        or os.environ.get("OPENROUTER_API_KEY") or "").strip()):
        provider = "videoagents"
    pc = dict(cfg.get(provider) or {})
    if provider == "minimax":
        # 海外/国内区域 Key 分别保存,按 api_base 归一到 api_key 供下游统一取用
        pc["api_key"] = _minimax_key(pc)
    if provider == "videoagents":
        _videoagents_connection()
        if kind == "image":
            # 图像分文生图(t2i)/图生图(i2i)两个 profile(2026-09-18):出图时按有无参考图自动选,
            # 单一 model/profile_code 只在调用方显式 --model 时才有值(见下 ov_model)
            pc["t2i"] = str(pc.get("t2i") or "").strip()
            pc["i2i"] = str(pc.get("i2i") or "").strip()
            pc["profile_code"] = pc["model"] = ""
        elif kind == "tts":
            # TTS 分 Voice Design / Voice Clone 两个 profile(2026-09-20):按用途自动选(见 generate_tts),
            # 单一 model/profile_code 只在调用方显式指定模型时才有值
            pc["design"] = str(pc.get("design") or "").strip()
            pc["clone"] = str(pc.get("clone") or "").strip()
            pc["profile_code"] = pc["model"] = ""
        else:
            pc["profile_code"] = str(pc.get("profile_code") or "").strip()
            # Keep the common model field aligned so existing group-level video
            # overrides can target another VideoAgents profile without a special path.
            pc["model"] = pc["profile_code"]
    elif provider == "rhapi":
        # RunningHub 标准模型 API:站点 ai/cn 账号与 Key 不互通,Key 按站点分存(api_key_ai/api_key_cn);
        # 图像/视频两段任一段填过同站点的 Key 即共用;环境变量 RUNNINGHUB_API_KEY 兜底
        from modules import rh_models
        site = rh_models.site_of(pc.get("site"))
        pc["site"] = site
        key = rh_models.api_key(pc, site)
        if not key:
            allcfg = json.loads(CONFIG_PATH.read_text())
            key = next((rh_models.api_key((allcfg.get(k) or {}).get("rhapi") or {}, site)
                        for k in ("image", "video") if k != kind
                        and rh_models.api_key((allcfg.get(k) or {}).get("rhapi") or {}, site)), "")
        pc["api_key"] = key or os.environ.get("RUNNINGHUB_API_KEY", "")
        if not pc["api_key"]:
            raise RuntimeError(f"{kind} 渠道 RH 未配置 {rh_models.SITES[site]['label']} 的 API Key"
                               "(「🎨 生成模型」页 RH 标签页填入,或设环境变量 RUNNINGHUB_API_KEY)")
        if kind == "image":
            pc["t2i"] = str(pc.get("t2i") or "").strip()
            pc["i2i"] = str(pc.get("i2i") or "").strip()
            pc["model"] = ov_model or ""
        else:
            pc["model"] = ov_model or str(pc.get("model") or "").strip()
            if not pc["model"]:
                raise RuntimeError(f"{kind} 渠道 RH 未选择模型")
    elif provider != "comfyui":
        if provider == "openrouter":
            base_url, key, uses_wrapper = _openrouter_connection(pc.get("api_key") or "")
            pc["api_key"] = key
            pc["_base_url"] = base_url
            pc["_uses_wrapper"] = uses_wrapper
        else:
            pc["api_key"] = pc.get("api_key") or os.environ.get(ENV_KEYS[provider], "")
            if provider == "fal" and not pc["api_key"]:
                # Fal 账号一个 Key 通用:图像/视频任一段填过就共用,免得两处重复粘贴
                allcfg = json.loads(CONFIG_PATH.read_text())
                pc["api_key"] = next((str((allcfg.get(k) or {}).get("fal", {}).get("api_key") or "").strip()
                                      for k in ("image", "video") if k != kind
                                      and str((allcfg.get(k) or {}).get("fal", {}).get("api_key") or "").strip()), "")
        # 火山 TTS 音色设计两格都选音频生成 1.5 时只用方舟 API Key(合成时再查),不要求语音技术控制台的 X-Api-Key
        speech_key_optional = (kind == "tts" and provider == "volcengine"
                               and not voice_library.volc_tts_needs_speech_key(pc))
        if not pc["api_key"] and not speech_key_optional:
            raise RuntimeError(f"{kind} 渠道 {provider} 未配置 API Key(Web 控制台填入,或设环境变量 {ENV_KEYS[provider]})")
        pc["model"] = ov_model or pc.get("custom_model") or pc.get("model") or ""
        if not pc["model"]:
            raise RuntimeError(f"{kind} 渠道 {provider} 未选择模型")
    if ov_model and provider == "videoagents":
        pc["profile_code"] = pc["model"] = ov_model
    if ov_model and provider == "comfyui":
        # ComfyUI 的二级选项是运行方式(本地/云端/RunningHub 国内/国际),不是模型 id
        if ov_model not in COMFY_MODES:
            raise RuntimeError(f"{kind} 渠道 comfyui 按工作流运行、无模型 id;二级选项只能是运行方式"
                               f"({', '.join(COMFY_MODES)}),收到 {ov_model}")
        if not comfy_mode_configured(pc, ov_model):
            raise RuntimeError(f"{kind} 渠道 ComfyUI 的运行方式「{COMFY_MODE_LABELS[ov_model]}」未配置"
                               "(「🎨 生成模型」页 ComfyUI 渠道填写地址/Key/工作流)")
        pc = comfy_with_mode(pc, ov_model)
    if kind == "tts":
        # 语音模式(2026-10-02,modules/voice_library.py):design=音色设计 / library=音色库;火山按模式定模型
        # (音色设计=音频生成 1.0,音色库=Seed-TTS 档),其余渠道模型不变
        raw = cfg.get(provider) if isinstance(cfg.get(provider), dict) else {}
        pc["voice_mode"] = voice_library.voice_mode(provider, raw)
        pc["voice_library"] = voice_library.voice_library_kind(provider, raw)
        if provider == "volcengine" and not ov_model:
            pc["model"] = voice_library.effective_model(provider, raw)
    return {"provider": provider, **pc}


# ---------------- HTTP 基础 ----------------

def _request(url: str, data: bytes | None = None, headers: dict | None = None,
             method: str | None = None, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            if r.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
            return body
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")[:800]
        raise _HTTPStatusError(e.code, url, body) from e
    except (urllib.error.URLError, TimeoutError, ConnectionError,
            http.client.HTTPException, OSError) as e:
        raise _TransportError(url, e) from e


class _HTTPStatusError(RuntimeError):
    """HTTP failure retaining status/body while preserving the historical text."""

    def __init__(self, status: int, url: str, body: str):
        self.status = status
        self.url = url
        self.body = body
        super().__init__(f"HTTP {status} {url}\n{body}")


class _TransportError(RuntimeError):
    """Retryable DNS/TCP/TLS/read failure without an authoritative HTTP response."""

    def __init__(self, url: str, cause: BaseException):
        self.url = url
        self.cause = cause
        super().__init__(f"网络传输失败 {url}: {cause}")


def _post_json(url: str, payload: dict, headers: dict | None = None, timeout: int = 300) -> dict:
    h = {"Content-Type": "application/json", **(headers or {})}
    return json.loads(_request(url, json.dumps(payload).encode(), h, timeout=timeout))


def _get_json(url: str, headers: dict | None = None, timeout: int = 60) -> dict:
    return json.loads(_request(url, headers=headers, timeout=timeout))


def _save(data: bytes, output: str) -> str:
    p = Path(output)
    if not p.is_absolute():
        p = Path.cwd() / p
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return str(p)


def _output_format(output: str) -> str:
    """Return the stable media-generation/v1 format value for an output path."""
    suffix = Path(output).suffix.lower().lstrip(".")
    return "jpeg" if suffix == "jpg" else suffix


_IMAGE_MAGIC = ((b"\xff\xd8\xff", "image/jpeg"), (b"\x89PNG\r\n\x1a\n", "image/png"), (b"GIF8", "image/gif"), (b"RIFF", "image/webp"))
REF_INLINE_MAX_BYTES = 2 * 1024 * 1024   # 方舟图像接口内联参考图的单张上限(见 _file_to_data_url)


def _file_to_data_url(path: str, max_bytes: int | None = None) -> str:
    """参考图 → data URL。MIME 按文件头判(本库出的图常是 JPEG 字节配 .png 扩展名),不按扩展名。
    max_bytes:超过就在内存里转 JPEG(透明底铺白;质量 92→80 逐级降,仍超再按 0.85 逐级缩),**不改磁盘上的原图**。
    2026-09-20 fengshen3 SCN-0036:layout_top.png 是被 Agent 用 PIL 镜像后另存的真 PNG(4.4 MB,同项目其余为 0.3–0.6 MB 的 JPEG 字节),
    两张参考图的请求体 6.3 MB,方舟 images/generations 直接回 HTTP 400「Error when parsing request」,同批同模型其余场景(≈1 MB)全部成功。"""
    p = Path(path)
    if not p.is_file():
        raise RuntimeError(f"参考图不存在: {path}")
    data = p.read_bytes()
    mime = next((m for magic, m in _IMAGE_MAGIC if data.startswith(magic)), None) or mimetypes.guess_type(p.name)[0] or "image/png"
    if max_bytes and len(data) > max_bytes:
        import io
        from PIL import Image, ImageFile
        im = Image.open(io.BytesIO(data))
        ImageFile.MAXBLOCK = max(ImageFile.MAXBLOCK, im.size[0] * im.size[1] * 4)   # optimize=True 对高熵大图会撑爆默认缓冲
        if im.mode in ("RGBA", "LA", "P"):
            rgba = im.convert("RGBA")
            im = Image.new("RGB", rgba.size, (255, 255, 255)); im.paste(rgba, mask=rgba.split()[-1])
        else:
            im = im.convert("RGB")
        before = len(data)
        for _ in range(8):
            for quality in (92, 86, 80):
                buf = io.BytesIO(); im.save(buf, "JPEG", quality=quality, optimize=True)
                if buf.tell() <= max_bytes:
                    break
            if buf.tell() <= max_bytes:
                break
            im = im.resize((max(64, int(im.width * .85)), max(64, int(im.height * .85))), Image.LANCZOS)
        data, mime = buf.getvalue(), "image/jpeg"
        print(f"[genmedia] 参考图 {p.name} {before / 1e6:.1f} MB 超过内联上限 {max_bytes / 1e6:.1f} MB,已在内存里转 JPEG "
              f"{im.width}x{im.height} {len(data) / 1e6:.1f} MB 后发送(原图未改)", file=sys.stderr, flush=True)
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def _decode_data_url(url: str) -> bytes:
    if url.startswith("data:"):
        return base64.b64decode(url.split(",", 1)[1])
    return _request(url, timeout=300)


# ---------------- VideoAgents 账号媒体生成 ----------------

_VIDEOAGENTS_PROFILE_LIST_CACHE: tuple[float, list[dict]] | None = None
_VIDEOAGENTS_PROFILE_DETAIL_CACHE: dict[str, tuple[str, dict]] = {}
_VIDEOAGENTS_PROFILE_TTL = 60


class VideoAgentsServiceError(RuntimeError):
    """Structured service error used for field diagnostics and safe retries."""

    def __init__(self, status: int, code: int, message: str, details: dict | None = None):
        self.status = status
        self.code = code
        self.details = details or {}
        self.reason = str(self.details.get("reason") or "")
        self.retryable = (bool(self.details.get("retryable"))
                          or status in (408, 425, 429, 500, 502, 503, 504))
        location = str(self.details.get("location") or "")
        field = str(self.details.get("field") or "")
        where = ".".join(value for value in (location, field) if value)
        detail_message = str(self.details.get("message") or "")
        suffix = f" [{where}]" if where else ""
        if self.reason:
            suffix += f" ({self.reason})"
        super().__init__(f"VideoAgents 服务错误 {code or status}{suffix}:"
                         f"{detail_message or message or '请求失败'}")


def _videoagents_data(payload: dict, status: int = 200) -> dict:
    """Unwrap videoagents-service's ``{code,msg,data}`` envelope."""
    if not isinstance(payload, dict):
        raise RuntimeError("VideoAgents 服务返回了无效响应")
    if "code" not in payload:
        return payload
    if payload.get("code") != 0 or not isinstance(payload.get("data"), dict):
        details = payload.get("details") if isinstance(payload.get("details"), dict) else {}
        raise VideoAgentsServiceError(status, int(payload.get("code") or status),
                                   str(payload.get("msg") or "VideoAgents 服务请求失败")[:500],
                                   details)
    return payload["data"]


def _videoagents_json(path: str, payload: dict | None = None,
                    extra_headers: dict | None = None, timeout: int = 30) -> dict:
    origin, jwt = _videoagents_connection()
    headers = {"Authorization": f"Bearer {jwt}", **(extra_headers or {})}
    url = origin + path
    try:
        raw = (_post_json(url, payload, headers, timeout=timeout)
               if payload is not None else _get_json(url, headers, timeout=timeout))
    except _HTTPStatusError as exc:
        try:
            error_payload = json.loads(exc.body)
        except (TypeError, json.JSONDecodeError):
            error_payload = {}
        if isinstance(error_payload, dict) and error_payload.get("code"):
            raise VideoAgentsServiceError(
                exc.status, int(error_payload.get("code") or exc.status),
                str(error_payload.get("msg") or "VideoAgents 服务请求失败")[:500],
                error_payload.get("details") if isinstance(error_payload.get("details"), dict) else {},
            ) from exc
        retryable = exc.status in (408, 425, 429, 500, 502, 503, 504)
        raise VideoAgentsServiceError(
            exc.status, exc.status, "VideoAgents 服务请求失败",
            {"retryable": retryable, "message": exc.body or f"HTTP {exc.status}"},
        ) from exc
    except VideoAgentsServiceError:
        raise
    except _TransportError:
        raise
    except json.JSONDecodeError as exc:
        raise _TransportError(url, RuntimeError("服务响应不是完整 JSON")) from exc
    except RuntimeError as exc:
        raise RuntimeError(f"VideoAgents 服务请求失败:{exc}") from exc
    return _videoagents_data(raw)


def _videoagents_profiles(kind: str, refresh: bool = False) -> list[dict]:
    """Fetch the lightweight catalog once, then split it locally by media type."""
    global _VIDEOAGENTS_PROFILE_LIST_CACHE
    cached = _VIDEOAGENTS_PROFILE_LIST_CACHE
    if not cached or refresh or time.time() - cached[0] >= _VIDEOAGENTS_PROFILE_TTL:
        data = _videoagents_json("/v1/media_generation/profiles")
        profiles = [p for p in data.get("profiles") or []
                    if isinstance(p, dict) and p.get("profile_code")]
        _VIDEOAGENTS_PROFILE_LIST_CACHE = (time.time(), profiles)
    else:
        profiles = cached[1]
    media_type = VIDEOAGENTS_MEDIA_TYPES[kind]
    return [profile for profile in profiles if profile.get("media_type") == media_type]


def _videoagents_profile(kind: str, configured: str, refresh: bool = False) -> dict:
    """Resolve a catalog summary and fetch/cache its full schema-bearing detail."""
    profiles = _videoagents_profiles(kind, refresh)
    selected = next((profile for profile in profiles
                     if not configured or profile.get("profile_code") == configured), None)
    if selected is None and configured and not refresh:
        return _videoagents_profile(kind, configured, True)
    if selected is None:
        if configured:
            raise RuntimeError(f"VideoAgents {kind} profile 不存在或已下线:{configured}")
        raise RuntimeError(f"VideoAgents 后端暂无{kind} profile")
    profile_code = str(selected["profile_code"])
    updated_at = str(selected.get("updated_at") or "")
    cached = _VIDEOAGENTS_PROFILE_DETAIL_CACHE.get(profile_code)
    if cached and not refresh and cached[0] == updated_at:
        return cached[1]
    data = _videoagents_json(
        "/v1/media_generation/profiles/" + urllib.parse.quote(profile_code, safe=""))
    profile = data.get("profile")
    if not isinstance(profile, dict) or profile.get("profile_code") != profile_code:
        raise RuntimeError(f"VideoAgents profile 详情响应无效:{profile_code}")
    contract = str(profile.get("contract_version") or "")
    if contract and contract != "media-generation/v1":
        raise RuntimeError(f"VideoAgents profile 契约版本不受支持:{contract}")
    if profile.get("media_type") != VIDEOAGENTS_MEDIA_TYPES[kind]:
        raise RuntimeError(f"VideoAgents profile 类型与 {kind} 不匹配:{profile_code}")
    _VIDEOAGENTS_PROFILE_DETAIL_CACHE[profile_code] = (
        str(profile.get("updated_at") or updated_at), profile)
    return profile


def _videoagents_upload(token: str, file_path: str) -> dict:
    path = Path(file_path)
    if not path.is_file():
        raise RuntimeError(f"VideoAgents 参考文件不存在:{file_path}")
    size = path.stat().st_size
    if size <= 0 or size > 200 * 1024 * 1024:
        raise RuntimeError(f"VideoAgents 参考文件大小须在 1B–200MB 之间:{path.name}")
    content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    upload = _videoagents_json("/v1/user/upload", {
        "file_name": path.name, "content_type": content_type, "size": size,
    })
    upload_url = str(upload.get("upload_url") or "")
    file_url = str(upload.get("file_url") or "")
    if not upload_url or not file_url:
        raise RuntimeError("VideoAgents 文件上传服务未返回有效 URL")
    headers = {str(k): str(v) for k, v in (upload.get("headers") or {}).items()}
    _request(upload_url, path.read_bytes(), headers,
             method=str(upload.get("method") or "PUT"), timeout=600)
    return {
        "token": token,
        "url": file_url,
        "key": str(upload.get("key") or ""),
        "name": path.name,
        "content_type": content_type,
        "size": size,
    }


_VIDEOAGENTS_FIXED_PARAMETERS = {
    "video": {
        "prompt": ("string", 1, None), "negative_prompt": ("string", None, None),
        "duration": ("integer", 1, None), "resolution": ("string", None, None),
        "aspect_ratio": ("string", None, None), "fps": ("integer", 1, 120),
        "seed": ("integer", None, None), "steps": ("integer", 1, None),
        "guidance_scale": ("number", 0, None), "generate_audio": ("boolean", None, None),
    },
    "image": {
        "prompt": ("string", 1, None), "negative_prompt": ("string", None, None),
        "width": ("integer", 64, None), "height": ("integer", 64, None),
        "resolution": ("string", None, None), "aspect_ratio": ("string", None, None),
        "num_images": ("integer", 1, 16), "steps": ("integer", 1, None),
        "guidance_scale": ("number", 0, None), "denoise": ("number", 0, 1),
        "seed": ("integer", None, None), "output_format": ("string", None, None),
    },
    "music": {
        "prompt": ("string", 1, None), "lyrics": ("string", None, None),
        "duration": ("number", 1, None), "instrumental": ("boolean", None, None),
        "language": ("string", None, None), "bpm": ("integer", 1, None),
        "key": ("string", None, None), "seed": ("integer", None, None),
        "num_tracks": ("integer", 1, 16), "steps": ("integer", 1, None),
        "guidance_scale": ("number", 0, None), "output_format": ("string", None, None),
    },
    "tts": {
        "text": ("string", 1, None), "voice_id": ("string", None, None),
        # 嗓音文字描述(Voice Design profile 声明其一即可):instruction 为 VideoAgents 后端 TTS 固定契约的
        # 正式名(2026-10-14 起);instruct 与 RunningHub Qwen3-TTS VoiceDesign 节点输入位同名;其余为兼容名
        "instruction": ("string", None, None),
        "instruct": ("string", None, None), "voice_instruction": ("string", None, None),
        "voice_description": ("string", None, None), "instructions": ("string", None, None),
        "language": ("string", None, None), "speed": ("number", 0.1, None),
        "pitch": ("number", None, None), "volume": ("number", 0, None),
        "seed": ("integer", None, None), "sample_rate_hz": ("integer", 8000, None),
        "output_format": ("string", None, None),
    },
}

_VIDEOAGENTS_FIXED_FILES = {
    "video": {"reference_images", "reference_videos", "reference_audios",
              "first_frame", "last_frame"},
    "image": {"input_images", "style_images", "mask_image", "control_images"},
    "music": {"reference_audios", "vocal_audio"},
    "tts": {"reference_audios"},
}
# media_type=5 uses the service's DIGITAL_HUMAN.md contract, not video inputs.
_VIDEOAGENTS_FIXED_PARAMETERS["digital_human"] = {
    "avatar_id": ("string", 1, None), "text": ("string", 1, None),
    "audio_id": ("string", 1, None), "voice_id": ("string", 1, None),
    "language": ("string", 1, None), "speed": ("number", 0.1, None),
    "pitch": ("number", None, None), "volume": ("number", 0, None),
    "emotion": ("string", 1, None), "prompt": ("string", None, None),
    "negative_prompt": ("string", None, None), "audio_mode": ("string", None, None),
    "audio_start": ("number", 0, None), "audio_end": ("number", 0, None),
    "duration": ("number", 0.1, None), "resolution": ("string", 1, None),
    "aspect_ratio": ("string", 1, None), "width": ("integer", 64, None),
    "height": ("integer", 64, None), "fps": ("number", 1, 120),
    "seed": ("integer", None, None), "steps": ("integer", 1, None),
    "guidance_scale": ("number", 0, None), "audio_strength": ("number", 0, None),
    "audio_guidance_scale": ("number", 0, None), "mode": ("string", 1, None),
    "background_color": ("string", 1, None), "output_format": ("string", 1, None),
}
_VIDEOAGENTS_FIXED_FILES["digital_human"] = {
    "avatar_image", "avatar_video", "driving_audios", "dialogue_audio",
    "speaker_masks", "reference_audios", "background_image", "background_video",
}
# 超分 profile(media_type=Scale,2026-09-25):固定字段=目标档位/宽高/放大倍数/种子/步数/fps,
# prompt 可选(SeedVR2 类不需要);源视频只可能走 input_video / input_videos / reference_videos
# 之一(按 profile 实际映射选第一个声明的附件位),客户端不猜其它 token
_VIDEOAGENTS_FIXED_PARAMETERS["upscale"] = {
    "prompt": ("string", None, None), "negative_prompt": ("string", None, None),
    "resolution": ("string", None, None), "aspect_ratio": ("string", None, None),
    "width": ("integer", 64, None), "height": ("integer", 64, None),
    "scale": ("number", 1, None), "seed": ("integer", None, None),
    "steps": ("integer", 1, None), "fps": ("integer", 1, 120),
    "guidance_scale": ("number", 0, None),
}
_VIDEOAGENTS_UPSCALE_VIDEO_TOKENS = ("input_video", "input_videos", "reference_videos", "video")
_VIDEOAGENTS_FIXED_FILES["upscale"] = set(_VIDEOAGENTS_UPSCALE_VIDEO_TOKENS)
# token_schema.media_type 文本别名 -> 本地 kind
_VIDEOAGENTS_SCHEMA_KIND_ALIASES = {
    "digital_human": "digital_human", "digitalhuman": "digital_human",
    "digital-human": "digital_human", "avatar": "digital_human",
    "upscale": "upscale", "scale": "upscale", "video_upscale": "upscale",
    "video-upscale": "upscale", "super_resolution": "upscale", "sr": "upscale",
}


def _videoagents_profile_kind(profile: dict, schema: dict) -> str:
    expected = next((kind for kind, media_type in VIDEOAGENTS_MEDIA_TYPES.items()
                     if media_type == profile.get("media_type")), "")
    actual = str(schema.get("media_type") or "")
    actual = _VIDEOAGENTS_SCHEMA_KIND_ALIASES.get(actual.lower(), actual)
    if schema.get("version") != 1 or not expected or actual != expected:
        raise RuntimeError(
            f"VideoAgents profile {profile.get('profile_code')} 不是有效的 media-generation/v1 映射")
    return expected


def _videoagents_fixed_value(kind: str, name: str, value: object,
                           mapping: dict) -> object:
    spec = _VIDEOAGENTS_FIXED_PARAMETERS[kind].get(name)
    if spec is None:
        raise RuntimeError(f"VideoAgents profile 包含未知的 {kind} 参数:{name}")
    expected, minimum, maximum = spec
    number_value = isinstance(value, (int, float)) and not isinstance(value, bool)
    valid = {
        "string": isinstance(value, str),
        "number": number_value,
        "integer": number_value and float(value).is_integer(),
        "boolean": isinstance(value, bool),
    }[expected]
    if not valid:
        raise RuntimeError(f"VideoAgents 参数 {name} 必须是 {expected}")
    if expected == "integer" and isinstance(value, float):
        value = int(value)
    if (expected == "string" and name in ("prompt", "text") and not value
            and not (kind == "digital_human" and name == "prompt")):
        raise RuntimeError(f"VideoAgents 参数 {name} 不能为空")
    if number_value and minimum is not None and value < minimum:
        raise RuntimeError(f"VideoAgents 参数 {name} 不能小于 {minimum}")
    if number_value and maximum is not None and value > maximum:
        raise RuntimeError(f"VideoAgents 参数 {name} 不能大于 {maximum}")
    value_map = mapping.get("value_map") or {}
    if value_map:
        if not isinstance(value, str) or not isinstance(value_map, dict):
            raise RuntimeError(f"VideoAgents profile 参数 {name} 的 value_map 无效")
        if value not in value_map:
            match = next((candidate for candidate in value_map
                          if candidate.lower() == value.lower()), "")
            if not match:
                raise RuntimeError(
                    f"VideoAgents profile {name} 不支持值 {value!r};可选:{list(value_map)}")
            value = match
    return value


VIDEOAGENTS_FILE_LIMIT = 10


def _check_videoagents_files(*groups):
    count = sum(1 for group in groups for path in (group or []) if path)
    if count > VIDEOAGENTS_FILE_LIMIT:
        raise RuntimeError(f"VideoAgents 单个任务最多支持 {VIDEOAGENTS_FILE_LIMIT} 个参考文件，实际 {count} 个（含首尾帧、图像、音频和视频）")


def _videoagents_target_conflict(mapping, fields):
    # Reject known incompatible target names without guessing workflow node IDs.
    return any(isinstance(value, str) and value.rsplit(".", 1)[-1] in fields
               for target in mapping.get("targets") or [] if isinstance(target, dict)
               for value in target.values())


def _videoagents_payload(profile: dict, values: dict,
                       available_files: dict[str, list[str]]) -> tuple[dict, list[dict]]:
    schema = profile.get("token_schema") or {}
    if not isinstance(schema, dict):
        raise RuntimeError(f"VideoAgents profile {profile.get('profile_code')} 缺少 token_schema")
    kind = _videoagents_profile_kind(profile, schema)
    mappings = schema.get("parameters")
    file_mappings = schema.get("files") or {}
    if (not isinstance(mappings, dict) or not isinstance(file_mappings, dict)
            or (not mappings and not (kind == "digital_human" and file_mappings))):
        raise RuntimeError(f"VideoAgents profile {profile.get('profile_code')} 映射结构无效")

    parameters: dict = {}
    missing: list[str] = []
    for name, raw_mapping in mappings.items():
        if not isinstance(raw_mapping, dict):
            raise RuntimeError(f"VideoAgents profile 参数 {name} 的映射结构无效")
        mapping = raw_mapping
        if name not in _VIDEOAGENTS_FIXED_PARAMETERS[kind]:
            raise RuntimeError(f"VideoAgents profile 包含未知的 {kind} 参数:{name}")
        value = values.get(name)
        if kind == "music" and name == "duration" and _videoagents_target_conflict(mapping, {"top_k", "cfg_scale"}):
            raise RuntimeError("VideoAgents 音乐 profile 将 duration 绑定到采样参数，请修正服务端映射后重试")
        allow_empty_prompt = kind == "digital_human" and name == "prompt"
        if value is not None and (allow_empty_prompt or not (isinstance(value, str) and not value)):
            parameters[name] = _videoagents_fixed_value(kind, name, value, mapping)
        elif mapping.get("required") and "default" not in mapping:
            missing.append(name)

    prepared_files: dict[str, list[str]] = {}
    for token, raw_mapping in file_mappings.items():
        if token not in _VIDEOAGENTS_FIXED_FILES[kind]:
            raise RuntimeError(f"VideoAgents profile 包含未知的 {kind} 附件字段:{token}")
        if not isinstance(raw_mapping, dict):
            raise RuntimeError(f"VideoAgents profile 附件 {token} 的映射结构无效")
        mapping = raw_mapping
        paths = [str(path) for path in (available_files.get(token) or []) if path]
        minimum = int(mapping.get("min_items") or 0)
        maximum = int(mapping.get("max_items") or 0)
        if len(paths) < minimum or (mapping.get("required") and not paths):
            missing.append(f"{token}(至少 {minimum or 1} 个)")
            continue
        if maximum < 1:
            raise RuntimeError(f"VideoAgents profile 附件 {token} 的 max_items 无效")
        if len(paths) > maximum:
            raise RuntimeError(
                f"VideoAgents profile {token} 最多接受 {maximum} 个附件，实际 {len(paths)} 个")
        prepared_files[token] = paths

    unsupported_files = sorted(token for token, paths in available_files.items()
                               if paths and token not in file_mappings)
    if unsupported_files:
        raise RuntimeError(
            f"VideoAgents profile {profile.get('profile_code')} 不支持附件:"
            + ", ".join(unsupported_files))
    if missing:
        raise RuntimeError(
            f"VideoAgents profile {profile.get('profile_code')} 缺少必填参数/参考文件:"
            + ", ".join(sorted(missing)))
    _check_videoagents_files(*prepared_files.values())

    files: list[dict] = []
    uploaded_files: dict[str, dict] = {}
    for token, paths in prepared_files.items():
        for index, path in enumerate(paths):
            uploaded = uploaded_files.get(path)
            if uploaded is None:
                uploaded = _videoagents_upload(token, path)
                uploaded_files[path] = uploaded
            files.append({**uploaded, "token": token, "index": index})
    return parameters, files


def _videoagents_cancel(task_id: str) -> None:
    try:
        _videoagents_json(
            "/v1/media_generation/task/" + urllib.parse.quote(task_id, safe="") + "/cancel", {})
        print(f"[genmedia] VideoAgents 任务已取消 {task_id}", file=sys.stderr, flush=True)
    except VideoAgentsServiceError as exc:
        if exc.status != 409:
            print(f"[genmedia] VideoAgents 取消任务失败:{exc}", file=sys.stderr, flush=True)
    except RuntimeError as exc:
        print(f"[genmedia] VideoAgents 取消任务失败:{exc}", file=sys.stderr, flush=True)


def _videoagents_download(task_id: str, artifact_url: str, deadline: float) -> bytes:
    """Download a completed artifact without turning a transient TLS fault into a rerun."""
    failures = 0
    while True:
        try:
            remaining = max(1, int(deadline - time.time()))
            return _request(artifact_url, timeout=min(600, remaining))
        except _TransportError as exc:
            failures += 1
            error = exc
        except _HTTPStatusError as exc:
            if exc.status not in (408, 425, 429, 500, 502, 503, 504):
                raise
            failures += 1
            error = exc
        if time.time() >= deadline:
            raise RuntimeError(
                f"VideoAgents 任务 {task_id} 已成功，但产物下载持续失败；"
                f"可用 reclaim --task-id {task_id} 继续取回，最后错误:{error}") from error
        delay = min(30, 2 ** min(failures, 5))
        print(f"[genmedia] VideoAgents 任务 {task_id} 已成功，产物下载暂时失败；"
              f"{delay}s 后继续下载(不会重新生成):{error}", file=sys.stderr, flush=True)
        time.sleep(delay)


def _videoagents_wait(kind: str, task_id: str, task: dict | None = None, *, metadata=None) -> bytes:
    """Wait for one existing task; transport failures never create a replacement task."""
    timeout = {"video": VIDEOAGENTS_VIDEO_TIMEOUT, "digital_human": VIDEOAGENTS_VIDEO_TIMEOUT,
               "upscale": VIDEOAGENTS_VIDEO_TIMEOUT,
               "image": IMAGE_TIMEOUT, "music": MUSIC_TIMEOUT, "tts": TTS_TIMEOUT}.get(kind, 600)
    started = time.time()
    deadline = started + timeout
    long_task = kind in VIDEOAGENTS_LONG_KINDS
    poll_interval = VIDEO_POLL_INTERVAL if long_task else 2
    last_status: int | None = None
    last_beat = 0.0
    failures = 0
    next_delay = 0 if task is None else poll_interval
    task_url = "/v1/media_generation/task/" + urllib.parse.quote(task_id, safe="")

    try:
        while True:
            if task is not None:
                try:
                    status = int(task.get("status", 0))
                except (TypeError, ValueError) as exc:
                    raise RuntimeError(
                        f"VideoAgents 任务 {task_id} 返回无效状态:{task.get('status')!r}") from exc
                now = time.time()
                if status != last_status or now - last_beat >= VIDEOAGENTS_HEARTBEAT_INTERVAL:
                    state = {0: "排队中", 1: "生成中", 2: "已完成",
                             3: "失败", 4: "已取消"}.get(status, f"状态 {status}")
                    print(f"[genmedia] VideoAgents {kind} 任务 {task_id}: {state}，"
                          f"已等待 {int(now - started)}s", file=sys.stderr, flush=True)
                    last_status, last_beat = status, now
                if status == 2:
                    result = task.get("result") or {}
                    if isinstance(result, str):
                        try:
                            result = json.loads(result)
                        except json.JSONDecodeError:
                            result = {}
                    artifacts = result.get("artifacts") if isinstance(result, dict) else []
                    artifact = next((item for item in artifacts or []
                                     if isinstance(item, dict) and item.get("url")), None)
                    if not artifact:
                        raise RuntimeError(
                            f"VideoAgents 任务 {task_id} 成功但未返回可下载产物")
                    if metadata is not None:
                        # Never persist the task payload, prompts, or signed artifact URLs.
                        metadata["task_id"] = task_id
                        if isinstance(task.get("profile_code"), str):
                            metadata["model"] = task["profile_code"]
                        usage = task.get("usage") or result.get("usage") or {}
                        for key in ("completion_tokens", "total_tokens", "cost_usd", "consume_coins", "provider_task_cost_time"):
                            value = task.get(key)
                            if value is None and isinstance(usage, dict):
                                value = usage.get(key)
                            if isinstance(value, (int, float)) or (isinstance(value, str) and re.fullmatch(r"-?\d+(?:\.\d+)?", value)):
                                metadata[key] = value
                    return _videoagents_download(
                        task_id, str(artifact["url"]), max(deadline, time.time() + 600))
                if status in (3, 4):
                    state = "已取消" if status == 4 else "失败"
                    raise RuntimeError(
                        f"VideoAgents 任务 {task_id} {state}(status={status},"
                        f"code={task.get('error_code') or '-'}):"
                        f"{task.get('error_message') or '未知错误'}")

            if time.time() >= deadline:
                if not long_task:
                    _videoagents_cancel(task_id)
                action = ("任务未被取消，可用 reclaim --task-id 继续等待，切勿重新提交"
                          if long_task else "任务已请求取消")
                raise RuntimeError(
                    f"VideoAgents {kind} 等待超过 {timeout}s，任务 {task_id} 未确认终态；"
                    f"{action}")

            if next_delay:
                time.sleep(min(next_delay, max(0, deadline - time.time())))
            try:
                task = _videoagents_json(task_url).get("task") or {}
                failures = 0
                next_delay = poll_interval
            except VideoAgentsServiceError as exc:
                if not exc.retryable:
                    raise
                failures += 1
                next_delay = min(30, poll_interval * (2 ** min(failures - 1, 3)))
                print(f"[genmedia] VideoAgents 任务 {task_id} 轮询暂时失败；"
                      f"{next_delay}s 后继续查询同一任务:{exc}", file=sys.stderr, flush=True)
            except _TransportError as exc:
                failures += 1
                next_delay = min(30, poll_interval * (2 ** min(failures - 1, 3)))
                print(f"[genmedia] VideoAgents 任务 {task_id} 轮询网络异常；"
                      f"{next_delay}s 后继续查询同一任务(不会重新提交):{exc}",
                      file=sys.stderr, flush=True)
    except KeyboardInterrupt:
        _videoagents_cancel(task_id)
        raise


def _videoagents_generate(kind: str, cfg: dict, values: dict,
                        available_files: dict[str, list[str]], profile: dict | None = None,
                        on_submit=None, metadata=None) -> bytes:
    """创建一个 VideoAgents 媒体任务并等待产物;on_submit(task_id) 在任务创建后立即回调
    (数字人台账据此记录 task_id,进程中断后可接着轮询同一任务)。"""
    configured = str(cfg.get("model") or cfg.get("profile_code") or "")
    profile = profile or _videoagents_profile(kind, configured)
    parameters, files = _videoagents_payload(profile, values, available_files)
    idempotency_key = str(uuid.uuid4())
    create_payload = {"profile_code": profile["profile_code"], "parameters": parameters,
                      **({"files": files} if files else {})}
    schema_refreshed = False
    retry_count = 0
    while True:
        try:
            # A retry deliberately reuses the same key: if the first response
            # was lost after creation, videoagents-service returns that task.
            data = _videoagents_json(
                "/v1/media_generation/task", create_payload,
                {"Idempotency-Key": idempotency_key}, timeout=60)
            break
        except VideoAgentsServiceError as exc:
            if (exc.status == 422 and exc.reason in ("unknown_field", "unsupported_field")
                    and not schema_refreshed):
                # The catalog summary may have changed inside its short TTL.
                # Refresh just the selected detail and rebuild the fixed-field payload.
                profile = _videoagents_profile(kind, configured or str(profile["profile_code"]), True)
                parameters, files = _videoagents_payload(profile, values, available_files)
                create_payload = {"profile_code": profile["profile_code"],
                                  "parameters": parameters,
                                  **({"files": files} if files else {})}
                print("[genmedia] VideoAgents profile 已更新，按最新详情重建请求",
                      file=sys.stderr, flush=True)
                schema_refreshed = True
                continue
            if not exc.retryable or retry_count >= 4:
                raise
            print("[genmedia] VideoAgents 服务暂不可用，正在用相同幂等键重试",
                  file=sys.stderr, flush=True)
            time.sleep(max(1, int(exc.details.get("retry_after_seconds")
                                  or min(15, 2 ** retry_count))))
            retry_count += 1
        except _TransportError as exc:
            if retry_count >= 4:
                raise
            print(f"[genmedia] VideoAgents 创建任务响应中断，正在用相同幂等键重试:"
                  f"{exc}",
                  file=sys.stderr, flush=True)
            time.sleep(min(15, 2 ** retry_count))
            retry_count += 1
    task = data.get("task") or {}
    task_id = str(task.get("task_id") or "")
    if not task_id:
        raise RuntimeError("VideoAgents 媒体任务未返回 task_id")
    print(f"[genmedia] VideoAgents {kind} 任务已创建 {task_id}"
          f" (profile={profile['profile_code']})", file=sys.stderr, flush=True)
    if on_submit is not None:
        on_submit(task_id)
    if metadata is not None:
        metadata["model"] = profile["profile_code"]
        return _videoagents_wait(kind, task_id, task, metadata=metadata)
    return _videoagents_wait(kind, task_id, task)


# 对象存储:AK/SK 为空时的环境变量兜底(按渠道)
STORAGE_ENV = {"tos": ("TOS_ACCESS_KEY", "TOS_SECRET_KEY"),
               "oss": ("OSS_ACCESS_KEY_ID", "OSS_ACCESS_KEY_SECRET"),
               "cos": ("COS_SECRET_ID", "COS_SECRET_KEY"),
               "s3": ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY")}


def _upload_tos(c, ak, sk, bucket, key, path, expires):
    try:
        import tos
    except ImportError as e:
        raise RuntimeError("缺少火山 TOS SDK:python3 -m pip install tos") from e
    client = tos.TosClientV2(ak, sk, c.get("endpoint") or "tos-cn-beijing.volces.com",
                             c.get("region") or "cn-beijing")
    try:
        client.put_object_from_file(bucket, key, path)
        return client.pre_signed_url(tos.HttpMethodType.Http_Method_Get, bucket, key,
                                     expires=expires).signed_url
    finally:
        client.close()


def _upload_oss(c, ak, sk, bucket, key, path, expires):
    try:
        import oss2
    except ImportError as e:
        raise RuntimeError("缺少阿里云 OSS SDK:python3 -m pip install oss2") from e
    ep = c.get("endpoint") or "oss-cn-beijing.aliyuncs.com"
    if not ep.startswith("http"):
        ep = f"https://{ep}"
    b = oss2.Bucket(oss2.Auth(ak, sk), ep, bucket)
    b.put_object_from_file(key, path)
    return b.sign_url("GET", key, expires)


def _upload_cos(c, ak, sk, bucket, key, path, expires):
    try:
        from qcloud_cos import CosConfig, CosS3Client
    except ImportError as e:
        raise RuntimeError("缺少腾讯云 COS SDK:python3 -m pip install cos-python-sdk-v5") from e
    client = CosS3Client(CosConfig(Region=c.get("region") or "ap-beijing",
                                   SecretId=ak, SecretKey=sk))
    client.upload_file(Bucket=bucket, Key=key, LocalFilePath=path)
    return client.get_presigned_url(Method="GET", Bucket=bucket, Key=key, Expired=expires)


def _upload_s3(c, ak, sk, bucket, key, path, expires):
    """S3 兼容通用:AWS 官方 endpoint 留空;R2/MinIO/B2 等填各自 endpoint。"""
    try:
        import boto3
    except ImportError as e:
        raise RuntimeError("缺少 S3 SDK:python3 -m pip install boto3") from e
    kw = {"aws_access_key_id": ak, "aws_secret_access_key": sk,
          "region_name": c.get("region") or "us-east-1"}
    if c.get("endpoint"):
        ep = c["endpoint"]
        kw["endpoint_url"] = ep if ep.startswith("http") else f"https://{ep}"
    s3 = boto3.client("s3", **kw)
    s3.upload_file(path, bucket, key)
    return s3.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": key},
                                     ExpiresIn=expires)


_STORAGE_UPLOADERS = {"tos": _upload_tos, "oss": _upload_oss,
                      "cos": _upload_cos, "s3": _upload_s3}


def _storage_upload_url(path: str) -> str:
    """上传本地文件到对象存储,返回预签名 GET URL。

    方舟对 reference_video 硬性要求公网 URL(base64 内联被 400 拒绝)。渠道与密钥
    在 Web 控制台「设置 → 存储与图库」配置(genconfig.json storage,provider 为生效
    渠道:tos/oss/cos/s3),AK/SK 为空时回退 STORAGE_ENV 对应环境变量。object key
    取文件内容 sha1,同文件重传幂等;桶保持私有,链接凭签名限时访问。
    """
    p = Path(path)
    if not p.is_file():
        raise RuntimeError(f"参考视频不存在: {path}")
    try:
        st = json.loads(CONFIG_PATH.read_text()).get("storage") or {}
    except Exception:
        st = {}
    provider = st.get("provider") or "tos"
    fn = _STORAGE_UPLOADERS.get(provider)
    if not fn:
        raise RuntimeError(f"未知存储渠道 {provider}(可选 {sorted(_STORAGE_UPLOADERS)})")
    c = st.get(provider) or {}
    ak_env, sk_env = STORAGE_ENV[provider]
    ak = c.get("access_key") or os.environ.get(ak_env, "")
    sk = c.get("secret_key") or os.environ.get(sk_env, "")
    bucket = c.get("bucket") or ""
    if not (ak and sk and bucket):
        raise RuntimeError(
            f"reference_video 需公网 URL:请在 Web 控制台「设置 → 存储与图库」的"
            f"「{provider}」标签页配置 bucket/access_key/secret_key"
            f"(AK/SK 也可用环境变量 {ak_env}/{sk_env})")
    key = ((c.get("prefix") or "genmedia-refs/")
           + hashlib.sha1(p.read_bytes()).hexdigest()[:16] + p.suffix.lower())
    url = fn(c, ak, sk, bucket, key, str(p), int(c.get("url_expires") or 86400))
    print(f"[genmedia] 参考视频已上传 {provider}: {key}", file=sys.stderr, flush=True)
    return url


# ---------------- 火山方舟 私域虚拟人像素材库(设置 → 高级 → 虚拟人像资产库) ----------------
# 台账由 services/runtime/core.py 在入库时落盘:{"assets": {<文件sha256>: {"asset_id", "status", ...}}}
AVATAR_LEDGER_PATH = RUNTIME_DIR / "avatar_assets.json"


def _avatar_lib_enabled() -> bool:
    """虚拟人像库开关(设置 → 高级 → 虚拟人像资产库);配置读不出按关闭处理
    (get_config 读的是同一文件,真读不出时生成流程在取 API Key 时早已失败)。"""
    try:
        return bool((json.loads(CONFIG_PATH.read_text())
                     .get("avatar_assets") or {}).get("enabled"))
    except Exception:
        return False


def _is_portrait_ref(path: str) -> bool:
    """人物概念图判定:平台约定人物图都在 assets/concepts/characters/ 目录下
    (与 core.py 虚拟人像库全自动整备的入库口径一致)。"""
    return "assets/concepts/characters/" in Path(path).as_posix()


def _avatar_required_msg(path: str, reason: str) -> str:
    return (f"虚拟人像库已启用,人物参考图必须以 asset:// 资产 URI 提交,"
            f"但 {path} 无法解析为库内资产:{reason}。"
            "base64 内联提交会绕过入库审核且实测人脸一致性明显劣化"
            "(2026-08-31 dzg6 ep01 前科:内联组人脸/服装全面漂移),已中止本次生成。"
            "请人工选择下一步:① 在「设置 → 高级 → 虚拟人像资产库」重新整备该项目人物图、"
            "等审核 Active 后重跑;② 确要临时改走 base64 内联时,先在设置中关闭虚拟人像库再重跑;"
            "③ 或从本组 refs 移除该图(需同步 [Image N] 编号)。")


def _avatar_asset_uri(path: str) -> str | None:
    """参考图已入方舟虚拟人像库(Active)且功能启用时返回 asset://<asset_ID>。

    以资产 URI 提交可规避 Seedance 对含人脸参考图的审核拦截(资产入库时已过审核),
    且对人脸一致性至关重要;按文件内容 sha256 匹配,与图片所在目录无关。
    库启用时,人物图(assets/concepts/characters/**)未命中不再静默降级 base64,
    直接抛错交人工定夺(2026-08-31 dzg6 前科:静默降级致 grp003-005 人脸全崩);
    非人物图(场景俯视图/九宫格等)未命中照旧返回 None 走内联。"""
    if not _avatar_lib_enabled():
        return None
    must = _is_portrait_ref(path)
    try:
        ledger = json.loads(AVATAR_LEDGER_PATH.read_text()).get("assets") or {}
    except Exception as e:
        if must:
            raise RuntimeError(_avatar_required_msg(
                path, f"人像库台账读取失败({AVATAR_LEDGER_PATH}:{e})"))
        return None
    p = Path(path)
    if not p.is_file():
        # 文件不存在交由后续内联环节报错,报文更准确(含调用方拼出的完整路径语境)
        return None
    ent = ledger.get(hashlib.sha256(p.read_bytes()).hexdigest()) or {}
    if ent.get("status") == "Active" and ent.get("asset_id"):
        return f"asset://{ent['asset_id']}"
    if must:
        reason = (f"台账中该图状态为 {ent.get('status')}(asset_id={ent.get('asset_id')}),非 Active"
                  if ent else "该图未入库(台账无此文件内容的 sha256)")
        raise RuntimeError(_avatar_required_msg(path, reason))
    return None


def _continuity_asset_resolver(cfg):
    """长镜头续接素材(前组尾帧图片 / 尾段视频)自动入虚拟人像库的解析函数(modules/ark_assets.py):
    path → asset://<id> | None。仅火山方舟 + Seedance 2.x 适用(asset:// 只有这条链路认),其余返回 None;
    资产库未启用、项目长镜头关闭、非续接素材或入库未成时解析为 None,照原方式提交。"""
    if cfg.get("provider") != "volcengine" or _seedance_gen(cfg.get("model") or "") < 2.0:
        return None
    from modules import ark_assets

    def log(msg):
        print(f"[genmedia] {msg}", file=sys.stderr, flush=True)
    return lambda path: ark_assets.continuity_asset_uri(
        path, config_path=CONFIG_PATH, ledger_path=AVATAR_LEDGER_PATH,
        upload=_storage_upload_url, log=log)


# ---------------- 图像:OpenRouter ----------------

# 专用图像 API 目录(/images/models,公开免鉴权):纯出图模型(gpt-image / grok-imagine-image /
# seedream / recraft / flux 等,output_modalities=["image"])只能走 POST /images,
# chat/completions 会 404。图文双出模型(gemini-*-image / nano-banana / gpt-5-image)两边都能调,
# 2026-10-10 起也先走 POST /images:画幅和分辨率档只有图像 API 能按参数传(chat 只能写进提示词,
# 出图一律是模型默认档);图像 API 回 404 时退回 chat。
_OPENROUTER_IMAGE_CATALOG: tuple[float, dict] | None = None
_OPENROUTER_IMAGE_CATALOG_TTL = 600


def _openrouter_image_model_info(model: str) -> dict | None:
    """该模型在 /images/models 目录里的条目(含 architecture / supported_parameters);取不到返回 None。"""
    global _OPENROUTER_IMAGE_CATALOG
    if not _OPENROUTER_IMAGE_CATALOG or time.time() - _OPENROUTER_IMAGE_CATALOG[0] > _OPENROUTER_IMAGE_CATALOG_TTL:
        try:
            data = _get_json(OPENROUTER_DIRECT_BASE + "/images/models", timeout=30).get("data") or []
        except Exception:  # noqa: BLE001 — 目录不可用时退回 chat 请求 + 404 兜底
            return None
        _OPENROUTER_IMAGE_CATALOG = (time.time(), {m.get("id"): m for m in data if m.get("id")})
    return _OPENROUTER_IMAGE_CATALOG[1].get(model)


def _is_openrouter_image_api_error(e: "_HTTPStatusError") -> bool:
    body = e.body or ""
    return e.status == 404 and ("/api/v1/images" in body or "output modalities" in body)


def _image_openrouter(cfg, prompt, negative, refs, width, height, seed):
    info = _openrouter_image_model_info(cfg["model"])
    outs = ((info or {}).get("architecture") or {}).get("output_modalities") or []
    tried_images_api = False
    if info and outs == ["image"]:
        return _image_openrouter_images_api(cfg, prompt, negative, refs, width, height, seed, info)
    if info and "image" in outs:
        try:
            return _image_openrouter_images_api(cfg, prompt, negative, refs, width, height, seed, info)
        except _HTTPStatusError as e:
            if e.status != 404:
                raise
            tried_images_api = True
            print(f"[genmedia] OpenRouter {cfg['model']} 图像 API 返回 404,改走 chat/completions"
                  "(画幅与分辨率只能写进提示词,按模型默认档出图)", file=sys.stderr, flush=True)
    content = [{"type": "text", "text": prompt
                + (f"\nNegative (avoid): {negative}" if negative else "")
                + f"\nImage size: {width}x{height}"}]
    for r in refs or []:
        content.append({"type": "image_url", "image_url": {"url": _file_to_data_url(r)}})
    body = {"model": cfg["model"],
            "messages": [{"role": "user", "content": content}],
            "modalities": ["image", "text"]}
    try:
        resp = _post_json((cfg.get("_base_url") or OPENROUTER_DIRECT_BASE) + "/chat/completions", body,
                          {"Authorization": f"Bearer {cfg['api_key']}"}, timeout=IMAGE_TIMEOUT)
    except _HTTPStatusError as e:
        # 目录没取到/未收录的纯出图模型:chat 报 404「Use the /api/v1/images endpoint」
        # 或「No endpoints found that support the requested output modalities」,改走图像 API
        if tried_images_api or not _is_openrouter_image_api_error(e):
            raise
        return _image_openrouter_images_api(cfg, prompt, negative, refs, width, height, seed, info)
    msg = (resp.get("choices") or [{}])[0].get("message") or {}
    images = msg.get("images") or []
    if not images:
        raise RuntimeError(f"OpenRouter 未返回图像(model={cfg['model']}):"
                           f"{(msg.get('content') or json.dumps(resp)[:400])!s:.400}")
    return _decode_data_url(images[0]["image_url"]["url"])


def _ratio_value(r: str) -> float:
    a, b = r.split(":")
    return float(a) / float(b)


# 分辨率档(1K / 2K / 4K …)面积够得上请求面积的这个比例就算够用,见 _resolution_tier
RESOLUTION_TIER_SLACK = 0.8


def _tier_side(value) -> float | None:
    """分辨率档名 → 该档的名义边长:"1K" → 1024、"1.5K" → 1536、"768" / "768sq" → 768;认不出返回 None。"""
    m = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*(k|sq)?\s*", str(value).lower())
    if not m:
        return None
    n = float(m.group(1))
    return n * 1024 if m.group(2) == "k" else n


def _resolution_tier(width: int, height: int, choices) -> str | None:
    """按请求宽高从模型的分辨率档里挑一档(OpenRouter 图像 API 的 resolution、Fal FLUX.3 的 resolution)。
    各家的 1K / 2K / 4K 按像素面积分(约 1024² / 2048² / 4096²,具体宽高随画幅变,如 2K 的 16:9 约 2752x1536),
    所以比面积不比长边:取面积够得上请求(≥ 请求面积 × RESOLUTION_TIER_SLACK)的最小一档,都够不上取最大一档。
    2560x1440 和 2858x1608 的母图都落 2K,不会因为长边略过 2560 就跳到贵数倍的 4K;请求约 5.2MP 以上才上 4K。"""
    tiers = sorted(((side * side, c) for c in choices for side in [_tier_side(c)] if side), key=lambda t: t[0])
    if not tiers:
        return None
    need = int(width) * int(height) * RESOLUTION_TIER_SLACK
    return next((c for area, c in tiers if area >= need), tiers[-1][1])


def _openrouter_images_body(cfg, prompt, negative, refs, width, height, seed, info, to_url=None) -> dict:
    """POST /images 的请求体:按目录 supported_parameters 只发模型支持的字段——比例取最接近的受支持值,
    分辨率档(2026-10-10 起)按请求宽高取(_resolution_tier);目录没给分辨率档的模型不发,按它的默认档出。"""
    to_url = to_url or _file_to_data_url
    params = (info or {}).get("supported_parameters") or {}
    body = {"model": cfg["model"],
            "prompt": prompt + (f"\nNegative (avoid): {negative}" if negative else "")}
    ratios = [v for v in ((params.get("aspect_ratio") or {}).get("values") or []) if ":" in v]
    want = width / height
    if ratios:
        body["aspect_ratio"] = min(ratios, key=lambda r: abs(_ratio_value(r) - want))
    elif not params:   # 目录缺失:发归一化比例,由 OpenRouter 按供应商钳制
        body["aspect_ratio"] = _closest_aspect(width, height)
    tier = _resolution_tier(width, height, (params.get("resolution") or {}).get("values") or [])
    if tier:
        body["resolution"] = tier
    if seed is not None and "seed" in params:
        body["seed"] = seed
    if refs:
        body["input_references"] = [{"type": "image_url", "image_url": {"url": to_url(r)}} for r in refs]
    return body


def _image_openrouter_images_api(cfg, prompt, negative, refs, width, height, seed, info):
    """POST /images(请求体见 _openrouter_images_body)。"""
    body = _openrouter_images_body(cfg, prompt, negative, refs, width, height, seed, info)
    if body.get("resolution"):
        print(f"[genmedia] OpenRouter {cfg['model']}:请求 {width}x{height} → 画幅 {body.get('aspect_ratio') or '默认'}"
              f" / 分辨率档 {body['resolution']}", file=sys.stderr, flush=True)
    resp = _post_json((cfg.get("_base_url") or OPENROUTER_DIRECT_BASE) + "/images", body,
                      {"Authorization": f"Bearer {cfg['api_key']}"}, timeout=IMAGE_TIMEOUT)
    data = resp.get("data") or []
    if not data:
        raise RuntimeError(f"OpenRouter 图像 API 未返回图像(model={cfg['model']}):{json.dumps(resp)[:400]}")
    if data[0].get("b64_json"):
        return base64.b64decode(data[0]["b64_json"])
    if data[0].get("url"):
        return _decode_data_url(data[0]["url"])
    raise RuntimeError(f"OpenRouter 图像 API 返回格式异常:{json.dumps(data[0])[:400]}")


def _closest_aspect(width: int, height: int) -> str:
    ratio = width / height
    return min(ASPECT_SIZES, key=lambda a: abs(ASPECT_SIZES[a][0] / ASPECT_SIZES[a][1] - ratio))


# ---------------- 图像:方舟同构渠道(火山引擎 / BytePlus,Seedream 系列) ----------------

# volcengine=火山方舟国内区;byteplus=字节海外 ModelArk(ap-southeast-1),两者 API 同构,
# 仅域名与模型 ID 前缀不同(doubao-seedream-* vs seedream-*/dreamina-seedance-*;
# Seedance 2.5 为 doubao-seedance-2-5-260628 vs dreamina-seedance-2-5-260628;Seedream 5.5 为
# doubao-seedream-5-5-261028 vs dola-seedream-5-5-261028)
ARK_API_BASES = {"volcengine": "https://ark.cn-beijing.volces.com/api/v3",
                 "byteplus": "https://ark.ap-southeast.bytepluses.com/api/v3"}


def _ark_base(cfg) -> str:
    return ARK_API_BASES[cfg.get("provider") or "volcengine"]


def _image_ark(cfg, prompt, negative, refs, width, height, seed):
    """返回 (图像字节, usage dict);usage 供调用方落台账,响应无 usage 时为空 dict。"""
    text = prompt + (f"\n避免出现:{negative}" if negative else "")
    body = {"model": cfg["model"], "prompt": text,
            "size": f"{width}x{height}",
            "response_format": "url", "watermark": False}
    if seed is not None:
        body["seed"] = seed
    if refs:
        urls = [_file_to_data_url(r, REF_INLINE_MAX_BYTES) for r in refs]
        body["image"] = urls[0] if len(urls) == 1 else urls   # Seedream 4.x 图生图/多图融合
    resp = _post_json(f"{_ark_base(cfg)}/images/generations", body,
                      {"Authorization": f"Bearer {cfg['api_key']}"}, timeout=IMAGE_TIMEOUT)
    data = resp.get("data") or []
    if not data:
        raise RuntimeError(f"方舟未返回图像:{json.dumps(resp, ensure_ascii=False)[:400]}")
    usage = resp.get("usage") if isinstance(resp.get("usage"), dict) else {}
    if data[0].get("b64_json"):
        return base64.b64decode(data[0]["b64_json"]), usage
    if data[0].get("url"):
        return _request(data[0]["url"], timeout=IMAGE_TIMEOUT), usage
    raise RuntimeError(f"方舟返回格式异常:{json.dumps(data[0])[:400]}")


# ---------------- 图像:Fal(queue.fal.run 异步队列;托管 Seedream / Nano Banana / GPT Image / FLUX.2 / Qwen 等端点) ----------------

# 各家族端点与字段(2026-09-10 按 fal.ai OpenAPI 抄录,2026-10-10 对照 Fal 模型目录复核;模型 ID 存家族前缀,
# 按有无参考图补任务段):
#   seedream  fal-ai/bytedance/seedream/v5/lite | v4.5  → /text-to-image | /edit;image_size {width,height}
#             (v5 lite 总像素须在 2560x1440..4096x4096,越界由 Fal 等比缩放);image_urls ≤10;seed;无 output_format
#             bytedance/seedream/v5/pro | flash(2026-10-10;目录里 v5 各档的规范 ID 不带 fal-ai/ 前缀,v5 lite 的旧 ID
#             仍可调用)→ 同上两个任务段;image_size 总像素须在 1024x1024..2048x2048(文档没写越界会缩,
#             发之前先等比收进范围,见 _fit_area);image_urls ≤10。v5 三档的参数表都没有 seed(发了被忽略,
#             2026-10-10 用不带 prompt 的请求探过:多余字段不报错),只有 v4.5 的 seed 生效
#   banana    google/nano-banana-2.1 | fal-ai/nano-banana-pro | fal-ai/nano-banana-2 → 空 | /edit;
#             aspect_ratio 枚举 + resolution 1K/2K/4K;image_urls(官方上限 14);seed;output_format
#   gpt       openai/gpt-image-2.5/flare | sunburst、openai/gpt-image-2.6/flare | sunburst(2026-12-03)
#                                                         → /text-to-image | /edit;openai/gpt-image-2 → 空 | /edit;
#             image_size {width,height}(2026-10-10 用户确认,此前只发 square_hd / landscape_16_9 等枚举档):
#             两边 16 的倍数、长边 ≤3840、长宽比 ≤3:1、总像素 655,360..8,294,400,不合规的请求尺寸先收进约束
#             (_fit_size);计费随出图尺寸变;image_urls ≤16;无 seed;output_format
#   flux3     blackforestlabs/flux-3(2026-10-10)        → /text-to-image | /edit-image;aspect_ratio 枚举(含 2:1)
#             + resolution 512sq/768sq/1k/2k/4k(按像素面积取档,_resolution_tier;4k 出图要几分钟);
#             image_urls ≤10;无 seed;无负面提示词;output_format jpeg|png
#   flux2     fal-ai/flux-2-pro | flux-2-max               → 空 | /edit;image_size {width,height};image_urls;seed;output_format jpeg|png
#   kontext   fal-ai/flux-pro/kontext/max                 → /text-to-image | /multi;aspect_ratio 枚举;image_urls;seed;output_format
#   qwen      alibaba/qwen-image-3                        → /text-to-image | /edit;image_size {width,height};image_urls 1-3;
#             seed;negative_prompt(≤500 字);output_format
#   hunyuan   fal-ai/hunyuan-image/v3                     → /text-to-image(无编辑端点);image_size;seed;negative_prompt;output_format
#   ideogram  ideogram/v4.5(2026-10-10)、ideogram/v4.6(2026-12-03;只认这两版,其它 Ideogram 端点字段不同,走 generic)→ 空 | /edit;
#             V4.5 文生图 image_size {width,height} 只收白名单尺寸(FAL_IDEOGRAM45_SIZES,取画幅最近、其次面积最近的一个);
#             V4.6 文生图收任意尺寸:32 的倍数、每边 256–4096、长宽比 ≤6:1(总像素超 2048x2048 按 4K 计价,这里封顶 2048x2048);
#             /edit 必填 image_url(被编辑的底图 = 第一张参考图)+ reference_image_urls ≤4(其余参考图),
#             image_size 两边 32 的倍数、≥256、总像素 ≤2048x2048、长宽比 ≤6:1;seed;无 output_format
#   generic   其它端点:先按 Fal 模型目录里该端点的参数表组请求体(_fal_catalog_image_body,2026-10-06);目录里没有
#             (私有应用等)才用 prompt + image_size {width,height} + seed(+ image_urls),字段不对由 Fal 侧 422 报错
FAL_IMAGE_TASK_SUFFIXES = ("text-to-image", "edit", "multi", "image-to-image", "edit-image")
FAL_IMAGE_ENUM_SIZES = {"1:1": "square_hd", "4:3": "landscape_4_3", "16:9": "landscape_16_9",
                        "3:4": "portrait_4_3", "9:16": "portrait_16_9"}
FAL_BANANA_RATIOS = ("21:9", "16:9", "3:2", "4:3", "5:4", "1:1", "4:5", "3:4", "2:3", "9:16")
FAL_KONTEXT_RATIOS = ("21:9", "16:9", "4:3", "3:2", "1:1", "2:3", "3:4", "9:16", "9:21")
FAL_FLUX3_RATIOS = ("21:9", "2:1", "16:9", "3:2", "7:5", "4:3", "5:4", "1:1", "4:5", "3:4", "5:7", "2:3", "9:16", "1:2")
FAL_FLUX3_TIERS = ("512sq", "768sq", "1k", "2k", "4k")
FAL_IMAGE_MAX_REFS = {"seedream": 10, "banana": 14, "gpt": 16, "qwen": 3, "flux3": 10, "ideogram": 5}
# GPT Image 2 / 2.5 的具体宽高约束(Fal 文生图端点参数表,2026-10-10 抄录)
FAL_GPT_SIZE = {"multiple": 16, "area": (655_360, 8_294_400), "max_edge": 3840, "max_ratio": 3.0}
# Ideogram V4.5 /edit 的自定义尺寸约束:两边 ≥256(长宽比 ≤6:1 时面积 ≥256x1536 即可保证)、32 的倍数、总像素 ≤2048x2048
FAL_IDEOGRAM_EDIT_SIZE = {"multiple": 32, "area": (256 * 1536, 2048 * 2048), "max_ratio": 6.0}
# Ideogram V4.6 文生图 / 不带蒙版的编辑:同上,另加每边 ≤4096(V4.6 参数表,2026-12-03 抄录);
# 总像素超过 2048x2048 时 Fal 按 4K 计价——封顶 2048x2048,要更大须用户明确要求(见 cost-switches 约定)
FAL_IDEOGRAM46_SIZE = {**FAL_IDEOGRAM_EDIT_SIZE, "max_edge": 4096}
# Ideogram V4.5 文生图只收这些具体尺寸(参数表 image_size 说明里的白名单,2026-10-10 抄录)
FAL_IDEOGRAM45_SIZES = (
    (1024, 1024), (2048, 2048), (1120, 896), (2240, 1792), (1152, 864), (2304, 1728), (1248, 832), (2496, 1664),
    (1280, 800), (2560, 1600), (1280, 720), (2560, 1440), (1440, 720), (2880, 1440), (3072, 1280), (3168, 1296),
    (2944, 1152), (3328, 1248), (3072, 1024),
    (896, 1120), (1792, 2240), (864, 1152), (1728, 2304), (832, 1248), (1664, 2496), (800, 1280), (1600, 2560),
    (720, 1280), (1440, 2560), (720, 1440), (1440, 2880), (1280, 3072), (1296, 3168), (1152, 2944), (1248, 3328),
    (1024, 3072))
# Seedream 5.0 Pro / Flash 的 image_size 总像素范围(Fal 参数表 x-fal min_area / max_area)
FAL_SEEDREAM_2K_AREA = (1024 * 1024, 2048 * 2048)


def _fal_image_family(model: str) -> str:
    m = (model or "").lower()
    if "seedream" in m:
        return "seedream"
    if "nano-banana" in m:
        return "banana"
    if "gpt-image" in m:
        return "gpt"
    if "kontext" in m:
        return "kontext"
    if "flux-2" in m:
        return "flux2"
    if "flux-3" in m:
        return "flux3"
    if "ideogram/v4.5" in m or "ideogram/v4.6" in m:
        return "ideogram"
    if "qwen-image" in m:
        return "qwen"
    if "hunyuan-image" in m:
        return "hunyuan"
    return "generic"


def _fal_ideogram_v46(model: str) -> bool:
    return "ideogram/v4.6" in (model or "").lower()


def _fal_seedream_2k(model: str) -> bool:
    """Fal 上出图总像素封顶 2048x2048 的 Seedream 档(5.0 Pro / Flash);5.0 Lite 与 4.5 到 4096x4096。"""
    m = (model or "").lower()
    return "seedream/v5/pro" in m or "seedream/v5/flash" in m


def _fit_area(width: int, height: int, lo: int, hi: int) -> tuple[int, int]:
    """把宽高等比缩放到总像素落在 [lo, hi] 内(偶数边);本来就在范围内的原样返回。"""
    width, height = int(width), int(height)
    area = width * height
    if lo <= area <= hi:
        return width, height
    grow = area < lo
    scale = ((lo if grow else hi) / area) ** 0.5

    def even(v: float) -> int:      # 缩小向下取偶(不超上限),放大向上取偶(不低于下限)
        n = int(v) // 2 * 2
        return n + 2 if grow and n < v else max(2, n)
    return even(width * scale), even(height * scale)


def _fit_size(width: int, height: int, *, multiple: int, area: tuple[int, int], max_edge: int = 0,
              max_ratio: float = 0.0) -> tuple[int, int]:
    """把宽高收进一个端点对具体尺寸的约束:长宽比 ≤ max_ratio、总像素在 area 内、长边 ≤ max_edge、
    两边是 multiple 的倍数。尽量保持原画幅;本来就满足的原样返回。"""
    w, h = float(width), float(height)
    lo, hi = area
    if max_ratio and max(w, h) / min(w, h) > max_ratio:        # 过扁 / 过长:保面积收到上限比例
        long_side, short_side = (w * h * max_ratio) ** 0.5, (w * h / max_ratio) ** 0.5
        w, h = (long_side, short_side) if w >= h else (short_side, long_side)
    scale = (hi / (w * h)) ** 0.5 if w * h > hi else (lo / (w * h)) ** 0.5 if w * h < lo else 1.0
    if max_edge and max(w, h) * scale > max_edge:
        scale = max_edge / max(w, h)
    m = int(multiple)
    wi, hi_ = max(m, round(w * scale / m) * m), max(m, round(h * scale / m) * m)
    for _ in range(64):                                         # 取整后可能刚好越界:一次挪一格到合规为止
        wide = wi >= hi_
        if wi * hi_ > hi or (max_edge and max(wi, hi_) > max_edge):
            wi, hi_ = (wi - m, hi_) if wide else (wi, hi_ - m)
        elif wi * hi_ < lo:
            grow_long = not (max_edge and max(wi, hi_) + m > max_edge)
            wi, hi_ = (wi + m, hi_) if wide == grow_long else (wi, hi_ + m)
        elif max_ratio and max(wi, hi_) / min(wi, hi_) > max_ratio:
            wi, hi_ = (wi, hi_ + m) if wide else (wi + m, hi_)
        else:
            break
    return int(wi), int(hi_)


def _fal_ideogram45_size(width: int, height: int) -> tuple[int, int]:
    """Ideogram V4.5 文生图的白名单尺寸里,画幅最接近、其次面积最接近请求的一个。"""
    ratio, area = width / height, width * height

    def off(a: float, b: float) -> float:
        return max(a / b, b / a)
    return min(FAL_IDEOGRAM45_SIZES, key=lambda s: (round(off(s[0] / s[1], ratio), 2), off(s[0] * s[1], area)))


def _fal_size_note(model: str, width: int, height: int, w: int, h: int, why: str) -> None:
    if (w, h) != (int(width), int(height)):
        print(f"[genmedia] Fal {model}:{width}x{height} {why},已调整为 {w}x{h}", file=sys.stderr, flush=True)


def _fal_image_endpoint(model: str, family: str, has_refs: bool) -> str:
    """家族前缀 → 按有无参考图补任务段;末段已是任务段(text-to-image/edit/multi)的完整端点 ID 原样使用。"""
    mid = (model or "").strip().strip("/")
    if not mid:
        raise RuntimeError("Fal 渠道未选择模型")
    if mid.rsplit("/", 1)[-1] in FAL_IMAGE_TASK_SUFFIXES:
        return mid
    if family == "hunyuan":
        if has_refs:
            raise RuntimeError("Fal HunyuanImage 3.0 只有文生图端点,不支持参考图(--ref),请换 Seedream / Nano Banana 等")
        return f"{mid}/text-to-image"
    if family == "kontext":
        return f"{mid}/multi" if has_refs else f"{mid}/text-to-image"
    if family == "flux3":
        return f"{mid}/edit-image" if has_refs else f"{mid}/text-to-image"
    if family in ("seedream", "qwen") or (family == "gpt" and ("2.5" in mid or "2.6" in mid)):
        return f"{mid}/edit" if has_refs else f"{mid}/text-to-image"
    if family in ("banana", "gpt", "flux2", "ideogram"):
        return f"{mid}/edit" if has_refs else mid
    return f"{mid}/edit" if has_refs else mid


def _closest_ratio(width: int, height: int, choices) -> str:
    ratio = width / height
    def _val(a):
        w, h = a.split(":")
        return int(w) / int(h)
    return min(choices, key=lambda a: abs(_val(a) - ratio))


def _fal_catalog_notes(endpoint: str, notes: list[str]) -> None:
    for note in notes:
        print(f"[genmedia] Fal {endpoint}:{note}", file=sys.stderr, flush=True)


def _fal_catalog_image_body(cfg, prompt, negative, refs, width, height, seed, output, to_url):
    """没有内置映射的 Fal 图像模型(家族 generic,多为设置页「搜索 Fal 模型」选来的):按 Fal 模型目录里该端点的
    参数表组请求体(modules/fal_models.py)。目录里没有这个端点(私有应用等)或目录连不上 → 返回 None,
    调用方回落旧的通用字段映射。"""
    from modules import fal_models
    try:
        entry = fal_models.resolve_image(cfg["model"], bool(refs), api_key=cfg.get("api_key") or "")
    except fal_models.CatalogUnavailable as e:
        print(f"[genmedia] {e};改按通用字段名组请求体", file=sys.stderr, flush=True)
        return None
    if not entry:
        return None
    body, notes = fal_models.shape_image(
        entry, prompt=prompt, negative=negative, width=width, height=height, seed=seed,
        fmt=_output_format(output) if output else "", refs=refs, to_url=to_url)
    _fal_catalog_notes(entry["endpoint_id"], notes)
    return entry["endpoint_id"], body


def _fal_image_body(cfg, prompt, negative, refs, width, height, seed, output="",
                    to_url=None, region=None) -> tuple[str, dict]:
    """构造 Fal 图像请求体,返回 (endpoint, body);to_url 可替换参考图 URL 化(dry-run 不内联)。
    region = 画板圈选的原生传法(见 image_region_support / _fal_apply_region);None = 普通出图。"""
    to_url = to_url or _file_to_data_url
    refs = list(refs or [])
    model = cfg["model"]
    family = _fal_image_family(model)
    if family == "generic":
        shaped = _fal_catalog_image_body(cfg, prompt, negative, refs, width, height, seed, output, to_url)
        if shaped:
            _region_ignored(region, f"fal {model}")
            return shaped
    endpoint = _fal_image_endpoint(model, family, bool(refs))
    cap = FAL_IMAGE_MAX_REFS.get(family)
    if cap and len(refs) > cap:
        raise RuntimeError(f"Fal {model} 参考图最多 {cap} 张,收到 {len(refs)}")
    body: dict = {"prompt": prompt}
    if negative:
        if family in ("qwen", "hunyuan"):
            body["negative_prompt"] = negative[:500]
        else:
            body["prompt"] = f"{prompt}\nAvoid: {negative}"
    fmt = _output_format(output) if output else ""
    if family == "banana":
        body["aspect_ratio"] = _closest_ratio(width, height, FAL_BANANA_RATIOS)
        long_side = max(width, height)
        body["resolution"] = "1K" if long_side <= 1280 else "2K" if long_side <= 2560 else "4K"
    elif family == "flux3":
        body["aspect_ratio"] = _closest_ratio(width, height, FAL_FLUX3_RATIOS)
        body["resolution"] = _resolution_tier(width, height, FAL_FLUX3_TIERS)
    elif family == "kontext":
        body["aspect_ratio"] = _closest_ratio(width, height, FAL_KONTEXT_RATIOS)
    elif family == "gpt":
        w, h = _fit_size(width, height, **FAL_GPT_SIZE)
        _fal_size_note(model, width, height, w, h, "不合 GPT Image 的尺寸约束(两边 16 的倍数、长边 ≤3840、"
                       "长宽比 ≤3:1、总像素 655,360 至 8,294,400)")
        body["image_size"] = {"width": w, "height": h}
    elif family == "ideogram":
        if refs or _fal_ideogram_v46(model):
            v46 = _fal_ideogram_v46(model)
            w, h = _fit_size(width, height, **(FAL_IDEOGRAM46_SIZE if v46 else FAL_IDEOGRAM_EDIT_SIZE))
            _fal_size_note(model, width, height, w, h, f"不合 Ideogram {'V4.6' if v46 else 'V4.5 编辑端点'}的尺寸约束(两边 32 的倍数、"
                           "不小于 256" + ("、不大于 4096" if v46 else "") + "、总像素不超过 2048x2048)")
        else:
            w, h = _fal_ideogram45_size(width, height)
            _fal_size_note(model, width, height, w, h, "不在 Ideogram V4.5 文生图支持的尺寸里,取最接近的一个")
        body["image_size"] = {"width": w, "height": h}
    else:
        w, h = int(width), int(height)
        if family == "seedream" and _fal_seedream_2k(model):
            w, h = _fit_area(w, h, *FAL_SEEDREAM_2K_AREA)
            _fal_size_note(model, width, height, w, h, "不在该模型出图范围(总像素 1024x1024 至 2048x2048)内")
        body["image_size"] = {"width": w, "height": h}
    if seed is not None and family not in ("gpt", "flux3"):
        body["seed"] = seed
    if fmt in ("png", "jpeg", "webp") and family not in ("seedream", "ideogram"):
        body["output_format"] = "png" if (fmt == "webp" and family in ("flux2", "kontext", "flux3")) else fmt
    if refs and family == "ideogram":
        body["image_url"] = to_url(refs[0])                     # 编辑端点的必填底图
        if refs[1:]:
            body["reference_image_urls"] = [to_url(r) for r in refs[1:]]
    elif refs:
        body["image_urls"] = [to_url(r) for r in refs]
    if region:
        _fal_apply_region(body, family, model, refs, region, to_url)
    return endpoint, body


def _image_fal(cfg, prompt, negative, refs, width, height, seed, output, region=None):
    endpoint, body = _fal_image_body(cfg, prompt, negative, refs, width, height, seed, output, region=region)
    res = _fal_queue_run(cfg, endpoint, body, IMAGE_TIMEOUT, Path(output).name, kind="图像", output=output)
    images = res.get("images") or []
    url = images[0].get("url") if images and isinstance(images[0], dict) else ""
    if not url:
        raise RuntimeError(f"Fal 任务成功但无图像 URL:{json.dumps(res, ensure_ascii=False)[:400]}")
    data = _decode_data_url(url)
    _pending_task_clear(output)
    return data


# ---------------- 画板圈选的原生局部编辑(2026-12-03,modules/image_canvas.py 用) ----------------
# 画板把用户圈的区域画成蒙版(白 = 可改)和带圈标注图。没有原生通道的模型照旧收「带圈标注图」当第二张参考图;
# 下面这几类模型有自己的接收方式,画板改发对应的东西(各渠道事实 2026-12-03 抄自 Fal 端点参数表 / 方舟文档):
#   bbox    火山 / BytePlus Seedream 5.0 Pro / Flash / 5.5:没有蒙版参数,提示词里写 `图 1 <bbox>x1 y1 x2 y2</bbox>`
#           (0–999 归一化、左上角 0,0;方舟「Seedream 5.0 pro 交互编辑指南」与图片生成教程能力表)。只改提示词,这里不发别的
#   mask    Fal GPT Image 2 / 2.5:mask_url,白 = 改、黑 = 保留;OpenAI 文档说 GPT Image 的蒙版只是引导,不保证照形状改
#           Fal Ideogram V4.5 / V4.6:mask_url,**黑 = 改、白 = 保留**(与别家相反),带蒙版时 image_size 只收 auto(不发);
#           蒙版里须同时有黑白两部分;最多底图 + 蒙版 + 3 张参考图。precise = edit_precision high + context_window auto
#           (只在蒙版周围编辑、保原分辨率与圈外像素;计费可能不同,只在用户勾选时发)
#   markup  Fal GPT Image 2.6:markup_image_url = 只画圈 / 编号的透明 PNG,与第一张图同尺寸,不能与 mask 同发
#   boxes   Fal FLUX.3(含 Klein)edit-image:bounding_boxes [{label, description, box{x_min,y_min,x_max,y_max}}](0–1),
#           提示词写 `<label>` 把框和文字对上(没被点名的框会被当成「往画面里加东西」)
# region 参数(_fal_image_body / generate_image):{"mode", "mask": 路径(白 = 改的 L 灰度 PNG), "markup": 路径, "boxes": [...], "precise": bool}
ARK_SEEDREAM_BBOX_MODELS = ("seedream-5-0-pro", "seedream-5-0-flash", "seedream-5-5")
FAL_IDEOGRAM_MASK_MAX_IMAGES = 4          # 带蒙版时 reference_image_urls 只剩 3 张(参数表:three references plus the primary source and mask)


def image_region_support(cfg: dict) -> dict:
    """生效图像渠道 / 模型怎么接收画板圈选:{"mode": bbox|mask|markup|boxes|"", "precise": 是否有「精确局部编辑」选项,
    "max_images": 这种传法下一次最多几张图(None = 按渠道平常的上限)}。mode 为空 = 没有原生通道,画板发带圈标注图。"""
    provider = cfg.get("provider")
    model = str(cfg.get("model") or "").strip().lower()
    out = {"mode": "", "precise": False, "max_images": None}
    if provider in ("volcengine", "byteplus"):
        if any(k in model for k in ARK_SEEDREAM_BBOX_MODELS):
            out["mode"] = "bbox"
    elif provider == "fal":
        family = _fal_image_family(model)
        if family == "gpt" and "gpt-image-2.6" in model:
            out["mode"] = "markup"
        elif family == "gpt" and "gpt-image-2" in model:
            out["mode"] = "mask"
        elif family == "ideogram":
            out.update(mode="mask", precise=True, max_images=FAL_IDEOGRAM_MASK_MAX_IMAGES)
        elif family == "flux3":
            out["mode"] = "boxes"
    return out


def _region_ignored(region, where: str) -> None:
    """渠道收不下本次的圈选附件(NSFW 兜底换了渠道、或发送后全局渠道变了):只记一行,照常出图——
    提示词里还有区域的位置说法,画板出图后另有圈外锁定兜住圈外。"""
    if region and any(region.get(k) for k in ("mask", "markup", "boxes")):
        print(f"[genmedia] {where} 不收画板圈选的{ {'mask': '蒙版', 'markup': '标注层', 'boxes': '坐标框'}.get(region.get('mode'), '附件') },"
              "本次只按提示词里的位置说法出图", file=sys.stderr, flush=True)


def _mask_black_edits(mask: str) -> str:
    """白 = 改的蒙版 → 黑 = 改(Ideogram 口径),另存在原蒙版旁边;只有黑或只有白时报错(Ideogram 要求两部分都有)。"""
    from PIL import Image, ImageOps
    src = Path(mask)
    with Image.open(src) as im:
        m = im.convert("L").point(lambda v: 255 if v > 127 else 0)
    lo, hi = m.getextrema()
    if lo == hi:
        raise RuntimeError("圈选覆盖了整张图(或一处都没有),Ideogram 带蒙版编辑要求蒙版里既有要改的也有要保留的部分;缩小圈选或不圈")
    out = src.with_name(src.stem + ".black-edits.png")
    ImageOps.invert(m).save(out)
    return str(out)


def _fal_apply_region(body: dict, family: str, model: str, refs: list, region: dict, to_url) -> None:
    """把画板圈选按该家族的原生字段写进 Fal 请求体(见上方说明)。收不下的只记一行(_region_ignored),不报错。"""
    m = (model or "").lower()
    if not refs:
        raise RuntimeError("画板局部编辑须带底图(第一张参考图)")
    if family == "gpt" and region.get("markup") and "gpt-image-2.6" in m:
        body["markup_image_url"] = to_url(region["markup"])
    elif family == "gpt" and region.get("mask") and "gpt-image-2" in m:
        body["mask_url"] = to_url(region["mask"])
    elif family == "ideogram" and region.get("mask"):
        if len(refs) > FAL_IDEOGRAM_MASK_MAX_IMAGES:
            raise RuntimeError(f"Ideogram 带蒙版编辑一次最多底图 + {FAL_IDEOGRAM_MASK_MAX_IMAGES - 1} 张参考图,收到 {len(refs) - 1} 张参考图")
        body["mask_url"] = to_url(_mask_black_edits(region["mask"]))
        body.pop("image_size", None)                             # 带蒙版的编辑只收 auto:按底图画幅出
        if region.get("precise"):
            body["edit_precision"] = "high"
            body["context_window"] = "auto"
    elif family == "flux3" and region.get("boxes"):
        body["bounding_boxes"] = [{"label": b["label"], "description": str(b.get("description") or "")[:500], "box": b["box"]}
                                  for b in region["boxes"]][:32]
    else:
        _region_ignored(region, f"fal {model}")


# ---------------- RH:RunningHub 标准模型 API(图像/视频,见 modules/rh_models.py) ----------------

def _rh_api_run(cfg, entry: dict, body: dict, notes: list[str], output: str, timeout: int,
                want: str) -> tuple[bytes, dict]:
    from modules import rh_models
    for n in notes:
        print(f"[genmedia] RH {entry['id']}:{n}", file=sys.stderr, flush=True)
    task_id = rh_models.submit(cfg["site"], cfg["api_key"], entry["id"], body)
    print(f"[genmedia] RH({rh_models.SITES[cfg['site']]['label']})建任务 {task_id} 模型 {entry['id']} "
          f"→ {Path(output).name}", file=sys.stderr, flush=True)
    resp = rh_models.wait(cfg["site"], cfg["api_key"], task_id, timeout, label=Path(output).name)
    usage = rh_models.usage_note(resp)
    if usage:
        print(f"[genmedia] RH 任务 {task_id} 用量 {usage}", file=sys.stderr, flush=True)
    return rh_models.download(rh_models.result_url(resp, want)), resp


def _image_rhapi(cfg, prompt, negative, refs, width, height, seed, output, aspect=""):
    from modules import rh_models
    mid = str(cfg.get("model") or (cfg.get("i2i") if refs else cfg.get("t2i")) or "").strip()
    if not mid:
        raise RuntimeError("image 渠道 RH 未选择" + ("图生图" if refs else "文生图")
                           + "模型(「🎨 生成模型」页图像 › RH)")
    entry = rh_models.find_entry(cfg["site"], mid)
    urls = [rh_models.upload(cfg["site"], cfg["api_key"], r) for r in (refs or [])]
    body, notes = rh_models.build_body(entry, prompt=prompt, negative=negative, image_urls=urls,
                                       width=width, height=height,
                                       aspect=aspect or _closest_aspect(width, height), seed=seed)
    data, _ = _rh_api_run(cfg, entry, body, notes, output, IMAGE_TIMEOUT, "image")
    return data


def _video_rhapi(cfg, prompt, first, last, duration, resolution, aspect, seed, output,
                 refs=None, audio_refs=None, gen_audio=None, return_last_frame="",
                 video_refs=None):
    from modules import happywan, kling45, rh_models
    refs, audio_refs, video_refs = list(refs or []), list(audio_refs or []), list(video_refs or [])
    entry = rh_models.pick_video_entry(cfg["site"], cfg["model"], bool(first), bool(last),
                                       len(refs), len(video_refs), len(audio_refs))
    if kling45.is_reference(entry["id"]):
        prompt = kling45.rh_prompt(prompt, len(refs))
    if happywan.is_happywan(entry["id"]):
        prompt = happywan.rh_prompt(prompt)
        for label, paths in (("参考视频", video_refs), ("参考音频", audio_refs)):
            durations = [_audio_duration_s(str(path)) for path in paths]
            known = [d for d in durations if d is not None]
            if any(d < 2 for d in known) or sum(known) > happywan.MAX_REF_SECONDS:
                raise RuntimeError(f"RH HappyWan {label}每段至少 2s，合计最多 {happywan.MAX_REF_SECONDS}s")
    up = lambda p: rh_models.upload(cfg["site"], cfg["api_key"], p)   # noqa: E731
    body, notes = rh_models.build_body(
        entry, prompt=prompt, image_urls=[up(p) for p in refs],
        first_url=up(first) if first else "", last_url=up(last) if last else "",
        video_urls=[up(p) for p in video_refs], audio_urls=[up(p) for p in audio_refs],
        duration=duration, resolution=resolution, aspect=aspect, seed=seed, gen_audio=gen_audio)
    data, _ = _rh_api_run(cfg, entry, body, notes, output, VIDEO_TIMEOUT, "video")
    saved = _save(data, output)
    if return_last_frame:
        # 各端点的 returnLastFrame 口径不一,续接锚统一从成片本地抽取
        _extract_last_frame(saved, return_last_frame)
    return saved


# ---------------- MiniMax 云端通用(图像/视频/音乐/TTS 共用) ----------------

# 海外版与国内版账号/Key 不互通,「生成模型」页「接口区域」落 api_base;两平台 API 同构
MINIMAX_DEFAULT_BASE = "https://api.minimax.io"


def _minimax_base(cfg) -> str:
    return (cfg.get("api_base") or MINIMAX_DEFAULT_BASE).rstrip("/")


def _minimax_key(pc) -> str:
    """按「接口区域」(api_base)取对应区域的 Key:国内版 minimaxi.com → api_key_cn,
    否则海外版 → api_key_io;旧版单一 api_key 兜底(环境变量兜底由调用方处理)。"""
    field = "api_key_cn" if "minimaxi.com" in str(pc.get("api_base") or "") else "api_key_io"
    return str(pc.get(field) or pc.get("api_key") or "").strip()


def _minimax_post(cfg, path: str, payload: dict, timeout: int = 300) -> dict:
    """MiniMax API POST:HTTP 200 也可能业务失败,统一校验 base_resp.status_code。"""
    resp = _post_json(_minimax_base(cfg) + path, payload,
                      {"Authorization": f"Bearer {cfg['api_key']}"}, timeout=timeout)
    base = resp.get("base_resp") or {}
    if base.get("status_code"):
        raise RuntimeError(
            f"MiniMax {path} 失败(code={base['status_code']}):"
            f"{base.get('status_msg') or json.dumps(resp, ensure_ascii=False)[:300]}")
    return resp


# ---------------- 图像:MiniMax(POST /v1/image_generation,Image-01) ----------------

def _image_minimax(cfg, prompt, negative, refs, width, height, seed):
    text = prompt + (f"\n避免出现:{negative}" if negative else "")
    body = {"model": cfg["model"], "prompt": text,
            "aspect_ratio": _closest_aspect(width, height),
            "response_format": "url"}   # Image-01 无 seed 参数,seed 入参不生效
    if refs:
        if len(refs) > 1:
            raise RuntimeError("MiniMax 图像每次仅支持 1 张参考图(subject_reference),"
                               f"收到 {len(refs)}")
        body["subject_reference"] = [{"type": "character",
                                      "image_file": _file_to_data_url(refs[0])}]
    resp = _minimax_post(cfg, "/v1/image_generation", body, timeout=IMAGE_TIMEOUT)
    data = resp.get("data") or {}
    urls = data.get("image_urls") or []
    if urls:
        return _request(urls[0], timeout=IMAGE_TIMEOUT)
    b64 = data.get("image_base64") or []
    if b64:
        return base64.b64decode(b64[0])
    raise RuntimeError(f"MiniMax 未返回图像(model={cfg['model']}):"
                       f"{json.dumps(resp, ensure_ascii=False)[:400]}")


# ---------------- ComfyUI 通用 ----------------

# Comfy Cloud(官方云端):与本地 ComfyUI 大体同构 API(/prompt /queue /view /upload/image
# 均在 /api 前缀下),X-API-Key 单头鉴权。已知差异(「同构」假设已破三次,勿再默认同构):
#   1) /history/{prompt_id} 不可用(404 "Use /api/jobs/{prompt_id} instead"),
#      任务状态须轮询 /jobs/{prompt_id}(_comfy_cloud_job);
#   2) 无单节点 /object_info/{class} (404),只能全量拉取且响应 gzip;
#   3) /view 返回 302 → 签名 URL。
COMFY_CLOUD_URL = "https://cloud.comfy.org/api"

# RunningHub(第三方云托管 ComfyUI):非原生同构 API,走私有 REST
# (/task/openapi/create → status 轮询 → outputs 取 fileUrl 下载);工作流须先保存在
# RunningHub 工作区并跑通,提交时以 workflow 字段整体覆盖云端模板(占位符替换与本地
# 同一套 {{TOKEN}} 约定)。JSON 任务接口同时携带 Bearer 头和 apiKey;素材上传走
# V2 /openapi/v2/media/upload/binary,只用 Bearer 头和 file multipart。.cn 与 .ai
# 各自使用对应站点与 Key,账号不互通。
RH_BASES = {"rh_cn": "https://www.runninghub.cn", "rh_ai": "https://www.runninghub.ai"}
RH_CACHE_DIR = RUNTIME_DIR / "rh_workflows"
# ComfyUI 渠道的「运行方式」(2026-09-13):预览页顶部图像/视频模型下拉选 ComfyUI 时,二级下拉选的不是模型
# 而是运行方式,值走同一个 model 槽(image_model_prefs[kind].model / episode.json video_model),
# get_config 遇 provider=comfyui 且 model 在此表内即改写 cfg["mode"](与「生成模型」页保存的全局 mode 平行)。
COMFY_MODES = ("local", "cloud", "rh_cn", "rh_ai")
COMFY_MODE_LABELS = {"local": "本地", "cloud": "云端(Comfy Cloud)",
                     "rh_cn": "RunningHub 国内(.cn)", "rh_ai": "RunningHub 国际(.ai)"}


def rh_workflow_for_site(pc: dict, mode: str) -> str:
    """该 RunningHub 站点生效的工作流 id:rh_workflow_id 属该站点(或旧条目无 site)则用它,
    否则取 rh_workflows 收藏里该站点的首个;都没有返回空。"""
    wfs = [w for w in (pc.get("rh_workflows") or []) if isinstance(w, dict)]
    cur = str(pc.get("rh_workflow_id") or "").strip()
    if cur:
        site = next((w.get("site") for w in wfs if str(w.get("id")) == cur), None)
        if not site or site == mode:
            return cur
    return next((str(w.get("id")) for w in wfs if w.get("id") and (not w.get("site") or w.get("site") == mode)), "")


def comfy_mode_configured(pc: dict, mode: str) -> bool:
    """ComfyUI 渠道某运行方式是否已配置到能跑:本地=服务地址,云端=Comfy Cloud Key,
    RunningHub=该站点 Key(旧版单一 rh_api_key/环境变量兜底)+ 该站点有可用工作流。"""
    pc = pc if isinstance(pc, dict) else {}
    if mode == "local":
        return bool(str(pc.get("url") or "").strip())
    if mode == "cloud":
        return bool(str(pc.get("cloud_api_key") or "").strip())
    if mode in RH_BASES:
        key = (str(pc.get(f"rh_api_key_{mode[3:]}") or "").strip() or str(pc.get("rh_api_key") or "").strip()
               or os.environ.get("RUNNINGHUB_API_KEY", "").strip())
        return bool(key) and bool(rh_workflow_for_site(pc, mode))
    return False


def comfy_with_mode(pc: dict, mode: str) -> dict:
    """按指定运行方式改写 ComfyUI 渠道配置副本:mode 换掉,RunningHub 站点的工作流 id 按站点重选
    (rh_workflow_id 属另一站点时换成该站点收藏的首个,避免拿 .cn 的 id 去 .ai 跑)。"""
    if mode not in COMFY_MODES:
        raise RuntimeError(f"ComfyUI 运行方式 {mode} 无效(可选 {', '.join(COMFY_MODES)})")
    out = dict(pc)
    out["mode"] = mode
    if mode in RH_BASES:
        out["rh_workflow_id"] = rh_workflow_for_site(pc, mode)
    return out
RH_POLL_INTERVAL = 5
RH_CREATE_WAIT_TIMEOUT = 7200

# RunningHub 工作流 create 接口的可恢复背压。421/1520 是并发上限，415 是机器资源不足，
# 804 表示同 Key 仍有任务运行；1003/1010/1011 是频率或服务繁忙。其余错误必须立即暴露，
# 尤其不能把鉴权、余额、参数、内容审核错误伪装成等待。
_RH_CREATE_BACKPRESSURE = {
    415: (30, "可用机器不足"),
    421: (20, "账户并发已满"),
    804: (20, "同一 API Key 仍有任务运行"),
    1003: (10, "请求频率受限"),
    1010: (30, "服务暂不可用"),
    1011: (30, "服务繁忙"),
    1520: (20, "账户并发已满"),
}


def _comfy_is_rh(cfg) -> bool:
    """ComfyUI 渠道运行方式是否 RunningHub(rh_cn/rh_ai)。"""
    return (cfg.get("mode") or "local") in RH_BASES


def _comfy_desc(cfg) -> str:
    """comfyui 渠道的人类可读描述,必带 mode:info/dry-run 曾只打 url/workflow,
    RunningHub 模式下与「本地未配置」输出一模一样,agent 据此误判渠道而拒跑。"""
    mode = cfg.get("mode") or "local"
    if _comfy_is_rh(cfg):
        return (f"mode={mode}(RunningHub {RH_BASES[mode].split('//')[1]})"
                f" workflow_id={cfg.get('rh_workflow_id') or '(未选择)'}"
                f" instance={cfg.get('rh_instance_type') or 'standard'}")
    if mode == "cloud":
        return f"mode=cloud(Comfy Cloud) workflow={cfg.get('workflow') or '(内置默认)'}"
    return (f"mode=local url={cfg.get('url') or '-'}"
            f" workflow={cfg.get('workflow') or '(内置默认)'}"
            f" checkpoint={cfg.get('checkpoint') or '-'}")


def _rh_ctx(cfg) -> tuple[str, str, str]:
    """RunningHub 生效上下文:返回 (base, api_key, workflow_id),缺配置即报错。"""
    mode = cfg.get("mode")
    base = RH_BASES[mode]
    # .cn/.ai 账号与 Key 不互通,按站点分别保存(rh_api_key_cn/rh_api_key_ai);
    # 旧版单一 rh_api_key 兜底
    key = (str(cfg.get(f"rh_api_key_{mode[3:]}") or "").strip()
           or str(cfg.get("rh_api_key") or "").strip()
           or os.environ.get("RUNNINGHUB_API_KEY", "").strip())
    if not key:
        raise RuntimeError("RunningHub 未配置 API Key:「🎨 生成模型」页 ComfyUI 渠道选"
                           "对应运行方式并填写(或设环境变量 RUNNINGHUB_API_KEY)")
    wf_id = str(cfg.get("rh_workflow_id") or "").strip()
    if not wf_id:
        raise RuntimeError("RunningHub 未选择云端工作流:「🎨 生成模型」页 ComfyUI 渠道"
                           "粘贴工作区的工作流 ID 验证并添加后选择")
    return base, key, wf_id


def _rh_post(base: str, key: str, path: str, payload: dict, timeout: int = 300) -> dict:
    """RunningHub OpenAPI POST;网络层错误转为可读 RuntimeError,业务码由调用方判定。"""
    try:
        return _post_json(base + path, {"apiKey": key, **payload},
                          {"Authorization": f"Bearer {key}"}, timeout=timeout)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"RunningHub 服务不可达:{base}{path}") from exc


def _rh_upload(cfg, path: str) -> str:
    """通过 RunningHub V2 媒体接口上传输入，返回 ComfyUI ``fileName``。"""
    p = Path(path)
    if not p.is_file():
        raise RuntimeError(f"输入文件不存在: {path}")
    if p.stat().st_size > 30 * 1024 * 1024:
        raise RuntimeError(f"RunningHub 上传限制单文件 30MB,超限: {path}")
    base, key, _ = _rh_ctx(cfg)
    boundary = uuid.uuid4().hex
    mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
    # V2 已废弃旧 /task/openapi/upload 所需的 apiKey/fileType form 字段。
    # Key 只放 Authorization 头，避免新端点将旧字段解析为冲突凭据。
    parts = [(f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; "
              f"filename=\"{p.name}\"\r\nContent-Type: {mime}\r\n\r\n").encode()]
    parts.append(p.read_bytes())
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    resp = json.loads(_request(base + "/openapi/v2/media/upload/binary", b"".join(parts),
                               {"Content-Type": f"multipart/form-data; boundary={boundary}",
                                "Authorization": f"Bearer {key}"}, timeout=300))
    if resp.get("code") != 0 or not (resp.get("data") or {}).get("fileName"):
        raise RuntimeError(f"RunningHub 上传失败(code={resp.get('code')}):"
                           f"{str(resp.get('message') or resp.get('msg'))[:300]}")
    return resp["data"]["fileName"]


def _rh_workflow_text(cfg) -> str:
    """RunningHub 工作流 JSON 文本:本地缓存优先(设置页验证时写入),缺失则拉取补缓存。"""
    base, key, wf_id = _rh_ctx(cfg)
    cache = RH_CACHE_DIR / f"{cfg.get('mode')}-{wf_id}.json"
    if cache.is_file():
        return cache.read_text(encoding="utf-8")
    resp = _rh_post(base, key, "/api/openapi/getJsonApiFormat", {"workflowId": wf_id})
    text = (resp.get("data") or {}).get("prompt") if resp.get("code") == 0 else None
    if not text:
        raise RuntimeError(f"RunningHub 获取工作流 {wf_id} 失败(code={resp.get('code')}):"
                           f"{str(resp.get('msg'))[:300]}")
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(text, encoding="utf-8")
    return text


def _rh_failed_reason(base: str, key: str, task_id: str) -> str:
    """任务失败后从 outputs 接口尽力取 failedReason(805 响应携带)。"""
    try:
        resp = _rh_post(base, key, "/task/openapi/outputs", {"taskId": task_id}, timeout=60)
    except RuntimeError:
        return "未能获取失败详情"
    detail = resp.get("data") or resp.get("msg") or resp
    return json.dumps(detail, ensure_ascii=False)[:800]


def _rh_prune_inert_nodes(workflow: dict) -> list[str]:
    """剪除不参与执行的孤岛节点(创作者留在工作流里的备注/模板文本,如 JjkText)。

    RH 提交以 workflow 整包文本覆盖云端模板,这类节点会把大段无关模板内容
    (曾实测三份共 ~20KB 的 H3 提示词模板)原样带进每次请求。判定取交集从严:
    输出无任何下游消费、输入无任何节点连线(纯字面量)、且非 Save/Preview 类
    落盘节点——三者同时成立才剪,连着线的一律不动。返回被剪节点 id 列表。"""
    consumed = {str(value[0]) for node in workflow.values() if isinstance(node, dict)
                for value in (node.get("inputs") or {}).values() if _node_link(value)}
    pruned = []
    for nid, node in list(workflow.items()):
        if not isinstance(node, dict) or nid in consumed:
            continue
        cls = str(node.get("class_type") or "").lower()
        if "save" in cls or "preview" in cls:
            continue
        if any(_node_link(value) for value in (node.get("inputs") or {}).values()):
            continue
        workflow.pop(nid)
        pruned.append(nid)
    return pruned


def _rh_create_backoff(value, attempt: int) -> tuple[float, str] | None:
    """Return a jittered create retry delay only for documented backpressure."""
    code = None
    if isinstance(value, dict):
        raw_code = value.get("code")
        if raw_code in (None, ""):
            raw_code = value.get("errorCode")
        text = " ".join(str(value.get(key) or "") for key in
                        ("msg", "message", "errorMessage", "errorCode"))
        try:
            code = int(raw_code)
        except (TypeError, ValueError):
            pass
    else:
        text = str(value)
        # _request 会把 HTTP 状态和响应 JSON 一起放入 RuntimeError；尽力提取业务码。
        match = re.search(r'["\'](?:code|errorCode)["\']\s*:\s*["\']?(-?\d+)', text)
        if match:
            code = int(match.group(1))
        elif re.search(r"\bHTTP\s+429\b", text, re.IGNORECASE):
            code = 1003
    if code in _RH_CREATE_BACKPRESSURE:
        base, reason = _RH_CREATE_BACKPRESSURE[code]
    else:
        normalized = text.lower()
        keyword_groups = (
            (("task_queue_maxed", "concurrency limit", "concurrent limit",
              "并发上限", "并发已满", "队列已满"), 20, "账户并发已满"),
            (("task_instance_maxed", "instance maxed", "machine unavailable",
              "机器数不足", "资源紧张"), 30, "可用机器不足"),
            (("api_key task is running", "apikey_task_is_running", "task is running",
              "任务正在运行"), 20, "同一 API Key 仍有任务运行"),
            (("rate limit", "too many requests", "请求频率", "限流"),
             10, "请求频率受限"),
            (("system is currently busy", "service unavailable", "系统繁忙", "服务繁忙"),
             30, "RunningHub 服务繁忙"),
        )
        found = next(((base, reason) for words, base, reason in keyword_groups
                      if any(word in normalized for word in words)), None)
        if not found:
            return None
        base, reason = found
    delay = min(120.0, base * (1.5 ** max(0, attempt - 1)))
    return delay + random.uniform(0.0, min(5.0, delay * 0.2)), reason


def _rh_run(cfg, workflow: dict, output: str, want_video: bool,
            task_id: str | None = None, on_submit=None, on_status=None, *, cancel_on_timeout=True) -> str:
    """RunningHub 建任务/恢复轮询并下载首个匹配产物。

    ``task_id`` 与回调供数字人等按片段持久化远端任务的调用方使用；普通生成调用
    不传时行为保持不变。已有 task_id 时绝不再次 create，避免中断恢复造成重复计费。
    """
    audio_exts = (".mp3", ".wav", ".flac", ".ogg", ".opus", ".m4a")
    video_exts = (".mp4", ".webm", ".gif", ".webp")
    want_audio = (not want_video) and Path(output).suffix.lower() in audio_exts
    base, key, wf_id = _rh_ctx(cfg)
    inst = str(cfg.get("rh_instance_type") or "").strip().lower()
    if not task_id:
        pruned = _rh_prune_inert_nodes(workflow)
        if pruned:
            print(f"[genmedia] RunningHub 提交前剪除 {len(pruned)} 个孤岛节点:"
                  + ",".join(pruned), file=sys.stderr, flush=True)
        payload = {"workflowId": wf_id,
                   "workflow": json.dumps(workflow, ensure_ascii=False)}
        # 运行模式(机器规格):standard 不传 instanceType 沿用平台默认(现行为);
        # plus/ultra 等直接透传,按秒单价更高,取值不合法由建任务接口报错(不计费)
        if inst and inst != "standard":
            payload["instanceType"] = inst
        create_deadline = time.time() + RH_CREATE_WAIT_TIMEOUT
        create_attempt = 0
        while True:
            create_attempt += 1
            try:
                resp = _rh_post(base, key, "/task/openapi/create", payload)
            except RuntimeError as exc:
                backoff = _rh_create_backoff(exc, create_attempt)
                if not backoff:
                    raise
                retry_source = exc
            else:
                # 813 表示请求已经进入平台队列；只要返回 taskId，就按成功受理继续轮询。
                create_data = resp.get("data")
                returned_task_id = (create_data.get("taskId")
                                    if isinstance(create_data, dict) else None)
                accepted = str(resp.get("code")) in ("0", "813") and returned_task_id
                if accepted:
                    break
                backoff = _rh_create_backoff(resp, create_attempt)
                if not backoff:
                    raise RuntimeError(f"RunningHub 建任务失败(code={resp.get('code')}):"
                                       f"{str(resp.get('msg') or resp.get('message'))[:400]}")
                retry_source = resp
            delay, reason = backoff
            remaining = create_deadline - time.time()
            if remaining <= 0:
                code = retry_source.get("code") if isinstance(retry_source, dict) else "HTTP"
                raise RuntimeError(
                    f"RunningHub 等待并发名额超时({RH_CREATE_WAIT_TIMEOUT}s,"
                    f"最后 code={code},尝试 {create_attempt} 次)：{reason}")
            delay = min(delay, remaining)
            if on_status:
                on_status("waiting_capacity")
            print(f"[genmedia] RunningHub {reason}，片段保持等待；"
                  f"{delay:.1f}s 后第 {create_attempt + 1} 次尝试创建任务",
                  file=sys.stderr, flush=True)
            time.sleep(delay)
        data = resp.get("data") or {}
        task_id = data.get("taskId")
        if not task_id:
            raise RuntimeError(f"RunningHub 建任务未返回 taskId:{json.dumps(resp)[:400]}")
        task_id = str(task_id)
        if on_submit:
            on_submit(task_id)
        if str(data.get("taskStatus") or "").upper() == "FAILED":
            if on_status:
                on_status("failed")
            raise RuntimeError("RunningHub 工作流校验失败:"
                               f"{str(data.get('promptTips') or resp.get('msg'))[:800]}")
        # taskId 是排错/对账/防重复计费的唯一凭据,创建即打印(非默认机器规格一并回显)
        print(f"[genmedia] RunningHub 任务已创建 {task_id} → {Path(output).name}"
              + (f"(instanceType={inst})" if inst and inst != "standard" else ""),
              file=sys.stderr, flush=True)
    else:
        task_id = str(task_id)
        print(f"[genmedia] RunningHub 恢复任务 {task_id} → {Path(output).name}",
              file=sys.stderr, flush=True)
    deadline = time.time() + COMFY_TIMEOUT
    poll_errors = 0
    while time.time() < deadline:
        time.sleep(RH_POLL_INTERVAL)
        try:
            st = _rh_post(base, key, "/task/openapi/status", {"taskId": task_id}, timeout=60)
        except RuntimeError:
            # 轮询窗口长,代理/网络瞬断不该丢掉远端仍在跑且已计费的任务;
            # 连续多次不可达才放弃(_rh_post 仅在网络层错误抛 RuntimeError)
            poll_errors += 1
            if poll_errors >= 3:
                raise RuntimeError(
                    f"RunningHub 状态轮询连续 {poll_errors} 次网络不可达"
                    f"(taskId={task_id});任务可能仍在云端执行,"
                    "请先到 RunningHub 网页端核对再决定重投,防止双份计费")
            continue
        poll_errors = 0
        status = st.get("data")
        if isinstance(status, dict):  # 容错:部分版本把状态包在对象里
            status = status.get("taskStatus") or status.get("status")
        status = str(status or "").upper()
        if on_status:
            on_status(status.lower() or "unknown")
        if status in ("SUCCESS",):
            if on_status:
                on_status("downloading")
            return _rh_download_output(base, key, task_id, output, want_video, want_audio)
        if status == "FAILED":
            raise RuntimeError(f"RunningHub 任务失败(taskId={task_id}):"
                               f"{_rh_failed_reason(base, key, task_id)}")
        if status in ("QUEUED", "RUNNING", "CREATE"):
            continue
        if st.get("code") != 0:
            raise RuntimeError(f"RunningHub 状态查询失败(code={st.get('code')}):"
                               f"{str(st.get('msg'))[:400]}")
    if not cancel_on_timeout:
        raise RuntimeError(f"RunningHub 查询超时，任务未取消，可继续认领(taskId={task_id})")
    try:
        _rh_post(base, key, "/task/openapi/cancel", {"taskId": task_id}, timeout=30)
    except RuntimeError:
        pass
    raise RuntimeError(f"RunningHub 超时({COMFY_TIMEOUT}s,taskId={task_id},已尝试取消)")


def _rh_download_output(base: str, key: str, task_id: str, output: str,
                        want_video: bool, want_audio: bool) -> str:
    """SUCCESS 后取 outputs 清单,按目标类型择优下载(fileUrl 为公网直链)。"""
    files = []
    for _ in range(6):  # SUCCESS 与 outputs 可见之间偶有间隙(804=running),短暂重试
        resp = _rh_post(base, key, "/task/openapi/outputs", {"taskId": task_id}, timeout=60)
        if resp.get("code") == 0 and resp.get("data"):
            files = [f for f in resp["data"] if isinstance(f, dict) and f.get("fileUrl")]
            if files:
                break
        if resp.get("code") not in (0, 804):
            raise RuntimeError(f"RunningHub 获取产物失败(code={resp.get('code')}):"
                               f"{str(resp.get('msg'))[:400]}")
        time.sleep(RH_POLL_INTERVAL)
    if not files:
        raise RuntimeError(f"RunningHub 任务成功但无文件产物(taskId={task_id};"
                           "工作流缺 SaveImage/SaveVideo/SaveAudio 落盘节点?)")
    audio_exts = (".mp3", ".wav", ".flac", ".ogg", ".opus", ".m4a")
    video_exts = (".mp4", ".webm", ".gif", ".webp")

    def _rank(f):
        name = (f.get("fileUrl") or "").split("?", 1)[0].lower()
        ext = "." + str(f.get("fileType") or "").lower().lstrip(".")
        if want_audio:
            return 0 if name.endswith(audio_exts) or ext in audio_exts else 1
        if want_video:
            return 0 if name.endswith(video_exts) or ext in video_exts else 1
        return 0 if name.endswith((".png", ".jpg", ".jpeg", ".webp")) else 1

    pick = sorted(files, key=_rank)[0]
    # 产物是公网直链的大文件(超分 mp4 数十 MB),中途断流(IncompleteRead/超时)只是
    # 网络抖动;任务已计费成功,重试下载而不是报失败让上层重投双份计费
    last_exc = None
    for attempt in range(4):
        try:
            return _save(_request(pick["fileUrl"], timeout=600), output)
        except (http.client.IncompleteRead, TimeoutError, ConnectionError, OSError) as exc:
            last_exc = exc
            print(f"[genmedia] RunningHub 产物下载中断({type(exc).__name__}),"
                  f"第 {attempt + 1}/4 次重试…", file=sys.stderr)
            time.sleep(RH_POLL_INTERVAL)
    raise RuntimeError(f"RunningHub 产物下载失败(taskId={task_id},任务已成功,产物直链 "
                       f"{pick['fileUrl']}):{last_exc}")


def _comfy_endpoint(cfg) -> tuple[str, dict]:
    """ComfyUI 渠道生效端点:mode=cloud 固定 Comfy Cloud,否则用配置的本地 url。

    返回 (base, headers);headers 须随该渠道全部 HTTP 请求发送。
    """
    if (cfg.get("mode") or "local") == "cloud":
        key = (cfg.get("cloud_api_key") or "").strip()
        if not key:
            raise RuntimeError("ComfyUI 云端(Comfy Cloud)未配置 API Key:"
                               "请在「🎨 生成模型」页 ComfyUI 渠道选「云端」并填写")
        return COMFY_CLOUD_URL, {"X-API-Key": key}
    base = (cfg.get("url") or "").rstrip("/")
    if not base:
        raise RuntimeError("ComfyUI 渠道未配置服务地址(「🎨 生成模型」页 ComfyUI 渠道)")
    return base, {}


def _comfy_upload(base: str, path: str, headers: dict | None = None) -> str:
    """上传输入文件到 ComfyUI input 目录,返回服务器端文件名(图/音频通用)。"""
    p = Path(path)
    if not p.is_file():
        raise RuntimeError(f"输入文件不存在: {path}")
    boundary = uuid.uuid4().hex
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"image\"; "
            f"filename=\"{p.name}\"\r\nContent-Type: {mime}\r\n\r\n").encode() \
        + p.read_bytes() \
        + (f"\r\n--{boundary}\r\nContent-Disposition: form-data; name=\"overwrite\"\r\n\r\ntrue"
           f"\r\n--{boundary}--\r\n").encode()
    resp = json.loads(_request(base + "/upload/image", body,
                               {"Content-Type": f"multipart/form-data; boundary={boundary}",
                                **(headers or {})}))
    return resp["name"]


def _comfy_video_frame_count(duration: float | None, fps: int = 16) -> int:
    """Convert seconds to the nearest Wan-compatible 4n+1 frame count."""
    seconds = duration if duration is not None and duration > 0 else 5
    return max(1, round(seconds * fps / 4) * 4 + 1)


def _comfy_ltx_video_frame_count(duration: float | None, fps: int = 24) -> int:
    """Convert seconds to the nearest LTX-compatible 8n+1 frame count."""
    seconds = duration if duration is not None and duration > 0 else 5
    return max(1, round(seconds * fps / 8) * 8 + 1)


def _comfy_h3_frame_count(duration: float | None, fps: int = 24) -> int:
    """MiniMax H3 requires a 17n+5 frame count at its configured output FPS."""
    seconds = duration if duration is not None and duration > 0 else 5
    frames = max(5, round(seconds * fps))
    return frames + (5 - frames % 17) % 17


# 图像模板统一命名(2026-10-22):文生图加 -t2i、图生图(原 -ref10 / -ref3 / -styleref / -img2img)改 -i2i。
# 旧文件名 → 新文件名,供存量配置迁移与解析兜底
COMFY_WORKFLOW_RENAMES = {
    "image-flux2-dev-fp8-api.json": "image-flux2-dev-fp8-t2i-api.json",
    "image-flux2-dev-fp8-ref10-api.json": "image-flux2-dev-fp8-i2i-api.json",
    "image-ideogram4-int8-api.json": "image-ideogram4-int8-t2i-api.json",
    "image-krea2-turbo-api.json": "image-krea2-turbo-t2i-api.json",
    "image-krea2-turbo-styleref-api.json": "image-krea2-turbo-i2i-api.json",
    "image-noctq-v4-int8-api.json": "image-noctq-v4-int8-t2i-api.json",
    "image-noctq-v4-int8-ref10-api.json": "image-noctq-v4-int8-i2i-api.json",
    "image-qwen-image-2.1-bf16-api.json": "image-qwen-image-2.1-bf16-t2i-api.json",
    "image-qwen-image-2.1-bf16-ref10-api.json": "image-qwen-image-2.1-bf16-i2i-api.json",
    "image-qwen-image-2.1-q8-gguf-api.json": "image-qwen-image-2.1-q8-gguf-t2i-api.json",
    "image-qwen-image-2.1-q8-gguf-ref10-api.json": "image-qwen-image-2.1-q8-gguf-i2i-api.json",
    "image-qwen-image-edit-2511-ref3-api.json": "image-qwen-image-edit-2511-i2i-api.json",
    "image-z-image-turbo-bf16-api.json": "image-z-image-turbo-bf16-t2i-api.json",
    "image-z-image-turbo-bf16-img2img-api.json": "image-z-image-turbo-bf16-i2i-api.json",
}


def migrate_comfy_workflow_path(wf_path: str) -> str:
    """存量配置里的模板路径改写为现行写法:``data/comfy/`` 前缀改 ``comfy/``,改过名的图像模板换新名。
    其它路径(含绝对路径、用户自备模板)原样返回。"""
    value = str(wf_path or "")
    if value.startswith("data/comfy/"):
        value = "comfy/" + value[len("data/comfy/"):]
    if value.startswith("comfy/") and value[len("comfy/"):] in COMFY_WORKFLOW_RENAMES:
        value = "comfy/" + COMFY_WORKFLOW_RENAMES[value[len("comfy/"):]]
    return value


def _resolve_comfy_workflow_path(wf_path: str) -> Path:
    """Resolve a workflow path, including configs saved before ``comfy/`` moved.

    ComfyUI templates are repository resources rather than runtime data.  Keep
    the old ``data/comfy/`` spelling and the pre-t2i/i2i template names readable
    so existing user settings do not break when templates move or get renamed.
    """
    path = Path(wf_path)
    if path.is_absolute():
        return path
    primary = ROOT / path
    if primary.is_file():
        return primary
    migrated = ROOT / migrate_comfy_workflow_path(str(path).replace("\\", "/"))
    if migrated.is_file():
        return migrated
    return primary


def _h3_reference_tags(prompt: str) -> str:
    """Translate project reference tags to MiniMax-H3's documented syntax.

    Prompt packages use the provider-neutral ``@Image 1`` notation.  H3's
    ReferenceToVideo node binds dynamic sockets through ``<Picture 1>`` (and
    analogous Audio/Video tags), so translate only direct reference markers at
    the ComfyUI H3 boundary.
    """
    def replace(match: re.Match[str]) -> str:
        kind = match.group(1).lower()
        target = {"image": "Picture", "picture": "Picture",
                  "audio": "Audio", "video": "Video"}[kind]
        return f"<{target} {match.group(2)}>"

    return re.sub(r"@(?:\s*)?(image|picture|audio|video)\s*(\d+)", replace,
                  prompt, flags=re.IGNORECASE)


def _h3_settings() -> dict:
    """Return the single supported MiniMax H3 runtime configuration."""
    settings = dict(H3_DEFAULTS)
    try:
        settings["fps"] = int(settings["fps"])
        settings["steps"] = int(settings["steps"])
    except (TypeError, ValueError) as exc:
        raise RuntimeError("ComfyUI MiniMax-H3 配置的 fps/steps 必须为整数") from exc
    if settings["fps"] <= 0 or settings["steps"] <= 0:
        raise RuntimeError("ComfyUI MiniMax-H3 配置的 fps/steps 必须大于 0")
    return settings


def _ltx25_settings() -> dict:
    settings = dict(LTX25_DEFAULTS)
    for key in ("fps", "tile_size", "tile_overlap", "temporal_size", "temporal_overlap"):
        try:
            settings[key] = int(settings[key])
        except (TypeError, ValueError) as exc:
            raise RuntimeError(f"ComfyUI LTX-2.5 配置的 {key} 必须为整数") from exc
        if settings[key] <= 0:
            raise RuntimeError(f"ComfyUI LTX-2.5 配置的 {key} 必须大于 0")
    for key in ("cfg", "first_strength", "last_strength", "ref_strength"):
        try:
            settings[key] = float(settings[key])
        except (TypeError, ValueError) as exc:
            raise RuntimeError(f"ComfyUI LTX-2.5 配置的 {key} 必须为数字") from exc
    return settings


def _h3_dimensions(aspect: str, resolution: str, default_short_side: int = 480) -> tuple[int, int]:
    """Map VideoAgents output settings to H3's 32-pixel latent grid."""
    ratio_text = aspect or "16:9"
    try:
        numerator, denominator = (float(x.strip()) for x in ratio_text.split(":", 1))
        ratio = numerator / denominator
        if ratio <= 0:
            raise ValueError
    except (TypeError, ValueError, ZeroDivisionError):
        ratio = 16 / 9
    resolution_sides = {"360p": 360, "480p": 480, "720p": 720, "1080p": 1080}
    if resolution == "4k":
        raise RuntimeError("MiniMax-H3 本地 Base 工作流不支持 4k;"
                           "请先按草稿档生成，再走现有 upscale 成片流程")
    short_side = resolution_sides.get(resolution, default_short_side)
    short_side = max(32, round(short_side / 32) * 32)
    if ratio >= 1:
        return max(32, round(short_side * ratio / 32) * 32), short_side
    return short_side, max(32, round(short_side / ratio / 32) * 32)


def _ltx25_dimensions(aspect: str, resolution: str) -> tuple[int, int]:
    """Map output settings to LTX's 32-pixel spatial grid."""
    ratio_text = aspect or "16:9"
    try:
        numerator, denominator = (float(x.strip()) for x in ratio_text.split(":", 1))
        ratio = numerator / denominator
        if ratio <= 0:
            raise ValueError
    except (TypeError, ValueError, ZeroDivisionError):
        ratio = 16 / 9
    short_side = {"360p": 360, "480p": 480, "720p": 720,
                  "1080p": 1080, "2k": 1440, "4k": 2160}.get(resolution, 512)
    short_side = max(32, round(short_side / 32) * 32)
    if ratio >= 1:
        return max(32, round(short_side * ratio / 32) * 32), short_side
    return short_side, max(32, round(short_side / ratio / 32) * 32)


def _comfy_configured_workflow(cfg: dict) -> dict | None:
    """读取配置的工作流 JSON 用于节点类型判定(RunningHub 为缓存/拉取的云端工作流);
    配置不全或不可读时返回 None,可读的配置错误留给后续 _comfy_workflow/_rh_run 报出。"""
    if _comfy_is_rh(cfg):
        try:
            return json.loads(_rh_workflow_text(cfg))
        except (RuntimeError, json.JSONDecodeError):
            return None
    wf_path = (cfg.get("workflow") or "").strip()
    if not wf_path:
        return None
    try:
        return json.loads(
            _resolve_comfy_workflow_path(wf_path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def _h3_apply_workflow_component_overrides(cfg: dict, settings: dict) -> None:
    """工作流里写死的模型文件名(非 {{TOKEN}} 占位符)覆盖内置 H3 默认值,
    使组件预检与占位符注入跟随模板实际加载的文件(如 qwen3vl 变体编码器模板)。"""
    workflow = _comfy_configured_workflow(cfg) or {}
    loaders = {"UNETLoader": ("unet", "unet_name"),
               "CLIPLoader": ("text_encoder", "clip_name")}
    for node in workflow.values():
        if not isinstance(node, dict) or node.get("class_type") not in loaders:
            continue
        key, field = loaders[node["class_type"]]
        value = (node.get("inputs") or {}).get(field)
        if isinstance(value, str) and value and not value.startswith("{{"):
            settings[key] = value


def _is_h3_ref2va_workflow(cfg: dict) -> bool:
    workflow = _comfy_configured_workflow(cfg) or {}
    return any(isinstance(node, dict) and node.get("class_type") == H3_REFERENCE_NODE
               for node in workflow.values())


def _is_ltx25_workflow(cfg: dict) -> bool:
    workflow = _comfy_configured_workflow(cfg) or {}
    return any(isinstance(node, dict) and node.get("class_type") == "EmptyLTXVLatentVideo"
               for node in workflow.values()) and any(
                   isinstance(node, dict) and node.get("class_type") == "LTXVConcatAVLatent"
                   for node in workflow.values())


def _seedance_cloud_workflow_gen(cfg: dict) -> float:
    """配置的工作流含 ByteDance2ReferenceNode 时返回其 Seedance 版本(2.5/2.0),否则 0。
    版本取节点 model 输入的字面量("Seedance 2.5"),非方舟 model id,不走 _seedance_gen。"""
    workflow = _comfy_configured_workflow(cfg) or {}
    for node in workflow.values():
        if isinstance(node, dict) and node.get("class_type") == SEEDANCE_REFERENCE_NODE:
            model = str((node.get("inputs") or {}).get("model") or "")
            return 2.5 if "2.5" in model else 2.0
    return 0.0


def _comfy_h3_validate_components(base: str, settings: dict,
                                  headers: dict | None = None) -> None:
    """Fail before upload when the selected H3 component files are not installed."""
    # Comfy Cloud 无单节点 /object_info/<节点> 端点(404: "Use /api/object_info
    # instead"),仅支持全量;本地同样兼容全量,统一一次取回。全量约 9MB,明文长流
    # 易被代理掐断(IncompleteRead),请求 gzip 压到约 0.7MB
    info = _get_json(f"{base}/object_info",
                     {"Accept-Encoding": "gzip", **(headers or {})}, timeout=120)
    try:
        unets = set(info["UNETLoader"]["input"]["required"]["unet_name"][0])
        text_encoders = set(info["CLIPLoader"]["input"]["required"]["clip_name"][0])
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("ComfyUI 未返回可用的 H3 模型清单，无法安全提交任务") from exc
    missing = []
    if settings["unet"] not in unets:
        missing.append(f"UNet={settings['unet']}")
    if settings["text_encoder"] not in text_encoders:
        missing.append(f"text encoder={settings['text_encoder']}")
    if not missing:
        return
    mode_hint = ""
    if ("minimax_h3_fl2va_pruned_int8_convrot.safetensors" in unets
            and settings["unet"].startswith("minimax_h3_ref2va_")):
        mode_hint = (
            " 已检测到 fl2va pruned，但当前工作流是 Ref2VA 多参考模式；"
            "FL2VA 权重不能替代 ref2va 权重。"
        )
    raise RuntimeError(
        "ComfyUI 缺少 MiniMax-H3 Ref2VA 所选组件: " + ", ".join(missing) + "."
        + mode_hint + " 请从 Comfy-Org/MiniMax-H3 安装对应文件后重启 ComfyUI。"
    )


def _node_link(value) -> bool:
    """ComfyUI 输入值是否节点连线([node_id, output_index])而非字面量。"""
    return (isinstance(value, list) and len(value) == 2
            and isinstance(value[1], int) and not isinstance(value[1], bool))


def _h3_node(workflow: dict) -> dict:
    target = next((node for node in workflow.values()
                   if isinstance(node, dict) and node.get("class_type") == H3_REFERENCE_NODE), None)
    if target is None:
        raise RuntimeError("MiniMax-H3 工作流缺少 MiniMaxH3ReferenceToVideo 节点")
    return target


def _apply_h3_prompt(workflow: dict, prompt: str) -> None:
    """Bind the request prompt through the Ref2VA-linked text primitive.

    Some exported RunningHub workflows contain a creator's demonstration text
    instead of a {{PROMPT}} token.  The reference node link is authoritative,
    so replace that linked primitive rather than letting the demo prompt leak
    into a production request.
    """
    inputs = _h3_node(workflow).setdefault("inputs", {})
    slot = inputs.get("prompt")
    if not _node_link(slot):
        inputs["prompt"] = prompt  # 字面值位(本地模板 {{PROMPT}} 填充后即此形态)
        return
    linked = (workflow.get(str(slot[0])) or {}).setdefault("inputs", {})
    for key in ("value", "text", "string"):
        if isinstance(linked.get(key), str):
            linked[key] = prompt
            return
    raise RuntimeError(
        "MiniMax-H3 工作流的 prompt 输入连到无法识别的节点(非 value/text/string 文本位),"
        "无法注入本次提示词;请把云端模板的 prompt 改接文本 primitive 或改用 {{PROMPT}} 占位符")


def _apply_h3_duration(workflow: dict, duration: float | None) -> None:
    """Bind requested seconds through Ref2VA's linked PrimitiveFloat duration node.

    RunningHub workflow exports commonly keep this value as a literal (rather
    than a {{DURATION}} token).  Patch only the node feeding the Ref2VA length
    expression so a group request is not silently rendered at the template's
    default duration.
    """
    if duration is None or duration <= 0:
        return
    inputs = _h3_node(workflow).setdefault("inputs", {})
    slot = inputs.get("length")
    if not _node_link(slot):
        # 字面值位 = 帧数语义(本地模板 {{H3_FRAMES}} 填充后即此形态)
        inputs["length"] = _comfy_h3_frame_count(duration)
        return
    upstream = (workflow.get(str(slot[0])) or {}).setdefault("inputs", {})
    if isinstance(upstream.get("value"), (int, float)) \
            and not isinstance(upstream.get("value"), bool):
        # length 直连数值 primitive,无秒→帧换算节点,按帧数语义填
        upstream["value"] = _comfy_h3_frame_count(duration)
        return
    # length ← 换算表达式(秒×fps 对齐 17n+5)← 秒数 primitive:只改喂表达式的秒数位
    seconds_nodes = []
    for value in upstream.values():
        if not _node_link(value):
            continue
        node = (workflow.get(str(value[0])) or {}).get("inputs") or {}
        if isinstance(node.get("value"), (int, float)) \
                and not isinstance(node.get("value"), bool):
            seconds_nodes.append(node)
    if len(seconds_nodes) != 1:
        raise RuntimeError(
            "MiniMax-H3 工作流的 length 连线无法定位唯一的时长 primitive"
            f"(候选 {len(seconds_nodes)} 个),无法注入 --duration;"
            "请把云端模板的时长改为单一 PrimitiveFloat 喂换算表达式,或改用 {{H3_FRAMES}} 占位符")
    seconds_nodes[0]["value"] = float(duration)


def _apply_h3_ref_image_size(workflow: dict, ref_image_size: str) -> None:
    """覆写 Ref2VA 节点的 ref_image_size 为内置默认(云端导出件常是作者写死的字面值,
    占位符替换空转;该输入是 combo 字面量位,直接赋值即幂等覆写)。"""
    _h3_node(workflow).setdefault("inputs", {})["ref_image_size"] = ref_image_size


def _apply_h3_size(workflow: dict, width: int, height: int) -> None:
    """宽高直绑到 Ref2VA 节点自身的 width/height 位:云端导出件这两位是作者写死的字面值,
    或连到 ResolutionSelector 一类分辨率节点(宽高比/像素量也是作者字面值),--aspect/--resolution
    进不了云端。两位都是 INT 输入,统一覆写为本次字面值;断开后无下游的分辨率节点由
    _rh_prune_inert_nodes 在提交前剪除(占位符模板下为幂等覆写)。"""
    inputs = _h3_node(workflow).setdefault("inputs", {})
    inputs["width"], inputs["height"] = int(width), int(height)


def _apply_h3_seed(workflow: dict, seed) -> None:
    """种子直绑:定位以 Ref2VA 节点 LATENT 输出为 latent_image 的采样器,复用图像路径的
    种子走线(采样器种子位 / noise 连线的 RandomNoise)。云端导出件的种子是写死的字面值,
    不绑则同提示词同参考的重出逐帧相同(占位符模板下为幂等覆写)。"""
    h3_id = next((nid for nid, node in workflow.items() if isinstance(node, dict)
                  and node.get("class_type") == H3_REFERENCE_NODE), None)
    for node in workflow.values():
        if not isinstance(node, dict) or node.get("class_type") not in IMAGE_SAMPLER_CLASSES:
            continue
        link = (node.get("inputs") or {}).get("latent_image")
        if _node_link(link) and str(link[0]) == h3_id:
            _apply_rh_image_seed(workflow, node, seed)
            return
    print("[genmedia] MiniMax-H3 工作流未定位到接 Ref2VA 潜变量的采样器,seed 未注入"
          "(按模板内种子生成)", file=sys.stderr)


def _h3_prepare_ref_video(path: str) -> tuple[str, bool]:
    """把参考视频整理成 MiniMaxH3ReferenceToVideo 要求的 24fps 帧序列源(2-15s):
    ffprobe 实测,<2s 拒绝,>15s 截到 15s(stderr 提示),非 24fps / 非 mp4 / 长边 >1344 时
    用 ffmpeg 转成 24fps h264 mp4(有音轨则保留为 aac,作为同号 ref_video_audio 配对音轨);
    结果按 (路径, mtime, size) 缓存在 RUNTIME_DIR/h3_ref_videos,重试不重转。
    返回 (可上传文件路径, 是否含音轨)。"""
    src = Path(path)
    if not src.is_file():
        raise RuntimeError(f"参考视频不存在: {path}")
    meta = _probe_video_meta(str(src))
    if meta is None:
        raise RuntimeError(f"无法实测参考视频规格(ffprobe 不可用或文件损坏): {path};"
                           "MiniMax-H3 参考视频须为 24fps 帧序列,需 ffmpeg/ffprobe 预处理")
    duration = _audio_duration_s(str(src))
    if duration is None and meta["fps"]:
        duration = meta["frames"] / meta["fps"]
    if duration is not None and duration + 1e-6 < COMFY_H3_REF_VIDEO_MIN_S:
        raise RuntimeError(f"MiniMax-H3 参考视频每段至少 {COMFY_H3_REF_VIDEO_MIN_S:g}s,"
                           f"{src.name} 实测 {duration:.2f}s")
    too_long = duration is not None and duration > COMFY_H3_REF_VIDEO_MAX_S + 1e-6
    if too_long:
        print(f"[genmedia] MiniMax-H3 参考视频每段最长 {COMFY_H3_REF_VIDEO_MAX_S:g}s,"
              f"{src.name} 实测 {duration:.1f}s,截取前 {COMFY_H3_REF_VIDEO_MAX_S:g}s", file=sys.stderr)
    compliant = (round(meta["fps"]) == COMFY_H3_REF_VIDEO_FPS and not too_long
                 and src.suffix.lower() == ".mp4"
                 and max(meta["width"], meta["height"]) <= COMFY_H3_REF_VIDEO_MAX_EDGE)
    if compliant:
        return str(src), meta["has_audio"]
    st = src.stat()
    digest = hashlib.sha1(f"{src.resolve()}|{st.st_mtime_ns}|{st.st_size}".encode()).hexdigest()[:16]
    out = H3_REF_VIDEO_CACHE_DIR / f"{src.stem}-{digest}.mp4"
    if not out.is_file():
        H3_REF_VIDEO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        edge = COMFY_H3_REF_VIDEO_MAX_EDGE
        vf = (f"fps={COMFY_H3_REF_VIDEO_FPS},"
              f"scale='min(1,{edge}/max(iw,ih))*iw':'min(1,{edge}/max(iw,ih))*ih',"
              "scale=trunc(iw/2)*2:trunc(ih/2)*2")
        cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(src)]
        if too_long:
            cmd += ["-t", f"{COMFY_H3_REF_VIDEO_MAX_S:g}"]
        cmd += ["-vf", vf, "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                "-pix_fmt", "yuv420p"]
        cmd += ["-c:a", "aac", "-b:a", "128k"] if meta["has_audio"] else ["-an"]
        tmp = out.with_suffix(".part.mp4")
        cmd += ["-movflags", "+faststart", str(tmp)]
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=600)
        except FileNotFoundError as exc:
            raise RuntimeError("ffmpeg 不可用,无法把参考视频转成 MiniMax-H3 要求的 24fps 帧序列") from exc
        except subprocess.CalledProcessError as exc:
            raise RuntimeError(f"参考视频 {src.name} 转 24fps 失败: {(exc.stderr or '')[-400:]}") from exc
        tmp.replace(out)
    return str(out), meta["has_audio"]


def _add_h3_references(workflow: dict, image_names: list[str], audio_names: list[str],
                       video_refs: list[tuple[str, bool]] | None = None) -> None:
    """Attach only submitted refs to H3's dynamic Ref2VA sockets.

    image_names → ref_images.ref_image_N(LoadImage);audio_names → ref_audios.ref_audio_N
    (LoadAudio);video_refs [(fileName, has_audio)] → LoadVideo → GetVideoComponents,帧序列接
    ref_videos.ref_video_N,含音轨时其音频接同号 ref_video_audios.ref_video_audio_N(官方按编号配对,
    提示词里该音轨是紧接 <Video k> 前的 <Audio j>)。上限按官方节点 Autogrow:9 图 / 3 视频 / 3 音频。"""
    video_refs = list(video_refs or [])
    if len(image_names) > COMFY_H3_MAX_IMAGE_REFS:
        raise RuntimeError(f"MiniMax-H3 参考图最多 {COMFY_H3_MAX_IMAGE_REFS} 张,收到 {len(image_names)}")
    if len(video_refs) > COMFY_H3_MAX_VIDEO_REFS:
        raise RuntimeError(f"MiniMax-H3 参考视频最多 {COMFY_H3_MAX_VIDEO_REFS} 段,收到 {len(video_refs)}")
    if len(audio_names) > COMFY_H3_MAX_AUDIO_REFS:
        raise RuntimeError(f"MiniMax-H3 参考音频最多 {COMFY_H3_MAX_AUDIO_REFS} 段,收到 {len(audio_names)}")
    if audio_names and not (image_names or video_refs):
        raise RuntimeError("MiniMax-H3 参考音频必须与至少一张参考图或一段参考视频一起使用")
    target = _h3_node(workflow)
    inputs = target.setdefault("inputs", {})
    # 先拆掉模板遗留的全部参考连线:云端导出件常带作者的演示素材,提交槽位数少于
    # 模板时残留连线会把演示图/音频/视频静默混入生产请求;拆线后不再被引用的
    # LoadImage/LoadAudio/LoadVideo→GetVideoComponents 链一并删除(其文件只存在于模板作者账号,
    # 留着会校验失败)。沿拆掉的连线逐级向上回收,只动这条链上失去下游的节点
    ref_prefixes = ("ref_images.", "ref_videos.", "ref_video_audios.", "ref_audios.")
    stale_ids = set()
    for key in [k for k in inputs if k.startswith(ref_prefixes)]:
        link = inputs.pop(key)
        if _node_link(link):
            stale_ids.add(str(link[0]))
    while stale_ids:
        referenced = {str(value[0]) for node in workflow.values() if isinstance(node, dict)
                      for value in (node.get("inputs") or {}).values() if _node_link(value)}
        removable = [nid for nid in stale_ids if nid not in referenced and nid in workflow]
        if not removable:
            break
        stale_ids = set()
        for nid in removable:
            node = workflow.pop(nid)
            for value in (node.get("inputs") or {}).values() if isinstance(node, dict) else ():
                if _node_link(value):
                    stale_ids.add(str(value[0]))
    node_ids = [int(key) for key in workflow if str(key).isdigit()]
    next_id = max(node_ids, default=0) + 1

    def new_node(class_type: str, node_inputs: dict) -> str:
        nonlocal next_id
        node_id = str(next_id)
        next_id += 1
        workflow[node_id] = {"class_type": class_type, "inputs": node_inputs}
        return node_id

    for index, name in enumerate(image_names):
        node_id = new_node("LoadImage", {"image": name})
        inputs[f"ref_images.ref_image_{index}"] = [node_id, 0]
    for index, (name, has_audio) in enumerate(video_refs):
        load_id = new_node("LoadVideo", {"file": name})
        parts_id = new_node("GetVideoComponents", {"video": [load_id, 0]})
        inputs[f"ref_videos.ref_video_{index}"] = [parts_id, 0]
        if has_audio:
            inputs[f"ref_video_audios.ref_video_audio_{index}"] = [parts_id, 1]
    for index, name in enumerate(audio_names):
        node_id = new_node("LoadAudio", {"audio": name})
        inputs[f"ref_audios.ref_audio_{index}"] = [node_id, 0]


def comfy_h3_ref_video_caps(cfg: dict) -> tuple[int, float] | None:
    """comfyui 渠道(本地 / Comfy Cloud / RunningHub .cn/.ai)的参考视频硬限:配置的工作流含
    MiniMaxH3ReferenceToVideo 节点时返回 (段数上限 3, 单段/合计时长上限 15s),其他工作流
    (LTX-2.5、Seedance 云节点等)不接参考视频返回 None。供白模/续接预算与机检共用。"""
    try:
        if _is_h3_ref2va_workflow(cfg):
            return COMFY_H3_MAX_VIDEO_REFS, COMFY_H3_REF_VIDEO_MAX_S
    except Exception:
        return None
    return None


def _add_seedance_references(workflow: dict, image_names: list[str]) -> None:
    """把已上传的参考图动态挂到 ByteDance2ReferenceNode 的 reference_images 接口。
    与 H3 同款约定:模板不含静态 LoadImage,只挂实际提交的参考图;编号从 1 起
    (对齐 Comfy Cloud 导出件的 model.reference_images.image_1 写法)。"""
    target = next((node for node in workflow.values()
                   if isinstance(node, dict)
                   and node.get("class_type") == SEEDANCE_REFERENCE_NODE), None)
    if target is None:
        raise RuntimeError("Seedance 云工作流缺少 ByteDance2ReferenceNode 节点")
    node_ids = [int(key) for key in workflow if str(key).isdigit()]
    next_id = max(node_ids, default=0) + 1
    inputs = target.setdefault("inputs", {})
    for index, name in enumerate(image_names):
        node_id = str(next_id)
        next_id += 1
        workflow[node_id] = {"class_type": "LoadImage", "inputs": {"image": name}}
        inputs[f"model.reference_images.image_{index + 1}"] = [node_id, 0]


def _add_ltx25_references(workflow: dict, image_names: list[str], first_name: str,
                          last_name: str, settings: dict, frames: int) -> None:
    """Attach LTX image inputs at runtime, keeping the API template input-free.

    ``first`` uses the native first-frame condition node. Other reference images
    and ``last`` use LTXVAddLatentGuide; guides are chained so all supplied
    images contribute to the same positive/negative conditioning and latent.
    """
    if not image_names and not first_name and not last_name:
        return
    nodes = [node for node in workflow.values() if isinstance(node, dict)]
    video_node = next((node for node in nodes
                       if node.get("class_type") == "EmptyLTXVLatentVideo"), None)
    concat = next((node for node in nodes
                   if node.get("class_type") == "LTXVConcatAVLatent"), None)
    conditioning = next((node for node in nodes
                         if node.get("class_type") == "LTXVConditioning"), None)
    guider = next((node for node in nodes if node.get("class_type") == "CFGGuider"), None)
    vae_ids = [key for key, node in workflow.items()
               if isinstance(node, dict) and node.get("class_type") == "VAELoader"]
    if not (video_node and concat and conditioning and guider and vae_ids):
        raise RuntimeError("LTX-2.5 工作流缺少首尾帧/参考图所需的核心节点")
    video_id = next(key for key, node in workflow.items() if node is video_node)
    concat_id = next(key for key, node in workflow.items() if node is concat)
    conditioning_id = next(key for key, node in workflow.items() if node is conditioning)
    vae_id = vae_ids[0]
    numeric_ids = [int(key) for key in workflow if str(key).isdigit()]
    next_id = max(numeric_ids, default=0) + 1

    def load_image(name: str) -> list:
        nonlocal next_id
        node_id = str(next_id)
        next_id += 1
        workflow[node_id] = {"class_type": "LoadImage", "inputs": {"image": name}}
        return [node_id, 0]

    current_video = [video_id, 0]
    current_positive, current_negative = [conditioning_id, 0], [conditioning_id, 1]

    if first_name:
        node_id = str(next_id)
        next_id += 1
        workflow[node_id] = {"class_type": "LTXVImgToVideoInplace", "inputs": {
            "vae": [vae_id, 0], "image": load_image(first_name),
            "latent": current_video, "strength": settings["first_strength"]}}
        current_video = [node_id, 0]

    # Reference images are identity/keyframe guides at the beginning of the clip.
    guide_names = [(name, 0, settings["ref_strength"]) for name in image_names]
    if last_name:
        guide_names.append((last_name, -1, settings["last_strength"]))
    for name, frame_idx, strength in guide_names:
        guide_id = str(next_id)
        next_id += 1
        workflow[guide_id] = {"class_type": "LTXVAddGuide", "inputs": {
            "vae": [vae_id, 0], "positive": current_positive,
            "negative": current_negative, "latent": current_video,
            "image": load_image(name), "frame_idx": frame_idx,
            "strength": strength}}
        current_positive, current_negative, current_video = [guide_id, 0], [guide_id, 1], [guide_id, 2]

    concat["inputs"]["video_latent"] = current_video
    guider["inputs"]["positive"] = current_positive
    guider["inputs"]["negative"] = current_negative


def _extract_last_frame(video_path: str, frame_path: str) -> None:
    """H3 muxes audio/video locally; derive the continuity anchor from its finished MP4."""
    target = Path(frame_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        ["ffmpeg", "-y", "-sseof", "-0.1", "-i", video_path,
         "-frames:v", "1", str(target)],
        capture_output=True, text=True, timeout=90)
    if result.returncode or not target.is_file() or target.stat().st_size == 0:
        detail = (result.stderr or result.stdout).strip()[-500:]
        raise RuntimeError(f"成片已生成但尾帧提取失败:{detail}")


def _comfy_execution_error(status: dict) -> str:
    """Extract the actionable node error without burying it in ComfyUI history JSON."""
    for message in status.get("messages") or []:
        if not isinstance(message, list) or len(message) < 2 or message[0] != "execution_error":
            continue
        detail = message[1] if isinstance(message[1], dict) else {}
        parts = []
        if detail.get("node_id"):
            parts.append(f"node_id={detail['node_id']}")
        if detail.get("node_type"):
            parts.append(f"node_type={detail['node_type']}")
        if detail.get("exception_type"):
            parts.append(f"exception_type={detail['exception_type']}")
        if detail.get("exception_message"):
            exception_message = str(detail["exception_message"]).strip()
            parts.append(f"exception_message={exception_message}")
            if "ACE-Step-v1-3.5B" in exception_message:
                parts.append(
                    "hint=ACE-Step 节点按 ComfyUI 安装目录的 models/TTS 查找，"
                    "请把共享模型目录映射到该目录并重启 ComfyUI;"
                    "仅下载到 HuggingFace cache 或 extra_model_paths.yaml 的其他目录不够"
                )
            if ("hostbuf_file_reader_read failed" in exception_message
                    or "HostBuffer.read_file_slice failed" in exception_message):
                parts.append(
                    "hint=MiniMax-H3 int8 权重在 ComfyUI async-offload/prefetch 读取失败;"
                    "停止重试，先核对 minimax_h3_ref2va_pruned_int8_convrot.safetensors 的 SHA256/"
                    "实际读取路径并更新 ComfyUI 与 comfy-aimdo；64G 主机先用 "
                    "--disable-pinned-memory --disable-async-offload 作一次诊断重试，"
                    "并确认宿主机 RAM/VRAM 没有被其他任务占用"
                )
        if parts:
            return ", ".join(parts)
        return json.dumps(message, ensure_ascii=False)[:1200]
    return "ComfyUI history 未提供 execution_error 详情"


def _comfy_queue_contains(queue: dict, prompt_id: str) -> bool:
    """Whether a prompt is still listed by ComfyUI as pending or running."""
    for name in ("queue_pending", "queue_running"):
        for item in queue.get(name) or []:
            # Queue entries are positional lists in current ComfyUI, but preserve
            # compatibility with custom queue serializers.
            if prompt_id in json.dumps(item, ensure_ascii=False):
                return True
    return False


_CLOUD_JOB_RUNNING = object()  # _comfy_cloud_job 哨兵:任务仍在排队/执行中


def _comfy_cloud_job(base: str, pid: str, headers: dict | None):
    """Comfy Cloud 任务状态:GET /jobs/{prompt_id},归一成本地 /history 条目结构。

    返回值:None = 云端尚无该任务记录(HTTP 404,刚提交尚未入库);
    _CLOUD_JOB_RUNNING = pending/in_progress;否则为 {"status": {...}, "outputs": {...}},
    status_str 取 success/error 与本地 history 对齐,execution_error 塞进 messages 供
    _comfy_execution_error 复用。真机返回体(2026-08 实测):
    {id, status: pending|in_progress|completed|failed|cancelled, outputs?: {node: {images|...}},
     execution_error?: {node_id, node_type, exception_type, exception_message, traceback},
     execution_status: null(与开源版不同,不能依赖), outputs_count, ...}
    """
    try:
        job = _get_json(f"{base}/jobs/{pid}", headers)
    except RuntimeError as exc:
        if str(exc).startswith("HTTP 404 "):
            return None
        raise
    state = str(job.get("status") or "").lower()
    if state in ("pending", "in_progress", "queued", "running"):
        return _CLOUD_JOB_RUNNING
    messages = []
    err = job.get("execution_error")
    if isinstance(err, dict) and err:
        messages.append(["execution_error", err])
    elif state != "completed":
        messages.append(["execution_error", {
            "exception_type": state or "unknown",
            "exception_message": ("任务在 Comfy Cloud 被取消" if state == "cancelled"
                                  else f"Comfy Cloud 任务状态 {state or '(空)'} 且未附 execution_error")}])
    ok = state == "completed"
    return {
        "status": {"status_str": "success" if ok else "error",
                   "completed": ok, "messages": messages},
        "outputs": job.get("outputs") or {},
    }


def _comfy_run(base: str, workflow: dict, output: str, want_video: bool,
               headers: dict | None = None, prompt_id: str | None = None,
               on_submit=None, on_status=None, should_stop=None) -> str:
    """提交工作流,轮询完成,下载首个产物到 output。

    want_video=True 优先选视频扩展名;want_video=False 时若 output 是音频扩展名
    则优先选音频产物,否则按图片处理(兼容旧调用)。
    """
    audio_exts = (".mp3", ".wav", ".flac", ".ogg", ".opus", ".m4a")
    video_exts = (".mp4", ".webm", ".gif", ".webp")
    want_audio = (not want_video) and Path(output).suffix.lower() in audio_exts
    pid = str(prompt_id or "").strip()
    if not pid:
        try:
            resp = _post_json(base + "/prompt",
                              {"prompt": workflow, "client_id": uuid.uuid4().hex}, headers)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(f"ComfyUI 服务不可达，未能提交任务:{base}") from exc
        pid = str(resp.get("prompt_id") or "").strip()
        if not pid:
            raise RuntimeError(f"ComfyUI 提交失败:{json.dumps(resp)[:400]}")
        if on_submit:
            on_submit(pid)
    deadline = time.time() + COMFY_TIMEOUT
    queue_missing_since = None
    seen_in_queue = False
    is_cloud = base.rstrip("/") == COMFY_CLOUD_URL
    while time.time() < deadline:
        if should_stop and should_stop():
            try:
                _post_json(f"{base}/interrupt", {}, headers)
            except Exception as exc:  # noqa: BLE001
                print(f"[genmedia] ComfyUI 中断请求失败(忽略):{str(exc)[:200]}", file=sys.stderr)
            raise RuntimeError("ComfyUI 任务已取消")
        time.sleep(2)
        try:
            if is_cloud:
                # Comfy Cloud 无 /history,状态在 /jobs/{prompt_id}
                hist = _comfy_cloud_job(base, pid, headers)
                if hist is _CLOUD_JOB_RUNNING:
                    seen_in_queue = True
                    queue_missing_since = None
                    continue
            else:
                hist = _get_json(f"{base}/history/{pid}", headers).get(pid)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise RuntimeError(
                f"ComfyUI 服务不可达，任务可能因服务重启或崩溃而中断(prompt_id={pid})"
            ) from exc
        if not hist:
            try:
                queue = _get_json(f"{base}/queue", headers)
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise RuntimeError(
                    f"ComfyUI 服务不可达，任务可能因服务重启或崩溃而中断(prompt_id={pid})"
                ) from exc
            if _comfy_queue_contains(queue, pid):
                seen_in_queue = True
                queue_missing_since = None
                if on_status:
                    on_status("running")
                continue
            if queue_missing_since is None:
                queue_missing_since = time.time()
            grace = (COMFY_QUEUE_DISAPPEAR_GRACE if seen_in_queue
                     else COMFY_QUEUE_SUBMIT_GRACE)
            if time.time() - queue_missing_since >= grace:
                state = ("执行中的任务已从队列消失" if seen_in_queue
                         else "已提交任务未出现在队列")
                raise RuntimeError(
                    f"ComfyUI {state}且未写入 history；服务可能已重启、任务被取消，"
                    f"或队列异常丢失(prompt_id={pid})"
                )
            continue
        status = hist.get("status") or {}
        if status.get("status_str") == "error":
            if on_status:
                on_status("failed")
            raise RuntimeError(f"ComfyUI 执行出错:{_comfy_execution_error(status)}")
        if on_status:
            on_status("running")
        outputs = hist.get("outputs") or {}
        files = []
        for node_out in outputs.values():
            # 收集全部已知媒体键,之后按目标扩展名排序。部分自定义音频节点会把
            # 产物放在 images/preview 键,只按键名判断会漏掉或拿错文件。
            for key in ("images", "gifs", "video", "videos", "audio", "audios"):
                files += node_out.get(key) or []
        if files:
            def _rank(f):
                name = f.get("filename", "").lower()
                if want_audio:
                    return 0 if name.endswith(audio_exts) else 1
                if want_video:
                    return 0 if name.endswith(video_exts) else 1
                return 0 if name.endswith((".png", ".jpg", ".jpeg", ".webp")) else 1
            pick = sorted(files, key=_rank)[0]
            q = urllib.parse.urlencode({"filename": pick["filename"],
                                        "subfolder": pick.get("subfolder", ""),
                                        "type": pick.get("type", "output")})
            # Comfy Cloud 的 /view 返回 302 → 签名 URL,urllib 自动跟随
            if on_status:
                on_status("downloading")
            return _save(_request(f"{base}/view?{q}", headers=headers, timeout=300), output)
        if status.get("completed"):
            need = ("SaveAudio/SaveAudioMP3" if want_audio
                    else "SaveVideo" if want_video else "SaveImage/SaveVideo")
            raise RuntimeError(f"ComfyUI 已完成但无文件产物(工作流缺 {need} 节点?)")
    raise RuntimeError(f"ComfyUI 超时({COMFY_TIMEOUT}s)")


def _comfy_fill_workflow(text: str, tokens: dict) -> dict:
    """工作流 JSON 文本的 {{TOKEN}} 占位符替换;残留占位符视为缺少输入。"""
    try:
        workflow = json.loads(text)
    except json.JSONDecodeError:
        # Backward compatibility for templates with unquoted numeric placeholders.
        workflow = None
    if workflow is not None:
        def replace_tokens(value):
            if isinstance(value, dict):
                return {k: replace_tokens(v) for k, v in value.items()}
            if isinstance(value, list):
                return [replace_tokens(v) for v in value]
            if not isinstance(value, str):
                return value
            for k, v in tokens.items():
                marker = "{{%s}}" % k
                if value == marker:
                    return v
                if marker in value:
                    value = value.replace(marker, str(v))
            return value

        workflow = replace_tokens(workflow)
        missing = sorted(set(re.findall(r"\{\{([A-Z][A-Z0-9_]*)\}\}",
                                              json.dumps(workflow))))
        if missing:
            raise RuntimeError(f"ComfyUI 工作流缺少输入:{', '.join(missing)}")
        return workflow
    for k, v in tokens.items():
        if isinstance(v, str):
            text = text.replace("{{%s}}" % k, json.dumps(v)[1:-1])  # 转义后嵌入字符串位
        else:
            text = text.replace("{{%s}}" % k, str(v))
    missing = sorted(set(re.findall(r"\{\{([A-Z][A-Z0-9_]*)\}\}", text)))
    if missing:
        raise RuntimeError(f"ComfyUI 工作流缺少输入:{', '.join(missing)}")
    return json.loads(text)


def _comfy_workflow(cfg, tokens: dict, kind: str) -> dict:
    """加载配置的工作流模板并做占位符替换;图像无模板时用内置 txt2img。

    RunningHub 运行方式改用云端工作流(rh_workflow_id 经 getJsonApiFormat 拉取,
    本地缓存),占位符约定与本地模板完全一致。
    """
    if _comfy_is_rh(cfg):
        return _comfy_fill_workflow(_rh_workflow_text(cfg), tokens)
    wf_path = (cfg.get("workflow") or "").strip()
    if wf_path:
        p = _resolve_comfy_workflow_path(wf_path)
        if not p.is_file():
            raise RuntimeError(f"配置的 ComfyUI 工作流不存在: {wf_path}")
        return _comfy_fill_workflow(p.read_text(), tokens)
    if kind == "video":
        raise RuntimeError("ComfyUI 视频生成必须在「🎨 生成模型」页配置工作流 JSON(API 格式)")
    if kind in ("music", "tts"):
        raise RuntimeError(f"ComfyUI {kind} 必须在「🎨 生成模型」页配置工作流 JSON"
                           f"(推荐 comfy/{'ace-step-v1-music' if kind=='music' else 'indextts2-tts'}-api.json)")
    ckpt = (cfg.get("checkpoint") or "").strip()
    if not ckpt:
        raise RuntimeError("ComfyUI 未配置 checkpoint(「🎨 生成模型」页测试连接后选择)")
    return {
        "3": {"class_type": "KSampler", "inputs": {
            "cfg": 7, "denoise": 1, "sampler_name": "euler", "scheduler": "normal",
            "steps": 25, "seed": tokens["SEED"], "model": ["4", 0],
            "positive": ["6", 0], "negative": ["7", 0], "latent_image": ["5", 0]}},
        "4": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": ckpt}},
        "5": {"class_type": "EmptyLatentImage", "inputs": {
            "batch_size": 1, "width": tokens["WIDTH"], "height": tokens["HEIGHT"]}},
        "6": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["4", 1], "text": tokens["PROMPT"]}},
        "7": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["4", 1], "text": tokens["NEGATIVE"]}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["3", 0], "vae": ["4", 2]}},
        "9": {"class_type": "SaveImage", "inputs": {"filename_prefix": "genmedia", "images": ["8", 0]}},
    }


IMAGE_SAMPLER_CLASSES = ("KSampler", "KSamplerAdvanced", "SamplerCustom", "SamplerCustomAdvanced")


def _image_primary_sampler(workflow: dict) -> dict:
    """定位工作流的主采样器:不(传递地)依赖其他采样器产物的那一个(图像/音乐共用)。

    云端模板常带二段式精修/放大链(第二个采样器拿第一段产物当参考),画面内容
    由主采样器的 conditioning 决定,prompt/negative/seed 直绑只认主采样器,
    精修链的增强提示词保持模板原值。
    """
    samplers = {nid: node for nid, node in workflow.items()
                if isinstance(node, dict) and node.get("class_type") in IMAGE_SAMPLER_CLASSES}

    def reaches_other_sampler(start: str) -> bool:
        seen, stack = {start}, [start]
        while stack:
            node = workflow.get(stack.pop())
            if not isinstance(node, dict):
                continue
            for value in (node.get("inputs") or {}).values():
                if not _node_link(value) or str(value[0]) in seen:
                    continue
                up = str(value[0])
                seen.add(up)
                if up in samplers:
                    return True
                stack.append(up)
        return False

    primary = [nid for nid in samplers if not reaches_other_sampler(nid)]
    if len(primary) != 1:
        raise RuntimeError(
            f"RunningHub 工作流无法定位唯一主采样器(KSampler 系候选 {len(primary)} 个),"
            "无法直绑本次参数;请精简模板或改用 {{PROMPT}} 等占位符")
    return samplers[primary[0]]


def _image_cond_text_slot(workflow: dict, sampler: dict, side: str,
                          text_keys: tuple = ("text", "prompt")):
    """顺主采样器 positive/negative conditioning 连线找文本编码节点。

    返回 (节点 inputs, 文本键, 节点id);途经单输入 conditioning 透传节点
    (FluxGuidance/ReferenceLatent 等)继续下探。ConditioningZeroOut 表示该侧
    文本被零化(模板不用这侧文本),返回 None 由调用方定性。
    音乐分支传 text_keys=("tags",...) 复用同一走线(ACE 风格位叫 tags)。
    """
    inputs = sampler.get("inputs") or {}
    link = inputs.get(side)
    if link is None and _node_link(inputs.get("guider")):
        # SamplerCustomAdvanced:conditioning 藏在 guider 节点
        # (CFGGuider 有 positive/negative,BasicGuider 只有 conditioning=正面)
        guider = (workflow.get(str(inputs["guider"][0])) or {}).get("inputs") or {}
        link = guider.get(side)
        if link is None and side == "positive":
            link = guider.get("conditioning")
    for _ in range(24):
        if not _node_link(link):
            return None
        nid = str(link[0])
        node = workflow.get(nid)
        if not isinstance(node, dict) or node.get("class_type") == "ConditioningZeroOut":
            return None
        node_inputs = node.setdefault("inputs", {})
        for text_key in text_keys:
            value = node_inputs.get(text_key)
            if isinstance(value, str) or _node_link(value):
                return node_inputs, text_key, nid
        link = node_inputs.get("conditioning")
    return None


def _rh_resolve_text_slot(workflow: dict, node_inputs: dict, text_key: str):
    """把编码节点的文本位解析为实际写入位置 (容器 inputs, 键)。

    字面值位就地覆写;连线则改写上游文本 primitive(value/text/string 值位,
    与 H3 同款);上游不可识别(如图像反推、字符串拼装节点)时退回编码节点断链
    覆写字面值——text/prompt 位本身就是标准文本位,断开的上游分支不再进执行图。
    """
    value = node_inputs.get(text_key)
    if _node_link(value):
        linked = (workflow.get(str(value[0])) or {}).setdefault("inputs", {})
        for key in ("value", "text", "string", "prompt"):
            if isinstance(linked.get(key), str):
                return linked, key
    return node_inputs, text_key


def _apply_rh_image_seed(workflow: dict, sampler: dict, seed) -> None:
    """种子直绑:采样器种子字面值位、种子位连线的上游种子节点(Seed (rgthree) 一类),
    或经 noise 连线的 RandomNoise 类节点。
    定位不到只如实提醒不报错——种子不注入只影响重跑变化,不产生错误内容。"""
    inputs = sampler.setdefault("inputs", {})
    candidates = [(inputs, ("seed", "noise_seed"))]
    for key in ("seed", "noise_seed", "noise"):
        if _node_link(inputs.get(key)):
            upstream = (workflow.get(str(inputs[key][0])) or {}).setdefault("inputs", {})
            candidates.append((upstream, ("noise_seed", "seed", "value")))
    for container, keys in candidates:
        for key in keys:
            value = container.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                container[key] = seed
                return
    print("[genmedia] RunningHub 工作流未定位到采样器种子位,seed 未注入(按模板内种子生成)",
          file=sys.stderr)


# image2 / image_2(EditPlus 一类),以及 Autogrow 可扩展槽位导出的 images.image_2(TextEncodeQwenImage21)
_RH_IMAGE_SLOT_RE = re.compile(r"^(?:images\.)?image_?(\d+)$")


def _rh_image_load_order(workflow: dict) -> list[str]:
    """图生图模板的 LoadImage 节点按「第几张参考图」排序。

    顺下游连线找最小的 imageN 输入位(TextEncodeQwenImageEditPlus 的 image1/2/3 一类,
    途经缩放等透传节点继续下探)定序;没有编号位的按节点 id 数值序垫后。"""
    consumers: dict[str, list[tuple[str, str]]] = {}
    for nid, node in workflow.items():
        if not isinstance(node, dict):
            continue
        for key, value in (node.get("inputs") or {}).items():
            if _node_link(value):
                consumers.setdefault(str(value[0]), []).append((nid, key))

    def slot_of(load_id: str) -> int:
        best, seen, stack = 10 ** 6, {load_id}, [load_id]
        while stack:
            for nid, key in consumers.get(stack.pop(), []):
                m = _RH_IMAGE_SLOT_RE.match(key)
                if m:
                    best = min(best, int(m.group(1)))
                if nid not in seen:
                    seen.add(nid)
                    stack.append(nid)
        return best

    loads = [nid for nid, node in workflow.items()
             if isinstance(node, dict) and node.get("class_type") == "LoadImage"]
    return sorted(loads, key=lambda nid: (slot_of(nid), int(nid) if nid.isdigit() else 10 ** 9, nid))


def _rh_bypass_reference_chain(workflow: dict, load_id: str) -> bool:
    """FLUX.2 式参考链(LoadImage → 缩放 → VAEEncode → ReferenceLatent 串联)的整条摘除:
    顺 load_id 单线下探到 ReferenceLatent 的 latent 位,把该 ReferenceLatent 的下游改接它的
    conditioning 上游(等同界面 Bypass),再删掉沿途节点。沿途节点另有旁支消费者时不动、返回 False。"""
    chain, cur = [load_id], load_id
    for _ in range(8):
        users = [(cid, key) for cid, node in workflow.items() if isinstance(node, dict)
                 for key, value in (node.get("inputs") or {}).items()
                 if _node_link(value) and str(value[0]) == cur]
        if len(users) != 1:
            return False
        cid, key = users[0]
        node = workflow[cid]
        if node.get("class_type") == "ReferenceLatent":
            upstream = (node.get("inputs") or {}).get("conditioning")
            if key != "latent" or not _node_link(upstream):
                return False
            for other in workflow.values():
                inputs = other.get("inputs") if isinstance(other, dict) else None
                for k, value in list((inputs or {}).items()):
                    if _node_link(value) and str(value[0]) == cid:
                        inputs[k] = list(upstream)
            for nid in chain + [cid]:
                workflow.pop(nid, None)
            return True
        chain.append(cid)
        cur = cid
    return False


def _apply_rh_image_reference(workflow: dict, file_names: list[str] | str) -> None:
    """把已上传的 --ref 按顺序绑进图生图模板的 LoadImage 输入图节点(第 N 张 → 第 N 个,
    顺序见 _rh_image_load_order)。

    模板 LoadImage 多于本次参考图时,多出的节点连同它接的可选图位(image2/image3…)一并摘掉——
    留着会把作者演示图静默混入生产请求;走 ReferenceLatent 串联链的(FLUX.2)整条旁路摘除;
    多出的节点接在其它必需输入位上则提交前报错不发请求。"""
    names = [file_names] if isinstance(file_names, str) else list(file_names)
    order = _rh_image_load_order(workflow)
    if not order:
        raise RuntimeError("图生图工作流没有 LoadImage 输入图节点,无法定位 --ref 绑定位;"
                           "请改选图生图模板或改用 {{FIRST_FRAME}} 占位符")
    if len(names) > len(order):
        raise RuntimeError(f"图生图工作流只有 {len(order)} 个 LoadImage 输入图节点,"
                           f"收到 {len(names)} 张 --ref;请减少参考图或改用支持更多输入图的模板")
    for nid, name in zip(order, names):
        workflow[nid].setdefault("inputs", {})["image"] = name
    for nid in order[len(names):]:
        if _rh_bypass_reference_chain(workflow, nid):
            continue
        for cid, node in workflow.items():
            if not isinstance(node, dict):
                continue
            inputs = node.get("inputs") or {}
            for key in [k for k, v in inputs.items() if _node_link(v) and str(v[0]) == nid]:
                m = _RH_IMAGE_SLOT_RE.match(key)
                if not m or int(m.group(1)) < 2:
                    raise RuntimeError(
                        f"图生图工作流第 {order.index(nid) + 1} 个 LoadImage(节点 {nid})"
                        f"接在节点 {cid} 的必需输入 {key} 上,本次只有 {len(names)} 张 --ref,"
                        "摘不掉会混入作者演示图;请补足参考图或把多出的输入图只接可选图位(image2/image3)")
                inputs.pop(key)
        workflow.pop(nid)


# 云端模板直绑宽高时初始 latent 的像素上限:平台出图规格 2560x1440(3.7 MP)远超多数模型
# (Qwen-Image / Ideogram 4 等)的原生生成分辨率,latent 按宽高比压到此上限内、取 16 的倍数,
# 目标尺寸交给模板末端的 ImageScale 放大节点。
RH_IMAGE_LATENT_MAX_PIXELS = 1_600_000


def _rh_size_carrier(workflow: dict, node: dict | None) -> dict | None:
    """latent 由条件节点自产(MiniMaxH3ImageConditioning 一类)时,找它的「画幅载体」:
    节点 width/height 同连一个取尺寸节点(GetImageSize),顺其 image 连线上溯
    (途经 ImageScaleToTotalPixels 等缩放节点)到 EmptyImage。找不到返回 None。"""
    inputs = (node or {}).get("inputs") or {}
    w_link, h_link = inputs.get("width"), inputs.get("height")
    if not (_node_link(w_link) and _node_link(h_link)) or str(w_link[0]) != str(h_link[0]):
        return None
    cur = workflow.get(str(w_link[0]))
    for _ in range(6):
        if not isinstance(cur, dict):
            return None
        if cur.get("class_type") == "EmptyImage":
            return cur
        link = (cur.get("inputs") or {}).get("image")
        if not _node_link(link):
            return None
        cur = workflow.get(str(link[0]))
    return None


def _apply_rh_image_size(workflow: dict, sampler: dict, width: int, height: int) -> bool:
    """宽高直绑:主采样器 latent_image 连的空 latent 节点(Empty*Latent*)的 width/height
    (字面值或上游 Int primitive——与 scheduler 共用同一 primitive 时一并生效),
    再把直连 Save 节点的唯一 ImageScale 绑到本次请求尺寸。latent 来自输入图(VAEEncode,
    原图重绘模板)时生成尺寸随输入图、只绑末端 ImageScale。latent 由条件节点自产、其宽高取自
    EmptyImage 画幅载体的模板(MiniMax-H3-Image),把载体绑成请求宽高,生成像素数仍由模板内的
    ImageScaleToTotalPixels 决定(不套 1.6 MP 上限)。都定位不到返回 False 由调用方提醒。"""
    link = (sampler.get("inputs") or {}).get("latent_image")
    latent = workflow.get(str(link[0])) if _node_link(link) else None
    cls = str((latent or {}).get("class_type") or "")
    generated = ""
    if cls.startswith("Empty") and "Latent" in cls:
        scale = min(1.0, (RH_IMAGE_LATENT_MAX_PIXELS / float(width * height)) ** 0.5)
        gen_w, gen_h = (max(256, int(round(v * scale / 16)) * 16) for v in (width, height))
        probe = json.loads(json.dumps(workflow))      # 两项都绑得上才落笔,不留半绑状态
        probe_inputs = probe[str(link[0])]["inputs"]
        if _rh_bind_number(probe, probe_inputs, "width", gen_w) \
                and _rh_bind_number(probe, probe_inputs, "height", gen_h):
            inputs = latent.setdefault("inputs", {})
            _rh_bind_number(workflow, inputs, "width", gen_w)
            _rh_bind_number(workflow, inputs, "height", gen_h)
            generated = f"{gen_w}x{gen_h}"
    carried = False
    if not generated:
        carrier = _rh_size_carrier(workflow, latent)
        if carrier is not None:
            probe = json.loads(json.dumps(carrier.get("inputs") or {}))
            if all(_rh_bind_number({}, probe, key, 1) for key in ("width", "height")):
                inputs = carrier.setdefault("inputs", {})
                inputs["width"], inputs["height"] = width, height
                carried = True
    savers = [node for node in workflow.values() if isinstance(node, dict)
              and "save" in str(node.get("class_type") or "").lower()]
    feeding = {str(value[0]) for node in savers
               for value in (node.get("inputs") or {}).values() if _node_link(value)}
    resizers = [workflow[nid] for nid in feeding
                if (workflow.get(nid) or {}).get("class_type") == "ImageScale"]
    resized = len(resizers) == 1 and all(
        _rh_bind_number(workflow, resizers[0].setdefault("inputs", {}), key, value)
        for key, value in (("width", width), ("height", height)))
    if not generated and not resized and not carried:
        return False
    head = f"按本次宽高比直绑 latent {generated}" if generated else \
        (f"按本次宽高比直绑画幅载体 EmptyImage {width}x{height}(生成像素数由模板缩放节点决定)"
         if carried else "生成尺寸随模板/输入图")
    tail = f",末端 ImageScale 放大到 {width}x{height}" if resized else \
        ("" if carried or generated == f"{width}x{height}"
         else f";模板无可绑的末端 ImageScale,成图即 {generated}")
    print(f"[genmedia] RunningHub 图像工作流{head}{tail}", file=sys.stderr)
    return True


def _apply_rh_image_bindings(raw: str, workflow: dict, prompt: str, negative: str,
                             ref_names: list[str] | None, seed,
                             width: int | None = None, height: int | None = None) -> None:
    """RunningHub 图像云工作流的无占位符直绑兜底(与视频 H3 同款语义)。

    云端工作区导出件常无 {{TOKEN}} 占位符而是作者演示字面值,占位符替换空转,
    演示提示词/演示图会静默混入生产请求;对缺对应占位符的模板顺主采样器连线
    直接绑定本次参数,prompt/ref 定位不到一律提交前报错不发请求不计费。
    带占位符的模板逐项跳过兜底,行为不变。
    """
    sampler_cache = []

    def sampler() -> dict:
        if not sampler_cache:
            sampler_cache.append(_image_primary_sampler(workflow))
        return sampler_cache[0]

    prompt_target = None
    if "{{PROMPT}}" not in raw:
        slot = _image_cond_text_slot(workflow, sampler(), "positive")
        if slot is None:
            raise RuntimeError(
                "RunningHub 图像工作流顺 positive 连线未找到可写文本位(text/prompt),"
                "无法注入本次提示词;请把模板提示词改接文本节点或改用 {{PROMPT}} 占位符")
        container, key = _rh_resolve_text_slot(workflow, slot[0], slot[1])
        container[key] = prompt
        prompt_target = (id(container), key)
    if negative and "{{NEGATIVE}}" not in raw:
        slot = _image_cond_text_slot(workflow, sampler(), "negative")
        target = None if slot is None else _rh_resolve_text_slot(workflow, slot[0], slot[1])
        if target is None or (id(target[0]), target[1]) == prompt_target:
            # 模板无独立负面文本位(ConditioningZeroOut / 负面与正面同位):自动并入正面提示词,
            # 与负面模式「并入正面提示词」(append_exclusions)同一写法;正面文本位也定位不到才报错
            positive = _image_cond_text_slot(workflow, sampler(), "positive")
            container, key = (None, None) if positive is None \
                else _rh_resolve_text_slot(workflow, positive[0], positive[1])
            if container is None or not isinstance(container.get(key), str):
                raise RuntimeError(
                    "当前 RunningHub 图像工作流无独立负面文本位,也未定位到可追加的正面文本位,"
                    "--negative 无法注入;请改用带 {{NEGATIVE}} 占位符的模板")
            container[key] = f"{container[key]}\nExclude from the image: {negative}"
            print("[genmedia] RunningHub 图像工作流无独立负面文本位,--negative 已自动并入正面提示词"
                  "(Exclude from the image: …)", file=sys.stderr)
        else:
            target[0][target[1]] = negative
    if seed is not None and "{{SEED}}" not in raw:
        _apply_rh_image_seed(workflow, sampler(), seed)
    if "{{WIDTH}}" not in raw and "{{HEIGHT}}" not in raw:
        if not (width and height and _apply_rh_image_size(workflow, sampler(), int(width), int(height))):
            print("[genmedia] RunningHub 图像工作流无分辨率占位符且未定位到可绑的空 latent 宽高位,"
                  "--aspect/--size 不进云端,按模板内分辨率节点出图", file=sys.stderr)
    if ref_names:
        if "{{FIRST_FRAME}}" not in raw:
            _apply_rh_image_reference(workflow, ref_names)
        elif len(ref_names) > 1:
            raise RuntimeError("RunningHub 图生图工作流用 {{FIRST_FRAME}} 占位符只接一张输入图,"
                               f"收到 {len(ref_names)} 张 --ref;多张参考图请用不带该占位符的多 LoadImage 模板")
        return
    # 无 --ref:文生图模板残留被引用的 LoadImage 会把作者演示图静默混入
    # (H3 残留素材同款纪律);未被引用的孤儿节点不进执行图,不拦
    referenced = {str(value[0]) for node in workflow.values() if isinstance(node, dict)
                  for value in (node.get("inputs") or {}).values() if _node_link(value)}
    if any(isinstance(node, dict) and node.get("class_type") == "LoadImage"
           and nid in referenced for nid, node in workflow.items()):
        raise RuntimeError(
            "RunningHub 文生图工作流含在用的 LoadImage 输入图节点,作者演示图会混入生产请求;"
            "该模板请配置为图生图工作流搭配 --ref 使用,或改选纯文生图模板")


def _rh_bind_number(workflow: dict, inputs: dict, key: str, value) -> bool:
    """数值位直绑:字面值就地覆写;连线则改写上游数值 primitive 的 value 位。"""
    slot = inputs.get(key)
    if isinstance(slot, (int, float)) and not isinstance(slot, bool):
        inputs[key] = value
        return True
    if _node_link(slot):
        linked = (workflow.get(str(slot[0])) or {}).setdefault("inputs", {})
        if isinstance(linked.get("value"), (int, float)) \
                and not isinstance(linked.get("value"), bool):
            linked["value"] = value
            return True
    return False


def _apply_rh_music_bindings(raw: str, workflow: dict, prompt: str, lyrics: str,
                             duration: float, seed, lyrics_configured: bool) -> None:
    """RunningHub 音乐云工作流的无占位符直绑兜底(与图像分支同款语义)。

    风格提示词绑主采样器 positive 连线上的音频文本编码节点(ACE 系的 tags 位、
    MiniMax Music 3 的 caption 位,兜底 text/prompt),歌词绑同节点 lyrics 位(模板演示歌词不得混入,未配歌词
    时按 [Instrumental] 覆写);时长绑编码节点 duration 位与各节点 seconds 位
    (ACE 两处常同连一个 Float primitive);prompt/时长定位不到提交前报错
    不发请求不计费。带占位符模板逐项跳过,兜底幂等。
    """
    cache: dict = {}

    def encode_slot():
        if "slot" not in cache:
            cache["sampler"] = _image_primary_sampler(workflow)
            cache["slot"] = _image_cond_text_slot(
                workflow, cache["sampler"], "positive", ("tags", "caption", "text", "prompt"))
        return cache["slot"]

    def encode_slot_soft():
        # prompt 之外的项缺位时,锚点定位失败不该硬报错(由各项自行定性)
        try:
            return encode_slot()
        except RuntimeError:
            return None

    if "{{PROMPT}}" not in raw:
        slot = encode_slot()
        if slot is None:
            raise RuntimeError(
                "RunningHub 音乐工作流顺 positive 连线未找到风格文本位(tags/caption/text/prompt),"
                "无法注入本次风格提示词;请把模板改接文本节点或改用 {{PROMPT}} 占位符")
        container, key = _rh_resolve_text_slot(workflow, slot[0], slot[1])
        container[key] = prompt
    if "{{LYRICS}}" not in raw:
        slot = encode_slot_soft()
        value = slot[0].get("lyrics") if slot else None
        if isinstance(value, str) or _node_link(value):
            container, key = _rh_resolve_text_slot(workflow, slot[0], "lyrics")
            container[key] = lyrics
        elif lyrics_configured:
            raise RuntimeError(
                "RunningHub 音乐工作流未找到 lyrics 歌词位,配置的歌词无法注入;"
                "请改用带歌词输入的 ACE 工作流或 {{LYRICS}} 占位符")
    if "{{DURATION}}" not in raw:
        # 编码节点 duration 与 latent seconds 常同连一个 Float primitive,分别尝试即可
        slot = encode_slot_soft()
        bound = False
        for key in ("duration", "max_duration"):  # MiniMax Music 3 编码节点叫 max_duration
            bound = (bool(slot) and _rh_bind_number(workflow, slot[0], key, duration)) or bound
        for node in workflow.values():
            if isinstance(node, dict) and "seconds" in (node.get("inputs") or {}):
                bound = _rh_bind_number(workflow, node["inputs"], "seconds", duration) or bound
        if not bound:
            raise RuntimeError(
                "RunningHub 音乐工作流未定位到时长位(duration/max_duration/seconds 数值或其上游 primitive),"
                "无法注入时长,模板默认时长会照单计费;请改模板或用 {{DURATION}} 占位符")
    if seed is not None and "{{SEED}}" not in raw:
        slot = encode_slot_soft()
        if cache.get("sampler") is None:
            print("[genmedia] RunningHub 工作流未定位到采样器种子位,seed 未注入(按模板内种子生成)",
                  file=sys.stderr)
        else:
            _apply_rh_image_seed(workflow, cache["sampler"], seed)
            if slot:  # ACE 编码节点自带音频码生成种子,一并绑定保证重跑有变化
                _rh_bind_number(workflow, slot[0], "seed", seed)


# TTS 生成节点的台词输入位名:多数节点叫 text,Qwen3-TTS 克隆节点(FB_Qwen3TTSVoiceClone)叫 target_text
_RH_TTS_TEXT_KEYS = ("text", "target_text")


def _rh_tts_text_key(inputs: dict) -> str:
    return next((key for key in _RH_TTS_TEXT_KEYS
                 if isinstance(inputs.get(key), str) or _node_link(inputs.get(key))), "")


def _rh_tts_generate_node(workflow: dict) -> dict:
    """TTS 生成节点定位:从 SaveAudio*/PreviewAudio 落盘节点顺 audio/samples 连线
    上溯到第一个带台词输入位(text / target_text)的节点(TTS 工作流通常无采样器,主采样器锚点不适用)。"""
    sinks = sorted((node for node in workflow.values() if isinstance(node, dict)
                    and str(node.get("class_type") or "").startswith(("SaveAudio", "PreviewAudio"))),
                   key=lambda n: 0 if str(n.get("class_type")).startswith("SaveAudio") else 1)
    for sink in sinks:
        link = (sink.get("inputs") or {}).get("audio")
        for _ in range(16):
            if not _node_link(link):
                break
            node = workflow.get(str(link[0]))
            if not isinstance(node, dict):
                break
            inputs = node.setdefault("inputs", {})
            if _rh_tts_text_key(inputs):
                return node
            link = inputs.get("audio") or inputs.get("samples")
    raise RuntimeError(
        "RunningHub TTS 工作流未定位到带 text 输入的生成节点(从 SaveAudio 顺 audio 连线上溯),"
        "无法注入本次台词;请检查模板接线或改用 {{TEXT}} 占位符")


def _apply_rh_tts_bindings(raw: str, workflow: dict, text: str, ref_audio: str,
                           seed, speed) -> None:
    """RunningHub TTS 云工作流的无占位符直绑兜底(与图像分支同款语义)。

    台词绑生成节点 text 位(字面值/上游文本 primitive,演示台词不得混入);
    自动选择并上传的参考音色绑模板唯一 LoadAudio(0/多个提交前报错,防止
    静默用作者演示音色出声);seed 绑生成节点;speed 无对应输入位时如实
    stderr 记录。带占位符模板逐项跳过,兜底幂等。
    """
    cache: list = []

    def gen_node() -> dict:
        if not cache:
            cache.append(_rh_tts_generate_node(workflow))
        return cache[0]

    if "{{TEXT}}" not in raw and "{{PROMPT}}" not in raw:
        inputs = gen_node()["inputs"]
        container, key = _rh_resolve_text_slot(workflow, inputs, _rh_tts_text_key(inputs))
        container[key] = text
    if "{{REF_AUDIO}}" not in raw and "{{VOICE}}" not in raw:
        loads = [node for node in workflow.values()
                 if isinstance(node, dict) and node.get("class_type") == "LoadAudio"]
        if len(loads) != 1:
            raise RuntimeError(
                f"RunningHub TTS 工作流须恰好 1 个 LoadAudio 参考音频节点(找到 {len(loads)} 个),"
                "无法定位音色绑定位,已选参考音色进不去会静默用模板演示音色;"
                "请精简模板或改用 {{REF_AUDIO}} 占位符")
        loads[0].setdefault("inputs", {})["audio"] = ref_audio
    if seed is not None and "{{SEED}}" not in raw:
        if not _rh_bind_number(workflow, gen_node()["inputs"], "seed", seed):
            print("[genmedia] RunningHub TTS 工作流未定位到种子位,seed 未注入(按模板内种子出声)",
                  file=sys.stderr)
    if speed and float(speed) != 1.0 and "{{SPEED}}" not in raw:
        if not _rh_bind_number(workflow, gen_node()["inputs"], "speed", float(speed)):
            print("[genmedia] RunningHub TTS 工作流无 speed 输入位,--speed 未注入(按模板语速出声)",
                  file=sys.stderr)


# Voice Design 生成节点的输入位名:台词位(TTS-Audio-Suite 的 Voice Designer 叫 reference_text)与嗓音描述位
_RH_TTS_DESIGN_TEXT_KEYS = ("text", "target_text", "reference_text")
_RH_TTS_DESIGN_DESC_KEYS = ("instruct", "voice_instruction", "voice_description", "description")


def _apply_rh_tts_design_bindings(raw: str, workflow: dict, text: str, desc: str, seed) -> None:
    """RunningHub Voice Design 云工作流的无占位符直绑:台词绑生成节点台词位、嗓音文字描述绑
    instruct / voice_instruction 位、seed 绑生成节点。该模式不用参考音频——模板里在用的
    LoadAudio 会把作者演示音色混进来,提交前报错。定位不到台词/描述位一律提交前报错不发请求。"""
    sinks = sorted((node for node in workflow.values() if isinstance(node, dict)
                    and str(node.get("class_type") or "").startswith(("SaveAudio", "PreviewAudio"))),
                   key=lambda n: 0 if str(n.get("class_type")).startswith("SaveAudio") else 1)
    gen = None
    for sink in sinks:
        link = (sink.get("inputs") or {}).get("audio")
        for _ in range(16):
            if not _node_link(link):
                break
            node = workflow.get(str(link[0]))
            if not isinstance(node, dict):
                break
            inputs = node.setdefault("inputs", {})
            if any(isinstance(inputs.get(k), str) or _node_link(inputs.get(k))
                   for k in _RH_TTS_DESIGN_DESC_KEYS):
                gen = inputs
                break
            link = inputs.get("audio") or inputs.get("samples")
        if gen is not None:
            break
    if gen is None:
        raise RuntimeError(
            "RunningHub Voice Design 工作流未定位到带嗓音描述输入位(instruct / voice_instruction)的生成节点"
            "(从 SaveAudio 顺 audio 连线上溯);请检查模板或改用 {{VOICE_DESC}} 占位符")
    if "{{TEXT}}" not in raw and "{{PROMPT}}" not in raw:
        key = next((k for k in _RH_TTS_DESIGN_TEXT_KEYS
                    if isinstance(gen.get(k), str) or _node_link(gen.get(k))), "")
        if not key:
            raise RuntimeError("RunningHub Voice Design 工作流的生成节点没有台词输入位"
                               "(text / target_text / reference_text),无法注入本次文本")
        container, slot = _rh_resolve_text_slot(workflow, gen, key)
        container[slot] = text
    if "{{VOICE_DESC}}" not in raw:
        key = next(k for k in _RH_TTS_DESIGN_DESC_KEYS
                   if isinstance(gen.get(k), str) or _node_link(gen.get(k)))
        container, slot = _rh_resolve_text_slot(workflow, gen, key)
        container[slot] = desc
    referenced = {str(v[0]) for node in workflow.values() if isinstance(node, dict)
                  for v in (node.get("inputs") or {}).values() if _node_link(v)}
    if any(isinstance(node, dict) and node.get("class_type") == "LoadAudio" and nid in referenced
           for nid, node in workflow.items()):
        raise RuntimeError("RunningHub Voice Design 工作流含在用的 LoadAudio 参考音频节点,作者演示音色会混入;"
                           "该模板请配置为 Voice Clone 工作流,或改选纯描述出声的模板")
    if seed is not None and "{{SEED}}" not in raw:
        if not _rh_bind_number(workflow, gen, "seed", seed):
            print("[genmedia] RunningHub Voice Design 工作流未定位到种子位,seed 未注入", file=sys.stderr)


def _rh_image_ref_slots(workflow: dict) -> int:
    """RunningHub 图生图模板能当「参考图」收几张:LoadImage 个数;输入图经 VAEEncode 作主采样器
    初始 latent 的原图重绘(img2img)模板返回 0——那张图锁死构图,不是参考图。"""
    try:
        link = (_image_primary_sampler(workflow).get("inputs") or {}).get("latent_image")
    except RuntimeError:
        return 0
    seen: set[str] = set()
    stack = [str(link[0])] if _node_link(link) else []
    while stack:
        nid = stack.pop()
        node = workflow.get(nid)
        if nid in seen or not isinstance(node, dict):
            continue
        seen.add(nid)
        if node.get("class_type") == "LoadImage":
            return 0
        # 编号参考图位(images.image_N,MiniMaxH3ImageConditioning 一类「条件节点自产 latent」的模板)
        # 不算初始 latent 的来源:那些图是参考图,不锁构图
        stack.extend(str(v[0]) for k, v in (node.get("inputs") or {}).items()
                     if _node_link(v) and not _RH_IMAGE_SLOT_RE.match(k))
    return len(_rh_image_load_order(workflow))


def _comfy_local_ref_slots(cfg: dict) -> int:
    """本地 / Comfy Cloud 参考图工作流(ref_workflow)的 LoadImage 个数;未配置或读不到按 1(单图模板)。"""
    try:
        path = _resolve_comfy_workflow_path((cfg.get("ref_workflow") or "").strip())
        workflow = json.loads(path.read_text())
        return sum(1 for node in workflow.values()
                   if isinstance(node, dict) and node.get("class_type") == "LoadImage") or 1
    except Exception:  # noqa: BLE001
        return 1


def image_ref_capacity(cfg: dict) -> int | None:
    """生效图像渠道的「图生图」一次能收几张参考图;None = 渠道自身不设此限(各直连渠道),
    0 = 没配置可用的图生图(调用方应走纯文生图、不传参考图)。

    comfyui:RunningHub 运行方式且已选图生图工作流时,按模板 LoadImage 个数(原图重绘模板算 0);
    本地 / Comfy Cloud 的 ref_workflow 是多 LoadImage 参考链模板时同样按槽位数,单图 img2img 模板算 0。
    videoagents:图生图 profile(显式 --model 优先)的 input_images.max_items;未选或 profile 不收图算 0。
    取不到模板/详情(未登录、断网)按 0,只提醒不报错。"""
    provider = cfg.get("provider")
    try:
        if provider == "comfyui":
            ref_id = str(cfg.get("rh_ref_workflow_id") or "").strip()
            if not _comfy_is_rh(cfg):
                # 本地 / Comfy Cloud:多 LoadImage 参考链模板按槽位数;单图 img2img 模板仍算 0
                slots = _comfy_local_ref_slots(cfg)
                if slots < 2:
                    return 0
                path = _resolve_comfy_workflow_path((cfg.get("ref_workflow") or "").strip())
                return _rh_image_ref_slots(json.loads(path.read_text()))
            if not ref_id:
                return 0
            return _rh_image_ref_slots(json.loads(_rh_workflow_text({**cfg, "rh_workflow_id": ref_id})))
        if provider == "videoagents":
            code = str(cfg.get("model") or cfg.get("i2i") or "").strip()
            if not code:
                return 0
            schema = _videoagents_profile("image", code).get("token_schema") or {}
            mapping = (schema.get("files") or {}).get("input_images")
            return max(0, int((mapping or {}).get("max_items") or 0)) if isinstance(mapping, dict) else 0
    except Exception as error:  # noqa: BLE001
        print(f"[genmedia] {provider} 图生图参考图容量未取到,按不传参考图处理:{str(error)[:200]}", file=sys.stderr)
        return 0
    return None


# 单图像素面积上限(2026-10-06 火山 / BytePlus 两区逐个模型实测:请求 8192x8192 读拒收报文里的上限,拒收不计费):
#   Seedream 5.0 Pro            → "image area must be at most 4624220 pixels"
#   Seedream 5.0 / 5.0 Lite / 4.5 / 4.0 → "image size must be at most 16777216 pixels"(4096x4096)
#   Seedream 4.0-20260415(4.0 下线后的迁移目标,2026-10-23 火山实测)同 4096x4096,下限 921600
#   Seedream 5.0 Flash 两区账号都未开通、没实测:方舟教程写明 size 规则与 5.0 Pro 相同,按 Pro 取
#   Seedream 5.5(2026-11-26 接入)两区账号都未开通:官方教程 docs/ark/seedream-5-5 写明分辨率规则与 5.0 Pro / Flash
#   一致([1280x720, 2048x2048x1.1025]);火山 64x64 请求实测拒收报文「at least 921600 pixels」与之相符,上限未能实测
IMAGE_MAX_PIXELS_SEEDREAM_PRO = 4_624_220
IMAGE_MAX_PIXELS_4K = 4096 * 4096
_ARK_SEEDREAM_4K_RE = re.compile(r"seedream-(?:4-0|4-5|5-0(?:-lite)?)-(?:\d{6}|\d{8})$")
_ARK_SEEDREAM_PRO_SIZE = ("seedream-5-0-pro", "seedream-5-0-flash", "seedream-5-5")
_ARK_SEEDREAM_DOC_SIZE = ("seedream-5-0-flash", "seedream-5-5")   # 上限抄自文档、没实测的(image_size_limits basis=doc)


def image_max_pixels(cfg: dict) -> int | None:
    """生效图像渠道/模型单张出图的像素面积上限(「按所选模型的最高分辨率出图」用,如分镜背景图的九宫格整图);
    None = 上限未知或该渠道不按请求宽高出图(OpenRouter 只收比例 + 分辨率档、MiniMax 只收比例、ComfyUI 原生
    latent 另有上限等),调用方用自己的保守默认。没列进来的方舟模型(含自定义模型 ID)也按未知处理,不猜。
    Fal 的 GPT Image(上限 3840x2160)、FLUX.3(最高 4k 档)、Ideogram V4.5 也返回 None:九宫格是否按它们的
    最高分辨率出(费用、耗时都高)用户没定过,先用默认面积。"""
    provider = cfg.get("provider")
    model = str(cfg.get("model") or "").strip().lower()
    if provider in ("volcengine", "byteplus"):
        if any(k in model for k in _ARK_SEEDREAM_PRO_SIZE):
            return IMAGE_MAX_PIXELS_SEEDREAM_PRO
        if _ARK_SEEDREAM_4K_RE.search(model):
            return IMAGE_MAX_PIXELS_4K
        return None
    if provider == "fal":
        # seedream:Fal 文档口径 5.0 Lite / 4.5 总像素到 4096x4096,5.0 Pro / Flash 到 2048x2048;
        # banana:resolution 枚举最高 4K(_fal_image_body 按长边 > 2560 取 4K 档)
        if _fal_seedream_2k(model):
            return FAL_SEEDREAM_2K_AREA[1]
        if _fal_image_family(model) in ("seedream", "banana"):
            return IMAGE_MAX_PIXELS_4K
    return None


# ---------------- 画板(modules/image_canvas.py,2026-10-10):出图尺寸约束 + 保真超分 ----------------
# image_size_limits:生效图像渠道 / 模型按请求宽高出图时的尺寸约束。画板「放大」据此显示「该模型最大宽高」,编辑时把请求尺寸收进范围。
#   {"mode": "pixels", "max_pixels", "min_pixels", "multiple", "max_edge", "max_ratio", "basis"}  按具体宽高出图,给了面积 / 边长上限
#   {"mode": "tiers", "tiers": [...], "rule": "area" | "long_edge", "basis"}                    只收分辨率档,实际像素由模型定
#   {"mode": "unknown"}                                                                        上限未知(不猜)
# basis:measured = 逐个模型实测过(火山 / BytePlus,见 image_max_pixels);doc = 抄自渠道参数表,没实测。
IMAGE_TIER_LONG_EDGE = {"1K": 1280, "2K": 2560, "4K": 3840}     # 按长边分档的渠道(Fal Nano Banana)各档的请求长边
ARK_SEEDREAM5_MIN_PIXELS = 3_686_400


def image_size_limits(cfg: dict) -> dict:
    provider = cfg.get("provider")
    model = str(cfg.get("model") or "").strip()
    if provider in ("volcengine", "byteplus"):
        cap = image_max_pixels(cfg)
        # Seedream 5.x 出图下限 3,686,400 像素(2560x1440 当量;与故事板草图 sketch_size 同口径):小图编辑时请求按这个下限出,结果再对回底图尺寸
        lo = ARK_SEEDREAM5_MIN_PIXELS if "seedream-5" in model.lower() else 0
        basis = "doc" if any(k in model.lower() for k in _ARK_SEEDREAM_DOC_SIZE) else "measured"
        return {"mode": "pixels", "max_pixels": cap, "min_pixels": lo, "multiple": 2, "basis": basis} if cap else {"mode": "unknown"}
    if provider == "fal":
        family = _fal_image_family(model)
        if family == "seedream":
            lo, hi = FAL_SEEDREAM_2K_AREA if _fal_seedream_2k(model) else (0, IMAGE_MAX_PIXELS_4K)
            return {"mode": "pixels", "max_pixels": hi, "min_pixels": lo, "multiple": 2, "basis": "doc"}
        if family == "gpt":
            return {"mode": "pixels", "max_pixels": FAL_GPT_SIZE["area"][1], "min_pixels": FAL_GPT_SIZE["area"][0],
                    "multiple": FAL_GPT_SIZE["multiple"], "max_edge": FAL_GPT_SIZE["max_edge"],
                    "max_ratio": FAL_GPT_SIZE["max_ratio"], "basis": "doc"}
        if family == "ideogram":      # 画板总带原图作参考,走 /edit 端点的约束
            lim = FAL_IDEOGRAM46_SIZE if _fal_ideogram_v46(model) else FAL_IDEOGRAM_EDIT_SIZE
            return {"mode": "pixels", "max_pixels": lim["area"][1], "min_pixels": lim["area"][0], "multiple": lim["multiple"],
                    "max_ratio": lim["max_ratio"], **({"max_edge": lim["max_edge"]} if lim.get("max_edge") else {}), "basis": "doc"}
        if family == "banana":
            return {"mode": "tiers", "tiers": ["1K", "2K", "4K"], "rule": "long_edge", "basis": "doc"}
        if family == "flux3":
            return {"mode": "tiers", "tiers": list(FAL_FLUX3_TIERS), "rule": "area", "basis": "doc"}
        return {"mode": "unknown"}
    if provider == "openrouter":
        info = _openrouter_image_model_info(model)
        tiers = [t for t in ((((info or {}).get("supported_parameters") or {}).get("resolution") or {}).get("values") or [])
                 if _tier_side(t)]
        if tiers:
            return {"mode": "tiers", "tiers": sorted(tiers, key=_tier_side), "rule": "area", "basis": "doc"}
    return {"mode": "unknown"}


def image_max_size(limits: dict, width: int, height: int) -> tuple[int, int] | None:
    """按具体宽高出图的模型在这个画幅下的最大宽高(向下取到 multiple 的倍数);分档 / 未知的模型返回 None。"""
    if limits.get("mode") != "pixels" or not limits.get("max_pixels"):
        return None
    w, h = float(width), float(height)
    ratio = limits.get("max_ratio") or 0
    if ratio and max(w, h) / min(w, h) > ratio:
        return None                                        # 画幅超出该模型允许的长宽比:不给上限,由调用方提示
    scale = (limits["max_pixels"] / (w * h)) ** 0.5
    if limits.get("max_edge"):
        scale = min(scale, limits["max_edge"] / max(w, h))
    m = max(1, int(limits.get("multiple") or 1))
    return max(m, int(w * scale) // m * m), max(m, int(h * scale) // m * m)


def image_tier_size(limits: dict, tier: str, width: int, height: int) -> tuple[int, int]:
    """分档模型:要落进某一档,按当前画幅该请求多大的宽高(area 规则按该档名义面积,long_edge 规则按该档长边)。"""
    ratio = width / height
    if limits.get("rule") == "long_edge":
        long_edge = IMAGE_TIER_LONG_EDGE.get(str(tier).upper()) or int(_tier_side(tier) or 1024)
        w, h = (long_edge, long_edge / ratio) if ratio >= 1 else (long_edge * ratio, long_edge)
    else:
        side = _tier_side(tier) or 1024
        w, h = (side * side * ratio) ** 0.5, (side * side / ratio) ** 0.5
    return max(2, int(round(w / 2)) * 2), max(2, int(round(h / 2)) * 2)


def fit_image_request(limits: dict, width: int, height: int) -> tuple[int, int]:
    """把一个想要的宽高收进模型约束(只对 pixels 模式生效,其余原样;各渠道自己的请求体整形照常再走一遍)。"""
    if limits.get("mode") != "pixels" or not limits.get("max_pixels"):
        return int(width), int(height)
    return _fit_size(width, height, multiple=max(1, int(limits.get("multiple") or 1)),
                     area=(int(limits.get("min_pixels") or 0) or 1, int(limits["max_pixels"])),
                     max_edge=int(limits.get("max_edge") or 0), max_ratio=float(limits.get("max_ratio") or 0))


# 保真超分:不重画内容的专用超分模型,与「图像模型重绘放大」并列。local = 本机 Lanczos 插值(不新增细节,免费)。
# Fal 各端点的字段抄自 Fal 模型目录参数表(2026-10-10,api.fal.ai/v1/models?endpoint_id=…&expand=openapi-3.0),没有真实出图实测:
#   fal-ai/seedvr/upscale/image       image_url + upscale_mode=factor + upscale_factor 1..10 + output_format png|jpg|webp
#   topaz/upscale/image/precision     image_url + upscale_factor 1..4 + output_format jpeg|png(model 等其余参数用默认)
#   fal-ai/esrgan                     image_url + scale 1..8 + output_format png|jpeg
#   fal-ai/aura-sr                    image_url(固定 4 倍,不发倍率)
#   bria/increase-resolution          image_url + desired_increase 2|4 + output_type png|jpeg
# 模型返回的图比目标大时宿主再用 Lanczos 缩到目标尺寸(固定 4 倍的模型做 2 倍放大就是这么来的);比目标小就按它实际给的尺寸存,不拿插值凑数。
IMAGE_UPSCALERS = (
    {"id": "local", "provider": "local", "label": "本机插值(Lanczos)", "max_factor": 8},
    {"id": "fal-ai/seedvr/upscale/image", "provider": "fal", "label": "SeedVR2", "max_factor": 10,
     "factor_key": "upscale_factor", "extra": {"upscale_mode": "factor"}, "format_key": "output_format"},
    {"id": "topaz/upscale/image/precision", "provider": "fal", "label": "Topaz Precision", "max_factor": 4,
     "factor_key": "upscale_factor", "format_key": "output_format"},
    {"id": "fal-ai/esrgan", "provider": "fal", "label": "Real-ESRGAN", "max_factor": 8,
     "factor_key": "scale", "format_key": "output_format"},
    {"id": "fal-ai/aura-sr", "provider": "fal", "label": "AuraSR", "max_factor": 4, "fixed_factor": 4},
    {"id": "bria/increase-resolution", "provider": "fal", "label": "Bria Increase Resolution", "max_factor": 4,
     "factor_key": "desired_increase", "factor_enum": (2, 4), "format_key": "output_type"},
)


def _fal_key_any() -> str:
    """Fal Key:图像 / 视频段任一段填过的,或环境变量;没有返回空串。"""
    try:
        return _fal_reclaim_key()
    except RuntimeError:
        return ""


def image_upscalers() -> list[dict]:
    """保真超分可选项(画板「放大」页),带 configured:Fal 的几项要有 Fal Key。"""
    fal = bool(_fal_key_any())
    return [{"id": u["id"], "provider": u["provider"], "label": u["label"], "max_factor": u["max_factor"],
             "fixed_factor": u.get("fixed_factor"), "configured": u["provider"] == "local" or fal} for u in IMAGE_UPSCALERS]


def _fal_upscale_body(spec: dict, image_url: str, factor: float) -> dict:
    body = {"image_url": image_url, **(spec.get("extra") or {})}
    key = spec.get("factor_key")
    if key and not spec.get("fixed_factor"):
        enum = spec.get("factor_enum")
        if enum:
            body[key] = min([e for e in enum if e >= factor] or [max(enum)])
        else:
            body[key] = round(min(max(float(factor), 1.0), float(spec["max_factor"])), 3)
    if spec.get("format_key"):
        body[spec["format_key"]] = "png"
    return body


@_studio_track("upscale")
def upscale_image(src: str, output: str, upscaler: str, width: int, height: int) -> dict:
    """保真超分一张图到目标宽高,结果写 output(PNG;调用方按自己的编码约定再存)。
    返回 {provider, model, factor, model_size: [w, h], size: [w, h]}。"""
    from PIL import Image
    spec = next((u for u in IMAGE_UPSCALERS if u["id"] == upscaler), None)
    if not spec:
        raise RuntimeError(f"未知的超分模型:{upscaler}(可选 {', '.join(u['id'] for u in IMAGE_UPSCALERS)})")
    with Image.open(src) as im:
        im.load()
        sw, sh = im.size
        source = im.copy()
    width, height = int(width), int(height)
    factor = max(width / sw, height / sh)
    if factor <= 1.0:
        raise RuntimeError(f"目标尺寸 {width}x{height} 没有比原图 {sw}x{sh} 大")
    if factor > spec["max_factor"] + 1e-6:
        raise RuntimeError(f"{spec['label']} 最多放大 {spec['max_factor']} 倍,这次要 {factor:.2f} 倍")
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    if spec["provider"] == "local":
        source.resize((width, height), Image.LANCZOS).save(output, "PNG")
        return {"provider": "local", "model": "lanczos", "factor": round(factor, 3), "model_size": [width, height], "size": [width, height]}
    key = _fal_key_any()
    if not key:
        raise RuntimeError("保真超分的 Fal 模型需要 Fal API Key:请在「🎨 生成模型」页图像或视频的 Fal 标签页填入")
    body = _fal_upscale_body(spec, _file_to_data_url(src), factor)
    print(f"[genmedia] Fal 超分 {spec['id']}:{sw}x{sh} → 目标 {width}x{height}"
          f"({'固定 ' + str(spec['fixed_factor']) + ' 倍' if spec.get('fixed_factor') else '倍率 ' + str(body.get(spec.get('factor_key') or ''))})",
          file=sys.stderr, flush=True)
    res = _fal_queue_run({"api_key": key}, spec["id"], body, IMAGE_TIMEOUT, Path(output).name, kind="图像", output=output)
    image = res.get("image") if isinstance(res.get("image"), dict) else ((res.get("images") or [None])[0])
    url = image.get("url") if isinstance(image, dict) else ""
    if not url:
        raise RuntimeError(f"Fal 超分任务成功但无图像 URL:{json.dumps(res, ensure_ascii=False)[:400]}")
    data = _decode_data_url(url)
    _pending_task_clear(output)
    import io
    got = Image.open(io.BytesIO(data))
    got.load()
    model_size = list(got.size)
    if got.size[0] * got.size[1] > width * height * 1.02:
        got = got.resize((width, height), Image.LANCZOS)
    got.save(output, "PNG")
    return {"provider": "fal", "model": spec["id"], "factor": round(factor, 3), "model_size": model_size, "size": list(got.size)}


def _image_comfyui(cfg, prompt, negative, refs, width, height, seed, output):
    rh = _comfy_is_rh(cfg)
    base = hdrs = None
    if not rh:
        base, hdrs = _comfy_endpoint(cfg)
    negative_mode = cfg.get("negative_mode") or "conditioning"
    if negative and negative_mode == "append_exclusions":
        prompt = f"{prompt}\nExclude from the image: {negative}"
        negative = ""
    elif negative and negative_mode == "unsupported":
        raise RuntimeError("当前 ComfyUI 图片工作流不支持 negative prompt")
    # GEN_WIDTH / GEN_HEIGHT:同宽高比压到 RH_IMAGE_LATENT_MAX_PIXELS 内、取 16 倍数的原生生成尺寸,供原生分辨率
    # 低于平台出图规格的模型(Qwen-Image-Edit / Ideogram 4 / Krea 2…)的本地模板用:latent 填 GEN_*,
    # 末端 ImageScale 填 WIDTH/HEIGHT(与 RunningHub 直绑 _apply_rh_image_size 同一口径)
    gen_scale = min(1.0, (RH_IMAGE_LATENT_MAX_PIXELS / float(width * height)) ** 0.5)
    gen_w, gen_h = (max(256, int(round(v * gen_scale / 16)) * 16) for v in (width, height))
    tokens = {"PROMPT": prompt, "NEGATIVE": negative or "",
              "WIDTH": width, "HEIGHT": height, "GEN_WIDTH": gen_w, "GEN_HEIGHT": gen_h, "SEED": seed,
              "CHECKPOINT": cfg.get("checkpoint") or ""}
    workflow_cfg = cfg
    rh_ref_names = None
    local_ref_names = None
    if refs:
        if len(refs) > 1 and not rh and _comfy_local_ref_slots(cfg) < 2:
            raise RuntimeError("当前 ComfyUI 参考图工作流仅支持一张 --ref"
                               "(多张参考图请选多 LoadImage 模板,如 comfy/image-flux2-dev-fp8-i2i-api.json)")
        if rh:
            ref_id = str(cfg.get("rh_ref_workflow_id") or "").strip()
            if not ref_id:
                raise RuntimeError("ComfyUI 图片渠道未配置 RunningHub 图生图工作流"
                                   "(「🎨 生成模型」页验证并添加后选择)")
            workflow_cfg = {**cfg, "rh_workflow_id": ref_id}
            # 多张 --ref 按顺序绑模板的多个 LoadImage(张数上限 = 模板 LoadImage 个数,绑定时校验)
            rh_ref_names = [_rh_upload(cfg, ref) for ref in refs]
            tokens["FIRST_FRAME"] = rh_ref_names[0]
        else:
            ref_workflow = (cfg.get("ref_workflow") or "").strip()
            if not ref_workflow:
                raise RuntimeError("ComfyUI 图片渠道未配置参考图工作流(ref_workflow)")
            local_ref_names = [_comfy_upload(base, ref, hdrs) for ref in refs]
            tokens["FIRST_FRAME"] = local_ref_names[0]
            workflow_cfg = {**cfg, "workflow": ref_workflow}
    wf = _comfy_workflow(workflow_cfg, tokens, "image")
    if local_ref_names and len(_rh_image_load_order(wf)) > 1:
        # 多 LoadImage 模板(FLUX.2 参考链一类):按序绑 --ref,多出的槽位整条摘除,与 RunningHub 同一逻辑
        _apply_rh_image_reference(wf, local_ref_names)
    if rh:
        # 云端工作区模板常无占位符,占位符替换空转;缺哪项就顺连线直绑哪项
        _apply_rh_image_bindings(_rh_workflow_text(workflow_cfg), wf, prompt,
                                 negative, rh_ref_names, seed, width, height)
        return _rh_run(workflow_cfg, wf, output, want_video=False)
    return _comfy_run(base, wf, output, want_video=False, headers=hdrs)


# ---------------- 视频:OpenRouter ----------------

# OpenRouter 视频请求体(POST /api/v1/videos,openapi.json VideoGenerationRequest):首尾帧走
# frame_images;参考素材走 input_references(image_url/video_url/audio_url 三类)。OpenRouter 说明
# 音视频参考仅「BytePlus Seedance 2 代及以上」等支持的供应商采用,其余供应商静默丢弃——所以本模块
# 只对 Seedance 2.x 与 MiniMax H3(minimax/hailuo-3,目录 input_modalities 含 video/audio)放行参考素材,
# 其它模型带参考仍报错,防止静默忽略。数量/时长上限 OpenRouter 未公开:Seedance 按 BytePlus 直连同口径
# 预检(_seedance_precheck),H3 按 MiniMax 直连同口径(9 图/3 视频/3 音频,参考视频合计 ≤15s)。
# 2026-09-13 接入,未真机实测:参考视频是否接受 data URL 未知,按方舟口径走对象存储预签名 URL;
# 图片/音频内联 data URL。
OPENROUTER_VIDEO_RESOLUTIONS = {"360p": "480p", "480p": "480p", "720p": "720p", "768p": "768p",
                                "1080p": "1080p", "1k": "1K", "2k": "2K", "4k": "4K"}
OPENROUTER_VIDEO_RATIOS = ("16:9", "9:16", "1:1", "4:3", "3:4", "3:2", "2:3", "21:9", "9:21")
OPENROUTER_H3_MAX_VIDEO_REFS = 3      # 同 MiniMax 直连口径(core.video_model_caps)
OPENROUTER_H3_MAX_AUDIO_REFS = 3
OPENROUTER_H3_MAX_VIDEO_TOTAL_S = 15.2


def _openrouter_is_h3(model: str) -> bool:
    """OpenRouter 上的 MiniMax H3 模型 id 为 minimax/hailuo-3(不含 h3 字样,不走 core 的 is_minimax_h3);
    H3 Max(hailuo-3-max)目录输入仅 text/image,不算。"""
    m = (model or "").lower()
    return m.startswith("minimax/hailuo-3") and not m.startswith("minimax/hailuo-3-max")


def _openrouter_h3_precheck(prompt, first, last, duration, resolution, aspect, seed,
                            refs, audio_refs, video_refs, gen_audio):
    """OpenRouter MiniMax H3 前置机检与参数修正(目录:分辨率仅 2K、时长 5-15 整数秒、无 seed、
    音画同生)。返回修正后的 (duration, resolution, aspect, seed, gen_audio)。"""
    if refs and (first or last):
        raise RuntimeError("首帧/首尾帧与多参考图(--ref)是互斥模式,不能同时传")
    if video_refs and (first or last):
        raise RuntimeError("参考视频(--ref-video)与首帧/尾帧是互斥模式,不能同时传")
    if len(refs) > MINIMAX_MAX_VIDEO_REFS:
        raise RuntimeError(f"MiniMax H3 参考图最多 {MINIMAX_MAX_VIDEO_REFS} 张,收到 {len(refs)}")
    if len(video_refs) > OPENROUTER_H3_MAX_VIDEO_REFS:
        raise RuntimeError(f"MiniMax H3 参考视频最多 {OPENROUTER_H3_MAX_VIDEO_REFS} 个,收到 {len(video_refs)}")
    if len(audio_refs) > OPENROUTER_H3_MAX_AUDIO_REFS:
        raise RuntimeError(f"MiniMax H3 参考音频最多 {OPENROUTER_H3_MAX_AUDIO_REFS} 段,收到 {len(audio_refs)}")
    for v in video_refs:
        p = Path(v)
        if p.is_file() and p.stat().st_size > MAX_VIDEOIN_BYTES:
            raise RuntimeError(f"参考视频 {v} 超过 {MAX_VIDEOIN_BYTES // 1024 // 1024}MB,请先压缩")
    vdurs = [_audio_duration_s(str(v)) for v in video_refs if Path(str(v)).is_file()]
    if video_refs and len(vdurs) == len(video_refs) and all(d is not None for d in vdurs) \
            and sum(vdurs) > OPENROUTER_H3_MAX_VIDEO_TOTAL_S:
        raise RuntimeError(f"参考视频总时长 {sum(vdurs):.1f}s 超过 MiniMax H3 上限 "
                           f"{OPENROUTER_H3_MAX_VIDEO_TOTAL_S}s,请先截短")
    if duration:
        d = int(round(duration))
        if d != duration:
            print(f"[genmedia] MiniMax H3 时长需整数,{duration} 取整为 {d}", file=sys.stderr)
        if not 5 <= d <= 15:
            raise RuntimeError(f"OpenRouter MiniMax H3 时长须在 [5,15] 整数秒,收到 {d}")
        duration = d
    if resolution and resolution.lower() != "2k":
        print(f"[genmedia] OpenRouter MiniMax H3 仅 2K 一档,分辨率 {resolution} 已改为 2K",
              file=sys.stderr)
    resolution = "2K"
    if aspect and aspect not in MINIMAX_VIDEO_RATIOS:
        if not (refs or video_refs or audio_refs or first or last):
            raise RuntimeError(f"MiniMax H3 文生视频画幅仅支持 "
                               f"{'/'.join(MINIMAX_VIDEO_RATIOS)},收到 {aspect}")
        print(f"[genmedia] MiniMax H3 不支持画幅 {aspect},按参考素材自适应", file=sys.stderr)
        aspect = ""
    if seed is not None:
        print("[genmedia] OpenRouter MiniMax H3 不支持 seed,已忽略", file=sys.stderr)
        seed = None
    if gen_audio is False:
        print("[genmedia] MiniMax H3 原生音画同生,不支持关闭 generate_audio,已忽略",
              file=sys.stderr)
        gen_audio = None
    return duration, resolution, aspect, seed, gen_audio


def _openrouter_video_body(cfg, prompt, first, last, duration, resolution, aspect, seed,
                           refs=None, audio_refs=None, gen_audio=None, video_refs=None,
                           to_url=None, video_to_url=None) -> dict:
    """构造 OpenRouter 视频请求体(dry-run 与正式提交共用;to_url/video_to_url 可替换文件 URL 化)。"""
    to_url = to_url or _file_to_data_url
    video_to_url = video_to_url or _storage_upload_url
    model = cfg["model"]
    refs, audio_refs, video_refs = list(refs or []), list(audio_refs or []), list(video_refs or [])
    gen = _seedance_gen(model)
    h3 = _openrouter_is_h3(model)
    audio_to_url = to_url
    if (refs or audio_refs or video_refs) and gen < 2.0 and not h3:
        raise RuntimeError(f"OpenRouter 渠道仅 Seedance 2.0/2.5 与 MiniMax H3 支持多参考图/参考音频/参考视频"
                           f"(当前模型 {model});请换 bytedance/seedance-2.0、bytedance/seedance-2.5 或 "
                           "minimax/hailuo-3,或在生成模型页切换到火山引擎/BytePlus/MiniMax/Fal,或改用首尾帧模式")
    body = {"model": model, "prompt": prompt}
    if h3:
        duration, resolution, aspect, seed, gen_audio = _openrouter_h3_precheck(
            prompt, first, last, duration, resolution, aspect, seed,
            refs, audio_refs, video_refs, gen_audio)
        if to_url is _file_to_data_url:
            # H3 按 MIME 子类型反推扩展名校验,audio/mpeg 等标准值会被拒,沿用直连的显式映射
            audio_to_url = _minimax_audio_data_url
    elif gen >= 2.0:
        resolution, aspect = _seedance_precheck(model, prompt, first, last, duration, resolution,
                                                aspect, refs, audio_refs, video_refs,
                                                vendor="OpenRouter(BytePlus)")
        if refs and _avatar_lib_enabled() and any(_is_portrait_ref(p) for p in refs):
            print("[genmedia] OpenRouter 渠道无法使用虚拟人像库 asset:// 资产 URI,"
                  "人物参考图按原图提交(可能触发真人脸审核)", file=sys.stderr)
        if duration:
            ver_name = "Seedance 2.5" if gen >= 2.5 else "Seedance 2.0"
            dmax = 30 if gen >= 2.5 else 15
            d = int(round(duration))
            if d != duration:
                print(f"[genmedia] {ver_name} 时长需整数,{duration} 取整为 {d}", file=sys.stderr)
            if d == -1:
                duration = None   # OpenRouter duration 须 ≥1,-1(模型自定)改为不传
            elif not 4 <= d <= dmax:
                raise RuntimeError(f"{ver_name} 时长须在 [4,{dmax}] 秒或 -1,收到 {d}")
            else:
                duration = d
    if duration:
        body["duration"] = duration
    if resolution:
        body["resolution"] = OPENROUTER_VIDEO_RESOLUTIONS.get(resolution.lower(), resolution)
    if aspect:
        if aspect in OPENROUTER_VIDEO_RATIOS:
            body["aspect_ratio"] = aspect
        elif aspect != "adaptive":
            print(f"[genmedia] OpenRouter 不支持画幅 {aspect},已不传(由模型自适应)", file=sys.stderr)
    if seed is not None:
        body["seed"] = seed
    if gen_audio is not None:
        body["generate_audio"] = bool(gen_audio)
    frames = []
    for path, ftype in ((first, "first_frame"), (last, "last_frame")):
        if path:
            frames.append({"type": "image_url", "frame_type": ftype,
                           "image_url": {"url": to_url(path)}})
    if frames:
        body["frame_images"] = frames
    # 顺序与方舟/MiniMax 直连一致:图 → 视频 → 音频(prompt 里按各自类别序号引用)
    inputs = [{"type": "image_url", "image_url": {"url": to_url(p)}} for p in refs]
    inputs += [{"type": "video_url", "video_url": {"url": video_to_url(p)}} for p in video_refs]
    inputs += [{"type": "audio_url", "audio_url": {"url": audio_to_url(p)}} for p in audio_refs]
    if inputs:
        body["input_references"] = inputs
    return body


def _video_openrouter(cfg, prompt, first, last, duration, resolution, aspect, seed, output,
                      refs=None, audio_refs=None, gen_audio=None, return_last_frame="",
                      video_refs=None):
    headers = {"Authorization": f"Bearer {cfg['api_key']}"}
    base = cfg.get("_base_url") or OPENROUTER_DIRECT_BASE
    body = _openrouter_video_body(cfg, prompt, first, last, duration, resolution, aspect, seed,
                                  refs, audio_refs, gen_audio, video_refs)
    job = _post_json(base + "/videos", body, headers)
    jid, poll = job.get("id"), job.get("polling_url")
    if not jid:
        raise RuntimeError(f"OpenRouter 视频任务创建失败:{json.dumps(job)[:400]}")
    deadline = time.time() + VIDEO_TIMEOUT
    while time.time() < deadline:
        time.sleep(VIDEO_POLL_INTERVAL)
        st = _get_json((None if cfg.get("_uses_wrapper") else poll)
                       or f"{base}/videos/{jid}", headers)
        status = st.get("status")
        if status == "completed":
            data = _request(f"{base}/videos/{jid}/content?index=0",
                            headers=headers, timeout=600)
            saved = _save(data, output)
            if return_last_frame:
                # OpenRouter 无尾帧返回参数,续接锚从成片本地抽取
                _extract_last_frame(saved, return_last_frame)
            return saved
        if status == "failed":
            raise RuntimeError(f"OpenRouter 视频生成失败:{json.dumps(st)[:400]}")
    raise RuntimeError(f"OpenRouter 视频超时({VIDEO_TIMEOUT}s),job={jid}")


# ---------------- 视频:方舟同构渠道(火山引擎 / BytePlus,Seedance 系列) ----------------

MAX_VIDEO_REFS = 9        # 方舟 reference_image 上限(Seedance 2.0 系列)
MAX_AUDIO_REFS = 3        # 方舟 reference_audio 上限(Seedance 2.0 系列)
MAX_AUDIO_TOTAL_S = 15.2  # 方舟 r2v reference_audio 总时长硬限(超限任务创建即 400 InvalidParameter;
                          # 实证:tothemoon 2026-07-20 两段 ~12s 样本合计 24.1s 被拒——voiceprint 规格 ≤5s/段,§8A)
# Seedance 2.5(doubao-seedance-2-5-* / dreamina-seedance-2-5-*)放宽后的上限
# (官方教程 docs.volcengine.com/docs/ark/seedance-2-5:30图+10视频+10音频,
#  参考音/视频总时长各 ≤30s,单段 [2,30]s;时长 [4,30] 或 -1)
# 分辨率:2026-11-26 起按火山 / BytePlus 两家教程放开 1080p / 4k(10bit H.265/HEVC 输出,下载后转 H.264 8bit,
# 见 _ensure_h264_8bit);2.5 Flash 仍仅 480p/720p。OpenRouter 的 Seedance 2.5 目录口径仍为 480p/720p,不放开
V25_ARK_RESOLUTIONS = ("480p", "720p", "1080p", "4k")
V25_BASE_RESOLUTIONS = ("480p", "720p")
V25_MAX_VIDEO_REFS = 30
V25_MAX_AUDIO_REFS = 10
V25_MAX_AUDIO_TOTAL_S = 30.2
V25_MAX_VIDEOIN_REFS = 10
V25_MAX_VIDEOIN_TOTAL_S = 30.2
# Seedance 2.5 Flash(doubao-seedance-2-5-flash-* / dreamina-seedance-2-5-flash-*;2026-11-26 接入):同属 2.5 系列,
# 时长 [4,30] 或 -1、参考音/视频总时长 ≤30s 与 2.5 相同;分辨率仅 480p/720p(2.5 另有 1080p/4k);参考素材上限收窄为
# 10图+5视频+5音频,且不支持样片(Draft)模式(官方教程 docs/ark/seedance-2-5「更多全模态参考素材输入」「样片模式」两节)
V25F_MAX_VIDEO_REFS = 10
V25F_MAX_AUDIO_REFS = 5
V25F_MAX_VIDEOIN_REFS = 5


def _audio_duration_s(path: str) -> float | None:
    """ffprobe 实测音频时长(秒);ffprobe 不可用/失败返回 None(跳过预检,交由方舟侧拒绝)。"""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "csv=p=0", path],
            capture_output=True, text=True, timeout=30)
        return float(out.stdout.strip())
    except Exception:
        return None
MAX_VIDEOIN_REFS = 3      # 方舟 reference_video 上限(Seedance 2.0:单个 2-15s,总时长 ≤15s)
MAX_VIDEOIN_BYTES = 45 * 1024 * 1024  # 参考视频 data URL 内联上限(base64 膨胀后仍须 <64MB 请求体)


def _seedance_gen(model: str) -> float:
    """Seedance 主版本号:2.5 / 2.0(其余 2.x 按 2.0 口径)/ 0(1.x 或非 Seedance)。
    大小写不敏感,并兼容 seedance-2.5 点号写法(容错自定义 model id)。"""
    m = (model or "").lower()
    if "seedance-2-5" in m or "seedance-2.5" in m:
        return 2.5
    return 2.0 if "seedance-2" in m else 0.0


def _is_seedance2(model: str) -> bool:
    return _seedance_gen(model) >= 2.0


def _is_seedance25_flash(model: str) -> bool:
    """Seedance 2.5 Flash:_seedance_gen 仍归 2.5(时长 / 分辨率 / 任务约束同 2.5),参考素材上限与样片模式另判。"""
    return _seedance_gen(model) >= 2.5 and re.search(r"seedance-2[-.]5-flash", (model or "").lower()) is not None


def _seedance_ref_caps(model: str) -> tuple[int, int, int, str]:
    """(参考图, 参考视频, 参考音频) 数量上限 + 版本名;按 2.5 Flash / 2.5 / 2.0 三档。"""
    if _is_seedance25_flash(model):
        return V25F_MAX_VIDEO_REFS, V25F_MAX_VIDEOIN_REFS, V25F_MAX_AUDIO_REFS, "Seedance 2.5 Flash"
    if _seedance_gen(model) >= 2.5:
        return V25_MAX_VIDEO_REFS, V25_MAX_VIDEOIN_REFS, V25_MAX_AUDIO_REFS, "Seedance 2.5"
    return MAX_VIDEO_REFS, MAX_VIDEOIN_REFS, MAX_AUDIO_REFS, "Seedance 2.0"


# Seedance 2.5 任务类型触发词(官方文档口径):视频编辑/视频延长任务对 ratio(仅
# adaptive)与 duration(编辑仅 -1)有硬约束,违规异步报错 TaskTypeConstraint。
# 意图最终由模型判定,此处仅作提交前的保守预警/参数修正,不拦截。
# 2026-09-09 收紧:只认「对某个视频素材下达的明确编辑/延长指令」——动词必须紧邻视频引用
# (@视频N / <视频N> / [Video N] / 视频N)。此前「延续/修改/增加」等裸词命中了普通参考生成
# prompt 里的「光照延续 Shot 1」「增加暖轮廓」之类散文(dzg6 grp005/grp010 实况),把 16:9 误改
# 成 adaptive;竖屏项目或参考视频画幅不同时会直接出错画幅。
_V25_VREF = r"(?:@\s*视频\s*\d+|<\s*视频\s*\d+\s*>|\[\s*Video\s*\d+\s*\]|视频\s*\d+)"
_V25_EDIT_RE = re.compile(
    r"(?:严格)?编辑\s*" + _V25_VREF                                   # 严格编辑@视频1 / 编辑视频1
    + r"|(?:删除|去掉|删掉|修改|替换|改成|增加|加上)[^。;;\n]{0,12}?" + _V25_VREF   # 修改@视频1中的… / 删除视频1里的…
    + r"|" + _V25_VREF + r"[^。;;\n]{0,6}?(?:是|作为)[^。;;\n]{0,12}?编辑母版")     # @视频1是唯一编辑母版
_V25_EXTEND_RE = re.compile(
    r"(?:向前|向后)延长\s*" + _V25_VREF                                # 向后延长@视频1
    + r"|" + _V25_VREF + r"[^。;;\n]{0,12}?(?:向前|向后)延长"           # @视频1是需要向后延长的原视频
    + r"|续写\s*" + _V25_VREF
    + r"|承接\s*" + _V25_VREF + r"\s*的结尾"                             # 长镜头尾段续写 cut 边界声明
    + r"|(?:Extend|Continue from the final moment of)\s*" + _V25_VREF)  # continuity_refs 英文声明
# 长镜头「尾段视频」续写素材(modules/continuity_refs.TAIL_VIDEO):方舟按「视频延长」判任务类型,
# cut / continuous 两种声明句都一样,直接以素材为判据,不依赖正文措辞(2026-09-29 fengshen3 ep07 grp003)
_TAIL_VIDEO_SUFFIX = ".continuation.mp4"


def _seedance_precheck(model, prompt, first, last, duration, resolution, aspect,
                       refs, audio_refs, video_refs, vendor="方舟", allow_hd=False):
    """Seedance 参考素材/参数前置机检(方舟与 OpenRouter 共用,OpenRouter 的 Seedance 2.x
    由 BytePlus 承接,硬限同口径):互斥模式、按代际的数量上限、参考音频/视频总时长、
    2.5 的 ratio/分辨率修正。allow_hd=True(方舟直连)时 Seedance 2.5 本体放开 1080p/4k。
    返回修正后的 (resolution, aspect);违规直接抛错。"""
    gen = _seedance_gen(model)
    is_v2 = gen >= 2.0
    is_v25 = gen >= 2.5
    # 按模型代际取参考素材上限(2.5 全面放宽:30图/10视频/10音频,2.5 Flash 10图/5视频/5音频;总时长各 ≤30s)
    max_refs, max_vrefs, max_arefs, ver_name = _seedance_ref_caps(model)
    max_atotal = V25_MAX_AUDIO_TOTAL_S if is_v25 else MAX_AUDIO_TOTAL_S
    if refs and (first or last):
        raise RuntimeError("首帧/首尾帧与多参考图(--ref)是互斥模式,不能同时传")
    if refs and len(refs) > max_refs:
        raise RuntimeError(f"参考图最多 {max_refs} 张({ver_name}),收到 {len(refs)};"
                           "请在分镜预览用该组「🎛 模型」单独换参考图上限更高的视频生成模型(如 Seedance 2.5:≤30 张,渠道不变),"
                           "或手动删减本组参考图(assets/prompts/<ep>/<grp>.json refs,并同步 [Image N] 编号)")
    if audio_refs and len(audio_refs) > max_arefs:
        raise RuntimeError(f"参考音频最多 {max_arefs} 段({ver_name}),收到 {len(audio_refs)}")
    if audio_refs:
        # 参考音频总时长前置机检(§7A audioref_total_le_15s;2.5 放宽至 30s):
        # 总时长超限方舟必拒,提交前拦下并给出修法
        durs = [_audio_duration_s(p) for p in audio_refs]
        if any(d is None for d in durs):
            print("[genmedia] 无法实测参考音频时长(ffprobe 不可用?),"
                  f"跳过总时长预检({vendor}硬限总时长 {max_atotal}s)",
                  file=sys.stderr)
        elif sum(durs) > max_atotal:
            detail = "、".join(f"{Path(p).name}={d:.1f}s"
                               for p, d in zip(audio_refs, durs))
            raise RuntimeError(
                f"参考音频总时长 {sum(durs):.1f}s 超过{vendor}硬限 {max_atotal}s"
                f"({ver_name};§7A):{detail}。"
                "请截短样本后重试(voiceprint 规格 ≤5s/段,§8A;可用 "
                "ffmpeg -i in.mp3 -t 4.9 -c copy out.mp3 截断)")
    if video_refs:
        if not is_v2:
            raise RuntimeError("参考视频(--ref-video,V2V 编辑/延长)仅 Seedance 2.x 系列支持")
        if first or last:
            raise RuntimeError("参考视频(--ref-video)与首帧/尾帧是互斥模式,不能同时传")
        if len(video_refs) > max_vrefs:
            raise RuntimeError(f"参考视频最多 {max_vrefs} 个({ver_name}),收到 {len(video_refs)}")
        for v in video_refs:
            p = Path(v)
            if p.is_file() and p.stat().st_size > MAX_VIDEOIN_BYTES:
                raise RuntimeError(f"参考视频 {v} 超过 {MAX_VIDEOIN_BYTES // 1024 // 1024}MB"
                                   f"({vendor}参考视频单文件上限),请先压缩")
        # 参考视频总时长预检(2.0 ≤15s / 2.5 ≤30s;ffprobe 不可用则跳过交平台拒绝)
        vmax = V25_MAX_VIDEOIN_TOTAL_S if is_v25 else 15.2
        vdurs = [_audio_duration_s(str(v)) for v in video_refs
                 if Path(str(v)).is_file()]
        if len(vdurs) == len(video_refs) and all(d is not None for d in vdurs) \
                and sum(vdurs) > vmax:
            raise RuntimeError(
                f"参考视频总时长 {sum(vdurs):.1f}s 超过{vendor}硬限 {vmax}s({ver_name}),请先截短")
    # Seedance 2.5 特殊任务约束(官方文档:违规将异步报错 TaskTypeConstraint):
    # 首帧/首尾帧任务 ratio 仅支持 adaptive → 自动改写;编辑/延长意图仅预警不拦截
    if is_v25 and aspect and aspect != "adaptive":
        if first or last:
            print(f"[genmedia] Seedance 2.5 首帧/首尾帧任务仅支持 ratio=adaptive"
                  f"(输出自动与首帧图同比),已忽略 --aspect {aspect}", file=sys.stderr)
            aspect = "adaptive"
        elif video_refs and (any(str(v).endswith(_TAIL_VIDEO_SUFFIX) for v in video_refs)
                             or _V25_EDIT_RE.search(prompt) or _V25_EXTEND_RE.search(prompt)):
            print(f"[genmedia] Seedance 2.5 视频编辑/延长任务仅支持 ratio=adaptive"
                  f"(输出自动与输入视频同比),已忽略 --aspect {aspect}", file=sys.stderr)
            aspect = "adaptive"
    if is_v25 and video_refs and _V25_EDIT_RE.search(prompt) \
            and duration is not None and duration != -1:
        print(f"[genmedia] 提示词疑似视频编辑任务:Seedance 2.5 编辑任务 duration 仅支持 -1"
              f"(自动与输入视频等长),当前 --duration {duration:g} 若被判定为编辑将异步报错",
              file=sys.stderr)
    if is_v25 and resolution:
        allowed = V25_ARK_RESOLUTIONS if allow_hd and not _is_seedance25_flash(model) else V25_BASE_RESOLUTIONS
        r = resolution.lower()
        if r not in allowed:
            # 360p 就近升到 480p;2k 落到 1080p(4k 费用高,不往上取);其余(1080p/4k 给了只收 480p/720p 的型号等)压 720p
            fixed = "480p" if r == "360p" else "1080p" if r == "2k" and "1080p" in allowed else "720p"
            print(f"[genmedia] {ver_name} 支持 {'/'.join(allowed)},分辨率 {resolution} 已改为 {fixed}",
                  file=sys.stderr)
            resolution = fixed
        else:
            resolution = r
    return resolution, aspect


def _draft_mode_active(cfg, resolution: str) -> bool:
    """Seedance 2.5 样片(Draft)模式是否对本次生成生效(2026-09-23):「生成模型」页超分渠道选了
    volcengine(样片模式超分)、当前视频渠道是方舟(火山引擎/BytePlus 同 API)、模型为 Seedance 2.5、
    且本次分辨率为 480p(官方:Draft 仅支持 480p,其他分辨率报错)。不满足时按普通生成,
    超分阶段会因缺 Draft 任务 ID 报错——这里只提示不拦截。"""
    try:
        provider = _upscale_config()["provider"]
    except Exception:
        return False
    if provider != "volcengine":
        return False
    if (cfg.get("provider") or "") not in ARK_API_BASES or _seedance_gen(cfg.get("model") or "") < 2.5:
        print("[genmedia] 超分渠道为「火山引擎样片模式」,但当前视频渠道/模型不是方舟 Seedance 2.5,"
              "本次按普通生成(该组后续无法按 Draft 任务 ID 出原片)", file=sys.stderr)
        return False
    if _is_seedance25_flash(cfg.get("model") or ""):
        print("[genmedia] 超分渠道为「火山引擎样片模式」,但 Seedance 2.5 Flash 不支持样片模式(官方仅 Seedance 2.5 支持),"
              "本次按普通生成(该组后续无法按 Draft 任务 ID 出原片;要用样片模式请把视频模型换成 Seedance 2.5)",
              file=sys.stderr)
        return False
    if (resolution or "").lower() != "480p":
        print(f"[genmedia] 超分渠道为「火山引擎样片模式」,但本次分辨率 {resolution or '(未指定)'} ≠ 480p"
              "(Draft 仅支持 480p),本次按普通生成;请把「输出设置」草稿档设为 480p", file=sys.stderr)
        return False
    return True


def _ark_video_body(cfg, prompt, first, last, duration, resolution, aspect, seed,
                    refs, audio_refs, gen_audio, want_last_frame,
                    video_refs=None, to_url=None, video_to_url=None, draft=False,
                    asset_uri_for=None):
    """构造方舟视频任务请求体(独立函数便于 dry-run 校验;to_url 可替换文件内联逻辑,
    video_to_url 单独指定参考视频的 URL 化方式——方舟要求 reference_video 为公网 URL)。
    draft=True 为 Seedance 2.5 样片模式:请求体顶层 draft=true + resolution=480p(官方样例写法),
    文本参数串里不再重复 --resolution,避免两处分辨率冲突。
    asset_uri_for(path) → asset://<id> | None:参数校验通过后逐份解析参考图/参考视频的资产 URI
    (长镜头续接素材自动入虚拟人像库,见 _continuity_asset_resolver;dry-run 不传,不入库)。"""
    to_url = to_url or _file_to_data_url
    video_to_url = video_to_url or to_url
    gen = _seedance_gen(cfg["model"])
    is_v2 = gen >= 2.0
    is_v25 = gen >= 2.5
    ver_name = "Seedance 2.5" if is_v25 else "Seedance 2.0"
    resolution, aspect = _seedance_precheck(cfg["model"], prompt, first, last, duration,
                                            resolution, aspect, refs, audio_refs, video_refs, allow_hd=True)
    if draft and (not is_v25 or _is_seedance25_flash(cfg["model"]) or (resolution or "").lower() != "480p"):
        raise RuntimeError(f"样片模式仅限 Seedance 2.5(Flash 不支持)+ 480p(当前 {cfg['model']} / {resolution or '-'})")
    text = prompt
    if resolution and not draft:
        text += f" --resolution {resolution}"
    if duration:
        if is_v2:
            # Seedance 2.x 只收整数秒或 -1(模型自定时长):2.0 为 [4,15],2.5 为 [4,30]
            dmax = 30 if is_v25 else 15
            d = int(round(duration))
            if d != duration:
                print(f"[genmedia] {ver_name} 时长需整数,{duration} 取整为 {d}", file=sys.stderr)
            if d != -1 and not 4 <= d <= dmax:
                raise RuntimeError(f"{ver_name} 时长须在 [4,{dmax}] 秒或 -1,收到 {d}")
            text += f" --dur {d}"
        else:
            text += f" --dur {duration:g}"
    if aspect:
        text += f" --ratio {aspect}"
    if seed is not None:
        if is_v2:
            print(f"[genmedia] {ver_name} 不支持 seed,已忽略", file=sys.stderr)
        else:
            text += f" --seed {seed}"
    content = [{"type": "text", "text": text}]
    for path, role in ((first, "first_frame"), (last, "last_frame")):
        if path:
            content.append({"type": "image_url", "role": role,
                            "image_url": {"url": to_url(path)}})
    for path in refs or []:
        # 已入虚拟人像库的参考图改用 asset://<id> 提交(仅 Seedance 2.x 支持资产 URI);
        # 库启用时人物图必须走 asset://,解析不到即在 _avatar_asset_uri 内抛错中止
        if not is_v2 and _avatar_lib_enabled() and _is_portrait_ref(path):
            raise RuntimeError(_avatar_required_msg(
                path, f"当前模型 {cfg['model']} 不支持 asset:// 资产 URI(仅 Seedance 2.x 支持),"
                      "可换用 Seedance 2.x 视频模型"))
        asset_uri = ((asset_uri_for(path) if asset_uri_for else None)
                     or (_avatar_asset_uri(path) if is_v2 else None))
        if asset_uri:
            print(f"[genmedia] 参考图已入虚拟人像库,以资产 URI 提交:"
                  f"{Path(path).name} → {asset_uri}", file=sys.stderr, flush=True)
        content.append({"type": "image_url", "role": "reference_image",
                        "image_url": {"url": asset_uri or to_url(path)}})
    for path in video_refs or []:
        asset_uri = asset_uri_for(path) if asset_uri_for else None
        content.append({"type": "video_url", "role": "reference_video",
                        "video_url": {"url": asset_uri or video_to_url(path)}})
    for path in audio_refs or []:
        content.append({"type": "audio_url", "role": "reference_audio",
                        "audio_url": {"url": to_url(path)}})
    body = {"model": cfg["model"], "content": content}
    if draft:
        body["draft"] = True
        body["resolution"] = "480p"
    if gen_audio is not None:
        body["generate_audio"] = bool(gen_audio)
    if want_last_frame:
        body["return_last_frame"] = True
    return body


DRAFT_FINAL_RESOLUTIONS = ("1080p", "4k")   # 样片出原片可选档(官方:1080p 或 4K,其余报错)
DRAFT_TASK_TTL_S = 7 * 86400   # 官方:Draft 视频任务 ID 自 created_at 起 7 天内可用于生成原片


def _record_draft_task(output: str, task_id: str, cfg: dict) -> None:
    """样片模式:任务一建成就把 Draft 任务 ID 合并写进输出同名 .meta.json(draft_task 段),
    超分阶段 genmedia.py upscale(渠道 volcengine)据此按 ID 生成 1080p / 4k 原片;写在轮询之前,
    进程中途被掐也不丢 ID。下游 agent 重写 meta 时须原样保留该段(同 usage 字段规则)。"""
    now = time.time()
    rec = {"id": task_id, "provider": cfg.get("provider"), "model": cfg.get("model"),
           "resolution": "480p",
           "created_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)),
           "expires_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now + DRAFT_TASK_TTL_S)),
           "created_ts": int(now)}
    try:
        _merge_meta(output, "draft_task", rec)
        print(f"[genmedia] 样片模式:Draft 任务 {task_id} 已记入 "
              f"{Path(output).with_suffix('.meta.json').name}(7 天内可按此 ID 出 1080p / 4k 原片)",
              file=sys.stderr, flush=True)
    except Exception as e:
        print(f"[genmedia] Draft 任务 ID 写入 meta.json 失败(请人工记录 {task_id}):{e}", file=sys.stderr)


def _merge_meta(output: str, key: str, value) -> None:
    """把一个字段合并写进 output 同名 .meta.json(已有内容保留;非法 JSON 视为空)。"""
    meta_path = Path(output).with_suffix(".meta.json")
    meta = {}
    if meta_path.exists():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    if not isinstance(meta, dict):
        meta = {}
    meta[key] = value
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _find_recent_ark_task(tasks_url, headers, since_ts: float, duration=None,
                          model: str = "") -> str:
    """提交查重:在方舟任务列表中找疑似"刚由本次提交建成"的任务。

    创建接口无幂等 token,弱网下响应丢包会让客户端误判失败;盲目重试=重复计费
    (前科:ep01 grp031 重复计费)。匹配口径:created_at 落在本次提交时刻之后
    (容忍 30s 时钟偏差)、model 一致(可得时)、且时长必须可证实一致——列表项缺
    duration(刚建成排队中常见)时补查任务详情,仍不可得则不认;窗口内命中多个
    候选也不认,一律返回空交上层报失败由人工核对(code/ark_task_list.py)。
    错认并发批次里其它组的任务会把别组成片下载成本组文件(前科:2026-08-31 dzg6
    grp019 错拿 grp004 的 14s 片),比重复计费更糟,宁可失败不可错认。"""
    want = int(round(duration)) if duration and duration != -1 else None
    for _ in range(3):
        try:
            d = _get_json(f"{tasks_url}?page_size=10", headers)
        except Exception:
            time.sleep(5)
            continue
        hits = []
        for t in (d.get("items") or []):
            if (t.get("created_at") or 0) < since_ts - 30:
                continue
            tid = t.get("id") or ""
            if not tid:
                continue
            if model and t.get("model") and t.get("model") != model:
                continue
            tdur = t.get("duration") or (t.get("content") or {}).get("duration")
            if want is not None and tdur is None:
                try:  # 排队中的任务列表项常缺 duration,补查详情再定
                    tdur = (_get_json(f"{tasks_url}/{tid}", headers) or {}).get("duration")
                except Exception:
                    tdur = None
            if want is not None and (tdur is None or want != int(tdur)):
                continue
            hits.append(tid)
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            print(f"[genmedia] 查重命中 {len(hits)} 个同窗口候选({', '.join(hits)}),"
                  "无法唯一归属本次提交,不认领(请用任务列表人工核对后 reclaim)",
                  file=sys.stderr, flush=True)
        return ""
    return ""


def _record_image_usage(output, cfg, usage, width, height):
    """图像生成成功后把接口返回的 usage 追加到输出目录 usage_ledger.jsonl(镜像
    _record_video_usage 的台账机制,kind=image 供工作流预览按图/视频分桶统计)。
    方舟图像 usage 无 completion_tokens,以 output_tokens 对齐口径。
    落盘失败只告警不中断:图像本体已保存,计费记录不应影响产出。"""
    rec = {"file": Path(output).name, "kind": "image",
           "provider": cfg.get("provider"), "model": cfg.get("model"),
           "size": f"{width}x{height}",
           "completion_tokens": usage.get("output_tokens"),
           "total_tokens": usage.get("total_tokens"),
           "generated_images": usage.get("generated_images"),
           "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    try:
        ledger = Path(output).parent / "usage_ledger.jsonl"
        with open(ledger, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"[genmedia] usage 台账写入失败(不影响产出):{e}", file=sys.stderr)


def _record_video_usage(output, task_id, cfg, usage, resolution, duration):
    """成功生成后把查询接口返回的 usage 落盘,双写:
    ① 同名 .meta.json 的 usage 字段(合并写,已有内容保留;下游 agent 重写 meta 时应保留该字段)
    ② 输出目录 usage_ledger.jsonl 追加一行累计台账——重roll/覆盖/删档都不丢历史,
       是项目级 token 消耗统计(工作流预览 API workflow preview)的权威数据源。
    落盘失败只告警不中断:视频本体已保存,计费记录不应影响产出。"""
    rec = {"file": Path(output).name, "task_id": task_id,
           "provider": cfg.get("provider"), "model": cfg.get("model"),
           "resolution": resolution, "duration_requested_s": duration,
           "completion_tokens": usage.get("completion_tokens"),
           "total_tokens": usage.get("total_tokens"),
           "recorded_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    if cfg.get("provider") == "videoagents":
        rec.update({k: usage[k] for k in ("cost_usd", "consume_coins", "provider_task_cost_time") if k in usage})
        rec["usage_status"] = "reported" if any(rec.get(k) is not None for k in
            ("cost_usd", "consume_coins", "completion_tokens", "total_tokens")) else "unavailable"
    try:
        ledger = Path(output).parent / "usage_ledger.jsonl"
        with open(ledger, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"[genmedia] usage 台账写入失败(不影响产出):{e}", file=sys.stderr)
    try:
        meta_path = Path(output).with_suffix(".meta.json")
        meta = {}
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        if not isinstance(meta, dict):
            meta = {}
        meta["usage"] = {k: v for k, v in rec.items() if k != "file"}
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
                             encoding="utf-8")
    except Exception as e:
        print(f"[genmedia] usage 写入 meta.json 失败(不影响产出):{e}", file=sys.stderr)
    print(f"[genmedia] {Path(output).name}: usage completion_tokens="
          f"{usage.get('completion_tokens')} total_tokens={usage.get('total_tokens')}"
          f"(已记 meta.json 与 usage_ledger.jsonl)", file=sys.stderr, flush=True)


def _video_ark(cfg, prompt, first, last, duration, resolution, aspect, seed, output,
               refs=None, audio_refs=None, gen_audio=None, return_last_frame="",
               video_refs=None):
    tasks_url = f"{_ark_base(cfg)}/contents/generations/tasks"
    headers = {"Authorization": f"Bearer {cfg['api_key']}"}
    draft = _draft_mode_active(cfg, resolution)
    body = _ark_video_body(cfg, prompt, first, last, duration, resolution, aspect, seed,
                           refs, audio_refs, gen_audio, bool(return_last_frame),
                           video_refs=video_refs, video_to_url=_storage_upload_url, draft=draft,
                           asset_uri_for=_continuity_asset_resolver(cfg))
    if draft:
        print("[genmedia] Seedance 2.5 样片模式(draft=true,480p):成片阶段按本任务 ID 生成成片档(1080p / 4k)原片",
              file=sys.stderr, flush=True)
    submit_ts = time.time()
    try:
        task = _post_json(tasks_url, body, headers)
        tid = task.get("id")
    except urllib.error.HTTPError:
        raise                     # 4xx/5xx 是明确失败(审核/参数/配额),不查重,照常抛出
    except (_TransportError, urllib.error.URLError, TimeoutError, OSError) as e:
        # 网络层异常(_request 包装为 _TransportError):任务可能已在方舟建成,先查重再定失败,避免上层重试重复计费
        print(f"[genmedia] 提交响应异常({e}),查任务列表核对是否已建成…",
              file=sys.stderr, flush=True)
        tid = _find_recent_ark_task(tasks_url, headers, submit_ts, duration,
                                    model=cfg.get("model") or "")
        if not tid:
            raise RuntimeError(f"方舟提交失败且任务列表未见新任务:{e}") from e
        print(f"[genmedia] 方舟侧已存在本次提交的任务 {tid},转入轮询(未重复提交)",
              file=sys.stderr, flush=True)
    if not tid:
        raise RuntimeError(f"方舟视频任务创建失败:{json.dumps(task)[:400]}")
    print(f"[genmedia] 任务已创建 {tid} → {Path(output).name}", file=sys.stderr, flush=True)
    if draft:
        _record_draft_task(output, str(tid), cfg)
    return _ark_wait_and_download(cfg, tid, output, resolution, duration, return_last_frame)


def _ensure_h264_8bit(path: str) -> bool:
    """方舟 Seedance 2.5 的 1080p/4k(及 2.0 的 4k)产物是 10bit H.265/HEVC(官方教程「输出视频规格」):
    下载后转成 H.264 yuv420p 8bit 原位替换(音轨流拷贝,fps/时长不变),返回是否转码。
    后期链路有多处 concat / 封装用 -c copy 直接拼组视频,混进 HEVC 会拼坏;部分浏览器 / Electron 也放不了 HEVC 10bit。
    已是 H.264 8bit 或 ffprobe / ffmpeg 不可用时原样保留(只提示,不让已计费的产物作废)。"""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                              "-show_entries", "stream=codec_name,pix_fmt", "-of", "json", path],
                             capture_output=True, text=True, timeout=30)
        stream = (json.loads(out.stdout or "{}").get("streams") or [{}])[0]
    except Exception as error:  # noqa: BLE001
        print(f"[genmedia] 无法检测视频编码({error}),{Path(path).name} 原样保留", file=sys.stderr)
        return False
    codec, pix_fmt = stream.get("codec_name") or "", stream.get("pix_fmt") or ""
    if not codec or (codec == "h264" and pix_fmt in ("yuv420p", "yuvj420p")):
        return False
    print(f"[genmedia] {Path(path).name} 为 {codec}/{pix_fmt},转成 H.264 yuv420p(后期拼接与网页预览兼容)",
          file=sys.stderr, flush=True)
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", path,
           "-map", "0:v:0", "-map", "0:a?", "-c:v", "libx264", "-preset", "medium", "-crf", "16",
           "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart"]
    try:
        _ffmpeg_replace(cmd, path, "h264", "转 H.264 失败")
    except (RuntimeError, OSError) as error:
        print(f"[genmedia] ⚠ {error};{Path(path).name} 保留 {codec}/{pix_fmt} 原片,"
              "后期拼接 / 网页预览可能不兼容", file=sys.stderr)
        return False
    return True


def _ark_wait_and_download(cfg, tid, output, resolution="", duration=None,
                           return_last_frame=""):
    """轮询方舟视频任务直至终态并下载产物(查询/下载接口零计费)。
    供 _video_ark(新建任务后)与 reclaim_video(认领既有任务)共用。"""
    tasks_url = f"{_ark_base(cfg)}/contents/generations/tasks"
    headers = {"Authorization": f"Bearer {cfg['api_key']}"}
    started = time.time()
    deadline = started + VIDEO_TIMEOUT
    last_status, last_beat = "", started
    while True:
        try:
            st = _get_json(f"{tasks_url}/{tid}", headers)
        except Exception as e:
            # 查无此任务立即失败(id 有误/已过保留期,重试无意义);
            # 其余轮询瞬时失败不中止:任务已在方舟运行,中止会诱发上层重试重复计费
            if "HTTP 404" in str(e):
                raise RuntimeError(f"方舟查无任务 {tid}:任务 id 有误或产物已过保留期"
                                   "(可用 code/ark_task_list.py 核对)") from e
            print(f"[genmedia] 轮询失败({e}),{VIDEO_POLL_INTERVAL}s 后重试",
                  file=sys.stderr, flush=True)
            st = None
        if st is not None:
            status = st.get("status")
            # 进度心跳:状态变化即报,同状态每 60s 报一次(方舟查询接口无百分比字段,只能报状态+等待时长)
            now = time.time()
            if status != last_status or now - last_beat >= 60:
                print(f"[genmedia] {Path(output).name}: {status},已等待 {int(now - started)}s",
                      file=sys.stderr, flush=True)
                last_status, last_beat = status, now
            if status == "succeeded":
                c = st.get("content") or {}
                url = c.get("video_url")
                if not url:
                    raise RuntimeError(f"方舟任务成功但无 video_url:{json.dumps(st)[:400]}")
                saved = _save(_request(url, timeout=600), output)
                _ensure_h264_8bit(saved)
                usage = st.get("usage") or {}
                if usage.get("completion_tokens") or usage.get("total_tokens"):
                    # reclaim 场景 resolution/duration/model 未随命令传入,以任务详情回填台账
                    if st.get("model"):
                        cfg = dict(cfg, model=st["model"])
                    _record_video_usage(output, tid, cfg, usage,
                                        resolution or st.get("resolution") or "",
                                        duration if duration is not None
                                        else st.get("duration"))
                else:
                    print("[genmedia] 任务成功但查询响应无 usage 明细,本次未落计费记录",
                          file=sys.stderr)
                lf_url = c.get("last_frame_url")
                if return_last_frame:
                    if lf_url:
                        _save(_request(lf_url, timeout=600), return_last_frame)
                    else:
                        print("[genmedia] 已请求 return_last_frame 但响应无 last_frame_url",
                              file=sys.stderr)
                return saved
            if status in ("failed", "cancelled"):
                raise RuntimeError(f"方舟视频生成失败:{json.dumps(st.get('error') or st)[:400]}")
        if time.time() >= deadline:
            raise RuntimeError(f"方舟视频超时({VIDEO_TIMEOUT}s),task={tid};任务可能仍在"
                               f"方舟侧运行,完成后可 reclaim --task-id {tid} 认领产物"
                               "(仅查询/下载,不重复计费),勿直接重投")
        time.sleep(VIDEO_POLL_INTERVAL)


# ---------------- 视频:MiniMax(POST /v2/video_generation,MiniMax-H3) ----------------

# H3 分辨率仅 768P/2K 两档;项目「输出设置」档位(360p..4k)就近映射,避免与现有
# draft/final 分辨率闸门(_resolution_gate)冲突:草稿档一律 768P,1080p/4k 走 2K
MINIMAX_RESOLUTION_MAP = {"360p": "768P", "480p": "768P", "720p": "768P",
                          "1080p": "2K", "4k": "2K", "768p": "768P", "2k": "2K"}
MINIMAX_VIDEO_RATIOS = ("21:9", "16:9", "4:3", "1:1", "3:4", "9:16")
MINIMAX_MAX_VIDEO_REFS = 9   # H3 reference_image 上限

# H3 校验 data URI 时由 MIME 子类型反推扩展名做白名单匹配,mimetypes 的标准值会被拒
# (audio/mpeg→".mpeg"、audio/x-wav→".x-wav"),须显式映射为「子类型=扩展名」的写法
MINIMAX_AUDIO_MIME = {".mp3": "audio/mp3", ".wav": "audio/wav", ".m4a": "audio/m4a",
                      ".aac": "audio/aac", ".flac": "audio/flac", ".ogg": "audio/ogg"}


def _minimax_audio_data_url(path: str) -> str:
    p = Path(path)
    if not p.is_file():
        raise RuntimeError(f"参考音频不存在: {path}")
    mime = MINIMAX_AUDIO_MIME.get(p.suffix.lower())
    if not mime:
        raise RuntimeError(f"MiniMax-H3 参考音频扩展名不受支持: {p.name}"
                           f"(支持 {'/'.join(sorted(MINIMAX_AUDIO_MIME))}),请先转码为 .mp3/.wav")
    return f"data:{mime};base64,{base64.b64encode(p.read_bytes()).decode()}"


def _minimax_video_resolution(resolution: str) -> str:
    if not resolution:
        return "768P"
    mapped = MINIMAX_RESOLUTION_MAP.get(resolution.lower())
    if not mapped:
        raise RuntimeError(f"MiniMax-H3 分辨率仅 768P/2K 两档,无法映射 {resolution}"
                           f"(可映射档位:{'/'.join(sorted(MINIMAX_RESOLUTION_MAP))})")
    if mapped.lower() != resolution.lower():
        print(f"[genmedia] MiniMax-H3 分辨率仅 768P/2K,{resolution} 已就近映射为 {mapped}",
              file=sys.stderr)
    return mapped


def _minimax_video_task(cfg, path: str, body: dict, output: str) -> str:
    """提交 MiniMax 异步视频任务并轮询到完成,下载产物到 output(生成与超分共用)。"""
    task = _minimax_post(cfg, path, body)
    tid = task.get("task_id")
    if not tid:
        raise RuntimeError(f"MiniMax 视频任务创建失败:"
                           f"{json.dumps(task, ensure_ascii=False)[:400]}")
    print(f"[genmedia] 任务已创建 {tid} → {Path(output).name}", file=sys.stderr, flush=True)
    headers = {"Authorization": f"Bearer {cfg['api_key']}"}
    query_url = f"{_minimax_base(cfg)}/v2/query/video_generation/{tid}"
    started = time.time()
    deadline = started + VIDEO_TIMEOUT
    last_status, last_beat = "", started
    while time.time() < deadline:
        time.sleep(VIDEO_POLL_INTERVAL)
        try:
            st = _get_json(query_url, headers)
        except Exception as e:
            # 轮询瞬时失败不中止:任务已在 MiniMax 侧运行,中止会诱发上层重试重复计费
            print(f"[genmedia] 轮询失败({e}),{VIDEO_POLL_INTERVAL}s 后重试",
                  file=sys.stderr, flush=True)
            continue
        # regeneration 查询响应包一层 task 对象,生成任务为扁平结构,两种形态都兼容
        st = st.get("task") or st
        status = st.get("status")
        now = time.time()
        if status != last_status or now - last_beat >= 60:
            print(f"[genmedia] {Path(output).name}: {status},已等待 {int(now - started)}s",
                  file=sys.stderr, flush=True)
            last_status, last_beat = status, now
        if status == "succeeded":
            url = (st.get("content") or {}).get("url")
            if not url:
                raise RuntimeError(f"MiniMax 任务成功但无视频 URL:{json.dumps(st)[:400]}")
            return _save(_request(url, timeout=600), output)
        if status in ("failed", "cancelled"):
            raise RuntimeError(f"MiniMax 视频任务失败:"
                               f"{json.dumps(st, ensure_ascii=False)[:400]}")
    raise RuntimeError(f"MiniMax 视频超时({VIDEO_TIMEOUT}s),task={tid}")


def _video_minimax(cfg, prompt, first, last, duration, resolution, aspect, seed, output,
                   refs=None, audio_refs=None, gen_audio=None, return_last_frame="",
                   video_refs=None):
    if refs and (first or last):
        raise RuntimeError("首帧/首尾帧与多参考图(--ref)是互斥模式,不能同时传")
    if video_refs and (first or last):
        raise RuntimeError("参考视频(--ref-video)与首帧/尾帧是互斥模式,不能同时传")
    if refs and len(refs) > MINIMAX_MAX_VIDEO_REFS:
        raise RuntimeError(f"MiniMax-H3 参考图最多 {MINIMAX_MAX_VIDEO_REFS} 张,收到 {len(refs)}")
    if gen_audio is False:
        print("[genmedia] MiniMax-H3 原生音画同生,不支持关闭 generate_audio,已忽略",
              file=sys.stderr)
    d = int(round(duration)) if duration else 5
    if duration and d != duration:
        print(f"[genmedia] MiniMax-H3 时长需整数,{duration} 取整为 {d}", file=sys.stderr)
    if not 4 <= d <= 15:
        raise RuntimeError(f"MiniMax-H3 时长须在 [4,15] 整数秒,收到 {d}")
    content = [{"type": "text", "text": prompt}]
    for path, role in ((first, "first_frame"), (last, "last_frame")):
        if path:
            content.append({"type": "image_url", "role": role,
                            "image_url": {"url": _file_to_data_url(path)}})
    for path in refs or []:
        content.append({"type": "image_url", "role": "reference_image",
                        "image_url": {"url": _file_to_data_url(path)}})
    for path in video_refs or []:
        # 参考视频体积大,内联 base64 易超请求体上限,与方舟同策略走对象存储预签名 URL
        content.append({"type": "video_url", "role": "reference_video",
                        "video_url": {"url": _storage_upload_url(path)}})
    for path in audio_refs or []:
        content.append({"type": "audio_url", "role": "reference_audio",
                        "audio_url": {"url": _minimax_audio_data_url(path)}})
    body = {"model": cfg["model"], "content": content,
            "resolution": _minimax_video_resolution(resolution), "duration": d}
    has_media = len(content) > 1
    if aspect and aspect in MINIMAX_VIDEO_RATIOS:
        body["ratio"] = aspect
    elif aspect and not has_media:
        raise RuntimeError(f"MiniMax-H3 文生视频画幅仅支持 "
                           f"{'/'.join(MINIMAX_VIDEO_RATIOS)},收到 {aspect}")
    elif aspect:
        print(f"[genmedia] MiniMax-H3 不支持画幅 {aspect},按参考素材自适应(adaptive)",
              file=sys.stderr)
    elif not has_media:
        body["ratio"] = "16:9"   # 文生视频 ratio 必填且不能 adaptive
    saved = _minimax_video_task(cfg, "/v2/video_generation", body, output)
    if return_last_frame:
        # H3 无 last_frame 返回参数,续接锚从成片本地抽取
        _extract_last_frame(saved, return_last_frame)
    return saved


# ---------------- 视频:Fal(queue.fal.run 异步队列;托管 Seedance / MiniMax H3 / Kling 等端点) ----------------

# Fal 统一队列 API(docs: fal.ai/docs/model-apis/queue):POST /{endpoint} 提交 → 返回
# request_id/status_url/response_url;GET status_url 轮询 IN_QUEUE/IN_PROGRESS/COMPLETED;
# GET response_url 取产物 JSON(video.url 为 CDN 地址)。鉴权头 Authorization: Key <FAL_KEY>。
FAL_QUEUE_BASE = "https://queue.fal.run"
FAL_TASKS = ("text-to-video", "image-to-video", "reference-to-video")
FAL_VIDEO_RATIOS = ("21:9", "16:9", "4:3", "1:1", "3:4", "9:16")
FAL_KLING_RATIOS = ("16:9", "9:16", "1:1")
# 项目档位(360p..4k)→ 各家族分辨率枚举:Seedance 2.0 = 480p/720p/1080p/4k;Seedance 2.5 =
# 480p/720p/1080p;MiniMax H3 = 480P/768P/2K/4K(2K/4K 为 768P 基底超采);Kling 无分辨率参数
FAL_SEEDANCE_RESOLUTIONS = ("480p", "720p", "1080p", "4k")
FAL_SEEDANCE25_RESOLUTIONS = ("480p", "720p", "1080p")
FAL_H3_RESOLUTION_MAP = {"360p": "480P", "480p": "480P", "720p": "768P",
                         "1080p": "2K", "4k": "4K"}
FAL_H3_MAX_TOTAL_REFS = 12   # H3 reference-to-video:图+视频+音频合计 ≤12 件
FAL_SEEDANCE_MAX_TOTAL_REFS = 12     # Seedance 2.0 reference-to-video:合计 ≤12 件
FAL_SEEDANCE25_MAX_TOTAL_REFS = 50   # Seedance 2.5 reference-to-video:合计 ≤50 件
# Wan 3.0(alibaba/wan-3.0,官方 OpenAPI 2026-09-10 抄录):三端点同款字段;分辨率 480p/720p/1080p
# (默认 1080p),aspect_ratio adaptive|16:9|4:3|1:1|3:4|9:16,duration [2,30] 整数秒(null=模型自选,
# 本模块不用),audio 布尔,seed 有效;reference-to-video 参考图 ≤10、参考视频 ≤5(合计 ≤15s,
# 每段 ≥16fps)、参考音频 ≤5(合计 ≤15s);首尾帧字段为 start_image_url/end_image_url
FAL_WAN_RESOLUTIONS = ("480p", "720p", "1080p")
FAL_WAN_RATIOS = ("16:9", "4:3", "1:1", "3:4", "9:16")
FAL_WAN_MAX_IMAGE_REFS = 10
FAL_WAN_MAX_VIDEO_REFS = 5
FAL_WAN_MAX_AUDIO_REFS = 5
FAL_WAN_REF_TOTAL_S = 15.2   # 参考视频 / 参考音频各自合计硬限(同 Seedance 2.0 的 15s+容差口径)
# Kling 4.0(kling/v4,官方 OpenAPI 2026-10-26 抄录):文生 / 图生 / 参考生三端点;duration [3,30] 整数秒
# (默认 5),resolution 720p/1080p(默认 1080p),无 seed / generate_audio;文生 aspect_ratio 16:9|9:16|1:1|21:9,
# 图生画幅随首帧(无该字段),参考生另有 auto;首尾帧字段 start_image_url/end_image_url;参考生 image_urls ≤10、
# video_urls ≤5(每段 3-30s、合计 ≤30s,宽高均 ≥700px、长边 ≤4553、宽高比 0.4-2.5、23.9-60fps),不收参考音频;
# 提示词用 @Image1 / @Video1 点名参考素材(elements / multi_prompt 本模块不用)
FAL_KLING4_RESOLUTIONS = ("720p", "1080p")
FAL_KLING4_RATIOS = ("16:9", "9:16", "1:1", "21:9")
FAL_KLING4_MAX_IMAGE_REFS = 10
FAL_KLING4_MAX_VIDEO_REFS = 5
FAL_KLING4_REF_VIDEO_MIN_S = 3.0
FAL_KLING4_REF_VIDEO_MAX_S = 30.05   # 单段与合计同一上限(30s + 平台容差)
FAL_KLING4_REF_VIDEO_MIN_SIDE = 700
FAL_KLING4_REF_VIDEO_MAX_SIDE = 4553
FAL_KLING4_REF_VIDEO_FPS = (23.9, 60.05)
KLING4_REF_VIDEO_CACHE_DIR = RUNTIME_DIR / "kling4_ref_videos"
# MiniMax H3 Max Lip Sync(minimax/h3-max/lip-sync/image-to-video,官方 OpenAPI 2026-09-20 抄录):
# 入参只有 image_url(宽高比 0.4-2.5)+ audio_url(≥5s;超 14.8s 平台自动截到前 14.8s,成片时长=音频时长)
# + resolution 480P/768P/1080P/2K(默认 768P)+ enable_transcription + seed;没有 prompt / duration / aspect_ratio
FAL_LIPSYNC_RESOLUTION_MAP = {"360p": "480P", "480p": "480P", "720p": "768P", "768p": "768P",
                              "1080p": "1080P", "2k": "2K", "4k": "2K"}
FAL_LIPSYNC_MIN_AUDIO_S = 5.0
FAL_LIPSYNC_MAX_AUDIO_S = 14.8


def _is_fal_kling4(model: str) -> bool:
    """Fal 托管的 Kling 4.0(kling/v4 及其 *-to-video 端点;fal-ai/kling-video/v4 写法一并认)。"""
    return bool(re.match(r"(?:fal-ai/)?kling(?:-video)?/v4(?:/|$)", (model or "").strip().lower()))


def _kling4_prompt(prompt: str) -> str:
    """项目提示词换成 Kling 4.0 文档写法:参考素材点名([Image N] / @Image N、[Video N] / @Video N)→ @Image1 / @Video1;
    团队 `{台词}` 记号 → 引号“台词”(官方:对白写在引号里),`{}` 外已套的引号不重复。"""
    text = re.sub(r"\[(image|video)\s*(\d+)\]|@\s*(image|video)\s*(\d+)",
                  lambda m: f"@{(m.group(1) or m.group(3)).capitalize()}{m.group(2) or m.group(4)}",
                  prompt or "", flags=re.IGNORECASE)
    return re.sub(r"[“\"]?\{([^{}\n]+)\}[”\"]?", r"“\1”", text)


def _kling4_prepare_ref_videos(paths: list) -> list[str]:
    """Fal Kling 4.0 参考视频提交前预检 + 整理,返回可上传的文件路径(与输入同序)。
    每段 3-30s、合计 ≤30s、宽高比 0.4-2.5 不合规直接报错(不计费);宽或高 <700px(白模 camera.mp4 为 960x540)
    按短边 720 等比放大、长边 >4553 等比缩小、帧率不在 23.9-60 的转 24fps,用 ffmpeg 转 h264 mp4(音轨转 aac 保留);
    结果按 (路径, mtime, size, 目标规格) 缓存在 RUNTIME_DIR/kling4_ref_videos,重试不重转。
    ffprobe 测不出规格时跳过该段预检原样上传(交由 Fal 拒绝)。"""
    probed, total = [], 0.0
    for p in paths:
        src = Path(str(p))
        if not src.is_file():
            raise RuntimeError(f"参考视频不存在: {p}")
        meta, dur = _probe_video_meta(str(src)), _audio_duration_s(str(src))
        if meta is None or dur is None:
            print(f"[genmedia] 无法实测参考视频 {src.name} 的规格(ffprobe 不可用或文件损坏),"
                  "跳过 Kling 4.0 预检原样上传", file=sys.stderr)
        else:
            if dur + 1e-6 < FAL_KLING4_REF_VIDEO_MIN_S or dur > FAL_KLING4_REF_VIDEO_MAX_S:
                raise RuntimeError(f"Fal Kling 4.0 参考视频每段须 3-30 秒,{src.name} 实测 {dur:.2f}s")
            w, h = meta["width"], meta["height"]
            if not 0.4 <= w / max(h, 1) <= 2.5:
                raise RuntimeError(f"Fal Kling 4.0 参考视频宽高比须在 0.4-2.5,{src.name} 为 {w}x{h}")
            total += dur
        probed.append((src, meta if dur is not None else None))
    if total > FAL_KLING4_REF_VIDEO_MAX_S:
        raise RuntimeError(f"Fal Kling 4.0 参考视频合计须 ≤30s,实测 {total:.1f}s;请先截短或减少段数")
    out = []
    for src, meta in probed:
        if meta is None:
            out.append(str(src))
            continue
        w, h, fps = meta["width"], meta["height"], meta["fps"]
        scale = (720 / min(w, h) if min(w, h) < FAL_KLING4_REF_VIDEO_MIN_SIDE else
                 FAL_KLING4_REF_VIDEO_MAX_SIDE / max(w, h) if max(w, h) > FAL_KLING4_REF_VIDEO_MAX_SIDE else 1.0)
        nw, nh = (int(round(w * scale / 2)) * 2, int(round(h * scale / 2)) * 2) if scale != 1.0 else (w, h)
        fix_fps = not FAL_KLING4_REF_VIDEO_FPS[0] <= fps <= FAL_KLING4_REF_VIDEO_FPS[1]
        if (nw, nh) == (w, h) and not fix_fps:
            out.append(str(src))
            continue
        st = src.stat()
        digest = hashlib.sha1(f"{src.resolve()}|{st.st_mtime_ns}|{st.st_size}|{nw}x{nh}|{fix_fps}"
                              .encode()).hexdigest()[:16]
        dst = KLING4_REF_VIDEO_CACHE_DIR / f"{src.stem}-{digest}.mp4"
        if not dst.is_file():
            KLING4_REF_VIDEO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            vf = (["fps=24"] if fix_fps else []) + ([f"scale={nw}:{nh}:flags=lanczos"] if (nw, nh) != (w, h) else [])
            tmp = dst.with_suffix(".part.mp4")
            cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vf", ",".join(vf),
                   "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
            cmd += ["-c:a", "aac", "-b:a", "128k"] if meta["has_audio"] else ["-an"]
            cmd += ["-movflags", "+faststart", str(tmp)]
            try:
                subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=600)
            except FileNotFoundError as exc:
                raise RuntimeError("ffmpeg 不可用,无法把参考视频整理成 Fal Kling 4.0 要求的规格"
                                   "(宽高均 ≥700px、23.9-60fps)") from exc
            except subprocess.CalledProcessError as exc:
                raise RuntimeError(f"参考视频 {src.name} 转码失败: {(exc.stderr or '')[-400:]}") from exc
            tmp.replace(dst)
        print(f"[genmedia] Fal Kling 4.0 参考视频须宽高均 ≥700px、23.9-60fps:{src.name}({w}x{h} {fps:g}fps)"
              f"已转为 {nw}x{nh}{' 24fps' if fix_fps else ''} 后上传", file=sys.stderr)
        out.append(str(dst))
    return out


def _fal_family(model: str) -> str:
    """按模型 ID 识别请求体家族:seedance / h3(MiniMax H3 系列)/ kling4(Kling 4.0)/ kling(Kling 3.0 等)/
    wan(阿里 Wan 3.0)/ generic(其它端点:先按 Fal 模型目录里该端点的参数表组请求体,见 _fal_catalog_video_body;
    目录里没有才按 fal 常见字段名 prompt/image_url/end_image_url/duration/resolution/aspect_ratio/seed 尽力映射)。"""
    m = (model or "").lower()
    if "seedance" in m:
        return "seedance"
    if "lip-sync" in m or "lipsync" in m:   # 须先于 h3:minimax/h3-max/lip-sync 入参完全不同(图+音频,无提示词)
        return "lipsync"
    if "minimax" in m and "h3" in m:
        return "h3"
    if _is_fal_kling4(m):   # 须先于 kling:4.0 时长整数 3-30s、有分辨率、收参考素材,与 3.0 请求体不同
        return "kling4"
    if "kling" in m:
        return "kling"
    if "wan-3" in m or "wan3" in m:   # 仅 Wan 3.x(Fal 上的 wan-2.x 端点字段不同,走 generic)
        return "wan"
    return "generic"


def _fal_task(first: str, last: str, refs, audio_refs, video_refs) -> str:
    """按输入决定任务段:有参考素材 → reference-to-video;有首/尾帧 → image-to-video;否则文生视频。"""
    if refs or audio_refs or video_refs:
        return "reference-to-video"
    if first or last:
        return "image-to-video"
    return "text-to-video"


def _fal_endpoint(model: str, task: str) -> str:
    """模型 ID 为家族前缀(bytedance/seedance-2.0、minimax/h3、fal-ai/kling-video/v3/pro、alibaba/wan-3.0)时
    按任务补 /text-to-video|image-to-video|reference-to-video;「自定义…」填的完整端点 ID
    (末段以 -to-video 结尾)原样使用,不按输入切换任务(输入与端点不匹配由 Fal 侧报 422)。"""
    mid = (model or "").strip().strip("/")
    if not mid:
        raise RuntimeError("Fal 渠道未选择模型")
    if mid.rsplit("/", 1)[-1].endswith("-to-video"):
        return mid
    return f"{mid}/{task}"


def _fal_plan(cfg, first, last, refs, audio_refs, video_refs) -> tuple[str, str, str]:
    """(family, task, endpoint);dry-run 与正式提交共用。"""
    if _fal_family(cfg["model"]) == "lipsync":   # 对口型只有 image-to-video 一个端点
        return "lipsync", "image-to-video", _fal_endpoint(cfg["model"], "image-to-video")
    task = _fal_task(first, last, refs, audio_refs, video_refs)
    return _fal_family(cfg["model"]), task, _fal_endpoint(cfg["model"], task)


def _fal_int_duration(duration, lo: int, hi: int, default: int, label: str) -> int:
    d = int(round(duration)) if duration else default
    if duration and d != duration:
        print(f"[genmedia] {label} 时长需整数,{duration} 取整为 {d}", file=sys.stderr)
    if not lo <= d <= hi:
        raise RuntimeError(f"{label} 时长须在 [{lo},{hi}] 整数秒,收到 {d}")
    return d


def _fal_lipsync_body(cfg, prompt, first, last, duration, resolution, aspect, seed,
                      refs, audio_refs, video_refs, to_url) -> tuple[str, dict]:
    """MiniMax H3 Max Lip Sync:一张人物图(--first,未给则取第 1 张 --ref)+ 一段音频(--audio-ref),
    成片口型对齐该音频、时长随音频;提示词/时长/画幅该端点都不收。"""
    image = first or (refs[0] if refs else "")
    if not image:
        raise RuntimeError("Fal MiniMax H3 Max Lip Sync 需要一张人物图:用 --first(或 --ref)传入")
    if len(audio_refs) != 1:
        raise RuntimeError(f"Fal MiniMax H3 Max Lip Sync 需要且只收 1 段驱动音频(--audio-ref),收到 {len(audio_refs)}")
    if last or video_refs or len(refs) > (0 if first else 1):
        raise RuntimeError("Fal MiniMax H3 Max Lip Sync 只收 1 张图 + 1 段音频,不支持尾帧/参考视频/多张参考图")
    dur = _audio_duration_s(audio_refs[0])
    if dur is not None and dur < FAL_LIPSYNC_MIN_AUDIO_S:
        raise RuntimeError(f"Fal MiniMax H3 Max Lip Sync 驱动音频须 ≥{FAL_LIPSYNC_MIN_AUDIO_S:g}s,实测 {dur:.2f}s")
    if dur is not None and dur > FAL_LIPSYNC_MAX_AUDIO_S:
        print(f"[genmedia] Lip Sync 驱动音频 {dur:.2f}s 超过 {FAL_LIPSYNC_MAX_AUDIO_S}s,平台只取前 "
              f"{FAL_LIPSYNC_MAX_AUDIO_S}s(成片同长)", file=sys.stderr)
    if (prompt or "").strip():
        print("[genmedia] Fal MiniMax H3 Max Lip Sync 端点无 prompt 入参,提示词已忽略", file=sys.stderr)
    if duration or aspect:
        print("[genmedia] Lip Sync 成片时长随音频、画幅随图片,--duration/--aspect 已忽略", file=sys.stderr)
    body: dict = {"image_url": to_url(image), "audio_url": to_url(audio_refs[0])}
    res = (resolution or "").lower()
    if res:
        mapped = FAL_LIPSYNC_RESOLUTION_MAP.get(res)
        if not mapped:
            raise RuntimeError(f"Fal MiniMax H3 Max Lip Sync 分辨率无法映射 {res}"
                               f"(可映射档位:{'/'.join(sorted(FAL_LIPSYNC_RESOLUTION_MAP))})")
        if mapped != res.upper():
            print(f"[genmedia] Lip Sync 分辨率 {res} 已映射为 {mapped}", file=sys.stderr)
        body["resolution"] = mapped
    if seed is not None:
        body["seed"] = seed
    return _fal_endpoint(cfg["model"], "image-to-video"), body


def _fal_catalog_video_body(cfg, task, prompt, first, last, duration, resolution, aspect, seed,
                            refs, audio_refs, gen_audio, video_refs, to_url, video_to_url):
    """没有内置映射的 Fal 视频模型(家族 generic):按 Fal 模型目录里该端点的参数表组请求体——只发它收的字段,
    时长 / 分辨率 / 画幅取它可选值里最接近的,首尾帧与参考素材用它的字段名;同模型的端点按本次输入挑
    (带尾帧而图生端点不收尾帧时改用 first-last-frame-to-video)。目录里没有或连不上 → None,回落旧的通用映射。"""
    from modules import fal_models
    try:
        entry = fal_models.resolve_video(cfg["model"], task, needs_last=bool(last),
                                         api_key=cfg.get("api_key") or "")
    except fal_models.CatalogUnavailable as e:
        print(f"[genmedia] {e};改按通用字段名组请求体", file=sys.stderr, flush=True)
        return None
    if not entry:
        return None
    body, notes = fal_models.shape_video(
        entry, prompt=prompt, duration=duration, resolution=resolution, aspect=aspect, seed=seed,
        gen_audio=gen_audio, first=first, last=last, refs=refs, video_refs=video_refs, audio_refs=audio_refs,
        to_url=to_url, video_to_url=video_to_url)
    _fal_catalog_notes(entry["endpoint_id"], notes)
    return entry["endpoint_id"], body


def _fal_video_body(cfg, prompt, first, last, duration, resolution, aspect, seed,
                    refs, audio_refs, gen_audio, video_refs=None,
                    to_url=None, video_to_url=None) -> tuple[str, dict]:
    """构造 Fal 请求体并返回 (endpoint, body)。to_url/video_to_url 可替换文件 URL 化逻辑
    (dry-run 不内联文件);图片/音频默认内联 data URI(Fal 文档明确接受),参考视频体积大,
    与方舟/MiniMax 同策略走对象存储预签名 URL。"""
    to_url = to_url or _file_to_data_url
    video_to_url = video_to_url or _storage_upload_url
    refs, audio_refs, video_refs = list(refs or []), list(audio_refs or []), list(video_refs or [])
    if _fal_family(cfg["model"]) == "lipsync":   # 图+音频同传,不适用下面的互斥规则
        return _fal_lipsync_body(cfg, prompt, first, last, duration, resolution, aspect, seed,
                                 refs, audio_refs, video_refs, to_url)
    if (refs or video_refs or audio_refs) and (first or last):
        raise RuntimeError("首帧/尾帧与参考素材(--ref/--ref-video/--audio-ref)是互斥模式,不能同时传")
    if last and not first:
        raise RuntimeError("Fal 首尾帧模式须同时给首帧(image_url),仅尾帧不受支持")
    family, task, endpoint = _fal_plan(cfg, first, last, refs, audio_refs, video_refs)
    model = cfg["model"]
    res = (resolution or "").lower()
    if family == "generic":
        shaped = _fal_catalog_video_body(cfg, task, prompt, first, last, duration, res, aspect, seed,
                                         refs, audio_refs, gen_audio, video_refs, to_url, video_to_url)
        if shaped:
            return shaped
    body: dict = {"prompt": prompt}
    if family == "seedance":
        is_v25 = _seedance_gen(model) >= 2.5
        max_i, max_v, max_a, max_total = (
            (V25_MAX_VIDEO_REFS, V25_MAX_VIDEOIN_REFS, V25_MAX_AUDIO_REFS, FAL_SEEDANCE25_MAX_TOTAL_REFS)
            if is_v25 else (MAX_VIDEO_REFS, MAX_VIDEOIN_REFS, MAX_AUDIO_REFS, FAL_SEEDANCE_MAX_TOTAL_REFS))
        if len(refs) > max_i:
            raise RuntimeError(f"Fal Seedance 参考图最多 {max_i} 张,收到 {len(refs)}")
        if len(video_refs) > max_v:
            raise RuntimeError(f"Fal Seedance 参考视频最多 {max_v} 个,收到 {len(video_refs)}")
        if len(audio_refs) > max_a:
            raise RuntimeError(f"Fal Seedance 参考音频最多 {max_a} 段,收到 {len(audio_refs)}")
        if len(refs) + len(video_refs) + len(audio_refs) > max_total:
            raise RuntimeError(f"Fal Seedance 参考素材合计最多 {max_total} 件")
        if task == "reference-to-video" and not (refs or video_refs):
            raise RuntimeError("Fal Seedance 参考模式至少要 1 张参考图或 1 个参考视频(仅参考音频不受支持)")
        if res:
            if res == "360p":
                print("[genmedia] Fal Seedance 无 360p 档,已就近映射为 480p", file=sys.stderr)
                res = "480p"
            allowed = FAL_SEEDANCE25_RESOLUTIONS if is_v25 else FAL_SEEDANCE_RESOLUTIONS
            if res not in allowed:
                if is_v25 and res == "4k":
                    print("[genmedia] Fal Seedance 2.5 最高 1080p,4k 已压到 1080p", file=sys.stderr)
                    res = "1080p"
                else:
                    raise RuntimeError(f"Fal Seedance 分辨率仅支持 {'/'.join(allowed)},收到 {res}")
            body["resolution"] = res
        body["duration"] = str(_fal_int_duration(duration, 4, 30 if is_v25 else 15, 5,
                                                 "Fal Seedance")) if duration else "auto"
        if aspect:
            if aspect in FAL_VIDEO_RATIOS:
                body["aspect_ratio"] = aspect
            else:
                print(f"[genmedia] Fal Seedance 不支持画幅 {aspect},按素材自适应(auto)", file=sys.stderr)
        if gen_audio is not None:
            body["generate_audio"] = bool(gen_audio)
        if seed is not None:
            print("[genmedia] Fal Seedance 端点无 seed 入参,--seed 已忽略(产物 seed 见日志)",
                  file=sys.stderr)
        if task == "image-to-video":
            body["image_url"] = to_url(first)
            if last:
                body["end_image_url"] = to_url(last)
        elif task == "reference-to-video":
            if refs:
                body["image_urls"] = [to_url(p) for p in refs]
            if video_refs:
                body["video_urls"] = [video_to_url(p) for p in video_refs]
            if audio_refs:
                body["audio_urls"] = [to_url(p) for p in audio_refs]
    elif family == "h3":
        # H3 Max Turbo(速度优先版)只有 text-/image-to-video 端点,分辨率仅 480P/768P
        turbo = "turbo" in model.lower()
        if turbo and task == "reference-to-video":
            raise RuntimeError("Fal MiniMax H3 Max Turbo 无 reference-to-video 端点,不支持参考素材"
                               "(--ref/--ref-video/--audio-ref),请改用首尾帧模式或换 minimax/h3-max")
        if len(refs) + len(video_refs) + len(audio_refs) > FAL_H3_MAX_TOTAL_REFS:
            raise RuntimeError(f"Fal MiniMax H3 参考素材(图+视频+音频)合计最多 {FAL_H3_MAX_TOTAL_REFS} 件")
        if gen_audio is False:
            print("[genmedia] MiniMax H3 原生音画同生,不支持关闭 generate_audio,已忽略", file=sys.stderr)
        body["duration"] = _fal_int_duration(duration, 4, 15, 5, "Fal MiniMax H3")
        if res:
            mapped = FAL_H3_RESOLUTION_MAP.get(res)
            if not mapped:
                raise RuntimeError(f"Fal MiniMax H3 分辨率无法映射 {res}"
                                   f"(可映射档位:{'/'.join(sorted(FAL_H3_RESOLUTION_MAP))})")
            if turbo and mapped not in ("480P", "768P"):
                print(f"[genmedia] Fal MiniMax H3 Max Turbo 仅 480P/768P,{res} 已压到 768P", file=sys.stderr)
                mapped = "768P"
            elif mapped != res.upper():
                print(f"[genmedia] Fal MiniMax H3 分辨率 {res} 已映射为 {mapped}", file=sys.stderr)
            body["resolution"] = mapped
        if seed is not None:
            body["seed"] = seed
        if task == "image-to-video":
            body["image_url"] = to_url(first)
            if last:
                body["end_image_url"] = to_url(last)
            if aspect:
                print(f"[genmedia] Fal MiniMax H3 首尾帧模式画幅随图片,--aspect {aspect} 已忽略",
                      file=sys.stderr)
        else:
            if aspect and aspect in FAL_VIDEO_RATIOS:
                body["aspect_ratio"] = aspect
            elif aspect:
                if task == "text-to-video":
                    raise RuntimeError(f"Fal MiniMax H3 文生视频画幅仅支持 "
                                       f"{'/'.join(FAL_VIDEO_RATIOS)},收到 {aspect}")
                print(f"[genmedia] Fal MiniMax H3 不支持画幅 {aspect},按参考素材自适应(adaptive)",
                      file=sys.stderr)
            if task == "reference-to-video":
                if refs:
                    body["reference_image_urls"] = [to_url(p) for p in refs]
                if video_refs:
                    body["reference_video_urls"] = [video_to_url(p) for p in video_refs]
                if audio_refs:
                    body["reference_audio_urls"] = [to_url(p) for p in audio_refs]
    elif family == "kling4":
        if audio_refs:
            raise RuntimeError("Fal Kling 4.0 不收参考音频(--audio-ref),参考模式只收参考图与参考视频")
        if len(refs) > FAL_KLING4_MAX_IMAGE_REFS:
            raise RuntimeError(f"Fal Kling 4.0 参考图最多 {FAL_KLING4_MAX_IMAGE_REFS} 张,收到 {len(refs)}")
        if len(video_refs) > FAL_KLING4_MAX_VIDEO_REFS:
            raise RuntimeError(f"Fal Kling 4.0 参考视频最多 {FAL_KLING4_MAX_VIDEO_REFS} 个,收到 {len(video_refs)}")
        body["duration"] = _fal_int_duration(duration, 3, 30, 5, "Fal Kling 4.0")
        if res:
            if res in ("360p", "480p"):
                print(f"[genmedia] Fal Kling 4.0 最低 720p,{res} 已就近映射为 720p", file=sys.stderr)
                res = "720p"
            elif res in ("2k", "4k"):
                print(f"[genmedia] Fal Kling 4.0 最高 1080p,{res} 已压到 1080p", file=sys.stderr)
                res = "1080p"
            if res not in FAL_KLING4_RESOLUTIONS:
                raise RuntimeError(f"Fal Kling 4.0 分辨率仅支持 {'/'.join(FAL_KLING4_RESOLUTIONS)},收到 {res}")
            body["resolution"] = res
        if gen_audio is not None:
            print("[genmedia] Fal Kling 4.0 端点无 generate_audio 开关,--generate-audio 已忽略", file=sys.stderr)
        if seed is not None:
            print("[genmedia] Fal Kling 4.0 端点无 seed 入参,--seed 已忽略", file=sys.stderr)
        if task == "image-to-video":
            if aspect:
                print(f"[genmedia] Fal Kling 4.0 首尾帧模式画幅随首帧,--aspect {aspect} 已忽略", file=sys.stderr)
            body["start_image_url"] = to_url(first)
            if last:
                body["end_image_url"] = to_url(last)
        elif task == "text-to-video":
            if aspect:
                if aspect not in FAL_KLING4_RATIOS:
                    raise RuntimeError(f"Fal Kling 4.0 文生视频画幅仅支持 {'/'.join(FAL_KLING4_RATIOS)},收到 {aspect}")
                body["aspect_ratio"] = aspect
        else:
            if aspect in FAL_KLING4_RATIOS:
                body["aspect_ratio"] = aspect
            elif aspect:
                print(f"[genmedia] Fal Kling 4.0 不支持画幅 {aspect}(可选 {'/'.join(FAL_KLING4_RATIOS)}),"
                      "按参考素材自适应(auto)", file=sys.stderr)
                body["aspect_ratio"] = "auto"
            body["prompt"] = _kling4_prompt(prompt)
            if refs:
                body["image_urls"] = [to_url(p) for p in refs]
            if video_refs:
                body["video_urls"] = [video_to_url(p) for p in _kling4_prepare_ref_videos(video_refs)]
    elif family == "kling":
        if task == "reference-to-video":
            raise RuntimeError("Fal Kling 3.0 端点不支持参考素材(--ref/--ref-video/--audio-ref),"
                               "请改用首尾帧模式,或换 Kling 4.0(kling/v4)/ Seedance / MiniMax H3")
        body["duration"] = str(_fal_int_duration(duration, 3, 15, 5, "Fal Kling"))
        if gen_audio is not None:
            body["generate_audio"] = bool(gen_audio)
        if res:
            print(f"[genmedia] Fal Kling 端点无分辨率参数,--resolution {res} 已忽略", file=sys.stderr)
        if seed is not None:
            print("[genmedia] Fal Kling 端点无 seed 入参,--seed 已忽略", file=sys.stderr)
        if task == "image-to-video":
            body["start_image_url"] = to_url(first)
            if last:
                body["end_image_url"] = to_url(last)
        elif aspect:
            if aspect not in FAL_KLING_RATIOS:
                raise RuntimeError(f"Fal Kling 文生视频画幅仅支持 {'/'.join(FAL_KLING_RATIOS)},收到 {aspect}")
            body["aspect_ratio"] = aspect
    elif family == "wan":
        # Wan 3.0:三端点字段同款(见 FAL_WAN_* 注释);参考模式字段名与 H3 同为 reference_*_urls
        if len(refs) > FAL_WAN_MAX_IMAGE_REFS:
            raise RuntimeError(f"Fal Wan 3.0 参考图最多 {FAL_WAN_MAX_IMAGE_REFS} 张,收到 {len(refs)}")
        if len(video_refs) > FAL_WAN_MAX_VIDEO_REFS:
            raise RuntimeError(f"Fal Wan 3.0 参考视频最多 {FAL_WAN_MAX_VIDEO_REFS} 个,收到 {len(video_refs)}")
        if len(audio_refs) > FAL_WAN_MAX_AUDIO_REFS:
            raise RuntimeError(f"Fal Wan 3.0 参考音频最多 {FAL_WAN_MAX_AUDIO_REFS} 段,收到 {len(audio_refs)}")
        # 参考视频 / 参考音频各自合计 ≤15s(官方硬限;ffprobe 不可用则跳过交 Fal 拒绝)
        for kind, paths in (("参考视频", video_refs), ("参考音频", audio_refs)):
            durs = [_audio_duration_s(str(p)) for p in paths if Path(str(p)).is_file()]
            if paths and len(durs) == len(paths) and all(d is not None for d in durs) \
                    and sum(durs) > FAL_WAN_REF_TOTAL_S:
                detail = "、".join(f"{Path(p).name}={d:.1f}s" for p, d in zip(paths, durs))
                raise RuntimeError(f"Fal Wan 3.0 {kind}总时长 {sum(durs):.1f}s 超过硬限 15s:{detail};请先截短")
        body["duration"] = _fal_int_duration(duration, 2, 30, 5, "Fal Wan 3.0")
        if gen_audio is not None:
            body["audio"] = bool(gen_audio)
        if res:
            if res == "360p":
                print("[genmedia] Fal Wan 3.0 无 360p 档,已就近映射为 480p", file=sys.stderr)
                res = "480p"
            elif res == "4k":
                print("[genmedia] Fal Wan 3.0 最高 1080p,4k 已压到 1080p", file=sys.stderr)
                res = "1080p"
            if res not in FAL_WAN_RESOLUTIONS:
                raise RuntimeError(f"Fal Wan 3.0 分辨率仅支持 {'/'.join(FAL_WAN_RESOLUTIONS)},收到 {res}")
            body["resolution"] = res
        if seed is not None:
            body["seed"] = seed
        if aspect:
            if task == "image-to-video":
                print(f"[genmedia] Fal Wan 3.0 首尾帧模式画幅随图片(adaptive),--aspect {aspect} 已忽略",
                      file=sys.stderr)
            elif aspect in FAL_WAN_RATIOS:
                body["aspect_ratio"] = aspect
            else:
                print(f"[genmedia] Fal Wan 3.0 不支持画幅 {aspect}(可选 {'/'.join(FAL_WAN_RATIOS)}),"
                      "按素材自适应(adaptive)", file=sys.stderr)
        if task == "image-to-video":
            body["start_image_url"] = to_url(first)
            if last:
                body["end_image_url"] = to_url(last)
        elif task == "reference-to-video":
            if refs:
                body["reference_image_urls"] = [to_url(p) for p in refs]
            if video_refs:
                body["reference_video_urls"] = [video_to_url(p) for p in video_refs]
            if audio_refs:
                body["reference_audio_urls"] = [to_url(p) for p in audio_refs]
    else:
        # 未知端点:按 fal 通用字段名尽力映射,仅支持文生/首尾帧;参考素材不映射(字段名因端点而异)
        if task == "reference-to-video":
            raise RuntimeError(f"Fal 自定义端点 {model} 的参考素材字段未知,genmedia 仅对 Seedance /"
                               " MiniMax H3 / Wan 3.0 / Kling 4.0 支持 --ref/--ref-video/--audio-ref")
        if duration:
            body["duration"] = _fal_int_duration(duration, 1, 60, 5, "Fal")
        if res:
            body["resolution"] = res
        if aspect:
            body["aspect_ratio"] = aspect
        if seed is not None:
            body["seed"] = seed
        if gen_audio is not None:
            body["generate_audio"] = bool(gen_audio)
        if task == "image-to-video":
            body["image_url"] = to_url(first)
            if last:
                body["end_image_url"] = to_url(last)
    return endpoint, body


# ---- 在途任务台账(2026-10-06;目前只有 Fal 渠道用) ----
# 任务一建成、开始轮询之前,就把 request_id / status_url / response_url 写进
# data/.videoagents/pending_tasks/<输出绝对路径的 sha1>.json;产物下载完(或任务明确失败)才删。
# 进程中途被掐(工具超时、Agent 寿命到)后,同一条命令原样重跑会按台账续接同一个任务,不重新提交、不重复计费;
# `reclaim --output <原路径>` 则是「只查询 + 下载、绝不提交」的取回入口。
# 「同一条命令」按请求指纹判:端点 + 请求体,其中预签名 URL 去掉签名参数、内联 data URI 取摘要、seed 不计
# (不带 --seed 时每次运行随机取,计入就永远对不上)。请求内容变了 = 另一个任务,不续接。
PENDING_TASK_DIR = RUNTIME_DIR / "pending_tasks"
PENDING_TASK_STALE_S = 6 * 3600    # 续接时任务仍未完成、且提交已超过这么久 → 当它卡死,放弃并重新提交


def _pending_task_path(output: str) -> Path:
    return PENDING_TASK_DIR / (hashlib.sha1(os.path.abspath(output).encode("utf-8")).hexdigest()[:20] + ".json")


def _pending_task_read(output: str) -> dict | None:
    try:
        rec = json.loads(_pending_task_path(output).read_text(encoding="utf-8"))
    except Exception:
        return None
    return rec if isinstance(rec, dict) else None


def _pending_task_write(output: str, rec: dict) -> None:
    path = _pending_task_path(output)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except OSError as e:
        print(f"[genmedia] 在途任务记录写入失败(本次不影响生成,中断后无法自动续接):{e}", file=sys.stderr)


def _pending_task_clear(output: str) -> None:
    if output:
        _pending_task_path(output).unlink(missing_ok=True)


def _request_fingerprint(endpoint: str, body: dict) -> str:
    def norm(value):
        if isinstance(value, dict):
            return {k: norm(value[k]) for k in sorted(value) if k != "seed"}
        if isinstance(value, list):
            return [norm(v) for v in value]
        if isinstance(value, str):
            if value.startswith("data:"):
                return "data:" + hashlib.sha1(value.encode("utf-8")).hexdigest()
            if value.startswith(("http://", "https://")):
                return value.split("?", 1)[0]
        return value
    raw = json.dumps([endpoint, norm(body)], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class _FalRequestGone(RuntimeError):
    """续接的旧任务已不可用(查询被拒 / 结果过期 / 卡死太久),调用方决定是否重新提交。"""


def _fal_wait(headers: dict, rec: dict, timeout: int, kind: str, poll: float | None = None,
              output: str = "", resumed: bool = False) -> dict:
    """轮询 Fal 任务到 COMPLETED 并返回 response JSON。resumed=True 是续接旧任务:先查一次再等,
    查询 / 取结果被拒(4xx)或任务过久仍未完成时抛 _FalRequestGone。"""
    rid = rec["request_id"]

    def gone(e: BaseException) -> bool:
        return resumed and isinstance(e, _HTTPStatusError) and 400 <= e.status < 500 and e.status not in (408, 429)

    started = time.time()
    deadline = started + timeout
    last_status, last_beat = "", started
    skip_sleep = resumed
    while time.time() < deadline:
        if not skip_sleep:
            time.sleep(poll if poll is not None else VIDEO_POLL_INTERVAL)
        skip_sleep = False
        try:
            st = _get_json(rec["status_url"], headers)
        except Exception as e:
            if gone(e):
                raise _FalRequestGone(f"查询返回 HTTP {e.status}") from e
            # 轮询瞬时失败不中止:任务已在 Fal 侧运行,中止会诱发上层重试重复计费
            print(f"[genmedia] Fal 轮询异常(继续等待):{str(e)[:200]}", file=sys.stderr, flush=True)
            continue
        status = str(st.get("status") or "")
        if status != last_status or time.time() - last_beat >= 60:
            pos = st.get("queue_position")
            print(f"[genmedia] Fal {rid} {status or '?'}"
                  f"{f' 排队位 {pos}' if pos is not None else ''} "
                  f"已等待 {int(time.time() - started)}s", file=sys.stderr, flush=True)
            last_status, last_beat = status, time.time()
        if status == "COMPLETED":
            if st.get("error"):
                _pending_task_clear(output)
                raise RuntimeError(f"Fal {kind}任务失败({st.get('error_type') or 'error'}):"
                                   f"{str(st.get('error'))[:400]}")
            try:
                return _get_json(rec["response_url"], headers, timeout=120)
            except Exception as e:
                if gone(e):
                    raise _FalRequestGone(f"取结果返回 HTTP {e.status}") from e
                raise
        if resumed and time.time() - float(rec.get("submitted_ts") or 0) > PENDING_TASK_STALE_S:
            raise _FalRequestGone(f"提交已超过 {PENDING_TASK_STALE_S // 3600} 小时仍是 {status or '未知状态'}")
    raise RuntimeError(f"Fal {kind}超时({timeout}s),request={rid};任务可能仍在 Fal 侧运行,"
                       "原命令原样重跑会续接这条任务(不重新提交)")


def _fal_queue_run(cfg, endpoint: str, body: dict, timeout: int, label: str,
                   kind: str = "视频", poll: float | None = None, output: str = "") -> dict:
    """提交 Fal 队列任务并轮询到 COMPLETED,返回 response JSON(图像/视频/音效共用;
    鉴权 Authorization: Key,status_url/response_url 以提交返回为准)。
    给了 output 就记在途任务台账:该输出路径上有同一请求的未完成任务时续接它,不重新提交;
    调用方把产物取回后须 _pending_task_clear(output)。"""
    headers = {"Authorization": f"Key {cfg['api_key']}"}
    fingerprint = _request_fingerprint(endpoint, body)
    rec = _pending_task_read(output) if output else None
    if rec and rec.get("provider") == "fal" and not (
            rec.get("fingerprint") == fingerprint and rec.get("request_id")
            and rec.get("status_url") and rec.get("response_url")):
        print(f"[genmedia] {label} 有一条未完成的 Fal 任务 {rec.get('request_id')},但本次请求内容不同,"
              "不续接,重新提交", file=sys.stderr, flush=True)
        rec = None
    if rec and rec.get("provider") == "fal":
        print(f"[genmedia] 续接未完成的 Fal 任务 {rec['request_id']}(提交于 {rec.get('submitted_at') or '?'})"
              f"→ {label}(仅查询/下载,不重新提交不重复计费)", file=sys.stderr, flush=True)
        try:
            return _fal_wait(headers, rec, timeout, kind, poll, output, resumed=True)
        except _FalRequestGone as e:
            print(f"[genmedia] 旧任务无法续接({e}),重新提交", file=sys.stderr, flush=True)
            _pending_task_clear(output)
    submit_url = f"{FAL_QUEUE_BASE}/{endpoint}"
    job = _post_json(submit_url, body, headers)
    rid = job.get("request_id")
    if not rid:
        raise RuntimeError(f"Fal {kind}任务创建失败:{json.dumps(job, ensure_ascii=False)[:400]}")
    now = time.time()
    rec = {"schema": "pending_task/1", "provider": "fal", "kind": kind, "endpoint": endpoint,
           "request_id": rid,
           "status_url": job.get("status_url") or f"{submit_url}/requests/{rid}/status",
           "response_url": job.get("response_url") or f"{submit_url}/requests/{rid}",
           "fingerprint": fingerprint, "output": os.path.abspath(output) if output else "",
           "submitted_at": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(now)), "submitted_ts": int(now)}
    if output:
        _pending_task_write(output, rec)     # 写在轮询之前,进程中途被掐也不丢任务
    print(f"[genmedia] Fal 任务已创建 {rid}({endpoint})→ {label}", file=sys.stderr, flush=True)
    return _fal_wait(headers, rec, timeout, kind, poll, output)


def _fal_save_video(res: dict, output: str) -> str:
    video = res.get("video")
    vurl = video.get("url") if isinstance(video, dict) else ""
    if not vurl:
        raise RuntimeError(f"Fal 任务成功但无视频 URL:{json.dumps(res, ensure_ascii=False)[:400]}")
    saved = _save(_decode_data_url(vurl), output)
    _pending_task_clear(output)
    return saved


def _fal_submit_and_wait(cfg, endpoint: str, body: dict, output: str) -> str:
    """提交 Fal 视频任务(或续接该输出路径上未完成的同一任务)并轮询到 COMPLETED,取 video.url 下载到 output。"""
    res = _fal_queue_run(cfg, endpoint, body, VIDEO_TIMEOUT, Path(output).name, kind="视频", output=output)
    return _fal_save_video(res, output)


def _fal_reclaim_key() -> str:
    """reclaim 只需 Fal Key:图像 / 视频段任一段填过的,或环境变量 FAL_KEY(与生效渠道无关)。"""
    try:
        raw = json.loads(CONFIG_PATH.read_text())
    except Exception:
        raw = {}
    for kind in ("video", "image"):
        key = str(((raw.get(kind) or {}).get("fal") or {}).get("api_key") or "").strip()
        if key:
            return key
    key = os.environ.get(ENV_KEYS["fal"], "").strip()
    if not key:
        raise RuntimeError("reclaim Fal 任务需要 Fal API Key:请在「🎨 生成模型」页图像或视频的 Fal 标签页填入,"
                           f"或设环境变量 {ENV_KEYS['fal']}")
    return key


def _fal_reclaim_video(rec: dict, output: str, return_last_frame: str = "") -> str:
    """按在途任务台账取回 Fal 视频任务:只查询 + 下载,任何情况下都不提交。"""
    rid = rec.get("request_id")
    if rec.get("kind") != "视频":
        raise RuntimeError(f"该输出路径上的在途 Fal 任务 {rid} 是{rec.get('kind') or '非视频'}任务,"
                           "reclaim 只取视频;原生成命令原样重跑即可续接")
    if not (rid and rec.get("status_url") and rec.get("response_url")):
        raise RuntimeError("在途任务记录不完整,无法恢复")
    print(f"[genmedia] 恢复 Fal 任务 {rid} → {Path(output).name}"
          "(仅查询/下载,不重新提交不重复计费)", file=sys.stderr, flush=True)
    headers = {"Authorization": f"Key {_fal_reclaim_key()}"}
    try:
        res = _fal_wait(headers, rec, VIDEO_TIMEOUT, "视频", None, output, resumed=True)
    except _FalRequestGone as e:
        raise RuntimeError(f"Fal 任务 {rid} 已无法恢复({e});需要重新提交时,原生成命令原样重跑") from e
    saved = _fal_save_video(res, output)
    if return_last_frame:
        _extract_last_frame(saved, return_last_frame)
    return saved


def _video_fal(cfg, prompt, first, last, duration, resolution, aspect, seed, output,
               refs=None, audio_refs=None, gen_audio=None, return_last_frame="",
               video_refs=None):
    endpoint, body = _fal_video_body(cfg, prompt, first, last, duration, resolution, aspect,
                                     seed, refs, audio_refs, gen_audio, video_refs)
    saved = _fal_submit_and_wait(cfg, endpoint, body, output)
    if return_last_frame:
        # Fal 端点无 last_frame 返回参数,续接锚从成片本地抽取
        _extract_last_frame(saved, return_last_frame)
    return saved


# ---------------- 超分:ffmpeg / 火山样片模式 / MiniMax / ComfyUI SeedVR2 / VideoAgents ----------------
# 2026-09-23 起唯一路由源 = genconfig.upscale(「生成模型」页超分段),不再跟随 video.provider。
# videoagents(2026-09-25):超分 profile(media_type=Scale,如 scale-seedvr2),与视频段同一份媒体目录

UPSCALE_PROVIDERS = ("ffmpeg", "volcengine", "minimax", "comfyui", "videoagents")
UPSCALE_FFMPEG_FILTERS = ("lanczos", "bicubic", "spline", "bilinear")
UPSCALE_FFMPEG_PRESETS = ("ultrafast", "fast", "medium", "slow", "veryslow")
UPSCALE_DEFAULTS = {"provider": "ffmpeg",
                    "ffmpeg": {"filter": "lanczos", "crf": 18, "preset": "slow"}}
UPSCALE_SHORT_SIDES = {"360p": 360, "480p": 480, "720p": 720, "1080p": 1080, "2k": 1440, "4k": 2160}


def _upscale_config() -> dict:
    """读取「生成模型」页超分段;旧版 genconfig 无该段时按默认 ffmpeg(升级后首次保存即落盘)。
    无降级开关:所选渠道失败即由 generate_upscale 抛错。"""
    try:
        up = dict(engine_compat.migrate_generation(json.loads(CONFIG_PATH.read_text())).get("upscale") or {})
    except Exception:
        up = {}
    provider = str(up.get("provider") or UPSCALE_DEFAULTS["provider"]).lower()
    if provider not in UPSCALE_PROVIDERS:
        raise RuntimeError(f"超分渠道无效: {provider},可选 {'/'.join(UPSCALE_PROVIDERS)}"
                           "(「🎨 生成模型」页超分段)")
    ff = dict(UPSCALE_DEFAULTS["ffmpeg"], **(up.get("ffmpeg") or {}))
    if ff.get("filter") not in UPSCALE_FFMPEG_FILTERS:
        ff["filter"] = "lanczos"
    if ff.get("preset") not in UPSCALE_FFMPEG_PRESETS:
        ff["preset"] = "slow"
    try:
        ff["crf"] = max(0, min(51, int(ff.get("crf", 18))))
    except (TypeError, ValueError):
        ff["crf"] = 18
    return {"provider": provider, "ffmpeg": ff,
            "comfyui": dict(up.get("comfyui") or {}),
            "videoagents": dict(up.get("videoagents") or {}), "raw": up}


# /v2/video_regeneration 仅支持 MiniMax-H3 + resolution=2K;源视频须满足 H3 768P
# 直出成片规格,不合规提交即拒——提交前用 ffprobe 预检拦下并给出修法
MINIMAX_UPSCALE_MODEL = "MiniMax-H3"
MINIMAX_UPSCALE_MIN_FRAMES = 107     # 约 4s @24fps
MINIMAX_UPSCALE_MAX_FRAMES = 362     # 约 15s @24fps
MINIMAX_UPSCALE_MAX_AREA = 768 * 1344   # 1,032,192 px


def _minimax_upscale_config() -> dict:
    """超分渠道 minimax 的凭证取「生成模型」页超分段自有的 MiniMax 标签页(upscale.minimax:
    接口区域 api_base + 两区域 Key,按 api_base 取用);环境变量 MINIMAX_API_KEY 兜底。
    请求 model 固定 MINIMAX_UPSCALE_MODEL,与配置里的 model 无关。"""
    pc = dict(_upscale_config()["raw"].get("minimax") or {})
    pc.setdefault("api_base", "https://api.minimax.io")
    pc["api_key"] = _minimax_key(pc) or os.environ.get(ENV_KEYS["minimax"], "")
    if not pc["api_key"]:
        raise RuntimeError("超分渠道 minimax 未配置 API Key(Web 控制台「🎨 生成模型」"
                           "超分段的 MiniMax 标签页填入当前接口区域的 Key,"
                           "或设环境变量 MINIMAX_API_KEY)")
    return {"provider": "minimax", **pc}


def _probe_video_meta(path: str) -> dict | None:
    """ffprobe 实测视频规格(宽高/fps/帧数/有无音轨);ffprobe 不可用/失败返回 None
    (跳过预检,交由 MiniMax 侧拒绝)。"""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error",
             "-show_entries", "stream=codec_type,width,height,r_frame_rate,nb_frames",
             "-show_entries", "format=duration", "-of", "json", path],
            capture_output=True, text=True, timeout=30)
        info = json.loads(out.stdout)
        meta = {"has_audio": False, "width": 0, "height": 0, "fps": 0.0, "frames": 0}
        for s in info.get("streams") or []:
            if s.get("codec_type") == "audio":
                meta["has_audio"] = True
            elif s.get("codec_type") == "video":
                meta["width"] = int(s.get("width") or 0)
                meta["height"] = int(s.get("height") or 0)
                num, _, den = (s.get("r_frame_rate") or "0/1").partition("/")
                meta["fps"] = float(num) / float(den) if den and float(den) else 0.0
                meta["frames"] = int(s.get("nb_frames") or 0)
        if not meta["frames"] and meta["fps"]:
            dur = float((info.get("format") or {}).get("duration") or 0)
            meta["frames"] = int(round(dur * meta["fps"]))
        return meta if meta["width"] else None
    except Exception:
        return None


def _minimax_upscale_precheck(path: str) -> None:
    """Regenerate-2K 源视频规格预检(须为 MiniMax-H3 768P 直出成片口径):
    含音轨、24fps、宽高均被 32 整除、面积 ≤768×1344、107-362 帧(约 4-15s)。"""
    meta = _probe_video_meta(path)
    if meta is None:
        print("[genmedia] 无法实测源视频规格(ffprobe 不可用?),跳过预检,"
              "不合规将被 MiniMax 侧拒绝", file=sys.stderr)
        return
    w, h = meta["width"], meta["height"]
    problems = []
    if not meta["has_audio"]:
        problems.append("缺少音轨(源视频必须含音频)")
    if round(meta["fps"]) != 24:
        problems.append(f"帧率 {meta['fps']:.2f}fps ≠ 24fps")
    if w % 32 or h % 32:
        problems.append(f"分辨率 {w}x{h} 宽高须均被 32 整除")
    if w * h > MINIMAX_UPSCALE_MAX_AREA:
        problems.append(f"面积 {w}x{h}={w * h}px 超过 {MINIMAX_UPSCALE_MAX_AREA}px(768×1344)")
    if meta["frames"] and not \
            MINIMAX_UPSCALE_MIN_FRAMES <= meta["frames"] <= MINIMAX_UPSCALE_MAX_FRAMES:
        problems.append(f"帧数 {meta['frames']} 不在 [{MINIMAX_UPSCALE_MIN_FRAMES},"
                        f"{MINIMAX_UPSCALE_MAX_FRAMES}](约 4-15s @24fps)")
    if problems:
        raise RuntimeError(
            f"源视频 {Path(path).name} 不满足 Regenerate-2K 输入规格"
            f"(须为 MiniMax-H3 768P 直出成片):{';'.join(problems)}。"
            "该超分渠道仅适用 H3 768P 生成的 clip,不合规请回退常规超分手段")


def _upscale_minimax(cfg, input_video: str, prompt: str, source_task_id: str,
                     output: str) -> str:
    if source_task_id:
        if input_video:
            raise RuntimeError("--input 与 --source-task-id 互斥:传任务 id 时无需源视频")
        body = {"model": MINIMAX_UPSCALE_MODEL, "source_task_id": source_task_id,
                "resolution": "2K"}
    else:
        p = Path(input_video or "")
        if not input_video or not p.is_file():
            raise RuntimeError(f"源视频不存在: {input_video or '(未传 --input)'}")
        if not prompt:
            raise RuntimeError("base_video 模式必须传 --prompt(该组生成时的原始 video_prompt)")
        _minimax_upscale_precheck(str(p))
        # 请求体上限 64MB:小文件 base64 内联,大文件与参考视频同策略走对象存储预签名 URL
        url = _storage_upload_url(str(p)) if p.stat().st_size > MAX_VIDEOIN_BYTES \
            else _file_to_data_url(str(p))
        body = {"model": MINIMAX_UPSCALE_MODEL, "resolution": "2K",
                "content": [{"type": "text", "text": prompt},
                            {"type": "video_url", "role": "base_video",
                             "video_url": {"url": url}}]}
    return _minimax_video_task(cfg, "/v2/video_regeneration", body, output)


SEEDVR2_WORKFLOW = "comfy/scale-seedvr2-api.json"


def _upscale_dimensions(aspect: str, resolution: str) -> tuple[int, int]:
    """目标像素尺寸 = 档位短边 × 画幅(8 的倍数取整)。"""
    ratio_text = aspect or "16:9"
    try:
        numerator, denominator = (float(x.strip()) for x in ratio_text.split(":", 1))
        ratio = numerator / denominator
        if ratio <= 0:
            raise ValueError
    except (TypeError, ValueError, ZeroDivisionError):
        raise RuntimeError(f"超分画幅无效: {aspect or ratio_text},应为如 16:9")
    short_side = UPSCALE_SHORT_SIDES.get((resolution or "1080p").lower())
    if not short_side:
        raise RuntimeError(f"超分分辨率不支持: {resolution},可选 {'/'.join(UPSCALE_SHORT_SIDES)}")
    if ratio >= 1:
        width, height = short_side * ratio, short_side
    else:
        width, height = short_side, short_side / ratio
    return max(8, round(width / 8) * 8), max(8, round(height / 8) * 8)


_seedvr2_dimensions = _upscale_dimensions   # 旧名兼容


def _upscale_target(input_video: str, resolution: str, aspect: str) -> tuple[int, int, str]:
    """目标尺寸:--aspect 给了按它;否则跟随源视频实测宽高比(无源视频时 16:9)。返回 (w, h, 画幅串)。"""
    if not aspect and input_video and Path(input_video).is_file():
        meta = _probe_video_meta(input_video)
        if meta and meta.get("width") and meta.get("height"):
            aspect = f"{meta['width']}:{meta['height']}"
    aspect = aspect or "16:9"
    w, h = _upscale_dimensions(aspect, resolution)
    return w, h, aspect


def _seedvr2_config() -> dict:
    """超分渠道 comfyui:读「生成模型」页超分段自有的 ComfyUI 连接(不再借用视频段);
    本地/Comfy Cloud 用超分段选中的 comfy/scale-* 模板(缺省 scale-seedvr2-api.json),
    RunningHub 用超分段自有的云端工作流(rh_workflow_id),节点直绑见 _apply_rh_upscale_bindings。"""
    pc = dict(_upscale_config()["comfyui"] or {})
    if not pc:
        raise RuntimeError("超分渠道 comfyui 需要先在「🎨 生成模型」页超分段配置 ComfyUI 连接")
    if not (pc.get("workflow") or "").strip():
        pc["workflow"] = SEEDVR2_WORKFLOW
    if _comfy_is_rh(pc) and not str(pc.get("rh_workflow_id") or "").strip():
        raise RuntimeError("超分渠道 comfyui(RunningHub)未选中云端超分工作流:在「🎨 生成模型」页超分段"
                           "「添加工作流」验证 SeedVR2 类工作流后选中并保存")
    return {"provider": "comfyui", **pc}


def _upscale_default_resolution() -> str:
    project = os.environ.get("VIDEOAGENTS_PROJECT", "")
    if project:
        try:
            settings = json.loads((DATA_DIR / "projects" / project / "settings.json").read_text())
            return str((settings.get("output") or {}).get("final_resolution") or "1080p")
        except Exception:
            pass
    return "1080p"


def _ffmpeg_replace(cmd: list, output: str, tag: str, what: str) -> None:
    """ffmpeg 先写 output 同目录的隐藏临时文件 `.<stem>.<随机>.<tag>.tmp<后缀>`,返回 0 且非空才 os.replace 到 output。

    输入输出是同一文件时(同一字符串 ffmpeg 直接拒绝;相对 / 绝对写法不同则 -y 先清空源文件,原片毁成 1 帧还报成功,#147)
    也安全;失败时原片不动、临时文件删掉。临时名保留后缀(ffmpeg 靠后缀选封装),随机段防同组并发撞名;
    由 ffmpeg 自建(不用 mkstemp:其 0600 权限会随 os.replace 带到成片上)。
    """
    out = Path(output)
    tmp = out.with_name(f".{out.stem}.{os.getpid()}-{uuid.uuid4().hex[:8]}.{tag}.tmp{out.suffix}")
    try:
        r = subprocess.run([*cmd, str(tmp)], capture_output=True, text=True)
        if r.returncode != 0 or not tmp.is_file() or tmp.stat().st_size == 0:
            raise RuntimeError(f"{what}:{(r.stderr or '').strip()[-400:]}")
        os.replace(tmp, out)
    finally:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass


def _upscale_ffmpeg(ff: dict, input_video: str, output: str, width: int, height: int) -> str:
    """内置非 AI 插值放大:scale 滤镜 + libx264,音轨流拷贝,fps/时长不变。输出可与输入同一文件(原位覆盖)。"""
    p = Path(input_video or "")
    if not input_video or not p.is_file():
        raise RuntimeError(f"源视频不存在: {input_video or '(未传 --input)'}")
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(p),
           "-vf", f"scale={width}:{height}:flags={ff['filter']}",
           "-c:v", "libx264", "-preset", ff["preset"], "-crf", str(ff["crf"]),
           "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart"]
    print(f"[genmedia] ffmpeg 插值放大 {p.name} → {width}x{height}"
          f"(flags={ff['filter']} crf={ff['crf']} preset={ff['preset']})", file=sys.stderr, flush=True)
    _ffmpeg_replace(cmd, output, "upscale", "ffmpeg 放大失败")
    return str(Path(output).resolve())


def _rescale_to(path: str, width: int, height: int) -> bool:
    """产物尺寸 ≠ 目标(如 MiniMax 固定 2K)时用 lanczos 缩放到成片档,原地替换;已一致返回 False。"""
    meta = _probe_video_meta(path)
    if meta and meta["width"] == width and meta["height"] == height:
        return False
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", path,
           "-vf", f"scale={width}:{height}:flags=lanczos", "-c:v", "libx264", "-preset", "slow",
           "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "copy", "-movflags", "+faststart"]
    _ffmpeg_replace(cmd, path, "rescale", "缩放到成片档失败")
    print(f"[genmedia] 产物已缩放到成片档 {width}x{height}(原 "
          f"{meta['width'] if meta else '?'}x{meta['height'] if meta else '?'})", file=sys.stderr)
    return True


def _ark_key_for(provider: str) -> dict:
    """方舟渠道(volcengine/byteplus)的 Key:视频段该渠道配置,环境变量兜底。"""
    try:
        raw = json.loads(CONFIG_PATH.read_text()).get("video") or {}
    except Exception:
        raw = {}
    pc = dict(raw.get(provider) or {})
    key = pc.get("api_key") or os.environ.get(ENV_KEYS.get(provider, ""), "")
    if not key:
        raise RuntimeError(f"超分渠道 volcengine(样片模式)需要方舟 {provider} 的 API Key:"
                           f"在「🎨 生成模型」页视频段填入,或设环境变量 {ENV_KEYS.get(provider, '')}")
    return {"provider": provider, **pc, "api_key": key,
            "model": pc.get("custom_model") or pc.get("model") or ""}


def _volc_draft_task(input_video: str, source_task_id: str) -> dict:
    """样片模式超分的 Draft 任务信息:--source-task-id 优先,否则读源 clip 同名 meta.json 的 draft_task 段。"""
    draft = {}
    if input_video:
        mp = Path(input_video).with_suffix(".meta.json")
        if mp.is_file():
            try:
                meta = json.loads(mp.read_text(encoding="utf-8"))
                draft = dict(meta.get("draft_task") or {}) if isinstance(meta, dict) else {}
            except Exception:
                draft = {}
    if source_task_id:
        draft["id"] = source_task_id
    if not draft.get("id"):
        raise RuntimeError(
            f"源 clip {Path(input_video).name if input_video else '(未传 --input)'} 未记录 Draft 任务 ID"
            "(meta.json 无 draft_task 段):该组不是样片模式生成的——样片模式须在生成前就把「生成模型 → 超分」"
            "选为火山引擎且视频渠道为方舟 Seedance 2.5、草稿档 480p;存量组只能重出草稿或改用其他超分渠道")
    ts = draft.get("created_ts")
    if isinstance(ts, (int, float)) and not isinstance(ts, bool) and time.time() - float(ts) > DRAFT_TASK_TTL_S:
        raise RuntimeError(f"Draft 任务 {draft['id']} 已超过 7 天有效期(created_at {draft.get('created_at')}),"
                           "方舟不再接受按该 ID 出原片;须重出草稿")
    return draft


def _upscale_volcengine(input_video: str, source_task_id: str, output: str, resolution: str) -> tuple[str, dict]:
    """Seedance 2.5 样片模式出原片:POST /contents/generations/tasks,content 只放 draft_task.id,
    resolution 取成片档,只认 1080p / 4k(官方 2026-11 起:基于 Draft 出正式视频支持 1080p 或 4K,其余报错;
    提示词/素材/时长/画幅/seed/音频由模型自动复用,禁止再传)。"""
    resolution = (resolution or "").lower()
    if resolution not in DRAFT_FINAL_RESOLUTIONS:
        raise RuntimeError(f"样片模式出原片仅支持 1080p / 4k,当前成片档 {resolution or '-'}:"
                           "请把「输出设置」成片分辨率改为 1080p 或 4k,或改用其他超分渠道")
    draft = _volc_draft_task(input_video, source_task_id)
    cfg = _ark_key_for(draft.get("provider") or "volcengine")
    model = draft.get("model") or cfg.get("model")
    if not model or _seedance_gen(model) < 2.5:
        raise RuntimeError(f"Draft 任务 {draft['id']} 记录的模型 {model or '-'} 不是 Seedance 2.5,无法按样片出原片")
    cfg["model"] = model
    body = {"model": model,
            "content": [{"type": "draft_task", "draft_task": {"id": draft["id"]}}],
            "resolution": resolution}
    tasks_url = f"{_ark_base(cfg)}/contents/generations/tasks"
    headers = {"Authorization": f"Bearer {cfg['api_key']}"}
    print(f"[genmedia] 样片模式出原片:Draft {draft['id']} → {resolution}({model})", file=sys.stderr, flush=True)
    task = _post_json(tasks_url, body, headers)
    tid = task.get("id")
    if not tid:
        raise RuntimeError(f"方舟原片任务创建失败:{json.dumps(task, ensure_ascii=False)[:400]}")
    print(f"[genmedia] 任务已创建 {tid} → {Path(output).name}", file=sys.stderr, flush=True)
    saved = _ark_wait_and_download(cfg, tid, output, resolution, None, "")
    return saved, {"draft_task_id": draft["id"], "task_id": tid, "model": model, "provider": cfg["provider"]}


def _rh_bind_number_like(workflow: dict, inputs: dict, key: str, value) -> bool:
    """数值位直绑(含数值字符串):RunningHub 导出的 Int/primitive 节点常把 value 存成
    "4096" 这类字符串,_rh_bind_number 只认 int/float 会漏绑;这里按原类型回写。"""
    if _rh_bind_number(workflow, inputs, key, value):
        return True
    slot = inputs.get(key)
    if isinstance(slot, str) and slot.strip().lstrip("-").isdigit():
        inputs[key] = str(value)
        return True
    if _node_link(slot):
        linked = (workflow.get(str(slot[0])) or {}).setdefault("inputs", {})
        cur = linked.get("value")
        if isinstance(cur, str) and cur.strip().lstrip("-").isdigit():
            linked["value"] = str(value)
            return True
    return False


def _rh_upscale_video_node(workflow: dict) -> tuple[dict, str]:
    """定位云端超分工作流唯一的源视频加载节点,返回 (inputs, 文件名键)。
    兼容 VHS_LoadVideo(video)/ 原生 LoadVideo(file)/ 其他 *LoadVideo* 节点。"""
    found = []
    for nid, node in workflow.items():
        if not isinstance(node, dict):
            continue
        cls = str(node.get("class_type") or "")
        if "loadvideo" not in cls.lower().replace("_", "").replace(" ", ""):
            continue
        inputs = node.setdefault("inputs", {})
        for key in ("video", "file", "video_path", "path"):
            if isinstance(inputs.get(key), str):
                found.append((nid, cls, inputs, key))
                break
    if len(found) != 1:
        raise RuntimeError(
            f"RunningHub 超分工作流须恰好 1 个源视频加载节点(LoadVideo 系,找到 {len(found)} 个),"
            "无法绑定 --input;请精简云端工作流或改用 {{VIDEO}} 占位符")
    return found[0][2], found[0][3]


def _rh_upscale_resize_node(workflow: dict) -> tuple[str, dict] | None:
    """定位决定目标尺寸的缩放节点:优先顺 SeedVR2Preprocess.resized_images 上溯,
    否则按已知缩放节点特征扫描;返回 (节点id, inputs),找不到返回 None。"""
    def is_resize(inputs: dict) -> bool:
        return ("scale_to_side" in inputs and "scale_to_length" in inputs) or \
            ("width" in inputs and "height" in inputs) or \
            ("resize_type.width" in inputs and "resize_type.height" in inputs)

    for node in workflow.values():
        if isinstance(node, dict) and node.get("class_type") == "SeedVR2Preprocess":
            link = (node.get("inputs") or {}).get("resized_images")
            for _ in range(8):  # 途经纯透传节点继续上溯
                if not _node_link(link):
                    break
                nid = str(link[0])
                up = workflow.get(nid)
                if not isinstance(up, dict):
                    break
                inputs = up.setdefault("inputs", {})
                if is_resize(inputs):
                    return nid, inputs
                link = inputs.get("image") or inputs.get("images") or inputs.get("input")
    # 新版一体节点 SeedVR2VideoUpscaler(numz):目标尺寸就是自身 resolution 位(短边),
    # 没有独立缩放节点;resolution 常连一个 INTConstant
    for nid, node in workflow.items():
        if isinstance(node, dict) and node.get("class_type") == "SeedVR2VideoUpscaler" \
                and "resolution" in (node.get("inputs") or {}):
            return nid, node.setdefault("inputs", {})
    for nid, node in workflow.items():
        if not isinstance(node, dict):
            continue
        inputs = node.setdefault("inputs", {})
        cls = str(node.get("class_type") or "").lower()
        if "scale_to_side" in inputs or (is_resize(inputs) and ("resize" in cls or "scale" in cls)):
            return nid, inputs
    return None


def _apply_rh_upscale_bindings(workflow: dict, video_name: str, width: int, height: int,
                               seed) -> dict:
    """RunningHub 超分云工作流的无占位符直绑兜底(与视频 H3 / 图像分支同款语义)。

    RH 工作区导出件通常没有 {{VIDEO}}/{{WIDTH}} 占位符而是作者演示字面值——源视频是
    作者的演示文件名、目标长边是模板默认值(如 4096),占位符替换会空转;这里顺节点
    直接写入本次源视频、目标尺寸与种子(占位符模板下为幂等覆写)。返回本次实际绑定
    摘要(target 描述)供日志/回执使用。"""
    inputs, key = _rh_upscale_video_node(workflow)
    inputs[key] = video_name
    summary = {"video_key": key}

    resize = _rh_upscale_resize_node(workflow)
    if resize is None:
        raise RuntimeError(
            "RunningHub 超分工作流未定位到目标尺寸缩放节点(SeedVR2Preprocess 上游的 "
            "ImageScaleByAspectRatio / ResizeImageMaskNode / width+height 类节点,或 "
            "SeedVR2VideoUpscaler 的 resolution 位),"
            "--resolution/--aspect 无法注入;请精简云端工作流或改用 {{WIDTH}}/{{HEIGHT}} 占位符")
    nid, r = resize
    if (workflow.get(nid) or {}).get("class_type") == "SeedVR2VideoUpscaler":
        # numz 一体节点:resolution = 目标短边,长边按源画幅等比;max_resolution 保持模板值
        target = min(width, height)
        if not _rh_bind_number_like(workflow, r, "resolution", target):
            raise RuntimeError(f"RunningHub 超分工作流节点 {nid}(SeedVR2VideoUpscaler)的 resolution 位"
                               f"不可写(值 {r.get('resolution')!r}),目标尺寸无法注入")
        summary["target"] = f"shortest={target}"
    elif "scale_to_side" in r and "scale_to_length" in r:
        # LayerUtility ImageScaleByAspectRatio V2:按边长缩放,画幅跟随源视频
        side = str(r.get("scale_to_side") or "").lower()
        if side == "longest":
            target = max(width, height)
        elif side == "shortest":
            target = min(width, height)
        elif side == "width":
            target = width
        elif side == "height":
            target = height
        else:
            r["scale_to_side"] = "longest"
            side, target = "longest", max(width, height)
        if not _rh_bind_number_like(workflow, r, "scale_to_length", target):
            raise RuntimeError(f"RunningHub 超分工作流节点 {nid} 的 scale_to_length 位不可写"
                               f"(值 {r.get('scale_to_length')!r}),目标尺寸无法注入")
        summary["target"] = f"{side}={target}"
    elif "resize_type.width" in r:
        r["resize_type"] = "scale dimensions"
        r["resize_type.width"], r["resize_type.height"] = width, height
        summary["target"] = f"{width}x{height}"
    else:
        ok_w = _rh_bind_number_like(workflow, r, "width", width)
        ok_h = _rh_bind_number_like(workflow, r, "height", height)
        if not (ok_w and ok_h):
            raise RuntimeError(f"RunningHub 超分工作流节点 {nid} 的 width/height 位不可写,"
                               "目标尺寸无法注入")
        summary["target"] = f"{width}x{height}"

    if seed is not None:
        seedvr2 = [n for n in workflow.values() if isinstance(n, dict)
                   and n.get("class_type") == "SeedVR2VideoUpscaler"]
        if seedvr2:
            for n in seedvr2:
                _apply_rh_image_seed(workflow, n, seed)
        else:
            try:
                _apply_rh_image_seed(workflow, _image_primary_sampler(workflow), seed)
            except RuntimeError:
                print("[genmedia] RunningHub 超分工作流未定位到采样器,seed 未注入(按模板内种子生成)",
                      file=sys.stderr)

    # VHS 元批处理(VHS_BatchManager + LoadVideo/VideoCombine 的 meta_batch)靠服务端
    # 把同一提示词以新 prompt_id 反复重排队分批处理,RunningHub 只跟踪首个 prompt:
    # 首批(如 36 帧)跑完即报 SUCCESS 而产物要到末批才落盘,表现为「任务成功但无产物」
    # (实测 taskId 2089256283901550594)。RH 提交一律拆掉批处理,整段一次处理
    batch_ids = {nid for nid, node in workflow.items() if isinstance(node, dict)
                 and node.get("class_type") == "VHS_BatchManager"}
    if batch_ids:
        for nid in batch_ids:
            workflow.pop(nid)
        for node in workflow.values():
            inputs = node.get("inputs") if isinstance(node, dict) else None
            if inputs and _node_link(inputs.get("meta_batch")) \
                    and str(inputs["meta_batch"][0]) in batch_ids:
                inputs.pop("meta_batch")
        summary["unbatched"] = sorted(batch_ids)

    # 作者常并挂一个 save_output=false 的预览合成节点:纯落盘旁路,不影响执行图,
    # 但云端会重复编码一遍且产物清单里多一份无音轨预览;有正式落盘节点时剪掉
    combines = {nid: node for nid, node in workflow.items()
                if isinstance(node, dict) and "videocombine" in
                str(node.get("class_type") or "").lower()}
    if any((n.get("inputs") or {}).get("save_output") is not False for n in combines.values()):
        for nid, node in combines.items():
            if (node.get("inputs") or {}).get("save_output") is False:
                workflow.pop(nid)
                summary.setdefault("pruned_preview", []).append(nid)
    return summary


def _upscale_seedvr2(cfg, input_video: str, output: str, resolution: str,
                     aspect: str, seed: int) -> str:
    p = Path(input_video or "")
    if not input_video or not p.is_file():
        raise RuntimeError(f"源视频不存在: {input_video or '(未传 --input)'}")
    width, height = _seedvr2_dimensions(aspect, resolution)
    if _comfy_is_rh(cfg):
        uploaded = _rh_upload(cfg, str(p))
        workflow = _comfy_workflow(cfg, {"VIDEO": uploaded, "WIDTH": width,
                                         "HEIGHT": height, "SEED": seed}, "video")
        summary = _apply_rh_upscale_bindings(workflow, uploaded, width, height, seed)
        print(f"[genmedia] RunningHub 超分直绑:video={uploaded} target={summary.get('target')}"
              + (f" 剪除预览合成节点 {summary['pruned_preview']}"
                 if summary.get("pruned_preview") else "")
              + (f" 拆除 VHS 元批处理 {summary['unbatched']}(RH 不支持重排队分批)"
                 if summary.get("unbatched") else ""), file=sys.stderr)
        return _rh_run(cfg, workflow, output, want_video=True)
    base, headers = _comfy_endpoint(cfg)
    uploaded = _comfy_upload(base, str(p), headers)
    workflow = _comfy_workflow(cfg, {"VIDEO": uploaded, "WIDTH": width,
                                     "HEIGHT": height, "SEED": seed}, "video")
    return _comfy_run(base, workflow, output, want_video=True, headers=headers)


VIDEOAGENTS_UPSCALE_DEFAULT_PROFILE = "scale-seedvr2"


def _videoagents_upscale_config() -> dict:
    """超分渠道 videoagents:读「生成模型」页超分段 VideoAgents 标签页选中的 profile_code
    (缺省 scale-seedvr2);凭证同其它 VideoAgents 段 = 登录桌面端账号 JWT。"""
    ac = dict(_upscale_config()["videoagents"] or {})
    code = str(ac.get("profile_code") or ac.get("model") or "").strip() or VIDEOAGENTS_UPSCALE_DEFAULT_PROFILE
    return {"provider": "videoagents", "profile_code": code, "model": code}


def _upscale_videoagents(cfg, input_video: str, output: str, resolution: str, aspect: str,
                      width: int, height: int, seed: int) -> tuple[str, dict]:
    """VideoAgents 超分:源视频按 profile 声明的视频附件位上传,目标档位/宽高/画幅/种子按固定字段
    提交(未映射的字段由 _videoagents_payload 忽略);任务同视频为长任务,进程中断后
    `reclaim --task-id <UUID>` 续等。返回 (保存路径, 记录信息)。"""
    p = Path(input_video or "")
    if not input_video or not p.is_file():
        raise RuntimeError(f"源视频不存在: {input_video or '(未传 --input)'}")
    profile = _videoagents_profile("upscale", cfg.get("profile_code") or "")
    schema = profile.get("token_schema") or {}
    file_mappings = schema.get("files") if isinstance(schema, dict) else {}
    file_mappings = file_mappings if isinstance(file_mappings, dict) else {}
    token = next((t for t in _VIDEOAGENTS_UPSCALE_VIDEO_TOKENS if t in file_mappings), "")
    if not token:
        raise RuntimeError(f"VideoAgents 超分 profile {profile.get('profile_code')} 未声明源视频附件位"
                           f"(可选 {'/'.join(_VIDEOAGENTS_UPSCALE_VIDEO_TOKENS)})")
    src = _probe_video_meta(str(p)) or {}
    values: dict = {"resolution": resolution, "aspect_ratio": aspect,
                    "width": width, "height": height, "seed": seed}
    if src.get("width") and src.get("height"):
        values["scale"] = round(max(width / src["width"], height / src["height"]), 4)
    info: dict = {"profile": profile.get("profile_code"), "video_token": token}
    data = _videoagents_generate("upscale", cfg, values, {token: [str(p)]}, profile=profile,
                              on_submit=lambda tid: info.update(task_id=tid))
    return _save(data, output), info


def _video_comfyui(cfg, prompt, first, last, duration, resolution, aspect, seed, output,
                   refs=None, audio_refs=None, generate_audio=None, return_last_frame="",
                   video_refs=None, ref_image_size=""):
    rh = _comfy_is_rh(cfg)
    base = hdrs = None
    if not rh:
        base, hdrs = _comfy_endpoint(cfg)

    def upload(path):
        return _rh_upload(cfg, path) if rh else _comfy_upload(base, path, hdrs)

    h3 = _is_h3_ref2va_workflow(cfg)
    if h3:
        if first or last:
            raise RuntimeError("当前 MiniMax-H3 Ref2VA 工作流支持多图/视频/音频参考;"
                               "首尾帧请使用对应 H3 FL2VA 工作流")
        # 官方节点四组动态输入上限(本地 ComfyUI 与 RunningHub .cn/.ai 同口径):
        # 9 图 / 3 视频(24fps,每段 2-15s)/ 3 段随视频配对音轨 / 3 段独立音频。上传前先拦
        n_img, n_vid, n_aud = len(refs or []), len(video_refs or []), len(audio_refs or [])
        if n_img > COMFY_H3_MAX_IMAGE_REFS:
            raise RuntimeError(f"MiniMax-H3 参考图最多 {COMFY_H3_MAX_IMAGE_REFS} 张,收到 {n_img}")
        if n_vid > COMFY_H3_MAX_VIDEO_REFS:
            raise RuntimeError(f"MiniMax-H3 参考视频最多 {COMFY_H3_MAX_VIDEO_REFS} 段,收到 {n_vid}")
        if n_aud > COMFY_H3_MAX_AUDIO_REFS:
            raise RuntimeError(f"MiniMax-H3 参考音频最多 {COMFY_H3_MAX_AUDIO_REFS} 段,收到 {n_aud}")
        if generate_audio is False:
            raise RuntimeError("MiniMax-H3 Ref2VA 固定输出原生音频,不支持 --generate-audio off")
        settings = _h3_settings()
        _h3_apply_workflow_component_overrides(cfg, settings)
        if ref_image_size:
            settings["ref_image_size"] = ref_image_size
        if not rh:
            # RunningHub 无 /object_info 组件预检;节点/模型缺失由建任务 promptTips
            # 或任务失败详情报出
            _comfy_h3_validate_components(base, settings, hdrs)
        prompt = _h3_reference_tags(prompt)
        width, height = _h3_dimensions(aspect, resolution)
        tokens = {
            "PROMPT": prompt, "SEED": seed, "WIDTH": width, "HEIGHT": height,
            "FPS": settings["fps"], "H3_FRAMES": _comfy_h3_frame_count(duration, settings["fps"]),
            "H3_UNET": settings["unet"], "H3_TEXT_ENCODER": settings["text_encoder"],
            "H3_VIDEO_VAE": settings["video_vae"], "H3_AUDIO_VAE": settings["audio_vae"],
            "H3_WEIGHT_DTYPE": settings["weight_dtype"], "H3_CLIP_DEVICE": settings["clip_device"],
            "H3_SAMPLER": settings["sampler"], "H3_SCHEDULER": settings["scheduler"],
            "H3_STEPS": settings["steps"], "H3_REF_IMAGE_SIZE": settings["ref_image_size"],
        }
        wf = _comfy_workflow(cfg, tokens, "video")
        # 云端导出件(尤其 RunningHub 工作区模板)常无 {{TOKEN}} 占位符而是作者演示
        # 字面值,占位符替换会空转;顺 H3 节点连线直接绑定本次 prompt、时长、宽高与种子,
        # 防止演示提示词/模板默认时长、分辨率、固定种子静默混入生产请求(占位符模板下为幂等覆写)
        _apply_h3_prompt(wf, prompt)
        _apply_h3_duration(wf, duration)
        _apply_h3_ref_image_size(wf, settings["ref_image_size"])
        _apply_h3_size(wf, width, height)
        _apply_h3_seed(wf, seed)
        prepared = [_h3_prepare_ref_video(path) for path in video_refs or []]
        _add_h3_references(wf, [upload(path) for path in refs or []],
                           [upload(path) for path in audio_refs or []],
                           [(upload(path), has_audio) for path, has_audio in prepared])
        saved = (_rh_run(cfg, wf, output, want_video=True) if rh
                 else _comfy_run(base, wf, output, want_video=True, headers=hdrs))
        if return_last_frame:
            _extract_last_frame(saved, return_last_frame)
        return saved
    ltx25 = _is_ltx25_workflow(cfg)
    if ltx25:
        if audio_refs:
            raise RuntimeError("LTX-2.5 原生工作流支持生成音频;当前模板不接受外部参考音频，"
                               "请使用 --prompt 描述音频内容")
        if generate_audio is False:
            raise RuntimeError("LTX-2.5 音视频联合工作流固定输出原生音频,不支持 --generate-audio off")
        settings = _ltx25_settings()
        width, height = _ltx25_dimensions(aspect, resolution)
        frames = _comfy_ltx_video_frame_count(duration, settings["fps"])
        tokens = {
            "PROMPT": prompt, "NEGATIVE": "", "SEED": seed,
            "WIDTH": width, "HEIGHT": height, "FPS": settings["fps"],
            "LTX_FRAMES": frames, "LTX_UNET": settings["unet"],
            "LTX_TEXT_ENCODER": settings["text_encoder"],
            "LTX_VIDEO_VAE": settings["video_vae"], "LTX_AUDIO_VAE": settings["audio_vae"],
            "LTX_WEIGHT_DTYPE": settings["weight_dtype"],
            "LTX_CLIP_DEVICE": settings["clip_device"], "LTX_CFG": settings["cfg"],
            "LTX_SAMPLER": settings["sampler"], "LTX_SIGMAS": settings["sigmas"],
            "LTX_TILE_SIZE": settings["tile_size"], "LTX_TILE_OVERLAP": settings["tile_overlap"],
            "LTX_TEMPORAL_SIZE": settings["temporal_size"],
            "LTX_TEMPORAL_OVERLAP": settings["temporal_overlap"],
        }
        wf = _comfy_workflow(cfg, tokens, "video")
        _add_ltx25_references(wf, [upload(path) for path in refs or []],
                              upload(first) if first else "", upload(last) if last else "",
                              settings, frames)
        saved = (_rh_run(cfg, wf, output, want_video=True) if rh
                 else _comfy_run(base, wf, output, want_video=True, headers=hdrs))
        if return_last_frame:
            _extract_last_frame(saved, return_last_frame)
        return saved
    if ref_image_size:
        raise RuntimeError("--ref-image-size 仅 MiniMax-H3 Ref2VA 工作流支持"
                           "(控制参考图是否压缩到输出像素面积),当前工作流请去掉该参数")
    sd_gen = _seedance_cloud_workflow_gen(cfg)
    if sd_gen:
        is_v25 = sd_gen >= 2.5
        ver_name = "Seedance 2.5" if is_v25 else "Seedance 2.0"
        if not rh and (cfg.get("mode") or "local") != "cloud":
            raise RuntimeError(f"{ver_name} 工作流用的 ByteDance2ReferenceNode 是 "
                               "Comfy Cloud 付费 API 节点,本地 ComfyUI 无法执行;"
                               "请把 ComfyUI 运行方式切到 Comfy Cloud")
        if first or last or video_refs:
            raise RuntimeError(f"当前 {ver_name} 云工作流是参考图生视频(r2v)模板,"
                               "不支持首尾帧与 --ref-video;这些模式请另建对应工作流"
                               "或改用方舟(火山引擎/BytePlus)渠道")
        if audio_refs:
            raise RuntimeError(f"{ver_name} 云节点(ByteDance2ReferenceNode)未暴露"
                               "参考音频接口;需要 --audio-ref 请改用方舟"
                               "(火山引擎/BytePlus)渠道")
        max_refs = V25_MAX_VIDEO_REFS if is_v25 else MAX_VIDEO_REFS
        if refs and len(refs) > max_refs:
            raise RuntimeError(f"参考图最多 {max_refs} 张({ver_name}),收到 {len(refs)};"
                           "请在分镜预览用该组「🎛 模型」单独换参考图上限更高的视频生成模型(如 Seedance 2.5:≤30 张,渠道不变),"
                           "或手动删减本组参考图(assets/prompts/<ep>/<grp>.json refs,并同步 [Image N] 编号)")
        if is_v25 and resolution and resolution not in ("480p", "720p"):
            print(f"[genmedia] Seedance 2.5 仅支持 480p/720p,分辨率 {resolution} 已压到 720p",
                  file=sys.stderr)
            resolution = "720p"
        if not is_v25 and resolution and resolution not in ("480p", "720p", "1080p"):
            fixed = "480p" if resolution == "360p" else "1080p"
            print(f"[genmedia] Seedance 2.0 云节点分辨率档位 480p/720p/1080p,"
                  f"{resolution} 已改为 {fixed}", file=sys.stderr)
            resolution = fixed
        ratio = aspect or "adaptive"
        if ratio != "adaptive" and ratio not in ASPECT_SIZES:
            print(f"[genmedia] {ver_name} 不支持比例 {ratio},已改用 adaptive(跟随参考图)",
                  file=sys.stderr)
            ratio = "adaptive"
        # Seedance 2.x 只收整数秒或 -1(模型自定时长):2.0 为 [4,15],2.5 为 [4,30]
        d = int(round(duration)) if duration else 5
        if duration and d != duration:
            print(f"[genmedia] {ver_name} 时长需整数,{duration:g} 取整为 {d}", file=sys.stderr)
        dmax = 30 if is_v25 else 15
        if d != -1 and not 4 <= d <= dmax:
            raise RuntimeError(f"{ver_name} 时长须在 [4,{dmax}] 秒或 -1,收到 {d}")
        tokens = {"PROMPT": prompt, "SEED": seed, "DURATION": d,
                  "RESOLUTION": resolution or "720p", "RATIO": ratio,
                  "GENERATE_AUDIO": True if generate_audio is None else bool(generate_audio)}
        wf = _comfy_workflow(cfg, tokens, "video")
        _add_seedance_references(wf, [upload(path) for path in refs or []])
        saved = (_rh_run(cfg, wf, output, want_video=True) if rh
                 else _comfy_run(base, wf, output, want_video=True, headers=hdrs))
        if return_last_frame:
            _extract_last_frame(saved, return_last_frame)
        return saved
    tokens = {"PROMPT": prompt, "NEGATIVE": "", "SEED": seed,
              "DURATION": duration or 5, "WIDTH": 0, "HEIGHT": 0,
              "FRAMES": _comfy_video_frame_count(duration),
              "LTX_FRAMES": _comfy_ltx_video_frame_count(duration),
              "CHECKPOINT": cfg.get("checkpoint") or ""}
    if aspect in ASPECT_SIZES:
        tokens["WIDTH"], tokens["HEIGHT"] = ASPECT_SIZES[aspect]
    if first:
        tokens["FIRST_FRAME"] = upload(first)
    if last:
        tokens["LAST_FRAME"] = upload(last)
    wf = _comfy_workflow(cfg, tokens, "video")
    if rh:
        return _rh_run(cfg, wf, output, want_video=True)
    return _comfy_run(base, wf, output, want_video=True, headers=hdrs)


# ---------------- 音乐:OpenRouter(Lyria 3 系列) ----------------
# OpenRouter 音频输出走 chat completions:modalities ["text","audio"],必须流式,
# 音频以 base64 分块经 delta.audio.data 返回(docs/guides/overview/multimodal/audio)。

MUSIC_TIMEOUT = 600
MUSIC_FORMATS = {".mp3": "mp3", ".wav": "wav", ".flac": "flac", ".opus": "opus"}


def _music_openrouter(cfg, prompt, output):
    fmt = MUSIC_FORMATS.get(Path(output).suffix.lower(), "mp3")
    body = {"model": cfg["model"],
            "messages": [{"role": "user", "content": prompt}],
            "modalities": ["text", "audio"],
            "audio": {"voice": "alloy", "format": fmt},
            "stream": True}
    req = urllib.request.Request(
        (cfg.get("_base_url") or OPENROUTER_DIRECT_BASE) + "/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 "Authorization": f"Bearer {cfg['api_key']}"})
    chunks, err_tail = [], ""
    try:
        with urllib.request.urlopen(req, timeout=MUSIC_TIMEOUT) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data: ") or line == "data: [DONE]":
                    continue
                try:
                    evt = json.loads(line[6:])
                except ValueError:
                    continue
                if evt.get("error"):
                    raise RuntimeError(f"OpenRouter 音乐生成失败:{json.dumps(evt['error'])[:400]}")
                for ch in evt.get("choices") or []:
                    audio = (ch.get("delta") or {}).get("audio") or {}
                    if audio.get("data"):
                        chunks.append(base64.b64decode(audio["data"]))
                    err_tail = (ch.get("delta") or {}).get("content") or err_tail
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code} 音乐生成失败:{e.read().decode('utf-8', 'replace')[:400]}") from e
    if not chunks:
        raise RuntimeError(f"OpenRouter 未返回音频(model={cfg['model']}):{err_tail[:200] or '空响应'}")
    return _save(b"".join(chunks), output)


# ---------------- 音乐:ElevenLabs(POST /v1/music,Eleven Music) ----------------
# body {prompt, model_id, music_length_ms?, force_instrumental};响应为音频字节流。
# music_length_ms ∈ [3000, 600000],省略则模型按 prompt 自定时长。

EL_MUSIC_FORMATS = {".mp3": "mp3_44100_192", ".opus": "opus_48000_128"}


def _music_elevenlabs(cfg, prompt, output, duration_s=None):
    fmt = EL_MUSIC_FORMATS.get(Path(output).suffix.lower())
    if not fmt:
        raise RuntimeError("ElevenLabs 音乐输出仅支持 .mp3 / .opus 扩展名")
    body = {"prompt": prompt, "model_id": cfg["model"],
            "force_instrumental": bool(cfg.get("force_instrumental", True))}
    if duration_s:
        body["music_length_ms"] = max(3000, min(600000, round(duration_s * 1000)))
    data = _request(f"https://api.elevenlabs.io/v1/music?output_format={fmt}",
                    json.dumps(body).encode(),
                    {"Content-Type": "application/json", "xi-api-key": cfg["api_key"]},
                    timeout=MUSIC_TIMEOUT)
    if not data:
        raise RuntimeError(f"ElevenLabs 音乐返回空音频(model={cfg['model']})")
    if data[:1] == b"{":
        raise RuntimeError(f"ElevenLabs 音乐生成失败:{data.decode('utf-8', 'replace')[:400]}")
    return _save(data, output)


# ---------------- 音乐:MiniMax(POST /v1/music_generation,Music 系列) ----------------
# force_instrumental(「生成模型」页配置,默认纯音乐)走 is_instrumental;关闭时开
# lyrics_optimizer,由模型按 prompt 自动写词演唱。音频以 hex 编码随响应返回。

MM_MUSIC_FORMATS = {".mp3": "mp3", ".wav": "wav"}


def _music_minimax(cfg, prompt, output, duration_s=None):
    fmt = MM_MUSIC_FORMATS.get(Path(output).suffix.lower())
    if not fmt:
        raise RuntimeError("MiniMax 音乐输出仅支持 .mp3 / .wav 扩展名")
    if duration_s:
        print("[genmedia] MiniMax 音乐渠道不支持 --duration,已忽略(时长由模型决定)",
              file=sys.stderr)
    body = {"model": cfg["model"], "prompt": prompt[:2000],
            "output_format": "hex",
            "audio_setting": {"sample_rate": 44100, "bitrate": 256000, "format": fmt}}
    if cfg.get("force_instrumental", True):
        body["is_instrumental"] = True
    else:
        body["lyrics_optimizer"] = True   # 无独立歌词入参,按 prompt 自动写词
    resp = _minimax_post(cfg, "/v1/music_generation", body, timeout=MUSIC_TIMEOUT)
    audio_hex = (resp.get("data") or {}).get("audio") or ""
    if not audio_hex:
        raise RuntimeError(f"MiniMax 未返回音频(model={cfg['model']}):"
                           f"{json.dumps(resp, ensure_ascii=False)[:400]}")
    return _save(bytes.fromhex(audio_hex), output)


# ---------------- 音乐:ComfyUI(本地,推荐 ACE-Step 工作流) ----------------
# 占位符:PROMPT / LYRICS(默认 [Instrumental]) / DURATION 秒 / SEED
# 工作流须以 SaveAudio 或 SaveAudioMP3 落盘,见 comfy/music-ace-step-v1-api.json。

def _music_comfyui(cfg, prompt, output, duration_s=None):
    rh = _comfy_is_rh(cfg)
    base = hdrs = None
    if not rh:
        base, hdrs = _comfy_endpoint(cfg)
        if not (cfg.get("workflow") or "").strip():
            raise RuntimeError("ComfyUI 音乐生成必须在「🎨 生成模型」页配置工作流 JSON"
                               "(推荐 comfy/music-ace-step-v1-api.json)")
    duration = max(1.0, min(240.0, float(duration_s))) if duration_s and duration_s > 0 else 30.0
    # ACE-Step 纯音乐用 [Instrumental];若配置 force_instrumental=false 且未给歌词,
    # 仍走 instrumental,避免空歌词触发节点 assert。
    lyrics = (cfg.get("lyrics") or "").strip() or "[Instrumental]"
    tokens = {
        "PROMPT": prompt,
        "LYRICS": lyrics,
        "DURATION": duration,
        "SEED": random.randint(0, 2**31 - 1),
    }
    wf = _comfy_workflow(cfg, tokens, "music")
    if rh:
        # 云端工作区模板常无占位符,占位符替换空转;缺哪项就顺连线直绑哪项
        _apply_rh_music_bindings(_rh_workflow_text(cfg), wf, prompt, lyrics,
                                 duration, tokens["SEED"],
                                 bool((cfg.get("lyrics") or "").strip()))
        return _rh_run(cfg, wf, output, want_video=False)
    return _comfy_run(base, wf, output, want_video=False, headers=hdrs)


# ---------------- 音效:Openverse 检索 / ElevenLabs Sound Effects v2(直连 / Fal 托管) ----------------
# 2026-10-06:缺陷单兜底贴片(09-audio/sound-effect 单条音效、09-audio/ambience 可循环床音)的生成入口。
# 2026-10-20 起有独立配置段 genconfig.sfx(「生成模型」页「🔊 音效模型」),新装默认 code(代码音效:--script 程序合成,
# 见 _code_audio);以下为检索 / 生成渠道:
#   openverse  不生成,按关键词检索 Openverse 收录的 CC0 / 公有领域(可选加 CC BY)音频并下载原文件(modules/openverse.py);
#              免费。非循环音同下面的后处理,给了 --duration 且素材更长时截到该长度(尾部 30 ms 淡出);
#              --loop 截 duration + 交叉淡化长度的一段,把超出的尾巴叠回开头做首尾交叉淡化,成为可无缝循环的床音,再峰值归一
#   elevenlabs 直连 POST /v1/sound-generation?output_format=…  body {text, model_id, duration_seconds?, prompt_influence, loop}
#              → 音频字节流;duration_seconds 0.5–30
#   fal        fal-ai/elevenlabs/sound-effects/v2(队列)  body {text≤450, duration_seconds? 0.5–22, prompt_influence,
#              output_format, loop} → audio.url
# ElevenLabs / Fal 的 Key 先取音效段自填的,留空沿用音乐 / TTS 段的 ElevenLabs Key、图像 / 视频段的 Fal Key,再环境变量兜底。
# 两个生成渠道都固定取 mp3_44100_128(各档账号都可用),再用 ffmpeg 转成 --output 扩展名的格式。
# 后处理(非循环):裁掉首尾静音(中间的停顿不动,如三下敲门的间隔)+ 峰值归一到 -3 dBFS(与 modules/audiodsp.py
# normalize_peak 同口径;成片电平由混音工位定)。生成的循环床音不裁不调,保住首尾接缝。

SFX_PROVIDERS = ("openverse", "elevenlabs", "fal", "code")    # code = 代码音效(2026-10-20,脚本程序合成)
SFX_DEFAULT_PROVIDER = "code"      # 新装 / 缺音效段 = 代码音效(2026-10-20 用户拍板)
SFX_FAL_ENDPOINT = "fal-ai/elevenlabs/sound-effects/v2"
SFX_EL_MODEL = "eleven_text_to_sound_v2"
SFX_SOURCE_FORMAT = "mp3_44100_128"
SFX_FORMATS = (".wav", ".mp3", ".flac", ".opus")
SFX_MAX_DURATION = {"openverse": 120.0, "elevenlabs": 30.0, "fal": 22.0, "code": 600.0}
SFX_MIN_DURATION = 0.5
SFX_FAL_MAX_PROMPT = 450
SFX_MAX_COUNT = 4
SFX_TIMEOUT = 300
SFX_SILENCE_DB = -45.0       # 低于此电平算静音
SFX_SILENCE_MIN_S = 0.03     # 短于此的静音不算
SFX_TAIL_KEEP_S = 0.02       # 裁尾时留一点余量,不切在衰减尾音上
SFX_CUT_FADE_S = 0.03        # 按 --duration 截短时尾部淡出,免得切在波形中间出爆音
SFX_PEAK_DBFS = -3.0
SFX_SAMPLE_RATE = 48000      # 后处理产物统一采样率(同 modules/audiodsp.py SR)
SFX_OV_ONESHOT_PREFER_S = 15.0   # Openverse 非循环音:这么长以内的素材排前面(更像单次音效)
SFX_OV_LOOP_DEFAULT_S = 30.0     # Openverse --loop 不给 --duration 时循环段长度上限
SFX_OV_LOOP_MIN_SOURCE_S = 3.0   # Openverse --loop 不给 --duration 时素材至少这么长


def _sfx_config(provider: str = "") -> dict:
    """音效渠道:「生成模型」页音效段 sfx.provider(配置没有这一段 = code 代码音效);provider 显式指定优先。"""
    try:
        raw = json.loads(CONFIG_PATH.read_text())
    except Exception:
        raw = {}
    sec = raw.get("sfx") if isinstance(raw.get("sfx"), dict) else {}
    chosen = (provider or str(sec.get("provider") or "") or SFX_DEFAULT_PROVIDER).strip().lower()
    if chosen not in SFX_PROVIDERS:
        raise RuntimeError(f"音效渠道无效: {chosen}(可选 {' / '.join(SFX_PROVIDERS)};「🎨 生成模型」页音效段)")
    pc = sec.get(chosen) if isinstance(sec.get(chosen), dict) else {}
    if chosen == "code":
        return {"provider": "code", "model": "code"}
    if chosen == "openverse":
        from modules import openverse
        lic = str(pc.get("license") or "")
        src = str(pc.get("source") or "")
        return {"provider": "openverse", "model": "openverse",
                "license": lic if lic in openverse.LICENSE_SETS else openverse.DEFAULT_LICENSES,
                "source": src if src in openverse.SOURCE_SETS else openverse.DEFAULT_SOURCES,
                "client_id": str(pc.get("client_id") or "").strip(),
                "client_secret": str(pc.get("client_secret") or "").strip()}

    def legacy_key(kinds: tuple) -> str:
        for kind in kinds:
            seg = (raw.get(kind) or {}).get(chosen)
            key = str((seg or {}).get("api_key") or "").strip() if isinstance(seg, dict) else ""
            if key:
                return key
        return os.environ.get(ENV_KEYS[chosen], "").strip()

    key = str(pc.get("api_key") or "").strip() or legacy_key(("music", "tts") if chosen == "elevenlabs"
                                                             else ("image", "video"))
    if not key:
        where = {"elevenlabs": "音效、音乐或 TTS 的 ElevenLabs 标签页",
                 "fal": "音效、图像或视频的 Fal 标签页"}[chosen]
        raise RuntimeError(f"音效生成未找到可用的 API Key:请在「🎨 生成模型」页{where}填入"
                           f"(或环境变量 {ENV_KEYS[chosen]})")
    model = str(pc.get("model") or "").strip() or (SFX_EL_MODEL if chosen == "elevenlabs" else SFX_FAL_ENDPOINT)
    return {"provider": chosen, "api_key": key, "model": model}


def _sfx_outputs(output: str, count: int) -> list[str]:
    """--count N 的各候选输出路径:1 条用原名,多条为 <名>_1…_N。"""
    p = Path(output)
    return [output] if count == 1 else [str(p.with_name(f"{p.stem}_{i}{p.suffix}")) for i in range(1, count + 1)]


def _sfx_fetch_elevenlabs(cfg, prompt, duration_s, loop, influence, output) -> bytes:
    body = {"text": prompt, "model_id": cfg["model"], "prompt_influence": influence, "loop": bool(loop)}
    if duration_s:
        body["duration_seconds"] = duration_s
    data = _request(f"https://api.elevenlabs.io/v1/sound-generation?output_format={SFX_SOURCE_FORMAT}",
                    json.dumps(body).encode(),
                    {"Content-Type": "application/json", "xi-api-key": cfg["api_key"]},
                    timeout=SFX_TIMEOUT)
    if not data:
        raise RuntimeError("ElevenLabs 音效返回空音频")
    if data[:1] == b"{":
        raise RuntimeError(f"ElevenLabs 音效生成失败:{data.decode('utf-8', 'replace')[:400]}")
    return data


def _sfx_fetch_fal(cfg, prompt, duration_s, loop, influence, output) -> bytes:
    body = {"text": prompt, "prompt_influence": influence, "loop": bool(loop),
            "output_format": SFX_SOURCE_FORMAT}
    if duration_s:
        body["duration_seconds"] = duration_s
    res = _fal_queue_run(cfg, cfg["model"], body, SFX_TIMEOUT, Path(output).name, kind="音效", poll=3,
                         output=output)
    audio = res.get("audio")
    url = audio.get("url") if isinstance(audio, dict) else ""
    if not url:
        raise RuntimeError(f"Fal 音效任务成功但无音频 URL:{json.dumps(res, ensure_ascii=False)[:400]}")
    data = _decode_data_url(url)
    _pending_task_clear(output)    # 取回即清:后处理判废(如全程静音)后重跑应重新生成,不再续接这一条
    return data


def _sfx_ffmpeg(args: list[str], what: str) -> str:
    """跑 ffmpeg 并返回 stderr(测量类滤镜的读数在 stderr);失败抛错。"""
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", *args],
                           capture_output=True, text=True, timeout=120)
    except FileNotFoundError as e:
        raise RuntimeError("音效后处理需要 ffmpeg,未在 PATH 中找到") from e
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg {what}失败:{r.stderr.strip()[-400:]}")
    return r.stderr


def _sfx_analyze(path: str) -> dict:
    """实测时长、峰值 / 平均电平、首尾静音长度(秒)。"""
    duration = _audio_duration_s(path)
    err = _sfx_ffmpeg(["-i", path, "-af",
                       f"silencedetect=noise={SFX_SILENCE_DB}dB:d={SFX_SILENCE_MIN_S},volumedetect",
                       "-f", "null", "-"], "测量")

    def db(name: str):
        m = re.search(name + r":\s*(-?(?:[0-9.]+|inf))\s*dB", err)
        return None if not m or "inf" in m.group(1) else float(m.group(1))

    starts = [float(x) for x in re.findall(r"silence_start:\s*(-?[0-9.]+)", err)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*(-?[0-9.]+)", err)]
    lead = trail = 0.0
    if duration:
        if starts and starts[0] <= 0.05:
            lead = ends[0] if ends else duration          # 没有 silence_end = 全程静音
        if len(starts) > len(ends):                       # 最后一段静音一直到文件末尾,未闭合
            trail = duration - starts[-1]
        elif ends and duration - ends[-1] <= 0.05:
            trail = duration - starts[len(ends) - 1]
    return {"duration_s": round(duration, 3) if duration else None,
            "peak_db": db("max_volume"), "mean_db": db("mean_volume"),
            "leading_silence_s": round(max(0.0, lead), 3), "trailing_silence_s": round(max(0.0, trail), 3)}


def _sfx_finish(src: str, output: str, loop: bool, postprocess: bool, max_len: float | None = None) -> dict:
    """把渠道返回的音频落成 output:循环音只转格式;非循环音裁首尾静音 + 峰值归一,
    给了 max_len 且裁完仍更长时截到 max_len(尾部淡出)。返回处理记录。"""
    ext = Path(output).suffix.lower()
    if loop or not postprocess:
        if Path(src).suffix.lower() == ext:
            Path(output).write_bytes(Path(src).read_bytes())    # 原样落盘,不重编码
        else:
            _sfx_ffmpeg(["-y", "-i", src, output], "转格式")
        return {"postprocessed": False,
                "reason": "循环音不裁不调,保住首尾接缝" if loop else "已用 --no-postprocess 关闭",
                "after": _sfx_analyze(output)}
    before = _sfx_analyze(src)
    dur = before["duration_s"] or 0.0
    start = before["leading_silence_s"]
    end = dur - max(0.0, before["trailing_silence_s"] - SFX_TAIL_KEEP_S)
    if before["peak_db"] is None or end - start < 0.05:
        raise RuntimeError("音效几乎全程静音(峰值读不到或裁完不足 0.05 s),请改描述重出")
    cut = bool(max_len) and end - start > float(max_len)
    if cut:
        end = start + float(max_len)
    gain = round(SFX_PEAK_DBFS - before["peak_db"], 2)
    filters = f"atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS,volume={gain}dB"
    if cut:
        filters += f",afade=t=out:st={end - start - SFX_CUT_FADE_S:.3f}:d={SFX_CUT_FADE_S}"
    _sfx_ffmpeg(["-y", "-i", src, "-af", filters, "-ar", str(SFX_SAMPLE_RATE), output], "后处理")
    after = _sfx_analyze(output)
    return {"postprocessed": True, "filters": filters, "gain_db": gain,
            "trimmed_s": {"leading": start, "trailing": round(dur - end, 3)},
            "before": before, "after": after}


def _sfx_loop_xfade(length: float | None) -> float:
    """循环段首尾交叉淡化长度:段长的 1/4,0.25–1 s。"""
    return 1.0 if not length else round(max(0.25, min(1.0, float(length) / 4)), 3)


def _sfx_make_loop(src: str, output: str, length: float | None) -> dict:
    """从素材截一段做成可无缝循环的床音(Openverse 用):跳过开头静音,取 length + xf 秒,把超出的 xf 秒尾巴
    等功率交叉淡化叠回开头——循环播放时末尾样本接的正是原素材里紧随其后的声音,接缝处连续。
    再按这一段的实测峰值整体归一到 -3 dBFS(现成录音电平差得很远;整体增益不影响接缝)。"""
    before = _sfx_analyze(src)
    dur = before["duration_s"] or 0.0
    start = before["leading_silence_s"]
    usable = dur - start - before["trailing_silence_s"]
    if before["peak_db"] is None or usable <= 0:
        raise RuntimeError("素材几乎全程静音")
    xf = _sfx_loop_xfade(length)
    if length is None:
        length = round(min(SFX_OV_LOOP_DEFAULT_S, usable - xf), 3)
    if length < SFX_MIN_DURATION or usable < length + xf:
        raise RuntimeError(f"素材有声部分只有 {usable:.1f} s,不够截 {length:g} s 的循环段(另需 {xf:g} s 交叉淡化)")
    end = start + length + xf
    graph = (f"[0:a]atrim=start={start:.3f}:end={end:.3f},asetpts=PTS-STARTPTS,asplit=3[a][b][c];"
             f"[a]atrim=end={xf:.3f},afade=t=in:st=0:d={xf:.3f}:curve=qsin[h1];"
             f"[b]atrim=start={length:.3f},asetpts=PTS-STARTPTS,afade=t=out:st=0:d={xf:.3f}:curve=qsin[h2];"
             f"[h1][h2]amix=inputs=2:normalize=0:duration=longest[head];"
             f"[c]atrim=start={xf:.3f}:end={length:.3f},asetpts=PTS-STARTPTS[body];"
             f"[head][body]concat=n=2:v=0:a=1[out]")
    raw = Path(output).with_name(f".{Path(output).name}.loop.wav")
    try:
        _sfx_ffmpeg(["-y", "-i", src, "-filter_complex", graph, "-map", "[out]", "-ar", str(SFX_SAMPLE_RATE),
                     "-c:a", "pcm_f32le", str(raw)], "做循环段")
        cut = _sfx_analyze(str(raw))
        if cut["peak_db"] is None:
            raise RuntimeError("截出的循环段几乎全程静音")
        gain = round(SFX_PEAK_DBFS - cut["peak_db"], 2)
        _sfx_ffmpeg(["-y", "-i", str(raw), "-af", f"volume={gain}dB", output], "归一")
    finally:
        raw.unlink(missing_ok=True)
    return {"postprocessed": True, "filters": f"loop crossfade {xf:g}s,volume={gain}dB", "gain_db": gain,
            "loop_cut": {"start_s": round(start, 3), "length_s": length, "crossfade_s": xf},
            "before": before, "after": _sfx_analyze(output)}


def _sfx_openverse(cfg: dict, prompt: str, query: str, output: str, duration_s: float | None, loop: bool,
                   count: int, postprocess: bool) -> list[str]:
    """Openverse 渠道:检索 → 按时长挑素材 → 下载 → 后处理 / 做循环段。count 条取不同素材;素材坏链、太大或
    后处理不合用就换下一条。返回保存的绝对路径列表。"""
    from modules import openverse
    ladder = openverse.query_ladder(query, prompt)
    if not ladder:
        raise RuntimeError('Openverse 检索需要英文关键词:用 --query 给 2–3 个词(如 "door slam"),'
                           "或在 --prompt 里写英文声音描述")
    if loop:
        xf = _sfx_loop_xfade(duration_s)
        need = float(duration_s) + xf if duration_s else SFX_OV_LOOP_MIN_SOURCE_S
        length = openverse.length_buckets(need, 600)   # 不取 10 分钟以上的长录音(下载太大)
        fits = lambda d: d is not None and d >= need + 0.2   # noqa: E731  首尾静音另扣,留一点余量
        prefer = lambda d: d <= max(60.0, 3 * need)   # noqa: E731  够长就行,短的先下(长录音动辄几 MB)
    else:
        # 单次音效:都收(太短的点击声也算),排序时把时长像单次音效的(给了 --duration 则不短于它一半)排前面
        hi = max(SFX_OV_ONESHOT_PREFER_S, 2 * float(duration_s or 0))
        lo = 0.5 * float(duration_s or 0)
        length = "shortest" if hi < 30 else openverse.length_buckets(0, 600)
        fits = lambda d: d is not None and d > 0   # noqa: E731
        prefer = lambda d: lo <= d <= hi   # noqa: E731
    tried, cands, used_q = [], [], ""
    for q in ladder:
        try:
            res = openverse.search(q, cfg["license"], cfg["source"], length, cfg["client_id"], cfg["client_secret"])
        except openverse.OpenverseError as e:
            raise RuntimeError(f"Openverse 检索失败:{e}") from e
        hits = [r for r in res["results"] if fits(r["duration_s"])]
        tried.append(f"「{q}」{len(hits)}/{res['result_count']} 条")
        if hits:
            cands, used_q = sorted(hits, key=lambda r: not prefer(r["duration_s"])), q   # 稳定排序:保留相关度次序
            break
    print(f"[genmedia] Openverse 检索({cfg['license']} · {cfg['source']}):{';'.join(tried)}",
          file=sys.stderr, flush=True)
    if not cands:
        raise RuntimeError(f"Openverse 没找到合用的素材(试过 {';'.join(tried)};条数=时长合用/命中)。换 --query 关键词"
                           "(2–3 个英文词,如 door slam / rain window),或在「生成模型」页音效切到 ElevenLabs / Fal 生成")
    saved, skipped = [], []
    outs = _sfx_outputs(output, int(count))
    for item in cands:
        if len(saved) == len(outs):
            break
        out = outs[len(saved)]
        p = Path(out) if Path(out).is_absolute() else Path.cwd() / out
        p.parent.mkdir(parents=True, exist_ok=True)
        ext = "." + (item["filetype"] or Path(urllib.parse.urlparse(item["url"]).path).suffix.lstrip(".") or "mp3")
        src = p.with_name(f".{p.name}.src{ext}")
        try:
            openverse.download(item["url"], src)
            analysis = (_sfx_make_loop(str(src), str(p), duration_s) if loop   # 现成素材不做成循环段就接不上
                        else _sfx_finish(str(src), str(p), False, postprocess, max_len=duration_s))
        except (RuntimeError, OSError) as e:      # OpenverseError 是 RuntimeError
            skipped.append(f"{item['title'] or item['id']}:{e}")
            p.unlink(missing_ok=True)
            continue
        finally:
            src.unlink(missing_ok=True)
        open_lic = item["license"] in ("cc0", "pdm")
        _merge_meta(str(p), "sfx", {
            "provider": "openverse", "model": "openverse",
            "license_source": " · ".join(x for x in ("Openverse", item["source_label"], item["license_label"],
                                                     item["landing_url"]) if x),
            "attribution_required": not open_lic,
            "openverse": {k: item[k] for k in ("id", "title", "creator", "creator_url", "license", "license_version",
                                               "license_url", "landing_url", "source", "attribution", "filetype")}
                         | {"original_url": item["url"], "original_duration_s": item["duration_s"]},
            "prompt": prompt, "query": used_q, "loop": bool(loop), "requested_duration_s": duration_s,
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "audio": analysis})
        after = analysis["after"]
        print(f"[genmedia] 音效 {p.name} ← Openverse「{item['title']}」({item['source_label']} · {item['license_label']}"
              f"{'' if open_lic else ',须署名'}):{after['duration_s']}s 峰值 {after['peak_db']} dB",
              file=sys.stderr, flush=True)
        saved.append(str(p))
    if skipped:
        print("[genmedia] Openverse 跳过的素材:" + ";".join(skipped)[:800], file=sys.stderr, flush=True)
    if not saved:
        raise RuntimeError(f"Openverse 找到 {len(cands)} 条素材但都不合用:" + ";".join(skipped)[:600])
    if len(saved) < len(outs):
        print(f"[genmedia] ⚠ 只取到 {len(saved)}/{len(outs)} 条合用素材", file=sys.stderr, flush=True)
    return saved


# ---------------- TTS 旁白:OpenRouter(/api/v1/audio/speech) ----------------
# OpenAI 兼容 Speech 接口:POST 后直接返回原始音频字节流(非 JSON)。
# response_format 仅 mp3 / pcm;OpenAI 系模型可经 provider.options.openai.instructions
# 控制语气情绪(如 "沉稳的纪录片旁白语气")。

TTS_TIMEOUT = 300


def _tts_openrouter(cfg, text, output, voice, speed, instructions):
    fmt = "mp3" if Path(output).suffix.lower() == ".mp3" else "pcm"
    vid = voice or voice_library.default_voice("openrouter", cfg, cfg["model"], text)
    if not vid:
        raise RuntimeError(f"OpenRouter TTS 未指定音色:--voice 传音色名(候选见 genmedia.py voices),"
                           f"模型 {cfg['model']} 没有公开音色清单时无法自动选")
    body = {"model": cfg["model"], "input": text, "voice": vid,
            "response_format": fmt}
    if speed:
        body["speed"] = speed
    if instructions:
        body["provider"] = {"options": {"openai": {"instructions": instructions}}}
    data = _request((cfg.get("_base_url") or OPENROUTER_DIRECT_BASE) + "/audio/speech",
                    json.dumps(body).encode(),
                    {"Content-Type": "application/json",
                     "Authorization": f"Bearer {cfg['api_key']}"},
                    timeout=TTS_TIMEOUT)
    if not data:
        raise RuntimeError(f"OpenRouter TTS 返回空音频(model={cfg['model']})")
    if data[:1] == b"{":  # 错误时返回 JSON 而非音频
        raise RuntimeError(f"OpenRouter TTS 失败:{data.decode('utf-8', 'replace')[:400]}")
    return _save(data, output)


# ---------------- TTS:火山引擎 豆包语音(openspeech v3 单向流式) ----------------
# 凭证是新版语音技术控制台「API Key 管理」的 API Key(X-Api-Key 单头鉴权,与方舟
# ARK Key 不同体系;旧版 App ID + Access Token 双头已废弃)。
# X-Api-Resource-Id 即模型档(seed-tts-2.0 / seed-tts-1.0 / 克隆 seed-icl-2.0);
# 响应为 NDJSON:每行 {"code":0,"data":"<base64 音频分片>"},结束行 code=20000000。

# ---- Doubao-音频生成 1.0(seed-audio-1.0,描述定制嗓音)----
# 同一 X-Api-Key 走非流式音频生成接口:不选音色库 speaker,按「声线文字描述」直接生成
# 定制嗓音(嗓音模板/voiceprint 样本、旁白、后期配音同一条路)。角色描述由项目声纹卡
# bible/characters/<id>/voice.json 的**声学字段**(gender/presented_gender、pitch、timbre、
# accent;--variant 命中 age_variants 时逐字段覆盖)自动拼装——reference_style 等含剧情
# 叙述的字段不进描述(2026-08-31 实测:剧情文字会被模型当内容读进音频)。旁白(不传
# --character)优先取项目旁白声线卡 assets/audio/voice/narrator.json 的冻结描述
# (2026-09-01,--instructions 降为语气),无卡才用 --instructions 作声线描述、缺省内置
# 旁白声线。注意:同一描述两次生成的音色不完全相同,voiceprint 样本必须一次冻结复用;
# 重生成=受控变更(§8A)。
# **嗓音一致性(自动参考锚)**:项目已有冻结样本时自动挂为 @音频1 参考——角色取
# assets/audio/voice/refs/<CHAR>[_<variant>]_voiceprint.mp3(形态样本缺失/正在生成
# 该形态样本时回退基础样本=同一副嗓子按描述变龄),旁白取 refs/NARRATOR_voiceprint.mp3
# (可选);输出路径即候选样本本身时跳过(首出样本走纯描述)。逐句 dub/逐段旁白因此
# 不随调用漂音色。
# **Doubao-音频生成 1.5**(2026-12-03,Seed Audio 1.5):提示词 / 参考锚 / 导演式写法与 1.0 同口径(同样用 @音频1
# 指代参考音频),只是接口换成火山方舟 POST /api/v3/contents/generations(Authorization: Bearer 方舟 API Key,
# 同步返回下载 URL);参考音频仅 wav / mp3、单段 2–30 s,提示词上限 10000 字。音色设计两格各自选 1.0 / 1.5:
# 出嗓音样本(*_voiceprint.*)用 Voice Design 格,其余用 Voice Clone 格(_seedaudio_cfg)。

SEEDAUDIO_MODEL = voice_library.SEEDAUDIO_MODEL
SEEDAUDIO15_MODEL = voice_library.SEEDAUDIO15_MODEL
SEEDAUDIO_MODELS = voice_library.SEEDAUDIO_MODELS
SEEDAUDIO15_URL = "https://ark.cn-beijing.volces.com/api/v3/contents/generations"
SEEDAUDIO15_REF_EXTS = (".mp3", ".wav")
SEEDAUDIO_NARRATOR_DESC = ("成年旁白,中低音,音色沉稳干净,吐字清晰,"
                           "叙事感强,官话标准音无口音")
# 音色库 speaker 名/克隆音色 id 的常见形态:desc 模式下拒作声线描述(陈旧 casting 兜底)
_SEEDAUDIO_STALE_VOICE = re.compile(
    r"^(S_|zh_|en_|ja_|es_|id_|pt_|multi_)|_bigtts$|_mars_|_moon_|_uranus_")


def _seedaudio_char_desc(character: str, variant: str, project: str, output: str) -> str:
    """从项目声纹卡拼装角色声线描述(只取声学字段,剧情性文字不进 prompt)。"""
    try:
        from modules.timbre_selector import _resolve_project
    except ImportError:                               # 脚本直跑时无包前缀
        from timbre_selector import _resolve_project
    root = _resolve_project(project, output)
    if not root:
        raise RuntimeError("seed-audio 描述定制需要项目上下文:--project 传项目名/目录"
                           "(Agent 环境通常由 VIDEOAGENTS_PROJECT 自动注入)")
    vp = root / "bible" / "characters" / character / "voice.json"
    try:
        v = json.loads(vp.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise RuntimeError(f"seed-audio 描述定制读不到声纹卡 {vp}"
                           "(03-characters/voiceprint 先出 voice.json)")
    sel = {}
    if variant:
        wanted = variant.casefold()
        for item in v.get("age_variants") or []:
            identity = " ".join(str(item.get(k) or "") for k in
                                ("version_id", "id", "name", "variant", "label"))
            if wanted in identity.casefold():
                sel = item
                break
        if not sel:
            raise RuntimeError(f"声纹卡 age_variants 无匹配形态 {variant!r}({vp})")
    gender = str(sel.get("presented_gender") or v.get("presented_gender") or v.get("gender") or "").strip()
    parts = []
    if gender:
        parts.append({"男": "男性", "女": "女性", "male": "男性", "female": "女性"}.get(gender.casefold(), gender))
    for label, key in (("音高", "pitch"), ("音色:", "timbre"), ("口音:", "accent")):
        val = str(sel.get(key) or v.get(key) or "").strip()
        if val:
            parts.append(f"{label}{val}")
    if len(parts) < 2:
        raise RuntimeError(f"声纹卡声学字段不足以定制嗓音(gender/pitch/timbre/accent"
                           f" 至少两项非空):{vp}")
    return ",".join(parts)


def _seedaudio_char_brief(character: str, variant: str, project: str, output: str) -> tuple[str, str]:
    """导演式提示词用的(称呼, 一句话音色):称呼取人物规范名(旁白=「旁白」);音色只取声纹卡 timbre 的头一句
    加音高档位——整段声学规格(基频多少 Hz、鼻腔胸腔比、句读习惯)会压过表演指示,有的还和情绪打架。"""
    try:
        from modules.timbre_selector import _resolve_project
    except ImportError:                               # 脚本直跑时无包前缀
        from timbre_selector import _resolve_project
    root = _resolve_project(project, output)
    if not character:
        card = _narrator_card(project, output)[0] if root else {}
        desc = re.split(r"[。;;]", str(card.get("description") or SEEDAUDIO_NARRATOR_DESC))[0]
        return "旁白", desc.strip()
    name, v, sel = character, {}, {}
    if root:
        try:
            v = json.loads((root / "bible" / "characters" / character / "voice.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            v = {}
        name = str(v.get("canonical_name") or "").strip() or character
        if variant:
            sel = next((item for item in v.get("age_variants") or [] if isinstance(item, dict) and variant.casefold() in
                        " ".join(str(item.get(k) or "") for k in ("version_id", "id", "name", "variant", "label")).casefold()), {})
    timbre = re.split(r"[。::;;]", str(sel.get("timbre") or v.get("timbre") or "").strip())[0].strip()
    if not timbre or "同本卡" in timbre:              # 形态分版写「同本卡 timbre 主字段」的取主字段
        timbre = re.split(r"[。::;;]", str(v.get("timbre") or "").strip())[0].strip()
    pitch_raw = str(sel.get("pitch") or "")
    pitch = re.split(r"[。,,;;]", (pitch_raw if pitch_raw and "同本卡" not in pitch_raw else str(v.get("pitch") or "")).strip())[0].strip()
    gender = {"男": "男声", "女": "女声", "male": "男声", "female": "女声"}.get(
        str(sel.get("presented_gender") or v.get("presented_gender") or v.get("gender") or "").strip().casefold(), "")
    parts = [timbre or gender]
    if pitch and len(pitch) <= 8 and pitch not in parts[0]:
        parts.append(f"音高{pitch}")
    return name, ",".join(x for x in parts if x)


def _seedaudio_direct_prompt(text, direction, scene, target_s, name, brief, has_ref) -> str:
    """导演式提示词(2026-10-02,modules/dialogue_direction.py 的演法):音色一句话 + 状态与演法 + 场景与对象 + 目标时长。
    fengshen3 ep07 六句对照实测:比「用××的语气说道」情绪明显到位,时长基本落在目标上。"""
    lines = []
    if has_ref:
        lines.append(f"@音频1 是{name}的嗓音参考:只取音色。它是一段平静的念白,语气、力度、语速不要照搬它,按下面的要求来演。")
    lines.append("生成一段纯人声干声:只有这一个人说话,无背景音乐、无环境音、无混响、无音效。")
    if scene:
        lines.append(f"场景:{scene}")
    who = f"{name}({brief}{',与@音频1 同一副嗓子' if has_ref else ''})" if brief else name
    lines.append(f"{who}{direction.rstrip('。.;;,, ')},说道:“{text}”")
    if target_s:
        lines.append(f"全长约 {float(target_s):g} 秒。")
    return "\n".join(lines)


def _seedaudio_ref(character: str, variant: str, project: str, output: str):
    """描述定制模式的自动参考锚:返回项目冻结样本路径(无则 None)。
    角色:refs/<CHAR>_<variant>_voiceprint.mp3 → refs/<CHAR>_voiceprint.mp3;
    旁白:refs/NARRATOR_voiceprint.mp3。候选与输出同路径(正在首出/重出该样本)跳过,
    变体样本重出因此自动锚定基础样本(同一副嗓子按描述变龄)。"""
    try:
        from modules.timbre_selector import _resolve_project
    except ImportError:
        from timbre_selector import _resolve_project
    root = _resolve_project(project, output)
    if not root:
        return None
    refs = root / "assets" / "audio" / "voice" / "refs"
    try:
        out = Path(output).resolve()
    except OSError:
        out = Path(output)
    names = []
    if character:
        if variant:
            names.append(f"{character}_{variant}_voiceprint.mp3")
        names.append(f"{character}_voiceprint.mp3")
    else:
        names.append("NARRATOR_voiceprint.mp3")
    for name in names:
        cand = refs / name
        try:
            if cand.is_file() and cand.resolve() != out:
                return cand
        except OSError:
            continue
    if character and not _is_voiceprint_sample(output):
        # 多形态人物(2026-10-02):该人物有别的形态样本,但本次形态对不上任何样本 → 多半是 --variant 没传/传错,
        # 出来的声音没有参考锚(逐句漂音色)且用的是另一个年龄的描述
        others = sorted(f.name for f in refs.glob(f"{character}_*_voiceprint.mp3"))
        if others:
            print(f"[genmedia] WARN {character} 形态 {variant or 'default'} 没有对应嗓音样本,本次不挂参考音频;"
                  f"该人物已有形态样本:{', '.join(others)}——多形态人物须传对 --variant",
                  file=sys.stderr)
    return None


NARRATOR_CARD_REL = "assets/audio/voice/narrator.json"


def _narrator_card(project: str, output: str):
    """项目级旁白声线卡(narrator.json,旁白声线唯一事实源;2026-09-01):由 voice-generation
    按项目基调设计声线描述并选型/合成冻结样本,此后旁白声线不随「生成模型」页 TTS 设置变。
    返回 (卡片 dict, 冻结样本路径或 None);无卡返回 ({}, None)。样本路径即当前输出
    (正在首出/重出样本)时不作参考。"""
    try:
        from modules.timbre_selector import _resolve_project
    except ImportError:                               # 脚本直跑时无包前缀
        from timbre_selector import _resolve_project
    root = _resolve_project(project, output)
    if not root:
        return {}, None
    try:
        card = json.loads((root / NARRATOR_CARD_REL).read_text(encoding="utf-8"))
        if not isinstance(card, dict):
            return {}, None
    except Exception:
        return {}, None
    vp = root / (card.get("voiceprint")
                 or "assets/audio/voice/refs/NARRATOR_voiceprint.mp3")
    try:
        if not vp.is_file() or vp.resolve() == Path(output).resolve():
            vp = None
    except OSError:
        vp = None
    return card, vp


def _seedaudio_desc(voice, instructions, character, variant, project, output):
    """解析描述定制模式的(声线描述, 语气)。--voice 只接受声线描述文本;疑似音色库
    speaker 名(陈旧 casting 传入)忽略并告警。旁白:项目有旁白声线卡(narrator.json)时
    冻结描述优先,--instructions 降为语气;无卡沿用 --instructions 描述/内置声线。"""
    override = (voice or "").strip()
    if override and _SEEDAUDIO_STALE_VOICE.search(override):
        print(f"[genmedia] seed-audio 描述定制模式下 --voice 只接受声线描述文本,"
              f"疑似音色库 speaker 名 {override!r} 已忽略(改按声纹卡/旁白描述拼装)",
              file=sys.stderr)
        override = ""
    if character:
        desc = override or _seedaudio_char_desc(character, variant, project, output)
        tone = (instructions or "").strip() or "平静自然"
    else:
        frozen = ""
        if not override:
            card, _ = _narrator_card(project, output)
            frozen = (card.get("description") or "").strip()
        if frozen:
            desc = frozen
            tone = (instructions or "").strip() or "平静自然"
        else:
            desc = override or (instructions or "").strip() or SEEDAUDIO_NARRATOR_DESC
            tone = "平静自然"
    return desc, tone


def _tts_volc_seedaudio(cfg, text, output, voice, speed, instructions,
                        character="", variant="", project="", direction="", scene="", target_s=None):
    model = cfg.get("model") if cfg.get("model") in SEEDAUDIO_MODELS else SEEDAUDIO_MODEL
    ref = _seedaudio_ref(character, variant, project, output)
    direction = (direction or "").strip()
    if direction:
        # 带演法 = 导演式提示词;目标时长写进提示词(模型按它出声),语速倍率折进目标时长而不另传 speech_rate
        name, brief = _seedaudio_char_brief(character, variant, project, output)
        if target_s and speed and speed != 1.0:
            target_s = round(float(target_s) / float(speed), 2)
        desc, tone = brief, direction
        text_prompt = _seedaudio_direct_prompt(text, direction, (scene or "").strip(), target_s, name, brief, ref is not None)
        speed = None
    else:
        desc, tone = _seedaudio_desc(voice, instructions, character, variant, project, output)
        if ref is not None:
            text_prompt = ("@音频1 是说话人的嗓音参考(仅音色,非本段台词的朗读)。"
                           "生成一段纯人声语音:无背景音乐、无环境音、无混响、无附加音效。"
                           f"说话人(与@音频1 同一副嗓子;{desc})"
                           f"用{tone}的语气说道:“{text}”")
        else:
            text_prompt = ("生成一段纯人声语音:无背景音乐、无环境音、无混响、无附加音效。"
                           f"说话人({desc})用{tone}的语气说道:“{text}”")
    data, dur = _seedaudio_generate(cfg, model, text_prompt, [ref] if ref is not None else [], output, speed)
    print(f"[genmedia] seed-audio {'导演式' if direction else '描述定制嗓音'}"
          f"({voice_library.SEEDAUDIO_LABELS[model]}):desc={desc!r} tone={tone!r}"
          f" ref={ref.name if ref is not None else '无(纯描述)'}"
          + (f" target={float(target_s):g}s" if direction and target_s else "")
          + f" dur={dur}s", file=sys.stderr)
    return _save(data, output)


def _seedaudio_cfg(cfg: dict, output: str) -> dict:
    """火山音色设计模式按用途取模型:出嗓音样本(*_voiceprint.*)用 Voice Design 格,其余(对白 / 旁白)用
    Voice Clone 格;get_config 给的 model 已是 Voice Clone 格(effective_model)。非火山音色设计配置原样返回。"""
    if cfg.get("provider") != "volcengine" or cfg.get("model") not in SEEDAUDIO_MODELS:
        return cfg
    if not _is_voiceprint_sample(output):
        return cfg
    return {**cfg, "model": voice_library.seedaudio_model(cfg, "design")}


def _volc_tts_ark_key(cfg: dict) -> str:
    """音频生成 1.5 用的方舟 API Key:TTS › 火山引擎填的 → 图像 / 视频火山引擎标签填过的方舟 Key → 环境变量 ARK_API_KEY。"""
    key = str(cfg.get("ark_api_key") or "").strip()
    if not key:
        try:
            allcfg = json.loads(CONFIG_PATH.read_text())
        except (OSError, ValueError):
            allcfg = {}
        key = next((str(((allcfg.get(k) or {}).get("volcengine") or {}).get("api_key") or "").strip()
                    for k in ("video", "image")
                    if str(((allcfg.get(k) or {}).get("volcengine") or {}).get("api_key") or "").strip()), "")
    return key or os.environ.get("ARK_API_KEY", "").strip()


def _seedaudio_generate(cfg: dict, model: str, text_prompt: str, refs: list, output: str, speed) -> tuple[bytes, float | None]:
    """音频生成一次合成(1.0 / 1.5 按 model 分接口);refs 为参考音频路径(按序即 @音频1、@音频2…)。
    返回 (音频字节, 时长秒或 None)。"""
    if model == SEEDAUDIO15_MODEL:
        return _seedaudio15_create(_volc_tts_ark_key(cfg), text_prompt, refs, output, speed)
    api_key = str(cfg.get("api_key") or "").strip()
    if not api_key:
        raise RuntimeError("火山 Doubao-音频生成 1.0 未配置 API Key(新版语音技术控制台「API Key 管理」创建,"
                           "「🎨 生成模型」页 TTS → 火山引擎 填入)")
    resp = _seedaudio_create(api_key, text_prompt,
                             [{"audio_data": base64.b64encode(Path(r).read_bytes()).decode()} for r in refs],
                             output, speed)
    return base64.b64decode(resp["audio"]), resp.get("original_duration")


def _seedaudio15_ref_url(path) -> str:
    """参考音频 → data URL(1.5 只收 wav / mp3:其余格式先用 ffmpeg 转 mp3,不改磁盘上的原文件)。"""
    p = Path(path)
    ext = p.suffix.lower()
    if ext in SEEDAUDIO15_REF_EXTS:
        data, fmt = p.read_bytes(), ext.lstrip(".")
    else:
        try:
            r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(p), "-vn", "-ac", "1", "-ar", "24000",
                                "-f", "mp3", "-"], capture_output=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise RuntimeError(f"Doubao-音频生成 1.5 参考音频只收 wav / mp3,转换 {p.name} 失败:{e}") from e
        if r.returncode != 0 or not r.stdout:
            raise RuntimeError(f"Doubao-音频生成 1.5 参考音频只收 wav / mp3,ffmpeg 转换 {p.name} 失败:"
                               f"{r.stderr.decode('utf-8', 'replace')[-300:]}")
        data, fmt = r.stdout, "mp3"
    return f"data:audio/{fmt};base64,{base64.b64encode(data).decode()}"


def _seedaudio15_create(ark_key: str, text_prompt: str, refs: list, output: str, speed) -> tuple[bytes, float | None]:
    """火山方舟 Doubao-音频生成 1.5(Seed Audio 1.5)一次同步合成:POST contents/generations,响应给下载 URL(24 小时有效),
    下载后返回 (音频字节, 时长秒)。"""
    if not ark_key:
        raise RuntimeError("Doubao-音频生成 1.5 走火山方舟,需要方舟 API Key:「🎨 生成模型」页 TTS › 火山引擎 填「方舟 API Key」"
                           "(图像 / 视频的火山引擎标签填过方舟 Key 的自动共用;也可设环境变量 ARK_API_KEY),"
                           "并在火山方舟「开通管理」开通 Seed Audio 1.5")
    if len(text_prompt) > 10000:
        raise RuntimeError(f"seed-audio 1.5 提示词超 10000 字符上限({len(text_prompt)}):文本过长,分段合成后拼接")
    content = [{"type": "audio_url", "audio_url": {"url": _seedaudio15_ref_url(r)}, "role": "reference_audio"}
               for r in refs]
    content.append({"type": "text", "text": text_prompt})
    suffix = Path(output).suffix.lower()
    fmt = {".mp3": "mp3", ".wav": "wav", ".ogg": "ogg_opus", ".opus": "ogg_opus"}.get(suffix, "pcm")
    audio_config = {} if fmt == "ogg_opus" else {"sample_rate": 24000}
    if speed and speed != 1.0:
        # speech_rate ∈ [-50,100]:0=常速,100=2 倍速,-50=0.5 倍速(与 1.0 同口径)
        audio_config["speech_rate"] = max(-50, min(100, round((speed - 1) * 100)))
    body = {"model": SEEDAUDIO15_MODEL, "content": content, "output_format": fmt, "watermark": False,
            **({"audio_config": audio_config} if audio_config else {})}
    try:
        resp = json.loads(_request(SEEDAUDIO15_URL, json.dumps(body, ensure_ascii=False).encode(),
                                   {"Content-Type": "application/json", "Authorization": f"Bearer {ark_key}"},
                                   timeout=TTS_TIMEOUT))
    except _HTTPStatusError as e:
        if "ModelNotOpen" in e.body:
            # 2026-12-03 实测:目录里在售(Published),但账号没开通时 404 ModelNotOpen
            raise RuntimeError("这个方舟账号还没开通 Seed Audio 1.5(ModelNotOpen):到火山方舟控制台「开通管理」开通"
                               f" Doubao-Seed-Audio 1.5 后重试\n{e}") from e
        raise
    err = resp.get("error") if isinstance(resp, dict) else None
    audios = ((resp.get("content") or {}).get("audios") or []) if isinstance(resp, dict) else []
    url = str((audios[0] or {}).get("url") or "") if audios else ""
    if err or not url:
        detail = (f"{err.get('code')}: {err.get('message')}" if isinstance(err, dict) and err
                  else json.dumps(resp, ensure_ascii=False)[:300])
        raise RuntimeError(f"火山方舟音频生成 1.5 没有返回音频:{detail}")
    data = _request(url, timeout=TTS_TIMEOUT)
    if not data:
        raise RuntimeError("火山方舟音频生成 1.5 返回的下载地址拿到空文件")
    dur_ms = (resp.get("usage") or {}).get("final_duration_ms") or (resp.get("usage") or {}).get("duration_ms")
    return data, (round(float(dur_ms) / 1000, 2) if dur_ms else None)


def _seedaudio_create(api_key: str, text_prompt: str, references: list, output: str, speed) -> dict:
    """火山 Doubao-音频生成 1.0 一次合成请求;返回响应(audio 为 base64,已校验非空)。"""
    if len(text_prompt) > 3000:
        raise RuntimeError(f"seed-audio text_prompt 超 3000 字符上限"
                           f"({len(text_prompt)}):文本过长,分段合成后拼接")
    fmt = "mp3" if Path(output).suffix.lower() == ".mp3" else "pcm"
    audio_config = {"format": fmt, "sample_rate": 24000}
    if speed and speed != 1.0:
        # speech_rate ∈ [-50,100]:0=常速,100=2 倍速,-50=0.5 倍速
        audio_config["speech_rate"] = max(-50, min(100, round((speed - 1) * 100)))
    resp = json.loads(_request(
        "https://openspeech.bytedance.com/api/v3/tts/create",
        json.dumps({"model": SEEDAUDIO_MODEL, "text_prompt": text_prompt,
                    **({"references": references} if references else {}),
                    "audio_config": audio_config, "watermark": {}},
                   ensure_ascii=False).encode(),
        {"Content-Type": "application/json", "X-Api-Key": api_key,
         "X-Api-Request-Id": str(uuid.uuid4())},
        timeout=TTS_TIMEOUT))
    if not resp.get("audio"):
        raise RuntimeError(f"火山音频生成(seed-audio)返回空音频"
                           f"(code={resp.get('code')}):{resp.get('message') or json.dumps(resp, ensure_ascii=False)[:300]}")
    return resp


def _tts_volcengine(cfg, text, output, voice, speed, instructions,
                    character="", variant="", project="", direction="", scene="", target_s=None):
    if (cfg.get("model") or "") in SEEDAUDIO_MODELS:
        return _tts_volc_seedaudio(_seedaudio_cfg(cfg, output), text, output, voice, speed, instructions,
                                   character, variant, project, direction, scene, target_s)
    api_key = str(cfg.get("api_key") or "").strip()
    if not api_key:
        raise RuntimeError("火山 TTS 未配置 API Key(新版语音技术控制台「API Key 管理」"
                           "创建,「🎨 生成模型」页 TTS → 火山引擎 填入)")
    speaker = voice or voice_library.default_voice("volcengine", cfg, cfg["model"] or "seed-tts-2.0", text)
    if not speaker:
        raise RuntimeError("火山 TTS(音色库模式)未指定音色:--voice 传 speaker 名(候选见 genmedia.py voices);"
                           "自动取音色需要在「🎨 生成模型」页 TTS › 火山引擎 填 Access Key / Secret Key")
    # S_ 开头=账号里的复刻音色(设置页已不再提供声音复刻档,存量选角表里登记过的仍可用)
    resource = "seed-icl-2.0" if speaker.startswith("S_") else (cfg["model"] or "seed-tts-2.0")
    audio_params = {"format": "mp3" if Path(output).suffix.lower() == ".mp3" else "pcm",
                    "sample_rate": 24000}
    if speed and speed != 1.0:
        # speech_rate ∈ [-50,100]:0=常速,100=2 倍速,-50=0.5 倍速
        audio_params["speech_rate"] = max(-50, min(100, round((speed - 1) * 100)))
    req_params = {"text": text, "speaker": speaker, "audio_params": audio_params}
    if instructions:
        req_params["additions"] = json.dumps(
            {"context_texts": [instructions]}, ensure_ascii=False)
    data = _request("https://openspeech.bytedance.com/api/v3/tts/unidirectional",
                    json.dumps({"user": {"uid": "videoagents"},
                                "req_params": req_params}).encode(),
                    {"Content-Type": "application/json",
                     "X-Api-Key": api_key,
                     "X-Api-Resource-Id": resource},
                    timeout=TTS_TIMEOUT)
    chunks = []
    for line in data.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        code = obj.get("code", 0)
        if code == 0 and obj.get("data"):
            chunks.append(base64.b64decode(obj["data"]))
        elif code not in (0, 20000000):
            raise RuntimeError(f"火山 TTS 失败(code={code}):"
                               f"{obj.get('message') or json.dumps(obj, ensure_ascii=False)[:300]}")
    if not chunks:
        raise RuntimeError(f"火山 TTS 返回空音频(speaker={speaker},resource={resource}):"
                           f"{data.decode('utf-8', 'replace')[:300]}")
    return _save(b"".join(chunks), output)


# ---------------- TTS:MiniMax(POST /v1/t2a_v2,Speech 系列) ----------------
# 音色为 voice_id(「生成模型」页可拉取音色库选择,克隆音色需先在平台创建);
# instructions 不支持自由文本(官方仅 emotion 枚举,不做不可靠的自动映射)。

def _tts_minimax(cfg, text, output, voice, speed, instructions):
    vid = voice or voice_library.default_voice("minimax", cfg, cfg["model"], text)
    if not vid:
        raise RuntimeError("MiniMax TTS 未指定音色:--voice 传 voice_id(候选见 genmedia.py voices)")
    voice_setting = {"voice_id": vid}
    if speed and speed != 1.0:
        voice_setting["speed"] = max(0.5, min(2.0, float(speed)))
    if instructions:
        print("[genmedia] MiniMax TTS 不支持自由文本 instructions,已忽略"
              "(情绪仅官方 emotion 枚举,可通过文本措辞/标点控制语气)", file=sys.stderr)
    fmt = "mp3" if Path(output).suffix.lower() == ".mp3" else "pcm"
    audio_setting = {"sample_rate": 24000, "format": fmt, "channel": 1}
    if fmt == "mp3":
        audio_setting["bitrate"] = 128000
    body = {"model": cfg["model"], "text": text,
            "voice_setting": voice_setting, "audio_setting": audio_setting,
            "language_boost": "auto", "output_format": "hex"}
    resp = _minimax_post(cfg, "/v1/t2a_v2", body, timeout=TTS_TIMEOUT)
    audio_hex = (resp.get("data") or {}).get("audio") or ""
    if not audio_hex:
        raise RuntimeError(f"MiniMax TTS 返回空音频(model={cfg['model']},voice={vid}):"
                           f"{json.dumps(resp, ensure_ascii=False)[:300]}")
    return _save(bytes.fromhex(audio_hex), output)


# ---------------- TTS:ElevenLabs(POST /v1/text-to-speech/{voice_id}) ----------------
# voice 传 voice_id(Voice Library 的音色须先加入自己账号,「生成模型」页可搜索+一键加入);
# instructions 不支持(v3 系模型的情绪走文本内 [audio tag],由上游在 text 里写)。

def _tts_elevenlabs(cfg, text, output, voice, speed, instructions):
    vid = voice or voice_library.default_voice("elevenlabs", cfg, cfg["model"], text)
    if not vid:
        raise RuntimeError("ElevenLabs TTS 未指定音色:--voice 传 voice_id(候选见 genmedia.py voices)")
    fmt = "mp3_44100_128" if Path(output).suffix.lower() == ".mp3" else "pcm_24000"
    body = {"text": text, "model_id": cfg["model"]}
    if speed and speed != 1.0:
        body["voice_settings"] = {"speed": speed}
    if instructions:
        print("[genmedia] ElevenLabs 不支持 instructions 参数,已忽略"
              "(情绪用 v3 模型的文内 [audio tag])", file=sys.stderr)
    data = _request(f"https://api.elevenlabs.io/v1/text-to-speech/{vid}"
                    f"?output_format={fmt}",
                    json.dumps(body).encode(),
                    {"Content-Type": "application/json", "xi-api-key": cfg["api_key"]},
                    timeout=TTS_TIMEOUT)
    if not data:
        raise RuntimeError(f"ElevenLabs TTS 返回空音频(model={cfg['model']},voice={vid})")
    if data[:1] == b"{":
        raise RuntimeError(f"ElevenLabs TTS 失败:{data.decode('utf-8', 'replace')[:400]}")
    return _save(data, output)


# ---------------- TTS:ComfyUI(本地,推荐 IndexTTS-2 工作流) ----------------
# 占位符:TEXT / REF_AUDIO(参考音频文件名) / SEED / SPEED
# 默认根据角色内容从内置音色目录自动选择参考音频(远端库按需下载缓存到 data/TimbreModel);
# voice 仅保留真实本地文件覆盖。
# 工作流须以 SaveAudio/SaveAudioMP3 落盘,见 comfy/tts-indextts2-api.json。


def _resolve_tts_reference(cfg, text, output, voice="", character="", variant="",
                           project="", instructions="") -> dict:
    if voice:
        raw = Path(voice)
        candidates = [raw] if raw.is_absolute() else [Path.cwd() / raw, ROOT / raw]
        manual = next((path.resolve() for path in candidates if path.is_file()), None)
        if manual:
            return {"path": str(manual), "file": manual.name, "score": None,
                    "reason": "explicit local file", "character": character or "manual",
                    "variant": variant or "default", "profile": {}}
        # 本地音色库条目名(选角表 casting.json 的 tts_voice 登记的就是它):按登记的用,不再自动选
        listed = find_timbre(voice, cfg.get("timbre_dir") or "data/TimbreModel",
                             cfg.get("timbre_catalog") or "data/TimbreModel/catalog.json")
        if listed:
            return {"path": str(listed), "file": listed.name, "score": None,
                    "reason": "casting 登记的本地音色", "character": character or "manual",
                    "variant": variant or "default", "profile": {}}
        print(f"[genmedia] 忽略非本地音频 --voice={voice!r},改用 TimbreModel 自动选型",
              file=sys.stderr)
    return select_timbre(
        text=text,
        output=output,
        character=character,
        variant=variant,
        project=project,
        instructions=instructions,
        timbre_dir=cfg.get("timbre_dir") or "data/TimbreModel",
        catalog_path=cfg.get("timbre_catalog") or "data/TimbreModel/catalog.json",
    )


# VideoAgents Voice Design profile 的嗓音描述参数名:首选后端 TTS 固定契约的 instruction,
# 其次与 RunningHub 节点输入位一致的 instruct
_VIDEOAGENTS_TTS_DESC_KEYS = ("instruction", "instruct", "voice_instruction", "voice_description", "instructions")


# ---------------- TTS:按用户上传的音频样本克隆声音(2026-10-20,数字人项目「克隆声音」,code/dialogue_clone.py) ----------------
# 零样本克隆 = 每次合成都把同一段样本当参考音频传给 Voice Clone 模型,不在平台注册音色。能做的渠道:
# VideoAgents(Voice Clone profile 须收参考音频)、ComfyUI(Voice Clone 工作流,与音色库模式同一套)、
# 火山 Doubao-音频生成 1.0(references);火山 Seed-TTS 2.0 的声音复刻要先在平台注册音色,OpenRouter / MiniMax /
# ElevenLabs 未接零样本克隆——这些渠道直接报错,不得退回音色库或声纹卡描述冒充克隆。
CLONE_SAMPLE_EXTS = (".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg")


def clone_support(cfg: dict) -> tuple[bool, str]:
    """当前 TTS 配置能否按任意音频样本克隆声音:(能否, 一句说明)。不联网(VideoAgents profile 是否收参考音频提交时再核)。"""
    prov = cfg.get("provider") or ""
    if prov == "videoagents":
        code = str(cfg.get("model") or cfg.get("profile_code") or cfg.get("clone") or "").strip()
        return (True, f"VideoAgents Voice Clone 模型 {code}") if code else \
            (False, "VideoAgents 没选 Voice Clone 模型(「🎨 生成模型」页 TTS › VideoAgents)")
    if prov == "comfyui":
        wf = str((cfg.get("rh_workflow_id") if _comfy_is_rh(cfg) else cfg.get("workflow")) or "").strip()
        return (True, f"ComfyUI Voice Clone 工作流 {wf}") if wf else \
            (False, "ComfyUI 没选 Voice Clone 工作流(「🎨 生成模型」页 TTS › ComfyUI)")
    if prov == "volcengine":
        if (cfg.get("model") or "") in SEEDAUDIO_MODELS:
            return True, f"火山 {voice_library.SEEDAUDIO_LABELS[cfg['model']]}(参考音频)"
        return False, ("火山 Seed-TTS 2.0 不能按上传样本直接克隆(声音复刻要先在平台注册音色);"
                       "把 TTS › 火山引擎切到音色设计模式(Doubao-音频生成 1.0 / 1.5)")
    return False, (f"TTS 渠道 {prov or '(未配置)'} 不支持按上传样本克隆声音;"
                   "到「🎨 生成模型」页 TTS 换成 VideoAgents(Voice Clone 模型)、ComfyUI(Voice Clone 工作流)"
                   "或火山 Doubao-音频生成 1.0 / 1.5")


def _clone_sample_path(sample: str) -> Path:
    raw = Path(sample)
    for cand in ([raw] if raw.is_absolute() else [Path.cwd() / raw, ROOT / raw]):
        if cand.is_file():
            if cand.suffix.lower() not in CLONE_SAMPLE_EXTS:
                raise RuntimeError(f"克隆样本须是音频文件({' / '.join(CLONE_SAMPLE_EXTS)}):{sample}")
            return cand.resolve()
    raise RuntimeError(f"克隆样本不存在:{sample}")


def _tts_clone_from(cfg, text, output, sample, speed, instructions, direction, scene, target_s):
    """用 sample 这段录音的音色合成 text(零样本克隆);不读声纹卡、音色库与项目冻结样本。"""
    ref = _clone_sample_path(sample)
    ok, why = clone_support(cfg)
    if not ok:
        raise RuntimeError(why)
    prov = cfg["provider"]
    print(f"[genmedia] 克隆声音:{prov} · {why} · 样本 {ref.name}", file=sys.stderr, flush=True)
    if prov == "videoagents":
        code = str(cfg.get("model") or cfg.get("profile_code") or cfg.get("clone") or "").strip()
        cfg = {**cfg, "model": code, "profile_code": code}
        profile = _videoagents_profile("tts", code)
        files = (profile.get("token_schema") or {}).get("files") or {}
        if not isinstance(files, dict) or not isinstance(files.get("reference_audios"), dict):
            raise RuntimeError(f"VideoAgents TTS 模型 {code} 不收参考音频,不能按上传样本克隆声音;"
                               "到「🎨 生成模型」页 TTS › VideoAgents 换一个收参考音频的 Voice Clone 模型(如 qwen3tts-clone)")
        data = _videoagents_generate("tts", cfg, {
            "text": text, "voice_id": "", "speed": speed, "output_format": _output_format(output),
        }, {"reference_audios": [str(ref)]}, profile=profile)
        return _save(data, output)
    if prov == "comfyui":
        # 音色库模式的 Voice Clone 路径:--voice 是本地文件即作参考音频(不走 Voice Design、不自动选音色)
        return _tts_comfyui({**cfg, "voice_mode": "library"}, text, output, str(ref), speed, instructions)
    direction = (direction or "").strip()
    if direction:
        text_prompt = _seedaudio_direct_prompt(text, direction, (scene or "").strip(), target_s, "说话人", "", True)
        speed = None
    else:
        tone = (instructions or "").strip() or "自然"
        text_prompt = ("@音频1 是说话人的嗓音参考(仅音色,非本段台词的朗读)。"
                       "生成一段纯人声语音:无背景音乐、无环境音、无混响、无附加音效。"
                       f"说话人(与@音频1 同一副嗓子)用{tone}的语气说道:“{text}”")
    data, _ = _seedaudio_generate(cfg, cfg["model"], text_prompt, [ref], output, speed)
    return _save(data, output)


def _is_voiceprint_sample(output: str) -> bool:
    """输出是否为嗓音样本文件(assets/audio/voice/refs/<CHAR|NARRATOR>[_<variant>]_voiceprint.*):
    出样本 = 人物嗓音设计,走 Voice Design;其余(对白/旁白)走 Voice Clone。"""
    return Path(output).stem.casefold().endswith("_voiceprint")


def _comfy_tts_design_cfg(cfg: dict) -> dict | None:
    """ComfyUI TTS 渠道的 Voice Design 工作流配置(与图像 ref_workflow 同款:主工作流位换成设计工作流);
    未配置返回 None = 单工作流旧行为。RunningHub 取 rh_design_workflow_id,本地 / Comfy Cloud 取 design_workflow。"""
    if _comfy_is_rh(cfg):
        wf_id = str(cfg.get("rh_design_workflow_id") or "").strip()
        return {**cfg, "rh_workflow_id": wf_id} if wf_id else None
    path = (cfg.get("design_workflow") or "").strip()
    return {**cfg, "workflow": path} if path else None


def _tts_comfyui_design(cfg, text, output, voice, instructions, character, variant, project):
    """Voice Design:按嗓音文字描述出声(不用参考音频)。描述来源与火山 seed-audio 描述定制同口径:
    角色取声纹卡 voice.json 声学字段(--voice 传描述文本可覆盖),旁白取旁白声线卡 / --instructions / 内置描述。"""
    desc, tone = _seedaudio_desc(voice, instructions, character, variant, project, output)
    if tone and tone != "平静自然":
        desc = f"{desc},语气:{tone}"
    print(f"[genmedia] Voice Design:{character or 'NARRATOR'}{'/' + variant if variant else ''} → {desc}",
          file=sys.stderr)
    rh = _comfy_is_rh(cfg)
    base = hdrs = None
    if not rh:
        base, hdrs = _comfy_endpoint(cfg)
    seed = random.randint(0, 2**31 - 1)
    tokens = {"TEXT": text, "PROMPT": text, "VOICE_DESC": desc, "SEED": seed}
    wf = _comfy_workflow(cfg, tokens, "tts")
    if rh:
        _apply_rh_tts_design_bindings(_rh_workflow_text(cfg), wf, text, desc, seed)
    try:
        return (_rh_run(cfg, wf, output, want_video=False) if rh
                else _comfy_run(base, wf, output, want_video=False, headers=hdrs))
    except RuntimeError as exc:
        raise RuntimeError(f"ComfyUI Voice Design 后端执行失败:{exc}") from exc


def _tts_comfyui(cfg, text, output, voice, speed, instructions,
                 character="", variant="", project=""):
    rh = _comfy_is_rh(cfg)
    base = hdrs = None
    if not rh:
        base, hdrs = _comfy_endpoint(cfg)
        if not (cfg.get("workflow") or "").strip():
            raise RuntimeError("ComfyUI TTS 必须在「🎨 生成模型」页配置工作流 JSON"
                               "(推荐 comfy/tts-indextts2-api.json)")
    # 语音模式(2026-10-02):音色设计=样本走 Voice Design、对白/旁白拿项目冻结样本克隆;
    # 音色库=一律 Voice Clone,参考音频取本地音色库(casting 登记的条目,没登记按人物自动选)
    design_mode = cfg.get("voice_mode") == "design"
    design_cfg = _comfy_tts_design_cfg(cfg) if design_mode else None
    if design_mode and not design_cfg:
        raise RuntimeError("ComfyUI TTS 是音色设计模式,但没选 Voice Design 工作流"
                           "(「🎨 生成模型」页 TTS › ComfyUI;不用音色设计就把模式切到「音色库」)")
    local_voice = bool(voice) and any(p.is_file() for p in (
        [Path(voice)] if Path(voice).is_absolute() else [Path.cwd() / voice, ROOT / voice]))
    if design_cfg and not local_voice and _is_voiceprint_sample(output):
        return _tts_comfyui_design(design_cfg, text, output, voice, instructions,
                                   character, variant, project)
    frozen = None if (local_voice or not design_cfg) else _seedaudio_ref(character, variant, project, output)
    if frozen:
        # 音色设计模式:对白/旁白按项目冻结的嗓音样本克隆(样本由 Voice Design 出)
        selection = {"path": str(frozen), "file": frozen.name, "score": None,
                     "reason": "project voiceprint sample", "character": character or "narrator",
                     "variant": variant or "default", "profile": {}}
    elif design_cfg and not local_voice:
        if character:
            raise RuntimeError(f"音色设计模式:{character} 还没有嗓音样本"
                               f"(assets/audio/voice/refs/{character}[_<形态>]_voiceprint.mp3),先出样本再合成对白")
        # 旁白还没冻结样本:直接按声线描述出声(每段音色不保证一致,冻结旁白声线卡样本后即固定)
        print("[genmedia] 旁白还没有冻结样本(refs/NARRATOR_voiceprint.mp3),本次按声线描述直接出声",
              file=sys.stderr)
        return _tts_comfyui_design(design_cfg, text, output, voice, instructions,
                                   character, variant, project)
    else:
        selection = _resolve_tts_reference(
            cfg, text, output, voice, character, variant, project, instructions)
    ref = selection["path"]
    print("[genmedia] 自动音色:"
          f"{selection['character']}/{selection['variant']} → {selection['file']}"
          f" (score={selection['score']}, {selection['reason']})", file=sys.stderr)
    if instructions:
        print("[genmedia] ComfyUI TTS 不支持 instructions 参数,已忽略"
              "(情绪请用工作流内 Emotion 节点或改 prompt 文本)", file=sys.stderr)
    ref_audio = _rh_upload(cfg, ref) if rh else _comfy_upload(base, ref, hdrs)
    tokens = {
        "TEXT": text,
        "PROMPT": text,  # 兼容把文本写在 PROMPT 位的工作流
        "REF_AUDIO": ref_audio,
        "VOICE": ref_audio,
        "SEED": random.randint(0, 2**31 - 1),
        "SPEED": float(speed) if speed else 1.0,
    }
    wf = _comfy_workflow(cfg, tokens, "tts")
    if rh:
        # 直绑兜底报错留在 try 外:属提交前配置问题,不得包装成「后端执行失败」
        _apply_rh_tts_bindings(_rh_workflow_text(cfg), wf, text, ref_audio,
                               tokens["SEED"], speed)
    try:
        return (_rh_run(cfg, wf, output, want_video=False) if rh
                else _comfy_run(base, wf, output, want_video=False, headers=hdrs))
    except RuntimeError as exc:
        raise RuntimeError(
            "ComfyUI TTS 后端执行失败"
            f"(自动参考音频已选择并上传:{selection['file']});"
            f"必须按以下原始错误分类,不得改写为缺少参考音频:{exc}"
        ) from exc


# ---------------- 对外 API ----------------

@_studio_track("image")
def generate_image(prompt: str, output: str, negative: str = "",
                   refs: list[str] | None = None, aspect: str = "",
                   size: str = "", seed: int | None = None, region: dict | None = None) -> str:
    """生成一张图,返回保存的绝对路径。渠道/模型按 data/.videoagents/genconfig.json
    (输出在 assets/concepts/<类别>/ 下时套用预览页为该类别选的渠道/模型,见 image_pref_env)。
    region = 画板圈选的原生传法(image_region_support;只有画板编辑传)。"""
    _forbid_dispatch_layer("图像")
    with image_pref_env(output):
        return _generate_image(prompt, output, negative, refs, aspect, size, seed, region)


def _generate_image(prompt: str, output: str, negative: str = "",
                    refs: list[str] | None = None, aspect: str = "",
                    size: str = "", seed: int | None = None, region: dict | None = None) -> str:
    group = _group_from_output(output)
    cfg = apply_nsfw_route("image", get_config("image"), group)
    try:
        return _generate_image_with(cfg, prompt, output, negative, refs, aspect, size, seed, region)
    except Exception as e:      # noqa: BLE001
        alt = nsfw_failover_cfg("image", cfg, e, group)
        if alt is None:
            raise
        return _generate_image_with(alt, prompt, output, negative, refs, aspect, size, seed, region)


def _check_output_size(width, height, *, aspect="", resolution="", size=""):
    mismatch = False
    if size:
        mismatch = f"{width}x{height}" != size.lower()
    if re.fullmatch(r"[1-9]\d*:[1-9]\d*", aspect or ""):
        w, h = map(int, aspect.split(":"))
        mismatch |= abs(width * h / (height * w) - 1) > 0.03
    if re.fullmatch(r"\d+[pP]", resolution or ""):
        mismatch |= abs(min(width, height) - int(resolution[:-1])) > 16
    if mismatch:
        print(f"[genmedia] 警告：VideoAgents 产物 {width}x{height} 与请求 {size or resolution} {aspect} 不符，保留原文件", file=sys.stderr)


def _generate_image_with(cfg: dict, prompt: str, output: str, negative: str = "",
                         refs: list[str] | None = None, aspect: str = "",
                         size: str = "", seed: int | None = None, region: dict | None = None) -> str:
    if size:
        width, height = (int(x) for x in size.lower().split("x"))
    else:
        width, height = ASPECT_SIZES.get(aspect or "16:9", ASPECT_SIZES["16:9"])
    seed = seed if seed is not None else random.randint(1, 2**31)
    if region and cfg["provider"] != "fal":       # 方舟的坐标框只在提示词里;其余渠道没有原生通道
        _region_ignored(region, f"{cfg['provider']} {cfg.get('model') or ''}".strip())
    if cfg["provider"] == "videoagents":
        # 显式 --model 优先;否则带参考图走图生图 profile、无参考图走文生图 profile
        code = str(cfg.get("model") or (cfg.get("i2i") if refs else cfg.get("t2i")) or "").strip()
        if not code:
            raise RuntimeError("image 渠道 videoagents 未选择" + ("图生图" if refs else "文生图")
                               + "模型(「🎨 生成模型」页图像 › VideoAgents)")
        print(f"[genmedia] videoagents 图像按{'图生图' if refs else '文生图'} profile {code} 出图",
              file=sys.stderr, flush=True)
        profile = _videoagents_profile("image", code) if negative else None
        negative_mapping = (((profile or {}).get("token_schema") or {}).get("parameters") or {}).get("negative_prompt")
        if profile and (negative_mapping is None or _videoagents_target_conflict(negative_mapping, {"reference_latents_method"})):
            # profile 未声明负面文本位(如 cfg=1 的 Lightning 工作流):自动并入正面提示词,
            # 与 RunningHub 直绑同一写法,否则 --negative 会被静默丢弃
            prompt = f"{prompt}\nExclude from the image: {negative}"
            negative = ""
            print(f"[genmedia] VideoAgents profile {code} 无独立负面文本位,--negative 已自动并入"
                  "正面提示词(Exclude from the image: …)", file=sys.stderr, flush=True)
        data = _videoagents_generate("image", {**cfg, "model": code, "profile_code": code}, {
            "prompt": prompt, "negative_prompt": negative,
            "width": width, "height": height, "aspect_ratio": aspect or _closest_aspect(width, height),
            "seed": seed, "num_images": 1, "output_format": _output_format(output),
        }, {"input_images": list(refs or [])}, profile=profile)
        saved = _save(data, output)
        if size or aspect:
            from PIL import Image
            try:
                with Image.open(saved) as image:
                    _check_output_size(*image.size, size=size, aspect=aspect)
            except OSError:
                print("[genmedia] 无法核验图像尺寸", file=sys.stderr)
        return saved
    if cfg["provider"] == "openrouter":
        return _save(_image_openrouter(cfg, prompt, negative, refs, width, height, seed), output)
    if cfg["provider"] in ("volcengine", "byteplus"):
        data, usage = _image_ark(cfg, prompt, negative, refs, width, height, seed)
        saved = _save(data, output)
        if usage.get("output_tokens") or usage.get("total_tokens"):
            _record_image_usage(output, cfg, usage, width, height)
        return saved
    if cfg["provider"] == "minimax":
        return _save(_image_minimax(cfg, prompt, negative, refs, width, height, seed), output)
    if cfg["provider"] == "fal":
        return _save(_image_fal(cfg, prompt, negative, refs, width, height, seed, output, region), output)
    if cfg["provider"] == "rhapi":
        return _save(_image_rhapi(cfg, prompt, negative, refs, width, height, seed, output, aspect), output)
    return _image_comfyui(cfg, prompt, negative, refs, width, height, seed, output)


def _resolution_gate(resolution: str) -> str:
    """API 派单链路的视频分辨率闸门:按项目输出设置的草稿/成片两档强制约束,
    防止 Agent 工单跑偏高分辨率烧钱(分辨率与费用平方级相关)。
    仅允许草稿档与成片档;空值取草稿档;其余一律压到草稿档并记 stderr。
    非服务派单环境(无 VIDEOAGENTS_PROJECT)不干预,手工调用照传。"""
    proj = os.environ.get("VIDEOAGENTS_PROJECT", "")
    if not proj:
        return resolution
    try:
        st = json.loads((DATA_DIR / "projects" / proj / "settings.json").read_text())
        out = st.get("output") or {}
    except Exception:
        out = {}
    draft = out.get("draft_resolution") or "480p"
    final = out.get("final_resolution") or "480p"
    if not resolution:
        print(f"[genmedia] 未指定分辨率,按「输出设置」草稿档 {draft}", file=sys.stderr)
        return draft
    if resolution in (draft, final):
        return resolution
    print(f"[genmedia] 分辨率 {resolution} 不在「输出设置」允许档(草稿 {draft}/成片 {final}),"
          f"已强制压到草稿档 {draft}", file=sys.stderr)
    return draft


@_studio_track("video")
def generate_video(prompt: str, output: str, first_frame: str = "",
                   last_frame: str = "", duration: float | None = None,
                   resolution: str = "", aspect: str = "",
                   seed: int | None = None, refs: list[str] | None = None,
                   audio_refs: list[str] | None = None,
                   generate_audio: bool | None = None,
                   return_last_frame: str = "",
                   video_refs: list[str] | None = None,
                   ref_image_size: str = "", group: str = "",
                   provider: str = "", model: str = "", resolution_gate: bool = True,
                   workflow: str = "", pin_channel: bool = False) -> str:
    """生成一段视频,返回保存的绝对路径。渠道/模型按 data/.videoagents/genconfig.json。

    provider/model:调用方显式指定渠道/模型(画板「动图」页按用户所选,2026-10-21),给了就不套集级/组级覆盖;
    Key 仍取该渠道在 genconfig 的配置,NSFW 路由照常。resolution_gate=False 跳过派单链路的分辨率闸门
    (_resolution_gate)——仅供分辨率由用户在页面上明确选定的宿主调用,Agent 工单一律走闸门。
    workflow:本次改用的 ComfyUI 工作流模板(只限本地 / Comfy Cloud 运行方式,不改「生成模型」页的配置);
    pin_channel=True 时渠道钉死,NSFW 路由与审核拒收兜底都不换渠道(画板 360° 环绕:只有那条工作流出得了,2026-10-27)。

    ref_image_size 仅 ComfyUI H3 Ref2VA 工作流支持:空=内置默认 match(参考图压到
    与输出同像素面积);max=短边 ≤2048 不压缩直进模型,人脸/身份保真更好但更慢更贵,
    建议仅对脸部一致性要求高的组按需指定。

    refs/audio_refs/generate_audio/return_last_frame 为多模态参考模式(Seedance 2.x
    多镜头组生成)专用,仅火山引擎/BytePlus/MiniMax(H3)/Fal(Seedance、MiniMax H3 端点)
    及 ComfyUI(H3 Ref2VA / LTX-2.5 / Seedance 云工作流;只有 H3 Ref2VA 支持 audio_refs 与
    video_refs——本地/Comfy Cloud/RunningHub 同一节点:≤9 图、≤3 段参考视频(24fps,每段 2-15s,
    提交前自动转码,有音轨则按编号配成 ref_video_audios)、≤3 段独立音频)
    渠道支持;refs 与 first/last_frame 互斥。fal 渠道:按输入自动选 text-/image-/
    reference-to-video 端点,Kling 3.0 仅首尾帧,Kling 4.0 收参考图/参考视频(不收参考音频;宽高 <700px 的参考视频
    提交前自动放大),return_last_frame 从成片本地抽帧。minimax 渠道:分辨率仅 768P/2K 两档(项目档位自动就近
    映射),时长 [4,15] 整数秒,原生音画同生(generate_audio=off 不生效),
    return_last_frame 从成片本地抽帧;video_refs 经对象存储预签名 URL 传入。
    video_refs 为 V2V 编辑/延长模式(Seedance 2.x):传待修改/待延长的原视频
    (2.0:≤3 个,单个 2-15s 且总时长 ≤15s;2.5:≤10 个,单个 2-30s 且总时长
    ≤30s),prompt 用「视频n/图片n」序号引用素材,典型用法是局部穿帮修复
    (定向修改,其余画面保持不变);与 first/last_frame 互斥。
    Seedance 2.5(doubao-seedance-2-5-* / dreamina-seedance-2-5-*)差异:时长上限
    30s、参考素材 30图+10视频+10音频、分辨率 480p/720p/1080p/4k(方舟直连;1080p/4k 为 10bit H.265,下载后转 H.264 8bit)、
    支持纯音频参考;视频编辑/延长与首帧任务 ratio 仅 adaptive(首帧任务自动改写)。
    Seedance 2.5 Flash(doubao-/dreamina-seedance-2-5-flash-*)同 2.5,但参考素材 10图+5视频+5音频、仅 480p/720p、不支持样片模式。
    """
    _forbid_dispatch_layer("视频")
    group = group or _group_from_output(output)
    base_cfg = get_config("video", provider, model) if provider else apply_group_video_override(get_config("video"), group)
    if workflow:
        if base_cfg.get("provider") != "comfyui" or _comfy_is_rh(base_cfg):
            raise RuntimeError(f"指定工作流模板 {workflow} 只能用于 ComfyUI 本地 / 云端运行方式,"
                               f"当前是 {base_cfg.get('provider')} {base_cfg.get('mode') or ''}".rstrip())
        base_cfg = dict(base_cfg, workflow=workflow)
    cfg = base_cfg if pin_channel else apply_nsfw_route("video", base_cfg, group)
    if cfg["provider"] == "videoagents":
        _check_videoagents_files(refs, audio_refs, video_refs, [first_frame, last_frame])
    _upscale_plate_refs(refs)
    if not resolution_gate:
        cfg = dict(cfg, _user_resolution=True)
    try:
        saved = _generate_video_with(cfg, prompt, output, first_frame, last_frame, duration, resolution, aspect,
                                     seed, refs, audio_refs, generate_audio, return_last_frame, video_refs,
                                     ref_image_size)
    except Exception as e:      # noqa: BLE001
        alt = None if pin_channel else nsfw_failover_cfg("video", cfg, e, group)
        if alt is None:
            raise
        cfg = dict(alt, _user_resolution=True) if not resolution_gate else alt
        saved = _generate_video_with(cfg, prompt, output, first_frame, last_frame, duration, resolution, aspect,
                                     seed, refs, audio_refs, generate_audio, return_last_frame, video_refs,
                                     ref_image_size)
    if cfg.get("_nsfw_route"):
        _merge_meta(output, "nsfw_route", _nsfw_route_record(cfg))
    return saved


def _upscale_plate_refs(refs) -> None:
    """视频生成前(2026-11-06):参考图里还没放大的九宫格分镜背景图格子先用场景图像模型就地放大
    (modules/shot_plates.upscale_plate_refs_before_video;与出图收尾、分镜预览换图同一入口,按格加锁不重复花钱)。
    放大不成只打印 [grid9_upscale_fallback]、照常用插值格出视频,绝不因此中断视频生成。"""
    if not refs:
        return
    try:
        from modules import shot_plates
        shot_plates.upscale_plate_refs_before_video(refs, log=lambda m: print(m, file=sys.stderr, flush=True))
    except Exception as e:  # noqa: BLE001
        print(f"[grid9_upscale_fallback] 视频生成前放大九宫格格子出错,本次沿用插值格:{str(e)[:300]}", file=sys.stderr, flush=True)


def _generate_video_with(cfg: dict, prompt: str, output: str, first_frame: str, last_frame: str,
                         duration: float | None, resolution: str, aspect: str, seed: int | None,
                         refs: list[str] | None, audio_refs: list[str] | None, generate_audio: bool | None,
                         return_last_frame: str, video_refs: list[str] | None, ref_image_size: str) -> str:
    """按给定 cfg 校验并分发到各渠道(generate_video 的主体;NSFW 兜底换渠道后重跑同一函数)。"""
    from modules.continuity_refs import validate_request
    validate_request(output, prompt, refs, video_refs, cfg, first_frame, last_frame)
    if ref_image_size and cfg["provider"] != "comfyui":
        raise RuntimeError(f"--ref-image-size 仅 ComfyUI MiniMax-H3 Ref2VA 工作流支持,"
                           f"当前渠道 {cfg['provider']} 请去掉该参数")
    if not cfg.get("_user_resolution"):
        resolution = _resolution_gate(resolution)
    seed = seed if seed is not None else random.randint(1, 2**31)
    if cfg["provider"] == "videoagents":
        metadata = {}
        data = _videoagents_generate("video", cfg, {
            "prompt": prompt, "duration": duration, "resolution": resolution,
            "aspect_ratio": aspect, "seed": seed, "generate_audio": generate_audio,
        }, {
            "reference_images": list(refs or []),
            "first_frame": [first_frame] if first_frame else [],
            "last_frame": [last_frame] if last_frame else [],
            "reference_audios": list(audio_refs or []),
            "reference_videos": list(video_refs or []),
        }, metadata=metadata)
        saved = _save(data, output)
        if metadata.get("task_id"):
            _record_video_usage(saved, metadata["task_id"], dict(cfg, model=metadata.get("model") or cfg.get("model")),
                                metadata, resolution, duration)
            spec = _probe_video_meta(saved)
            if spec and spec["height"]:
                _check_output_size(spec["width"], spec["height"], resolution=resolution, aspect=aspect)
            else:
                print("[genmedia] 无法核验视频规格", file=sys.stderr)
        if return_last_frame:
            _extract_last_frame(saved, return_last_frame)
        return saved
    if cfg["provider"] in ("volcengine", "byteplus"):
        return _video_ark(cfg, prompt, first_frame, last_frame, duration,
                          resolution, aspect, seed, output,
                          refs, audio_refs, generate_audio, return_last_frame,
                          video_refs)
    if cfg["provider"] == "minimax":
        return _video_minimax(cfg, prompt, first_frame, last_frame, duration,
                              resolution, aspect, seed, output,
                              refs, audio_refs, generate_audio, return_last_frame,
                              video_refs)
    if cfg["provider"] == "fal":
        return _video_fal(cfg, prompt, first_frame, last_frame, duration,
                          resolution, aspect, seed, output,
                          refs, audio_refs, generate_audio, return_last_frame,
                          video_refs)
    if cfg["provider"] == "rhapi":
        return _video_rhapi(cfg, prompt, first_frame, last_frame, duration,
                            resolution, aspect, seed, output,
                            refs, audio_refs, generate_audio, return_last_frame,
                            video_refs)
    if cfg["provider"] == "comfyui" and (_is_h3_ref2va_workflow(cfg)
                                         or _seedance_cloud_workflow_gen(cfg)
                                         or _is_ltx25_workflow(cfg)):
        return _video_comfyui(cfg, prompt, first_frame, last_frame, duration,
                              resolution, aspect, seed, output, refs, audio_refs,
                              generate_audio, return_last_frame, video_refs,
                              ref_image_size=ref_image_size)
    if cfg["provider"] == "openrouter":
        # 参考素材仅 Seedance 2.x / MiniMax H3 放行,其它模型在 _openrouter_video_body 内报错
        return _video_openrouter(cfg, prompt, first_frame, last_frame, duration,
                                 resolution, aspect, seed, output,
                                 refs, audio_refs, generate_audio, return_last_frame,
                                 video_refs)
    if refs or audio_refs or video_refs or return_last_frame or generate_audio is not None:
        raise RuntimeError(f"渠道 {cfg['provider']} 不支持多参考图/参考音频/参考视频"
                           "/return_last_frame/generate_audio,"
                           "请在生成模型页切换到火山引擎/BytePlus/MiniMax/Fal"
                           "(或 OpenRouter 的 Seedance 2.0/2.5、MiniMax H3)或改用首尾帧模式")
    fn = {"comfyui": _video_comfyui}[cfg["provider"]]
    # 非 H3 的 ComfyUI 基础工作流:透传后由 _video_comfyui 内部拒绝,防静默忽略
    return fn(cfg, prompt, first_frame, last_frame, duration, resolution, aspect,
              seed, output, ref_image_size=ref_image_size)


def _ark_reclaim_config() -> dict:
    """reclaim 只需方舟渠道(火山引擎/BytePlus)的 api_key(查询/下载接口):
    优先取当前生效视频渠道;非方舟(或生效配置本身报错)时回退直读配置里的方舟段,
    渠道切走后仍能认领历史任务。"""
    try:
        cfg = get_config("video")
        if cfg.get("provider") in ARK_API_BASES:
            return cfg
    except RuntimeError:
        pass
    try:
        raw = json.loads(CONFIG_PATH.read_text()).get("video") or {}
    except Exception:
        raw = {}
    for prov in ARK_API_BASES:
        pc = dict(raw.get(prov) or {})
        key = pc.get("api_key") or os.environ.get(ENV_KEYS.get(prov, ""), "")
        if key:
            return {"provider": prov, **pc, "api_key": key,
                    "model": pc.get("custom_model") or pc.get("model") or ""}
    raise RuntimeError("reclaim 需要方舟渠道(火山引擎/BytePlus)的 API Key:"
                       "当前视频渠道非方舟且配置无方舟 Key,请在「🎨 生成模型」页补齐"
                       f"或设环境变量 {ENV_KEYS['volcengine']}")


@_studio_track("reclaim")
def reclaim_video(task_id: str, output: str, return_last_frame: str = "", *, runninghub=False) -> str:
    """恢复 VideoAgents / 方舟 / Fal 侧已建成的视频任务，只查询并下载，绝不重新提交。

    适用场景:提交或下载阶段被网络/工具超时掐断,但服务端任务已经建成——
    succeeded 直接取回产物;排队/运行中则继续轮询到完成;failed/查无此任务
    如实报错。VideoAgents 使用 UUID；方舟使用 cgt-… ID;Fal 按 output 找在途任务台账
    (task_id 可省略,给了就须与台账里的 request_id 一致)。"""
    _forbid_dispatch_layer("视频")
    task_id = str(task_id or "").strip()
    if runninghub:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", task_id):
            raise RuntimeError("RunningHub 认领需要有效的 --task-id")
        cfg = get_config("video", "comfyui")
        if cfg.get("mode") not in RH_BASES:
            raise RuntimeError("请先选择任务所属的 RunningHub 站点")
        saved = _rh_run(cfg, {}, output, True, task_id=task_id, cancel_on_timeout=False)
        if return_last_frame:
            _extract_last_frame(saved, return_last_frame)
        return saved
    pending = _pending_task_read(output)
    if pending and pending.get("provider") == "fal" and task_id in ("", pending.get("request_id")):
        return _fal_reclaim_video(pending, output, return_last_frame)
    if not task_id:
        raise RuntimeError("reclaim 需要 --task-id(VideoAgents UUID 或方舟 cgt-…);只有 Fal 任务可以省略——"
                           "它按 --output 找在途任务记录,而该输出路径上没有未完成的 Fal 任务")
    try:
        is_videoagents = str(uuid.UUID(task_id)) == task_id.lower()
    except ValueError:
        is_videoagents = False
    if is_videoagents:
        print(f"[genmedia] 恢复 VideoAgents 任务 {task_id} → {Path(output).name}"
              "(仅查询/下载，不重新提交不重复计费)", file=sys.stderr, flush=True)
        metadata = {}
        saved = _save(_videoagents_wait("video", task_id, metadata=metadata), output)
        _record_video_usage(saved, task_id, {"provider": "videoagents", "model": metadata.get("model")},
                            metadata, None, None)
        if return_last_frame:
            _extract_last_frame(saved, return_last_frame)
        return saved
    cfg = _ark_reclaim_config()
    print(f"[genmedia] 认领任务 {task_id} → {Path(output).name}"
          "(仅查询/下载,不重新提交不重复计费)", file=sys.stderr, flush=True)
    return _ark_wait_and_download(cfg, task_id, output,
                                  return_last_frame=return_last_frame)


@_studio_track("upscale")
def generate_upscale(input_video: str = "", output: str = "", prompt: str = "",
                     source_task_id: str = "", resolution: str = "",
                     aspect: str = "", seed: int | None = None) -> str:
    """视频超分,返回保存的绝对路径。渠道只看「生成模型」页超分段(genconfig.upscale):
    ffmpeg 插值放大 / volcengine 样片模式按 Draft 任务 ID 出 1080p / 4k 原片 / minimax Regenerate-2K
    (2K 后缩到成片档)/ comfyui SeedVR2 类工作流 / videoagents VideoAgents 超分 profile(scale-seedvr2 等)。
    目标尺寸 = 成片档短边 × 画幅(缺省跟随源视频)。
    所选渠道预检失败/出错直接抛错,不降级(用户拍板 2026-09-23)。
    成功后把 upscale 段合并写进输出同名 .meta.json。
    """
    _forbid_dispatch_layer("超分")
    up = _upscale_config()
    provider = up["provider"]
    resolution = (resolution or _upscale_default_resolution()).lower()
    width, height, aspect = _upscale_target(input_video, resolution, aspect)
    rec = {"provider": provider, "method": provider, "resolution": resolution,
           "target": f"{width}x{height}", "aspect": aspect,
           "source": Path(input_video).name if input_video else "",
           "source_task_id": source_task_id or ""}
    src_meta = _probe_video_meta(input_video) if input_video and Path(input_video).is_file() else None
    if src_meta:
        rec["source_resolution"] = f"{src_meta['width']}x{src_meta['height']}"
    try:
        if provider == "ffmpeg":
            saved = _upscale_ffmpeg(up["ffmpeg"], input_video, output, width, height)
            rec["params"] = dict(up["ffmpeg"])
        elif provider == "volcengine":
            saved, info = _upscale_volcengine(input_video, source_task_id, output, resolution)
            rec.update(info)
            rec["params"] = {"draft": True, "resolution": "1080p"}
            if _rescale_to(saved, width, height):
                rec["rescaled_to_target"] = True
        elif provider == "minimax":
            cfg = _minimax_upscale_config()
            saved = _upscale_minimax(cfg, input_video, prompt, source_task_id, output)
            rec["model"] = MINIMAX_UPSCALE_MODEL
            rec["params"] = {"resolution": "2K", "api_base": _minimax_base(cfg)}
            if _rescale_to(saved, width, height):
                rec["rescaled_to_target"] = True
        elif provider == "comfyui":
            cfg = _seedvr2_config()
            seed = seed if seed is not None else random.randint(1, 2**31)
            saved = _upscale_seedvr2(cfg, input_video, output, resolution, aspect, seed)
            rec["workflow"] = (cfg.get("rh_workflow_id") if _comfy_is_rh(cfg) else cfg.get("workflow"))
            rec["params"] = {"mode": cfg.get("mode") or "local", "seed": seed,
                             "site": cfg.get("mode") if _comfy_is_rh(cfg) else ""}
            if _rescale_to(saved, width, height):
                rec["rescaled_to_target"] = True
        elif provider == "videoagents":
            cfg = _videoagents_upscale_config()
            seed = seed if seed is not None else random.randint(1, 2**31)
            saved, info = _upscale_videoagents(cfg, input_video, output, resolution, aspect,
                                            width, height, seed)
            rec["model"] = info.get("profile") or cfg["profile_code"]
            rec["params"] = {"resolution": resolution, "seed": seed,
                             "video_token": info.get("video_token", ""),
                             "task_id": info.get("task_id", "")}
            if _rescale_to(saved, width, height):
                rec["rescaled_to_target"] = True
        else:
            raise RuntimeError(f"超分渠道无效: {provider}")
    except SystemExit:
        raise
    except Exception as e:
        raise RuntimeError(f"超分渠道 {provider} 失败(不降级;在「🎨 生成模型 → 超分」改渠道后重跑):{e}") from e
    out_meta = _probe_video_meta(saved)
    if out_meta:
        rec["output_resolution"] = f"{out_meta['width']}x{out_meta['height']}"
    rec["recorded_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    try:
        _merge_meta(saved, "upscale", rec)
    except Exception as e:
        print(f"[genmedia] upscale 段写入 meta.json 失败(不影响产出):{e}", file=sys.stderr)
    print(f"[genmedia] 超分完成:{rec['method']} → {rec.get('output_resolution') or rec['target']}",
          file=sys.stderr, flush=True)
    return saved


@_studio_track("tts")
def generate_tts(text: str, output: str, voice: str = "", speed: float | None = None,
                 instructions: str = "", character: str = "", variant: str = "",
                 project: str = "", direction: str = "", scene: str = "",
                 target_s: float | None = None, clone_from: str = "") -> str:
    """TTS 旁白/语音合成,返回保存的绝对路径。渠道/模型按 data/.videoagents/genconfig.json 的 tts 段。

    clone_from(2026-10-20):给一段音频样本 = 按它的音色零样本克隆(数字人项目「克隆声音」),忽略 voice / character /
    声纹卡 / 冻结样本;只有 clone_support() 认可的渠道能做,其余直接报错。

    direction / scene / target_s(2026-10-02,台词演法 modules/dialogue_direction.py):演法(状态 + 怎么演 + 语速 /
    音量 / 停顿)、场景与对象、目标时长。火山 Doubao-音频生成 1.0 按「导演式提示词」整套用上(时长也按目标出);
    其余渠道只能把演法当语气指令传(支持指令的才生效),场景与目标时长用不上。不传 = 原来的写法。

    输出 .mp3 为 mp3,其余扩展名为 pcm(24kHz 裸流,需自行封装)。云渠道 voice 缺省用
    配置页默认音色(openrouter=音色名 / volcengine=speaker 名 /
    minimax=voice_id / elevenlabs=voice_id)。
    ComfyUI 渠道按 character(省略时从 output 的 CHAR-ID 推断)读取项目
    voice/personality/appearance,按 modules/timbre_catalog.json 索引的远端
    ComfyUI-Index-TTS/TimbreModel 音频库自动选择参考音频(首次使用下载缓存到
    data/TimbreModel/);旁白不传 character;voice 仅保留真实本地音频文件的兼容覆盖。
    VideoAgents 仅在所选 profile 的固定映射声明 files.reference_audios 时复用同一套
    自动参考音频逻辑；纯文本/voice-ID profile 不触发选型或上传。
    instructions:openrouter 仅 OpenAI 系模型生效,volcengine 注入 context_texts
    情绪指令,minimax/elevenlabs 不支持(忽略),comfyui 参与音色自动匹配、不注入合成。
    volcengine 模型为 seed-audio-1.0 时走描述定制嗓音(角色按声纹卡声学字段、旁白按
    instructions 描述直接生成,不选音色;--voice 传 speaker 名会被忽略)。
    旁白声线(2026-09-01):项目有旁白声线卡 assets/audio/voice/narrator.json 时以卡为准
    ——同渠道用卡冻结的 tts_voice、seed-audio 用卡冻结描述+样本参考锚、ComfyUI 直接用
    冻结样本作参考音频;此后用户改 TTS 设置不影响旁白声线(渠道不一致时告警回退并提示
    重定卡)。无卡才回退渠道「默认音色」旧行为。
    """
    _forbid_dispatch_layer("TTS 语音")
    cfg = get_config("tts")
    direction = (direction or "").strip()
    if (clone_from or "").strip():
        return _tts_clone_from(cfg, text, output, clone_from.strip(), speed, instructions, direction, scene, target_s)
    seedaudio = cfg["provider"] == "volcengine" and cfg.get("model") in SEEDAUDIO_MODELS
    if direction and not seedaudio:
        # 不支持导演式提示词的渠道:演法降级成语气指令(火山 Seed-TTS 2.0、OpenAI 系生效;其余渠道照旧忽略)
        instructions = direction
    if cfg["provider"] == "videoagents":
        # 显式模型优先;否则出嗓音样本(*_voiceprint.*,且未显式给本地参考音频)走 Voice Design profile,其余走 Voice Clone
        explicit = str(cfg.get("model") or cfg.get("profile_code") or "").strip()
        voice_file = bool(voice) and any(p.is_file() for p in (
            [Path(voice)] if Path(voice).is_absolute() else [Path.cwd() / voice, ROOT / voice]))
        design_code = str(cfg.get("design") or "").strip()
        # 语音模式(2026-10-02):音色库模式不用 Voice Design,一律 Voice Clone + 本地音色库参考音频;
        # 音色设计模式下旁白还没冻结样本时也按描述直接出声
        design_mode = cfg.get("voice_mode") != "library"
        no_sample_narration = (design_mode and not character and not (voice or "").strip()
                               and _seedaudio_ref("", "", project, output) is None)
        if (not explicit and design_mode and design_code and not voice_file
                and (_is_voiceprint_sample(output) or no_sample_narration)):
            profile = _videoagents_profile("tts", design_code)
            declared = ((profile.get("token_schema") or {}).get("parameters") or {})
            desc_keys = [k for k in _VIDEOAGENTS_TTS_DESC_KEYS if k in declared]
            if desc_keys:
                desc, tone = _seedaudio_desc(voice, instructions, character, variant, project, output)
                if tone and tone != "平静自然":
                    desc = f"{desc},语气:{tone}"
                print(f"[genmedia] videoagents TTS 按 Voice Design profile {design_code} 出嗓音样本:{desc}",
                      file=sys.stderr, flush=True)
                data = _videoagents_generate("tts", {**cfg, "model": design_code, "profile_code": design_code}, {
                    "text": text, **{k: desc for k in desc_keys},
                    "speed": speed, "output_format": _output_format(output),
                }, {"reference_audios": []}, profile=profile)
                return _save(data, output)
            print(f"[genmedia] VideoAgents Voice Design profile {design_code} 未声明嗓音描述参数"
                  f"({' / '.join(_VIDEOAGENTS_TTS_DESC_KEYS)}),无法按描述出声;本次改按 Voice Clone profile 处理",
                  file=sys.stderr, flush=True)
        code = explicit or str(cfg.get("clone") or "").strip()
        if not code:
            raise RuntimeError("tts 渠道 videoagents 未选择 Voice Clone 模型(「🎨 生成模型」页 TTS › VideoAgents)")
        if not explicit:
            print(f"[genmedia] videoagents TTS 按 Voice Clone profile {code} 出声", file=sys.stderr, flush=True)
        cfg = {**cfg, "model": code, "profile_code": code}
        profile = _videoagents_profile("tts", code)
        schema = profile.get("token_schema") or {}
        _videoagents_profile_kind(profile, schema)
        file_mappings = schema.get("files") if isinstance(schema, dict) else {}
        reference_mapping = ((file_mappings or {}).get("reference_audios")
                             if isinstance(file_mappings, dict) else None)
        has_reference_audio = isinstance(reference_mapping, dict)
        requires_reference_audio = bool(has_reference_audio and (
            reference_mapping.get("required")
            or int(reference_mapping.get("min_items") or 0) > 0))
        voice_path = ""
        voice_is_local = False

        # 只有当前 profile 声明了上传文件字段时才选参考音频；纯文本/voice-ID
        # profile 保持 voice 原值，不下载 TimbreModel，也不制造无关上传。
        if has_reference_audio:
            if voice:
                raw_voice = Path(voice)
                candidates = ([raw_voice] if raw_voice.is_absolute()
                              else [Path.cwd() / raw_voice, ROOT / raw_voice])
                local_voice = next((path.resolve() for path in candidates if path.is_file()), None)
                if local_voice is not None:
                    voice_path = str(local_voice)
                    voice_is_local = True
            if not voice_path and not character and not (voice or "").strip():
                card, voiceprint = _narrator_card(project, output)
                if card and voiceprint is not None and voiceprint.is_file():
                    voice_path = str(voiceprint.resolve())
                    print(f"[genmedia] VideoAgents TTS 使用旁白声线卡冻结样本 {voiceprint.name}",
                          file=sys.stderr)
            if not voice_path and design_mode and character and not (voice or "").strip():
                # 音色设计模式的角色对白:用项目冻结的嗓音样本(Voice Design 出的 *_voiceprint),全片同一副嗓子
                frozen = _seedaudio_ref(character, variant, project, output)
                if frozen is None:
                    raise RuntimeError(f"音色设计模式:{character} 还没有嗓音样本"
                                       f"(assets/audio/voice/refs/{character}[_<形态>]_voiceprint.mp3),先出样本再合成对白")
                voice_path = str(frozen.resolve())
                print(f"[genmedia] VideoAgents TTS 使用项目嗓音样本 {frozen.name}", file=sys.stderr)
            # 音色库模式:参考音频取本地音色库——casting 登记的条目(--voice 传文件名),没登记按人物自动选。
            # 必填文件必须补齐；可选参考音频仅在用户没有明确 voice ID 时自动附加。
            library_voice = "" if (design_mode or voice_is_local) else (voice or "").strip()
            if not voice_path and (requires_reference_audio or library_voice or not (voice or "").strip()):
                try:
                    selection = _resolve_tts_reference(
                        cfg, text, output, library_voice, character, variant, project, instructions)
                    if library_voice and selection["reason"].startswith("casting"):
                        voice_is_local = True          # 本地音色库条目名不是云端 voice_id,不随请求发出
                    voice_path = selection["path"]
                    print(f"[genmedia] VideoAgents TTS 自动参考音频:"
                          f" {selection['file']} (score={selection['score']}, {selection['reason']})",
                          file=sys.stderr)
                except RuntimeError as exc:
                    if requires_reference_audio:
                        raise RuntimeError(
                            f"VideoAgents TTS profile {profile.get('profile_code')} 需要参考音频，"
                            f"但自动音色选择失败:{exc}") from exc
                    print(f"[genmedia] VideoAgents TTS 可选参考音频选择失败，按无参考提交:{exc}",
                          file=sys.stderr)
        params = schema.get("parameters") or {}
        tone_key = next((key for key in ("instruction", "instructions", "instruct") if key in params), None)
        if direction and not tone_key:
            print("[genmedia] 当前 VideoAgents 克隆模型未声明演法参数，本句仅使用冻结声线，不传演法", file=sys.stderr)
        data = _videoagents_generate("tts", cfg, {
            **({tone_key: instructions} if instructions and tone_key else {}),
            "text": text, "voice_id": "" if voice_is_local else voice,
            "speed": speed, "output_format": _output_format(output),
        }, {"reference_audios": [voice_path] if voice_path else []}, profile=profile)
        return _save(data, output)
    # 旁白(不传 character、未显式 --voice):优先按项目旁白声线卡固定声线(不随 TTS 设置变)
    if not character and not (voice or "").strip():
        card, vp = _narrator_card(project, output)
        if card:
            prov, model = cfg["provider"], (cfg.get("model") or "")
            if prov == "comfyui":
                if vp is not None:
                    voice = str(vp)   # Index-TTS 直接以冻结样本为参考音频
                    print(f"[genmedia] 旁白声线取项目旁白声线卡冻结样本 {vp.name}"
                          f"({NARRATOR_CARD_REL})", file=sys.stderr)
            elif prov == "volcengine" and model in SEEDAUDIO_MODELS:
                pass   # 描述定制:_seedaudio_desc 取卡冻结描述,_seedaudio_ref 自动挂冻结样本锚
            elif (card.get("tts_voice") or "").strip():
                card_prov = (card.get("tts_provider") or prov).strip()
                if card_prov == prov:
                    voice = card["tts_voice"].strip()
                    print(f"[genmedia] 旁白声线取旁白声线卡冻结音色 {voice}"
                          f"({NARRATOR_CARD_REL},不随渠道默认音色变)", file=sys.stderr)
                else:
                    print(f"[genmedia] 警告:旁白声线卡冻结渠道 {card_prov} 与当前生效渠道"
                          f" {prov} 不一致,冻结音色不可用——本次由宿主从音色库自动取旁白音色,旁白声线可能"
                          "漂移;请回派 09-audio/voice-generation 按新渠道重定旁白声线卡",
                          file=sys.stderr)
    fn = {"openrouter": _tts_openrouter, "volcengine": _tts_volcengine,
          "minimax": _tts_minimax, "elevenlabs": _tts_elevenlabs,
          "comfyui": _tts_comfyui}.get(cfg["provider"])
    if not fn:
        raise RuntimeError(f"TTS 不支持渠道 {cfg['provider']}"
                           "(可选 videoagents / openrouter / volcengine / minimax / elevenlabs / comfyui)")
    if cfg["provider"] == "volcengine":
        return fn(cfg, text, output, voice, speed, instructions,
                  character, variant, project, direction, scene, target_s)
    if cfg["provider"] == "comfyui":
        return fn(cfg, text, output, voice, speed, instructions,
                  character, variant, project)
    return fn(cfg, text, output, voice, speed, instructions)


# 新装默认:网页版代码作曲(2026-10-20)、桌面端 VideoAgents(2026-10-22;桌面端拉起服务时才设 VIDEOAGENTS_CLIENT_VERSION,
# 成员进程继承);与 core.DEFAULT_GENCONFIG 同口径,已保存过配置的沿用保存值
MUSIC_DEFAULT_PROVIDER = "videoagents" if os.environ.get("VIDEOAGENTS_CLIENT_VERSION", "").strip() else "code"


def _music_provider(provider: str = "") -> str:
    """显式指定的渠道,否则「生成模型」页保存的音乐渠道;没有保存过配置返回 ''(交给 get_config 报「先保存配置」)。"""
    p = (provider or "").strip().lower()
    if p:
        return engine_compat.provider_id(p)
    try:
        sec = engine_compat.migrate_generation(json.loads(CONFIG_PATH.read_text())).get("music") or {}
    except Exception:
        return ""
    return str(sec.get("provider") or MUSIC_DEFAULT_PROVIDER).strip().lower()


def _code_audio(kind: str, script: str, prompt: str, output: str, duration_s: float | None = None,
                loop: bool = False) -> str:
    """代码作曲 / 代码音效:在宿主库环境里跑 Agent 写的脚本 → 按输出扩展名转格式 → 写 .meta.json 与采样署名。"""
    if not script:
        raise RuntimeError(("音乐" if kind == "music" else "音效") + "渠道是「代码" + ("作曲" if kind == "music" else "音效")
                           + "」:需要 --script <脚本.py>(Python;按环境变量 CODE_AUDIO_OUT 写 48 kHz wav,"
                           "sys.path.insert(0, os.environ['LIB']) 后可用 core.audio.sampler / sfx;说明见 agents/workflows/codevideo.md)")
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from modules.codevideo import CodeVideoError
    from modules.codevideo import audio as code_audio
    out = Path(output) if Path(output).is_absolute() else Path.cwd() / output
    ext = out.suffix.lower()
    if ext not in (".wav", ".mp3", ".flac", ".opus"):
        raise RuntimeError(f"代码{'作曲' if kind == 'music' else '音效'}输出仅支持 .wav / .mp3 / .flac / .opus,收到 {ext or '(无)'}")
    out.parent.mkdir(parents=True, exist_ok=True)
    wav = out if ext == ".wav" else out.with_name(f".{out.stem}.code.wav")
    try:
        st = code_audio.run_script(Path(script), wav, duration=duration_s,
                                   extra_env={"CODE_AUDIO_LOOP": "1" if loop else None, "CODE_AUDIO_PROMPT": prompt},
                                   log=lambda m: print(m, file=sys.stderr))
        if wav != out:
            code_audio.convert(wav, out)
            wav.unlink(missing_ok=True)
            cred = wav.with_name(wav.name + ".credits.json")
            if cred.is_file():
                cred.replace(out.with_name(out.name + ".credits.json"))
    except CodeVideoError as e:
        raise RuntimeError(str(e)) from e
    import hashlib
    _merge_meta(str(out), kind, {
        "provider": "code", "prompt": prompt, "script": str(Path(script).resolve()),
        "script_sha256": hashlib.sha256(Path(script).read_bytes()).hexdigest(),
        "requested_duration_s": duration_s, "loop": bool(loop) if kind == "sfx" else None,
        "audio": {k: st.get(k) for k in ("duration_s", "sr", "channels", "peak_db", "rms_db")},
        "credits": st.get("credits") or {}, "license_source": "代码生成(宿主采样乐器 / 程序合成)",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S")})
    print(f"[genmedia] 代码{'作曲' if kind == 'music' else '音效'} {out.name}:{st['duration_s']}s 峰值 {st['peak_db']} dB"
          f"({st.get('seconds')}s)", file=sys.stderr, flush=True)
    return str(out)


@_studio_track("music")
def generate_music(prompt: str, output: str, duration_s: float | None = None,
                   lyrics: str = "", instrumental: bool | None = None, provider: str = "", script: str = "") -> str:
    """生成一段音乐(BGM),返回保存的绝对路径。渠道/模型按 data/.videoagents/genconfig.json 的 music 段。

    输出格式按 output 扩展名(openrouter:mp3/wav/flac/opus;elevenlabs:mp3/opus;
    minimax:mp3/wav)。
    duration_s:VideoAgents 按 profile 约束、elevenlabs 生效(music_length_ms,3–600s);comfyui 注入 DURATION 占位符
    (默认 30s);openrouter/minimax 省略或忽略=模型按 prompt 自定。
    VideoAgents 默认生成纯音乐并为必填歌词字段发送 [Instrumental]；显式 lyrics 时
    作为歌词提交并关闭 instrumental 标记。
    openrouter 时长由模型决定:Lyria 3 Pro 完整歌曲,Lyria 3 Clip 30s 片段/Loop。
    code(代码作曲,2026-10-20 新装默认):不调模型,script = Agent 写的作曲脚本,宿主在采样乐器 / 合成器环境下运行
    (modules/codevideo/audio.py run_script),脚本按环境变量 CODE_AUDIO_OUT 写 wav。
    provider 显式指定渠道(动效短片项目 music_source=code 时传 code);省略 = 「生成模型」页音乐段。
    """
    _forbid_dispatch_layer("音乐")
    if _music_provider(provider) == "code":
        return _code_audio("music", script, prompt, output, duration_s)
    if script:
        raise RuntimeError("--script 只用于代码作曲渠道(--provider code 或「生成模型」页音乐选「代码作曲」)")
    cfg = get_config("music", provider_override=provider) if provider else get_config("music")
    if cfg["provider"] == "videoagents":
        instrumental = not bool(lyrics.strip()) if instrumental is None else instrumental
        data = _videoagents_generate("music", cfg, {
            "prompt": prompt, "duration": duration_s,
            "lyrics": lyrics.strip() or ("[Instrumental]" if instrumental else ""),
            "instrumental": instrumental, "output_format": _output_format(output),
        }, {})
        return _save(data, output)
    if cfg["provider"] == "elevenlabs":
        return _music_elevenlabs(cfg, prompt, output, duration_s)
    if cfg["provider"] == "minimax":
        return _music_minimax(cfg, prompt, output, duration_s)
    if cfg["provider"] == "comfyui":
        return _music_comfyui(cfg, prompt, output, duration_s)
    if cfg["provider"] != "openrouter":
        raise RuntimeError(f"音乐生成不支持渠道 {cfg['provider']}"
                           "(可选 videoagents / openrouter / elevenlabs / minimax / comfyui)")
    if duration_s:
        print("[genmedia] openrouter 音乐渠道不支持 --duration,已忽略(时长由模型决定)",
              file=sys.stderr)
    return _music_openrouter(cfg, prompt, output)


@_studio_track("sfx")
def generate_sfx(prompt: str, output: str, duration_s: float | None = None, loop: bool = False,
                 count: int = 1, prompt_influence: float = 0.3, postprocess: bool = True,
                 provider: str = "", query: str = "", script: str = "") -> list[str]:
    """音效 / 环境床音,返回保存的绝对路径列表(count 条候选)。

    渠道看「生成模型」页音效段(新装默认 code = 代码音效,script 为 Agent 写的音效脚本;openverse = 检索现成的 CC0 /
    公有领域素材,不生成;elevenlabs / fal =
    ElevenLabs Sound Effects v2 生成),provider 可显式指定。query 是 Openverse 检索关键词(省略则从 prompt 提取)。
    输出格式按 output 扩展名(.wav/.mp3/.flac/.opus)。loop=True 出可无缝循环的床音;
    否则裁掉首尾静音并把峰值归一到 -3 dBFS。每条产物同名 .meta.json 的 sfx 段记来源、提示词与实测数据。"""
    _forbid_dispatch_layer("音效")
    prompt = (prompt or "").strip()
    if not prompt:
        raise RuntimeError("音效需要 --prompt(英文声音描述)")
    ext = Path(output).suffix.lower()
    if ext not in SFX_FORMATS:
        raise RuntimeError(f"音效输出仅支持 {' / '.join(SFX_FORMATS)} 扩展名,收到 {ext or '(无)'}")
    if not 1 <= int(count) <= SFX_MAX_COUNT:
        raise RuntimeError(f"--count 须在 1–{SFX_MAX_COUNT} 之间")
    if not 0 <= float(prompt_influence) <= 1:
        raise RuntimeError("--prompt-influence 须在 0–1 之间")
    cfg = _sfx_config(provider)
    hi = SFX_MAX_DURATION[cfg["provider"]]
    if duration_s is not None and not SFX_MIN_DURATION <= float(duration_s) <= hi:
        raise RuntimeError(f"--duration 须在 {SFX_MIN_DURATION}–{hi:g} 秒之间(渠道 {cfg['provider']})")
    if cfg["provider"] == "code":
        if int(count) != 1:
            raise RuntimeError("代码音效一次出一条(--count 1);要几个版本就改脚本参数多跑几次")
        return [_code_audio("sfx", script, prompt, output, duration_s, loop)]
    if script:
        raise RuntimeError("--script 只用于代码音效渠道(--provider code 或「生成模型」页音效选「代码音效」)")
    if cfg["provider"] == "fal" and len(prompt) > SFX_FAL_MAX_PROMPT:
        raise RuntimeError(f"Fal 音效描述上限 {SFX_FAL_MAX_PROMPT} 字符,当前 {len(prompt)}")
    if cfg["provider"] == "openverse":
        _sfx_ffmpeg(["-version"], "自检")     # 素材格式各异、循环段要重编码,一律要 ffmpeg
        return _sfx_openverse(cfg, prompt, query, output, duration_s, loop, int(count), postprocess)
    needs_ffmpeg = ext != ".mp3" or (postprocess and not loop)
    if needs_ffmpeg:
        _sfx_ffmpeg(["-version"], "自检")     # 先确认 ffmpeg 可用,再发计费请求
    fetch = _sfx_fetch_elevenlabs if cfg["provider"] == "elevenlabs" else _sfx_fetch_fal
    source = ("ElevenLabs Sound Effects v2(AI 生成)· " +
              ("ElevenLabs 直连" if cfg["provider"] == "elevenlabs" else f"Fal 托管 {cfg['model']}"))
    saved = []
    for out in _sfx_outputs(output, int(count)):
        p = Path(out) if Path(out).is_absolute() else Path.cwd() / out
        p.parent.mkdir(parents=True, exist_ok=True)
        data = fetch(cfg, prompt, duration_s, loop, float(prompt_influence), str(p))
        src = p.with_name(f".{p.name}.src.mp3")
        src.write_bytes(data)
        try:
            analysis = _sfx_finish(str(src), str(p), loop, postprocess)
        finally:
            src.unlink(missing_ok=True)
        after = analysis["after"]
        _merge_meta(str(p), "sfx", {
            "provider": cfg["provider"], "model": cfg["model"], "license_source": source,
            "prompt": prompt, "loop": bool(loop), "requested_duration_s": duration_s,
            "prompt_influence": float(prompt_influence),
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "audio": analysis})
        print(f"[genmedia] 音效 {p.name}:{after['duration_s']}s 峰值 {after['peak_db']} dB"
              + (f",裁掉首 {analysis['trimmed_s']['leading']}s / 尾 {analysis['trimmed_s']['trailing']}s"
                 if analysis.get("postprocessed") else "(未做后处理)"),
              file=sys.stderr, flush=True)
        saved.append(str(p))
    return saved


# ---------------- CLI ----------------

def _check_id_digits(*paths):
    """grpsh_id_3digits 前置机检:输出路径里的组/镜编号必须三位零填充
    (grp001/sh001,与 shot_list 的 group_id/shot_id 逐字符一致,WORKFLOW.md §7A)。
    模型写盘时位数偶发漂移(grp01.mp4 对 group_id=grp001),webui 预览与后续机检
    全部对不上号,提交前拦下并给出正名。
    预留插入位制项目(settings.json#numbering.step=10,modules/id_scheme.py)编号四位
    (grp0010/sh0010),同一机检按四位核。"""
    from modules import id_scheme
    for path in paths:
        if not path:
            continue
        p = Path(path)
        base = id_scheme.project_dir_of(p)
        spaced = bool(base) and id_scheme.project_step(base) == id_scheme.STEP_SPACED
        for part in (*p.parent.parts, p.stem):
            m = re.match(r"^(grp|sh)(\d+)", part)
            if not m:
                continue
            if spaced:
                if len(m.group(2)) != 4 and int(m.group(2)) < 10000:
                    raise RuntimeError(
                        f"输出路径段 {part!r} 编号位数不合规(grpsh_id_3digits):"
                        f" 本项目为预留插入位编号制,grp/sh 编号固定四位零填充(首次编号 {m.group(1)}0010、"
                        f"{m.group(1)}0020…;插入组/镜请用相邻编号 +1,如 {m.group(1)}0010 后插 {m.group(1)}0011,"
                        f"不支持子组号),须与 shot_list 的 group_id/shot_id 逐字符一致(完整路径 {path})")
            elif len(m.group(2)) > 3 and int(m.group(2)) < 1000:
                # #86:逐一制存量项目里的四位号多半是拆组插入拼出的「原组号+序号」(grp0052 = grp005 后插第 2 个),
                # 补零式正名(grp052)会把它误导成第 52 组,不给
                raise RuntimeError(
                    f"输出路径段 {part!r} 编号位数不合规(grpsh_id_3digits):"
                    f" 本项目为逐一编号制,grp/sh 编号固定三位零填充,不支持子组号/四位号。"
                    f"插入组请用相邻组号 +1(预留插入位制);逐一编号的存量项目无插入位,请取末尾空号"
                    f"(本集现有最大编号 +1)作新号,并与 shot_list 的 group_id/shot_id 逐字符一致(完整路径 {path})")
            elif len(m.group(2)) != 3 and int(m.group(2)) < 1000:
                fixed = f"{m.group(1)}{int(m.group(2)):03d}{part[m.end():]}"
                raise RuntimeError(
                    f"输出路径段 {part!r} 编号位数不合规(grpsh_id_3digits):"
                    f" grp/sh 编号固定三位零填充,应为 {fixed!r}(完整路径 {path})")


def _check_video_prompt_signed(output):
    """video_prompt_signed 前置机检(H3V,workflow.yaml g7p,2026-10-05):组视频输出路径
    (…/assets/clips/<ep>/grpNNN*.mp4)所属的集,DAG 里有「视频提示词确认」闸门且用户还没签字 = 拒单。
    DAG 里没有该闸门的集(改版前已展开的存量集)不拦;过场素材等其它输出路径不在此列。"""
    from modules import prompt_gate
    target = prompt_gate.clip_target(output)
    if not target:
        return
    base, ep, _ = target
    blocked = prompt_gate.video_blocked(base, ep)
    if blocked:
        raise RuntimeError(
            f"本集视频提示词还没有签字(video_prompt_signed):{ep} 的人工闸门 {blocked} 未放行,"
            f"签字前不得生成组视频。用户在「分镜预览」页审看本集各组视频提示词并签字"
            f"「{prompt_gate.CHECKPOINT}」后再提交;本单原样上报总制片,不要改输出路径绕过。(输出 {output})")


def _cmd_info(args):
    group = getattr(args, "group", "") or ""
    for kind in ("image", "video", "music", "tts"):
        if kind == "music" and _music_provider() == "code":
            print(f"{'music':5s} → {'code':10s} 代码作曲(Agent 写作曲脚本,genmedia music --script;不调模型)")
            continue
        try:
            cfg = get_config(kind)
            if kind == "video" and group:
                cfg = apply_group_video_override(cfg, group)
            if kind in ("image", "video"):
                cfg = apply_nsfw_route(kind, cfg, group)
            desc = f"model={cfg['model']}" if cfg["provider"] != "comfyui" \
                else _comfy_desc(cfg)
            if cfg.get("_nsfw_route"):
                desc += f"  🔞 NSFW 路由({cfg['_nsfw_route']})"
            if kind == "video" and cfg["provider"] == "videoagents":
                desc += f"  max_total_files={VIDEOAGENTS_FILE_LIMIT} (含首尾帧、图像、音频和视频)"
            if cfg["provider"] == "videoagents" and not cfg.get("model"):
                sides = {"image": ("t2i", "i2i"), "tts": ("design", "clone")}.get(kind)
                if sides:   # 两个 profile 按用途自动选,没有单一模型 id
                    desc = " ".join(f"{side}={cfg.get(side) or '—'}" for side in sides)
            if kind == "tts":
                if cfg["provider"] == "volcengine" and cfg.get("model") in SEEDAUDIO_MODELS:
                    # 火山音色设计两格可选不同模型:model= 是对白 / 旁白用的 Voice Clone 格,出嗓音样本另列
                    design_model = voice_library.seedaudio_model(cfg, "design")
                    if design_model != cfg["model"]:
                        desc += f"  出嗓音样本={design_model}"
                desc += "  模式=" + ("音色设计" if cfg.get("voice_mode") == "design" else
                                    "音色库(本地)" if cfg.get("voice_library") == "local" else "音色库")
            if cfg.get("_group_override"):
                g = get_config("video")
                desc += f"  (组 {group} {cfg.get('_override_scope') or '组级'}覆盖;全局 {g['provider']} model={g['model']})"
            print(f"{kind:5s} → {cfg['provider']:10s} {desc}")
        except RuntimeError as e:
            print(f"{kind:5s} → ⚠ {e}")
    try:
        cfg = _sfx_config()
        desc = (f"检索现成素材(不生成) 许可={cfg['license']} 来源={cfg['source']}"
                if cfg["provider"] == "openverse" else
                "代码音效(Agent 写音效脚本,genmedia sfx --script;不调模型)" if cfg["provider"] == "code"
                else f"model={cfg['model']}")
        print(f"{'sfx':5s} → {cfg['provider']:10s} {desc}")
    except RuntimeError as e:
        print(f"{'sfx':5s} → ⚠ {e}")
    try:
        from modules import model3d
        cfg = model3d.resolve(json.loads(CONFIG_PATH.read_text()), zh=True)
        print(f"{'3d':5s} → {cfg['provider']:10s} model={cfg['model']}")
    except (RuntimeError, OSError, ValueError) as e:
        print(f"{'3d':5s} → ⚠ {e}")


def _cmd_model3d(args):
    """图生 3D(2026-11-25):参考图 → GLB。渠道 / 模型按「生成模型」页 3D 模型段,--provider / --model 本次改用;
    多视图 = 正面(必填)+ 左 / 后 / 右(选填),所选模型收不下的视角如实写进日志(modules/model3d.py)。
    成功时 stdout 打「已生成: <路径>」与一行 MODEL3D_META <JSON>(实际渠道 / 模型 / 端点 / 视角 / 说明)。"""
    from modules import model3d
    if not CONFIG_PATH.is_file():
        raise RuntimeError(f"未找到生成模型配置 {CONFIG_PATH};先在 Web 控制台「🎨 生成模型」页保存配置")
    if Path(args.output).suffix.lower() != ".glb":
        raise RuntimeError("--output 须是 .glb 文件")
    views = {v: getattr(args, v) for v in model3d.VIEWS if getattr(args, v)}
    meta = model3d.generate(json.loads(CONFIG_PATH.read_text()), views, args.output,
                            provider=args.provider, model=args.model, texture=args.texture)
    print(f"已生成: {Path(args.output).resolve()}")
    print(model3d.META_PREFIX + json.dumps(meta, ensure_ascii=False), flush=True)


def _cmd_image(args):
    _check_id_digits(args.output)
    # --provider/--model:本次出图改走指定渠道/模型(不改全局设置;见 get_config)
    if getattr(args, "provider", ""):
        os.environ["VIDEOAGENTS_IMAGE_PROVIDER"] = args.provider
    if getattr(args, "model", ""):
        os.environ["VIDEOAGENTS_IMAGE_MODEL"] = args.model
    # 没显式指定时,按输出目录类别(assets/concepts/<scenes|characters|creatures|props>/)套用预览页选的模型;
    # CLI 进程一次只出一类图,整个进程内生效即可
    _pref_ctx = image_pref_env(args.output)
    _pref_ctx.__enter__()
    if args.dry_run:
        cfg = apply_nsfw_route("image", get_config("image"), _group_from_output(args.output))
        desc = _comfy_desc(cfg) if cfg["provider"] == "comfyui" \
            else f"model={cfg.get('model') or '-'}"
        line = f"[dry-run] image via {cfg['provider']} {desc}" + (f" 🔞NSFW({cfg['_nsfw_route']})" if cfg.get("_nsfw_route") else "") + f" → {args.output}"
        if cfg["provider"] == "fal":
            # 走真实构造逻辑校验(家族/端点/参考图上限/尺寸映射),不发请求、不内联文件
            if args.size:
                w, h = (int(x) for x in args.size.lower().split("x"))
            else:
                w, h = ASPECT_SIZES.get(args.aspect or "16:9", ASPECT_SIZES["16:9"])
            endpoint, body = _fal_image_body(dict(cfg, api_key="dry"), args.prompt, args.negative,
                                             args.ref, w, h, args.seed, args.output,
                                             to_url=lambda p: f"file://{p}")
            fields = {k: v for k, v in body.items() if k != "prompt"}
            line += (f"\n[dry-run] endpoint={FAL_QUEUE_BASE}/{endpoint}"
                     f"\n[dry-run] fields={json.dumps(fields, ensure_ascii=False)[:600]}")
        print(line)
        return
    outs = []
    for i in range(args.n):
        out = args.output if args.n == 1 else \
            str(Path(args.output).with_stem(f"{Path(args.output).stem}_{i+1:02d}"))
        seed = args.seed if (args.seed is not None and args.n == 1) else None
        outs.append(generate_image(args.prompt, out, args.negative, args.ref,
                                   args.aspect, args.size, seed))
        print(f"已生成: {outs[-1]}")


def _cmd_video(args):
    _check_id_digits(args.output, args.return_last_frame)
    gen_audio = {"on": True, "off": False, "": None}[args.generate_audio]
    group = args.group or _group_from_output(args.output)
    if not args.dry_run:
        _check_video_prompt_signed(args.output)
    if args.dry_run:
        cfg = apply_nsfw_route("video", apply_group_video_override(get_config("video"), group), group)
        from modules.continuity_refs import validate_request
        if cfg["provider"] == "videoagents":
            _check_videoagents_files(args.ref, args.audio_ref, args.ref_video, [args.first_frame, args.last_frame])
        validate_request(args.output, args.prompt, args.ref, args.ref_video, cfg, args.first_frame, args.last_frame)
        resolution = _resolution_gate(args.resolution)
        desc = _comfy_desc(cfg) if cfg["provider"] == "comfyui" \
            else f"model={cfg.get('model') or '-'}" + (f" (组级覆盖 {group})" if cfg.get("_group_override") else "")
        line = f"[dry-run] video via {cfg['provider']} {desc}" + (f" 🔞NSFW({cfg['_nsfw_route']})" if cfg.get("_nsfw_route") else "") + f" → {args.output}"
        if cfg["provider"] in ("volcengine", "byteplus"):
            # 走真实构造逻辑校验参数组合(互斥/上限/时长),但不发请求、不内联文件
            draft = _draft_mode_active(cfg, resolution)
            body = _ark_video_body(dict(cfg, api_key="dry"), args.prompt,
                                   args.first_frame, args.last_frame,
                                   args.duration, resolution, args.aspect, args.seed,
                                   args.ref, args.audio_ref,
                                   gen_audio, bool(args.return_last_frame),
                                   video_refs=args.ref_video,
                                   to_url=lambda p: f"file://{p}", draft=draft)
            roles = [c.get("role") for c in body["content"] if c["type"] != "text"]
            line += (f"\n[dry-run] text={body['content'][0]['text'][:200]}"
                     f"\n[dry-run] roles={roles}"
                     f" generate_audio={body.get('generate_audio')}"
                     f" return_last_frame={body.get('return_last_frame')}"
                     f" draft={body.get('draft', False)} body_resolution={body.get('resolution', '-')}")
        elif cfg["provider"] == "fal":
            # 同样走真实构造逻辑校验(家族/任务段/上限/时长),不发请求、不内联文件
            endpoint, body = _fal_video_body(dict(cfg, api_key="dry"), args.prompt,
                                             args.first_frame, args.last_frame,
                                             args.duration, resolution, args.aspect, args.seed,
                                             args.ref, args.audio_ref, gen_audio,
                                             video_refs=args.ref_video,
                                             to_url=lambda p: f"file://{p}",
                                             video_to_url=lambda p: f"file://{p}")
            fields = {k: v for k, v in body.items() if k != "prompt"}
            line += (f"\n[dry-run] endpoint={FAL_QUEUE_BASE}/{endpoint}"
                     f"\n[dry-run] fields={json.dumps(fields, ensure_ascii=False)[:600]}")
        elif cfg["provider"] == "openrouter":
            body = _openrouter_video_body(dict(cfg, api_key="dry"), args.prompt,
                                          args.first_frame, args.last_frame,
                                          args.duration, resolution, args.aspect, args.seed,
                                          args.ref, args.audio_ref, gen_audio,
                                          video_refs=args.ref_video,
                                          to_url=lambda p: f"file://{p}",
                                          video_to_url=lambda p: f"file://{p}")
            fields = {k: v for k, v in body.items() if k != "prompt"}
            line += f"\n[dry-run] fields={json.dumps(fields, ensure_ascii=False)[:800]}"
        print(line)
        return
    out = generate_video(args.prompt, args.output, args.first_frame, args.last_frame,
                         args.duration, args.resolution, args.aspect, args.seed,
                         args.ref, args.audio_ref, gen_audio, args.return_last_frame,
                         video_refs=args.ref_video, ref_image_size=args.ref_image_size,
                         group=group)
    print(f"已生成: {out}")


def _cmd_reclaim(args):
    _check_id_digits(args.output, args.return_last_frame)
    out = reclaim_video(args.task_id, args.output, args.return_last_frame, runninghub=args.runninghub)
    print(f"已恢复: {out}")


def _cmd_upscale(args):
    _check_id_digits(args.output)
    if args.dry_run:
        up = _upscale_config()
        provider = up["provider"]
        resolution = (args.resolution or _upscale_default_resolution()).lower()
        width, height, aspect = _upscale_target(args.input, resolution, args.aspect)
        head = f"[dry-run] upscale via {provider} target={width}x{height}({resolution} {aspect})"
        if provider == "ffmpeg":
            ff = up["ffmpeg"]
            if not args.input or not Path(args.input).is_file():
                raise RuntimeError(f"源视频不存在: {args.input or '(未传 --input)'}")
            in_place = Path(args.output).is_file() and os.path.samefile(args.input, args.output)
            print(f"{head} flags={ff['filter']} crf={ff['crf']} preset={ff['preset']} → {args.output}"
                  + ("(原位覆盖:先写同目录临时文件,成功后替换)" if in_place else ""))
            return
        if provider == "volcengine":
            if (resolution or "").lower() not in DRAFT_FINAL_RESOLUTIONS:
                raise RuntimeError(f"样片模式出原片仅支持 1080p / 4k,当前成片档 {resolution}")
            draft = _volc_draft_task(args.input, args.source_task_id)
            cfg = _ark_key_for(draft.get("provider") or "volcengine")
            print(f"{head} draft_task={draft['id']} model={draft.get('model') or cfg.get('model')}"
                  f" expires_at={draft.get('expires_at') or '?'} → {args.output}")
            return
        if provider == "minimax":
            cfg = _minimax_upscale_config()
            if args.input and not args.source_task_id:
                _minimax_upscale_precheck(args.input)
                print(f"[dry-run] 源视频 {args.input} 通过 Regenerate-2K 输入规格预检")
            print(f"{head} model={MINIMAX_UPSCALE_MODEL} resolution=2K(→缩到 {width}x{height})"
                  f" api_base={_minimax_base(cfg)} → {args.output}")
            return
        if provider == "videoagents":
            cfg = _videoagents_upscale_config()
            if not args.input or not Path(args.input).is_file():
                raise RuntimeError(f"源视频不存在: {args.input or '(未传 --input)'}")
            # 只核对登录态与 profile 存在(拉目录不上传、不建任务)
            profile = _videoagents_profile("upscale", cfg["profile_code"])
            files = (profile.get("token_schema") or {}).get("files") or {}
            token = next((t for t in _VIDEOAGENTS_UPSCALE_VIDEO_TOKENS if t in files), "(未声明)")
            print(f"{head} videoagents profile={profile.get('profile_code')} video_token={token}"
                  f" seed={args.seed if args.seed is not None else '(random)'} → {args.output}")
            return
        cfg = _seedvr2_config()
        if _comfy_is_rh(cfg):
            # 只读校验云端工作流可直绑(不上传、不建任务)
            wf = json.loads(_rh_workflow_text(cfg))
            summary = _apply_rh_upscale_bindings(wf, "<uploaded>", width, height, args.seed)
            print(f"{head} runninghub workflow={cfg.get('rh_workflow_id')} site={cfg.get('mode')}"
                  f" bound={summary.get('target')} seed={args.seed if args.seed is not None else '(random)'}"
                  f" → {args.output}")
            return
        print(f"{head} workflow={cfg.get('workflow')} mode={cfg.get('mode') or 'local'}"
              f" seed={args.seed if args.seed is not None else '(random)'} → {args.output}")
        return
    out = generate_upscale(args.input, args.output, args.prompt, args.source_task_id,
                            args.resolution, args.aspect, args.seed)
    print(f"已生成: {out}")


def _cmd_music(args):
    if args.dry_run and _music_provider(args.provider) == "code":
        print(f"[dry-run] music via code(代码作曲)script={args.script or '(缺 --script)'} duration={args.duration or 'auto'}"
              f" → {args.output}")
        return
    if args.dry_run:
        cfg = get_config("music", provider_override=args.provider) if args.provider else get_config("music")
        desc = _comfy_desc(cfg) if cfg["provider"] == "comfyui" \
            else f"model={cfg.get('model') or '-'}"
        print(f"[dry-run] music via {cfg['provider']} {desc}"
              f" format={MUSIC_FORMATS.get(Path(args.output).suffix.lower(), 'mp3')} → {args.output}")
        return
    out = generate_music(args.prompt, args.output, args.duration, args.lyrics,
                         not bool(args.lyrics.strip()), provider=args.provider, script=args.script)
    if _music_provider(args.provider) != "code":
        # 模型生成的曲子补一份来源记录(2026-10-20,动效短片 music-fit 据此写 cue sheet 的 license 与 CREDITS)
        try:
            cfg = get_config("music", provider_override=args.provider) if args.provider else get_config("music")
            _merge_meta(out, "music", {"provider": cfg.get("provider"), "model": cfg.get("model") or cfg.get("profile_code") or "",
                                       "prompt": args.prompt, "requested_duration_s": args.duration,
                                       "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S")})
        except Exception:  # noqa: BLE001 — 记录失败不影响已生成的音乐
            pass
    print(f"已生成: {out}")


def _cmd_sfx(args):
    _check_id_digits(args.output)
    if args.dry_run:
        cfg = _sfx_config(args.provider)
        outs = _sfx_outputs(args.output, args.count)
        if cfg["provider"] == "code":
            print(f"[dry-run] sfx via code(代码音效)script={args.script or '(缺 --script)'}"
                  f" loop={'on' if args.loop else 'off'} duration={args.duration or 'auto'} → {args.output}")
            return
        if cfg["provider"] == "openverse":
            from modules import openverse
            ladder = openverse.query_ladder(args.query, args.prompt)
            print(f"[dry-run] sfx via openverse license={cfg['license']} source={cfg['source']}"
                  f" auth={'client' if cfg['client_id'] else 'anonymous'}"
                  f" queries={' | '.join(ladder) or '(无关键词)'}"
                  f" loop={'on' if args.loop else 'off'} duration={args.duration or 'auto'} → {', '.join(outs)}")
            return
        print(f"[dry-run] sfx via {cfg['provider']} model={cfg['model']}"
              f" loop={'on' if args.loop else 'off'} duration={args.duration or 'auto'}"
              f" postprocess={'off' if (args.loop or args.no_postprocess) else 'on'} → {', '.join(outs)}")
        return
    for out in generate_sfx(args.prompt, args.output, args.duration, args.loop, args.count,
                            args.prompt_influence, not args.no_postprocess, args.provider, args.query, args.script):
        print(f"已生成: {out}")


def _cmd_upload(args):
    """上传本地文件到对象存储,stdout 只打印预签名 URL(供 core/脚本捕获)。"""
    print(_storage_upload_url(args.input))


def _cmd_voices(args):
    """音色库候选(音色库模式):按人物声纹卡给当前 TTS 渠道的音色打分排序,stdout 输出 JSON。
    配音工位据此选音色、登记 casting.json 再合成;音色设计模式下只返回说明(不选音色)。"""
    raw = voice_library.load_tts_config()
    st = voice_library.tts_settings(raw)
    if args.add:
        if st["provider"] != "elevenlabs":
            raise RuntimeError("--add 只用于 ElevenLabs(把公共音色库的音色加入账号)")
        if not args.owner:
            raise RuntimeError("--add 需要同时给 --owner <public_owner_id>(见 --scope library 的搜索结果)")
        print(json.dumps(voice_library.elevenlabs_add(st["pc"], args.add, args.owner, args.name),
                         ensure_ascii=False, indent=1))
        return
    if args.scope == "library":
        if st["provider"] != "elevenlabs":
            raise RuntimeError("--scope library 只用于 ElevenLabs 公共音色库;其余渠道的音色库就是默认列表")
        found = voice_library.elevenlabs_search_library(st["pc"], args.search, args.top)
        print(json.dumps({"provider": "elevenlabs", "scope": "library", "total": len(found), "candidates": found,
                          "note": "公共音色库的音色须先 --add <voice_id> --owner <public_owner_id> 加入账号(占账号音色位)才能合成"},
                         ensure_ascii=False, indent=1))
        return
    out = voice_library.recommend(args.character, args.variant, args.project, "", args.text, args.search,
                                  args.top, args.refresh, raw, args.lang)
    if out.get("stale"):
        print(f"[genmedia] 音色库拉取失败,用的是本机旧缓存:{out['stale']}", file=sys.stderr)
    print(json.dumps(out, ensure_ascii=False, indent=1))


def _cmd_tts(args):
    if args.dry_run and args.clone_from:
        cfg = get_config("tts")
        ok, why = clone_support(cfg)
        print(f"[dry-run] tts clone via {cfg['provider']}:{why}"
              f" sample={_clone_sample_path(args.clone_from).name} → {args.output}" + ("" if ok else " (不支持)"))
        if not ok:
            raise SystemExit(2)
        return
    if args.dry_run:
        cfg = _seedaudio_cfg(get_config("tts"), args.output)   # 火山音色设计:出样本回显 Voice Design 格的模型
        voice = args.voice
        if not voice and cfg.get("voice_library") == "provider":
            # 没给音色:与正式合成同一口径(存量默认音色 → 音色库里自动取旁白型音色)
            voice = voice_library.default_voice(cfg["provider"], cfg, cfg.get("model") or "", args.text) \
                or "(未取到音色)"
        # 旁白声线卡(narrator.json)在 dry-run 同样生效,预览与正式合成一致
        card, card_vp = ({}, None)
        if not args.character and not (args.voice or "").strip():
            card, card_vp = _narrator_card(args.project, args.output)
            if card and (card.get("tts_voice") or "").strip() and \
                    (card.get("tts_provider") or cfg["provider"]) == cfg["provider"]:
                voice = f"narrator-card:{card['tts_voice'].strip()}"
        if cfg["provider"] == "comfyui":
            if card_vp is not None:
                voice = f"narrator-card:{card_vp.name}(冻结样本参考)"
            else:
                selected = _resolve_tts_reference(
                    cfg, args.text, args.output, args.voice, args.character,
                    args.variant, args.project, args.instructions)
                voice = f"auto:{selected['file']} ({selected['reason']})"
        elif cfg["provider"] == "volcengine" and cfg.get("model") in SEEDAUDIO_MODELS and args.direction.strip():
            name, brief = _seedaudio_char_brief(args.character, args.variant, args.project, args.output)
            ref = _seedaudio_ref(args.character, args.variant, args.project, args.output)
            print("[dry-run] 导演式提示词:\n" + _seedaudio_direct_prompt(
                args.text, args.direction.strip(), args.scene.strip(), args.target_duration, name, brief, ref is not None))
            voice = f"direct:{name}({brief});参考锚:{ref.name if ref is not None else '无'}"
        elif cfg["provider"] == "volcengine" and cfg.get("model") in SEEDAUDIO_MODELS:
            desc, tone = _seedaudio_desc(args.voice, args.instructions, args.character,
                                         args.variant, args.project, args.output)
            ref = _seedaudio_ref(args.character, args.variant, args.project, args.output)
            voice = (f"desc:{desc} (语气:{tone};"
                     f"参考锚:{ref.name if ref is not None else '无,纯描述'})")
        desc = _comfy_desc(cfg) if cfg["provider"] == "comfyui" \
            else f"model={cfg.get('model') or '-'}"
        print(f"[dry-run] tts via {cfg['provider']} {desc}"
              f" voice={voice}"
              f" format={'mp3' if Path(args.output).suffix.lower()=='.mp3' else 'pcm'} → {args.output}")
        return
    out = generate_tts(args.text, args.output, args.voice, args.speed, args.instructions,
                       args.character, args.variant, args.project,
                       args.direction, args.scene, args.target_duration, args.clone_from)
    print(f"已生成: {out}")


def _prompt_options(parser):
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--prompt")
    source.add_argument("--prompt-file", help="从 UTF-8 文本文件读取提示词，保留正文换行")


def main():
    ap = argparse.ArgumentParser(description="统一图像/视频/音乐生成(渠道按 data/.videoagents/genconfig.json)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    pi = sub.add_parser("info", help="查看当前生效渠道与模型")
    pi.add_argument("--group", default="",
                    help="组号 epNN/grpNNN:同时显示该组的组级视频模型覆盖(分镜预览「🎛 模型」)")

    pi = sub.add_parser("image", help="生成图像")
    _prompt_options(pi)
    pi.add_argument("--output", required=True,
                    help="输出路径(契约名 *.png;内容按渠道返回的编码原样保存,可能是 JPEG 字节,以文件头为准,不转码)")
    pi.add_argument("--negative", default="")
    pi.add_argument("--aspect", default="", help="画幅,如 16:9(与 --size 二选一)")
    pi.add_argument("--size", default="", help="精确尺寸,如 1280x720")
    pi.add_argument("--ref", nargs="+", action="extend", default=None,
                    help="参考图路径(可多张;重复给出时累积)")
    pi.add_argument("--n", type=int, default=1, help="候选张数(>1 时文件名加 _01.. 后缀)")
    pi.add_argument("--seed", type=int, default=None)
    pi.add_argument("--provider", default="",
                    help="本次改用指定图像渠道(须已在「生成模型」页配置 Key;默认全局生效渠道)")
    pi.add_argument("--model", default="",
                    help="本次改用指定图像模型 id(默认该渠道在「生成模型」页选定的模型)")
    pi.add_argument("--dry-run", action="store_true")

    pv = sub.add_parser("video", help="生成视频")
    _prompt_options(pv)
    pv.add_argument("--output", required=True, help="输出 mp4 路径")
    pv.add_argument("--first-frame", default="", help="首帧图路径(图生视频)")
    pv.add_argument("--last-frame", default="", help="尾帧图路径")
    pv.add_argument("--duration", type=float, default=None,
                    help="时长(秒);Seedance 2.0 为 [4,15] 整数或 -1(模型自定),"
                         "Seedance 2.5 为 [4,30] 整数或 -1(单段最长 30s 直出)")
    pv.add_argument("--resolution", default="", help="如 720p / 1080p")
    pv.add_argument("--aspect", default="", help="画幅,如 16:9")
    pv.add_argument("--seed", type=int, default=None)
    pv.add_argument("--ref-video", nargs="+", action="extend", default=None,
                    help="参考视频路径(2.0 ≤3 个/总时长≤15s,2.5 ≤10 个/总时长≤30s;"
                         "V2V 编辑/延长,Seedance 2.x 专用,"
                         "prompt 用「视频n」序号引用;与首尾帧互斥)")
    pv.add_argument("--ref", nargs="+", action="extend", default=None,
                    help="参考图路径(可多张,2.0 ≤9 / 2.5 ≤30;"
                         "多模态参考/多镜头组模式,与首尾帧互斥)")
    pv.add_argument("--audio-ref", nargs="+", action="extend", default=None,
                    help="参考音频路径(2.0 ≤3 段/总时长≤15s,2.5 ≤10 段/总时长≤30s;"
                         "如角色 TTS 音色样本)")
    pv.add_argument("--generate-audio", choices=["on", "off", ""], default="",
                    help="原生音频开关(Seedance 2.x;缺省沿用模型默认 on)")
    pv.add_argument("--ref-image-size", choices=["match", "max"], default="",
                    help="参考图尺寸策略(仅 MiniMax-H3 Ref2VA):默认 match 压到与输出"
                         "同像素面积;max 短边 ≤2048 不压缩,身份保真更好但更慢更贵")
    pv.add_argument("--return-last-frame", default="",
                    help="尾帧 PNG 落盘路径(用于组间续接锚)")
    pv.add_argument("--group", default="",
                    help="组号 epNN/grpNNN:按该组的组级视频模型覆盖生成(渠道不变);"
                         "缺省从 --output 路径 …/epNN/grpNNN.mp4 自动推断")
    pv.add_argument("--dry-run", action="store_true")

    pr = sub.add_parser("reclaim", help="恢复 VideoAgents/方舟/Fal 侧已建成的视频任务:"
                                        "仅查询+下载，不重新提交不重复计费")
    pr.add_argument("--runninghub", action="store_true", help="只查询当前 ComfyUI RunningHub 站点的已有视频任务")
    pr.add_argument("--task-id", default="",
                    help="VideoAgents UUID 或方舟 cgt-… ID(见「任务已创建」日志);"
                         "Fal 任务可省略,按 --output 找在途任务记录")
    pr.add_argument("--output", required=True, help="输出 mp4 路径")
    pr.add_argument("--return-last-frame", default="",
                    help="尾帧 PNG 落盘路径(原提交带 --return-last-frame 时才有产物)")

    pu = sub.add_parser("upscale", help="视频超分(渠道按「生成模型」页超分段:ffmpeg / 火山样片模式 / MiniMax / ComfyUI)")
    pu.add_argument("--input", default="",
                    help="源视频路径(ffmpeg/comfyui 必传;volcengine 读其同名 meta.json 的 draft_task;MiniMax 须为 H3 768P 直出规格)")
    pu.add_argument("--output", required=True, help="输出 mp4 路径")
    pu.add_argument("--prompt", default="",
                    help="MiniMax base_video 模式所需的原始 video_prompt;其他渠道忽略")
    pu.add_argument("--source-task-id", default="",
                    help="volcengine:Draft 任务 ID(缺省读源 clip meta);MiniMax:7 天内 succeeded 的任务 id(与 --input 互斥)")
    pu.add_argument("--resolution", default="", help="目标档位,缺省项目成片档(360p/480p/720p/1080p/2k/4k)")
    pu.add_argument("--aspect", default="", help="目标画幅,如 16:9;缺省跟随源视频实测宽高")
    pu.add_argument("--seed", type=int, default=None, help="ComfyUI SeedVR2 随机种子")
    pu.add_argument("--dry-run", action="store_true")

    pt = sub.add_parser("tts", help="TTS 旁白/语音合成")
    pt.add_argument("--text", required=True, help="要合成的文本(旁白/台词)")
    pt.add_argument("--output", required=True, help="输出音频路径(.mp3;其他扩展名为 pcm 裸流)")
    pt.add_argument("--character", default="",
                    help="角色 ID(如 CHAR-0001);省略时从输出文件名推断,旁白留空")
    pt.add_argument("--variant", default="", help="年龄/形态版本(如 child;可选)")
    pt.add_argument("--project", default=(os.environ.get("VIDEOAGENTS_PROJECT")
                                           or os.environ.get("WEBUI_PROJECT", "")),
                    help="项目名或项目目录;Agent 环境通常自动注入")
    pt.add_argument("--voice", default="",
                    help="音色(仅音色库模式:角色配音按 casting.json 登记的传——openrouter=音色名/"
                         "火山=speaker 名/minimax、elevenlabs=voice_id/本地音色库=条目文件名,候选见 voices 子命令;"
                         "音色设计模式不要传)")
    pt.add_argument("--speed", type=float, default=None, help="语速倍率(可选)")
    pt.add_argument("--instructions", default="",
                    help="语气/情绪指令(OpenAI 系模型生效,火山注入情绪指令;"
                         "comfyui 参与音色自动匹配、不注入合成)")
    pt.add_argument("--direction", default="",
                    help="演法(台词表演指示:状态 + 怎么演 + 语速 / 音量 / 停顿);火山 Doubao-音频生成 1.0 走导演式提示词,"
                         "其余渠道降级成语气指令。对白语音库自动从分镜表带入,一般不用手传")
    pt.add_argument("--scene", default="", help="配合 --direction:场景与对象(在哪、对谁说、刚发生了什么)")
    pt.add_argument("--target-duration", type=float, default=None,
                    help="配合 --direction:目标时长(秒),写进提示词让模型按它出声(仅火山 Doubao-音频生成 1.0)")
    pt.add_argument("--clone-from", default="",
                    help="克隆声音:按这段音频样本的音色出声(零样本克隆,忽略 --voice / --character);"
                         "仅 VideoAgents Voice Clone / ComfyUI Voice Clone / 火山 Doubao-音频生成 1.0 支持")
    pt.add_argument("--dry-run", action="store_true")

    pvo = sub.add_parser("voices", help="音色库候选(音色库模式):按人物声纹卡自动打分排序,输出 JSON;"
                                        "选定后登记 casting.json 再合成")
    pvo.add_argument("--character", default="", help="角色 ID(如 CHAR-0001);旁白留空")
    pvo.add_argument("--variant", default="", help="年龄/形态版本(可选)")
    pvo.add_argument("--project", default=(os.environ.get("VIDEOAGENTS_PROJECT")
                                            or os.environ.get("WEBUI_PROJECT", "")),
                     help="项目名或项目目录;Agent 环境通常自动注入")
    pvo.add_argument("--search", default="", help="关键词过滤(空格分隔,全部命中:名称/ID/性别/年龄/语言/标签/描述)")
    pvo.add_argument("--text", default="", help="要合成的文本样例(用来判断语言,可选)")
    pvo.add_argument("--lang", default="", help="目标语言代码(zh/en/ja…;省略时按 --text 与声纹卡判断)")
    pvo.add_argument("--top", type=int, default=8, help="返回前几名(默认 8)")
    pvo.add_argument("--refresh", action="store_true", help="忽略本机缓存,重新拉取音色库")
    pvo.add_argument("--scope", choices=("account", "library"), default="account",
                     help="仅 ElevenLabs:account=账号内音色(默认,可直接合成);library=搜公共音色库(只推荐)")
    pvo.add_argument("--add", default="", help="仅 ElevenLabs:把公共音色库的 voice_id 加入账号(占账号音色位)")
    pvo.add_argument("--owner", default="", help="配合 --add:该音色的 public_owner_id")
    pvo.add_argument("--name", default="", help="配合 --add:加入账号后的名字(可选)")

    pup = sub.add_parser("upload", help="上传本地文件到对象存储并打印预签名 URL"
                                        "(渠道按「设置 → 存储与图库」;供需要公网 URL 的 API 使用)")
    pup.add_argument("--input", required=True, help="本地文件路径")

    pm = sub.add_parser("music", help="生成音乐(BGM)")
    pm.add_argument("--prompt", required=True, help="英文音乐描述:风格/情绪/乐器/节奏(Lyria Pro 可含歌词)")
    pm.add_argument("--output", required=True, help="输出音频路径(.mp3/.wav/.flac/.opus;elevenlabs 仅 .mp3/.opus;minimax 仅 .mp3/.wav)")
    pm.add_argument("--duration", type=float, default=None,
                    help="目标时长秒(VideoAgents:按 profile;elevenlabs:3–600;"
                         "comfyui:注入 DURATION,默认 30;"
                         "openrouter/minimax 忽略;省略=模型/工作流默认)")
    pm.add_argument("--lyrics", default="",
                    help="歌词(VideoAgents profile 支持时提交；省略按纯音乐 [Instrumental])")
    pm.add_argument("--provider", default="",
                    help="渠道:code=代码作曲(配 --script)/ videoagents / openrouter / elevenlabs / minimax / comfyui;"
                         "省略=「生成模型」页音乐段选中的渠道(新装默认 code)")
    pm.add_argument("--script", default="",
                    help="代码作曲脚本(.py;按环境变量 CODE_AUDIO_OUT 写 wav,可用 core.audio.sampler / sfx);仅 code 渠道")
    pm.add_argument("--dry-run", action="store_true")

    ps = sub.add_parser("sfx", help="音效 / 环境床音(新装默认代码音效 --script;Openverse 检索现成素材;ElevenLabs / Fal 生成;缺陷单兜底贴片用)")
    ps.add_argument("--prompt", required=True, help="英文声音描述:声源 / 材质 / 空间感(Fal 托管上限 450 字符);不写音乐与人声")
    ps.add_argument("--query", default="",
                    help="Openverse 检索关键词(2–3 个英文词,如 \"door slam\";接口要求所有词都命中,长句搜不到);"
                         "省略=从 --prompt 提取,0 条时逐个减词重搜。生成渠道忽略")
    ps.add_argument("--output", required=True, help="输出音频路径(.wav/.mp3/.flac/.opus);--count>1 时为 <名>_1…_N")
    ps.add_argument("--duration", type=float, default=None,
                    help="时长秒(Openverse 0.5–120:素材更长时截到该长度,循环床音按此截段;"
                         "直连 0.5–30,Fal 托管 0.5–22;省略=模型按描述自定 / 素材原长)")
    ps.add_argument("--loop", action="store_true",
                    help="出可无缝循环的床音(环境声用);生成的循环音不做裁静音 / 归一,Openverse 素材截段后首尾交叉淡化")
    ps.add_argument("--count", type=int, default=1,
                    help=f"候选条数 1–{SFX_MAX_COUNT}(生成渠道每条单独计费;Openverse 取不同素材,不计费;默认 1)")
    ps.add_argument("--prompt-influence", type=float, default=0.3,
                    help="贴合描述的程度 0–1(越高越贴描述、各条越相似,默认 0.3;Openverse 忽略)")
    ps.add_argument("--no-postprocess", action="store_true", help="不裁首尾静音、不做峰值归一(只转格式)")
    ps.add_argument("--provider", default="", choices=("", *SFX_PROVIDERS),
                    help="渠道:openverse=检索现成素材 / elevenlabs=直连生成 / fal=Fal 托管生成 / code=代码音效(配 --script);"
                         "省略=「生成模型」页音效段选中的渠道(新装默认 code)")
    ps.add_argument("--script", default="",
                    help="代码音效脚本(.py;按环境变量 CODE_AUDIO_OUT 写 wav,CODE_AUDIO_LOOP=1 表示要无缝循环);仅 code 渠道")
    ps.add_argument("--dry-run", action="store_true")

    p3 = sub.add_parser("model3d", help="图生 3D 模型(GLB;渠道按「生成模型」页 3D 模型段:Tripo / Fal / RH / 腾讯云 / 本地 Hunyuan3D)")
    p3.add_argument("--front", "--image", dest="front", required=True, help="正面参考图(必填)")
    p3.add_argument("--left", default="", help="左侧视角图(选填;多视图,所选模型收不下时忽略并说明)")
    p3.add_argument("--back", default="", help="背面视角图(选填)")
    p3.add_argument("--right", default="", help="右侧视角图(选填)")
    p3.add_argument("--output", required=True, help="输出 .glb 路径")
    p3.add_argument("--provider", default="", choices=("", "tripo", "fal", "rhapi", "tencent", "hunyuan3d"),
                    help="本次改用指定 3D 渠道(须已在「生成模型」页配置;默认 3D 模型段的生效渠道)")
    p3.add_argument("--model", default="",
                    help="本次改用指定模型(Tripo 模型版本 / Fal 模型前缀或端点 / RH 图生 3D 端点 / 腾讯云 hy-3d-3.6;本地 = 服务端模型名,只作记录)")
    tx = p3.add_mutually_exclusive_group()
    tx.add_argument("--texture", dest="texture", action="store_true", default=None, help="出带纹理的模型")
    tx.add_argument("--no-texture", dest="texture", action="store_false", help="只出白模(几何)")

    args = ap.parse_args()
    if getattr(args, "prompt_file", None) is not None:
        path = Path(args.prompt_file)
        if not path.is_file():
            ap.error("--prompt-file 需要普通文本文件")
        try:
            args.prompt = path.read_text(encoding="utf-8-sig").rstrip("\r\n")
        except (OSError, UnicodeError) as exc:
            ap.error(f"无法读取 UTF-8 提示词文件: {exc}")
        if not args.prompt.strip():
            ap.error("--prompt-file 内容为空")
        digest = hashlib.sha256(args.prompt.encode("utf-8")).hexdigest()
        print(f"[genmedia] prompt sha256={digest}", file=sys.stderr)
    try:
        {"info": _cmd_info, "image": _cmd_image, "video": _cmd_video,
         "reclaim": _cmd_reclaim, "upscale": _cmd_upscale, "music": _cmd_music,
         "tts": _cmd_tts, "voices": _cmd_voices, "upload": _cmd_upload,
         "sfx": _cmd_sfx, "model3d": _cmd_model3d}[args.cmd](args)
    except RuntimeError as e:
        print(f"生成失败: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
