"""Plan and prepare inter-group continuation, without calling a generation API.

The join medium is chosen by the project setting duration.long_take_mode
(last_frame = previous group's last-frame image, default; tail_video = previous
group's last 2-3 s of video) regardless of the planned boundary_type (cut /
continuous), which only shapes the opening declaration. Prepared references are
invalidated when the predecessor changes; generated media is never modified by
this module.
"""
from __future__ import annotations

import copy
import json
import os
import re
import subprocess
from pathlib import Path

from modules import happywan
from modules.prompt_layout import paragraphize, same_layout_insensitive, through_shot
from modules.whitebox import component, read

START, END = 'Continuation reference:', 'End continuation reference.'
BLOCK = re.compile(r'\s*Continuation reference:.*?End continuation reference\.', re.S)
TAIL_IMAGE = '.last_frame.png'
TAIL_VIDEO = '.continuation.mp4'


def fingerprint(path):
    s = Path(path).stat()
    return {'size': s.st_size, 'mtime_ns': s.st_mtime_ns}


def probe(path):
    p = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                        '-of', 'json', str(path)], capture_output=True, text=True, check=True, timeout=120)
    return float(json.loads(p.stdout)['format']['duration'])


def local(base, value):
    p = (base / value).resolve()
    if not p.is_relative_to(base.resolve()):
        raise ValueError('参考素材路径越出项目目录')
    return p


def tail_window(source, meta):
    """Inspect actual final frames, never include a detected cut or black interval."""
    duration = probe(source)
    start = max(0., duration - 3.)
    cuts = [float(v) for v in meta.get('boundaries_s', []) if 0 < float(v) < duration]
    # Scan the last three seconds in decode order (not keyframe stream-copy).
    result = subprocess.run(['ffmpeg', '-hide_banner', '-ss', str(start), '-i', str(source),
        '-an', '-vf', "blackdetect=d=0.02:pix_th=0.10,select='gt(scene,0.3)',showinfo",
        '-f', 'null', '-'], capture_output=True, text=True, check=True, timeout=120)
    cuts += [start + float(v) for v in re.findall(r'pts_time:([\d.]+)', result.stderr)]
    black_ends = [start + float(v) for v in re.findall(r'black_end:([\d.]+)', result.stderr)]
    if black_ends and duration - max(black_ends) < .1:
        raise ValueError('前组结尾为黑场，尾段和尾帧均不适合续接；先修复前组或标记为转场断点')
    cuts += black_ends
    start = max([start] + cuts)
    return duration, start, duration - start


def video_caps(model, provider, cfg=None):
    """本模型/工作流的参考视频上限 (段数, 合计秒数),不支持时 None。
    comfyui/runninghub 的上限取决于所配工作流,须传入本组生效的整份视频配置 cfg;
    cfg 省略时只能回落到全局配置,集级覆盖到 ComfyUI 的组会被误判(DEF-p7-video-011)。"""
    m = str(model).lower()
    if provider in ('comfyui', 'runninghub'):
        # 按工作流运行、无模型 id:只有 MiniMax-H3 Ref2VA 工作流(MiniMaxH3ReferenceToVideo 节点,
        # 本地 / Comfy Cloud / RunningHub .cn/.ai 同一节点)接参考视频,≤3 段、≤15s
        from modules.genmedia import comfy_h3_ref_video_caps, get_config
        try:
            return comfy_h3_ref_video_caps(cfg if cfg is not None else get_config('video'))
        except (RuntimeError, KeyError, ValueError, OSError):
            return None
    if provider == 'rhapi':   # RunningHub 标准模型 API:按所选端点(或同系列)参数表的 videoUrls 上限
        if happywan.is_happywan(m):  # 可自动切到同系列 reference-to-video
            return happywan.MAX_VIDEOS, float(happywan.MAX_REF_SECONDS)
        from modules import rh_models
        try:
            c = rh_models.find_entry(rh_models.site_of((cfg or {}).get('site')), model)['caps']
        except (RuntimeError, KeyError, ValueError, OSError):
            return None
        return (int(c['videos']), 15.) if c.get('videos') else None
    if provider == 'openrouter':   # OpenRouter 仅 Seedance 2.x 与 MiniMax H3 接了参考视频(input_references)
        if m.startswith('minimax/hailuo-3') and not m.startswith('minimax/hailuo-3-max'):
            return 3, 15.
        if 'seedance-2' not in m:
            return None
    elif provider not in ('volcengine', 'byteplus', 'fal', 'minimax'):
        return None
    if m.endswith(('/image-to-video', '/text-to-video')) or 'turbo' in m and 'h3' in m:
        return None
    if 'seedance-2' in m:
        if re.search(r'seedance-2[-.]5-flash', m):
            return 5, 30.   # Seedance 2.5 Flash:参考视频 ≤5,合计 ≤30s
        return (10, 30.) if ('seedance-2-5' in m or 'seedance-2.5' in m) else (3, 15.)
    if 'minimax' in m and 'h3' in m:
        return 3, 15.
    if 'wan-3' in m or 'wan3' in m:
        return 5, 15.   # Fal alibaba/wan-3.0:参考视频 ≤5,合计 ≤15s
    # Fal Kling 4.0(kling/v4)有意不列:它的参考视频每段须 ≥3s,尾段素材最长 3s(遇切点 / 黑场更短),
    # 交上去会被拒,这类组按尾帧图片续接(白模 camera.mp4 走 whitebox_refs,不受影响)
    return None


def scenes_parent_child(base, a, b):
    """两个场景 ID 是否直接父子(bible/scenes/index.json 的 parent 或 sub_scenes,任一方向登记即算);同 ID / 缺 ID = False。"""
    if not a or not b or a == b:
        return False
    from modules.scene_int_ext import load_index
    index = load_index(Path(base))

    def subs(e):
        return {x if isinstance(x, str) else (x.get('id') if isinstance(x, dict) else None)
                for x in ((e or {}).get('sub_scenes') or [])} - {None}

    ea, eb = index.get(a) or {}, index.get(b) or {}
    return (ea.get('parent') == b or eb.get('parent') == a or a in subs(eb) or b in subs(ea))


def plan(base, ep, gid, prepare=False, budget=None):
    base = Path(base)
    ep, gid = component(ep), component(gid)
    result = {'mode': 'none', 'from_group': None, 'reason': '', 'ready': False}
    settings = read(base/'settings.json', {}) or {}
    if (settings.get('duration') or {}).get('long_take') is not True:
        result['reason'] = '长镜头关闭'
        return result
    sl = read(base/'directing'/ep/'shot_list.json', {}) or {}
    groups = sl.get('generation_groups', [])
    index = next((i for i, g in enumerate(groups) if g.get('group_id') == gid), None)
    if index is None:
        raise ValueError(f'{gid}: 分镜组不存在')
    if index == 0:
        result['reason'] = '组链起点'
        return result
    group, prev = groups[index], groups[index-1]
    cont = (read(base/'directing'/ep/'continuity.json', None)
            or read(base/'directing'/ep/'continuity_plan.json', {}) or {})
    tr = next((t for t in cont.get('group_transitions', []) if t.get('to_group') == gid), {})
    if tr.get('from_group') and tr['from_group'] != prev['group_id']:
        raise ValueError(f'{gid}: continuity 前组与实际组序不符')
    transition = (group.get('transition_in') or tr.get('transition') or {}).get('type', 'hard_cut')
    # 父子场景连续组界白名单(#71):一条连续运镜从父场景推进到它的直接子场景(或反向)被拆成两组时,
    # continuity 显式标 anchor=last_frame + boundary_type=continuous 即按同场景口径续接(覆盖 same_scene:false);
    # anchor 是规划标注,与连接方式(尾帧图片/尾段视频,由设置决定)无关,两种模式同样放行。兄弟场景、非 continuous 一律维持断点
    parent_child = (tr.get('anchor') == 'last_frame' and tr.get('boundary_type') == 'continuous'
                    and scenes_parent_child(base, group.get('scene_id'), prev.get('scene_id')))
    if (tr.get('anchor') == 'none' or (tr.get('same_scene') is False and not parent_child)
            or (group.get('scene_id') != prev.get('scene_id') and not parent_child)
            or transition not in ('hard_cut', 'match_cut', 'smash_cut')):
        result['reason'] = '跨场景、转场或显式断点'
        return result
    if not tr:
        raise ValueError(f'{gid}: 缺 group_transitions，先完成连戏规划')
    prev_id = component(prev['group_id'])
    # 连接方式由设置决定(2026-09-23):尾帧图片(默认)/尾段视频,不区分 cut / continuous;
    # boundary_type 只影响开场声明句(continuous 要求首镜不切镜、cut 允许按规划换构图)
    boundary = 'continuous' if tr.get('boundary_type') == 'continuous' else 'cut'
    join = (settings.get('duration') or {}).get('long_take_mode') or 'last_frame'
    result.update(mode='last_frame', from_group=prev_id, boundary=boundary,
                  image=f'assets/clips/{ep}/{prev_id}{TAIL_IMAGE}', reason='连接方式=尾帧图片')
    if join == 'tail_video':
        if budget is None:
            from modules.whitebox_refs import video_budget
            budget = video_budget(base, ep, gid)
        # comfyui/runninghub 的上限取决于所配工作流:预算已按本组生效渠道(集级/组级覆盖)算过,
        # 直接取 ref_caps,不能再用 video_caps 回落到全局配置(DEF-p7-video-011)
        caps = (budget.get('ref_caps') if budget['provider'] in ('comfyui', 'runninghub')
                else video_caps(budget['model'], budget['provider']))
        if caps:
            result.update(mode='tail_video', video=f'assets/continuity/{ep}/{prev_id}{TAIL_VIDEO}',
                          duration_s=3., reason='连接方式=尾段视频')
            source = base/f'assets/clips/{ep}/{prev_id}.mp4'
            meta_path = source.with_suffix('.meta.json')
            if source.is_file():
                result['source_fingerprint'] = fingerprint(source)
                result['meta_fingerprint'] = fingerprint(meta_path) if meta_path.exists() else None
                analysis_path = base/f'assets/continuity/{ep}/{prev_id}.continuation.analysis.json'
                cached = read(analysis_path, {}) or {}
                if (cached.get('source_fingerprint') == result['source_fingerprint']
                        and cached.get('meta_fingerprint') == result['meta_fingerprint']):
                    result.update({k: cached[k] for k in ('duration_s', 'start_s') if k in cached})
                elif prepare:
                    duration, start, length = tail_window(source, read(meta_path, {}) or {})
                    result.update(duration_s=length, start_s=start)
                    analysis_path.parent.mkdir(parents=True, exist_ok=True)
                    analysis_path.write_text(json.dumps({k: result[k] for k in
                        ('source_fingerprint', 'meta_fingerprint', 'duration_s', 'start_s')}))
            elif prepare:
                raise ValueError(f'{gid}: 前组视频尚未生成: {source}')
            if result['duration_s'] < 2.:
                result.update(mode='last_frame', reason='最后连续镜头不足 2 秒，回退尾帧')
            else:
                # Reserve the mandatory camera whitebox before optional top video.
                from modules.whitebox_refs import whitebox_group
                _, manifest = whitebox_group(base, ep, gid)
                camera_s = float((manifest or {}).get('duration_s') or 0) if (
                    settings.get('output') or {}).get('spatial_blocking') is True else 0.
                pj = read(base/f'assets/prompts/{ep}/{gid}.json', {}) or {}
                others = [v for v in pj.get('video_refs', [])
                          if '/whitebox/' not in v and not v.endswith(TAIL_VIDEO)]
                other_s = sum(probe(local(base, v)) for v in others)
                slots = min(caps[0], budget['max_videos'])
                seconds = min(caps[1], budget['max_total_s'])
                available_s = seconds - other_s - camera_s
                if available_s >= 2. and available_s < result['duration_s']:
                    if 'start_s' in result:
                        result['start_s'] += result['duration_s'] - available_s
                    result['duration_s'] = available_s
                if (len(others) + bool(camera_s) + 1 > slots
                        or other_s + camera_s + result['duration_s'] > seconds + 1e-6):
                    result.update(mode='last_frame', reason='参考视频预算不足，保留摄影机白模并回退尾帧')
        else:
            result['reason'] = '当前模型/渠道不支持视频参考，回退尾帧'
    source = base/f'assets/clips/{ep}/{prev_id}.mp4'
    if source.is_file():
        result['source_fingerprint'] = fingerprint(source)
    if prepare:
        source = base/f'assets/clips/{ep}/{prev_id}.mp4'
        if not source.is_file():
            raise ValueError(f'{gid}: 等待前组视频 {source}')
        result['source_fingerprint'] = fingerprint(source)
        if result['mode'] == 'tail_video':
            dest = local(base, result['video'])
            dest.parent.mkdir(parents=True, exist_ok=True)
            cache = dest.with_suffix('.json')
            old = read(cache, {}) or {}
            if not (dest.is_file() and old == result):
                tmp = dest.with_name(dest.stem + '.tmp.mp4')
                try:
                    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', str(result['start_s']),
                        '-i', str(source), '-t', str(result['duration_s']), '-map', '0:v:0',
                        '-an', '-c:v', 'libx264', '-crf', '18', '-pix_fmt', 'yuv420p',
                        '-movflags', '+faststart', str(tmp)], check=True, capture_output=True, timeout=120)
                    measured = probe(tmp)
                    if not 2. <= measured <= 3.05:
                        raise ValueError(f'尾段实际时长不合规: {measured}')
                    os.replace(tmp, dest)
                    cache.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
                finally:
                    tmp.unlink(missing_ok=True)
        else:
            dest = local(base, result['image'])
            tmp = dest.with_name(dest.stem + '.tmp.png')
            try:
                subprocess.run(['ffmpeg', '-v', 'error', '-y', '-sseof', '-0.2', '-i', str(source),
                    '-update', '1', str(tmp)], check=True, capture_output=True, timeout=120)
                os.replace(tmp, dest)
            finally:
                tmp.unlink(missing_ok=True)
        result['ready'] = True
    return result


def remap(text, kind, old, new):
    pattern = r'\['+kind+r'\s*(\d+)\]|@'+kind+r'\s*(\d+)(?!\d)'
    if kind == 'Image':
        pattern += r'|<Picture\s*(\d+)>'
    rx = re.compile(pattern)
    def replace(m):
        n = int(m.group(m.lastindex))
        if n < 1 or n > len(old) or old[n-1] not in new:
            raise ValueError(f'正文仍引用已移除/越界素材 {m.group(0)}，请先调整 prompt')
        index = new.index(old[n-1]) + 1
        if m.lastindex == 3:
            return f'<Picture {index}>'
        return f'[{kind} {index}]' if m.group(1) else f'@{kind} {index}'
    return rx.sub(replace, text)


_CUT = re.compile(r'cut to|reverse angle|切镜|反打', re.I)
_CLAUSE = re.compile(r'[,，。.;；:：!！?？()（）\n]')
# 否定词到关键词之间隔得太远就不再算同一句否定;「不仅/不断/不时切镜」这类实际是肯定
_NEGATED = re.compile(r"(?:不(?![同仅只但单止光断过久远禁由时妨少知觉])|没有|禁止|严禁|避免|杜绝|勿|而非|并非)[^\n]{0,12}$"
                      r"|无(?:任何)?\s*$"
                      r"|\b(?:no|not|never|without|avoid\w*|don['’]?t|doesn['’]?t|cannot|can['’]?t|nor)\b[^\n]{0,30}$", re.I)


def opening_cut_instruction(text):
    """continuous 边界开场的切镜指令(#111):看正文开头到 Shot 1 段结束(其后的【保持一致】、Global constraints 等
    约束段不看;没有「Shot 1:」段头的写法退回 Shot 2 之前的全文),「不出现切镜」「不给反打」「no cut to …」这类
    否定约束句本身就是在要求不切镜,不算。返回命中的词或 None。"""
    scope = through_shot(text, 1)
    if scope is None:
        scope = text.split('Shot 2:')[0]
    for m in _CUT.finditer(scope):
        clause = _CLAUSE.split(scope[:m.start()])[-1]
        # 「不出现跳剪、切镜」:顿号并列的光杆词沿用前面的否定;「不挪座、正反打换机位」是另起的肯定分句
        if not re.match(r'\s*(?:[、,，。.;；或和与及/]|$)', scope[m.end():]):
            clause = clause.split('、')[-1]
        if not _NEGATED.search(clause):
            return m.group(0)
    return None


def apply_prompt(prompt, continuation):
    out = copy.deepcopy(prompt)
    text = BLOCK.sub('', out.get('video_prompt') or '').strip()
    old_i, old_v = out.get('refs') or [], out.get('video_refs') or []
    images = [v for v in old_i if not v.endswith(TAIL_IMAGE)]
    videos = [v for v in old_v if not v.endswith(TAIL_VIDEO)]
    # Remove only the legacy opening declaration; never discard a full Shot block.
    for i, value in enumerate(old_i, 1):
        if value.endswith(TAIL_IMAGE):
            text = re.sub(r'(?:opening continues from|same location and lighting as)\s*\[Image\s*'
                          +str(i)+r'\]\s*[,.;:]?', '', text, flags=re.I)
    c = continuation
    if c['mode'] == 'tail_video':
        images_new, videos_new = images, videos + [c['video']]
    else:
        images_new = images + ([c['image']] if c['mode'] == 'last_frame' else [])
        videos_new = videos
    text = remap(remap(text, 'Image', old_i, images_new), 'Video', old_v, videos_new)
    text = text.strip()
    continuous = c.get('boundary') == 'continuous'
    if c['mode'] == 'tail_video':
        if continuous and opening_cut_instruction(text):
            raise ValueError('连续动作边界的开场仍有切镜指令，请调整首镜 prompt/分镜')
        n = videos_new.index(c['video']) + 1
        if continuous:
            clause = (f'向后延长 [Video {n}]。Extend [Video {n}] forward from its final frame. '
                      'Generate only the new continuation, never replay the supplied clip. '
                      'Keep pose, props, lighting, camera framing, motion direction and speed continuous at the join; '
                      'no cut or restart at the opening. ')
        else:
            clause = (f'承接 [Video {n}] 的结尾。Continue from the final moment of [Video {n}]: same location, '
                      'lighting, character positions and prop state, then open on the planned framing of Shot 1 '
                      '(a new camera setup is allowed). Generate only the new continuation, never replay the supplied clip. ')
        clause += ('Character images define identity and detail. '
                   'Whitebox references guide subsequent staging, never override the continuation boundary. '
                   'The continuation clip is visual only; follow this group’s dialogue and sound instructions.')
    elif c['mode'] == 'last_frame':
        if continuous:
            clause = f'opening continues from [Image {len(images_new)}]. Preserve identity, lighting and prop state.'
        else:
            clause = f'same location and lighting as [Image {len(images_new)}]. Follow the planned opening framing.'
    else:
        clause = ''
    out.update(refs=images_new, video_refs=videos_new,
               video_prompt=paragraphize(f'{START} {clause} {END}\n{text}' if clause else text),
               continuity_ref=c)
    return out


def sync_group(base, ep, gid, write=False, prepare=False):
    path = Path(base)/f'assets/prompts/{component(ep)}/{component(gid)}.json'
    prompt = read(path, None)
    if not isinstance(prompt, dict):
        raise ValueError(f'{gid}: 缺组 prompt')
    c = plan(base, ep, gid, prepare=prepare)
    saved = prompt.get('continuity_ref') or {}
    if not prepare and saved.get('ready') and {k: v for k, v in saved.items() if k != 'ready'} == {k: v for k, v in c.items() if k != 'ready'}:
        target = c.get('video') if c['mode'] == 'tail_video' else c.get('image')
        c['ready'] = bool(target and local(Path(base), target).is_file())
    updated = apply_prompt(prompt, c)
    # Re-budget and renumber whitebox refs after continuation reservation.
    if ((read(Path(base)/'settings.json', {}) or {}).get('output') or {}).get('spatial_blocking') is True:
        from modules.whitebox_refs import apply_prompt as apply_whitebox, plan_refs
        updated = apply_whitebox(updated, plan_refs(Path(base), ep, gid, continuation=c, prompt=updated))
    changed = updated != prompt
    if write or prepare:
        if changed:
            backup = Path(base)/f'directing/{ep}/continuity/prompt_backups/{gid}.json'
            backup.parent.mkdir(parents=True, exist_ok=True)
            if not backup.exists():
                backup.write_bytes(path.read_bytes())
            tmp = path.with_suffix('.json.tmp')
            tmp.write_text(json.dumps(updated, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
            os.replace(tmp, path)
    elif changed and not layout_only(prompt, updated):
        raise ValueError(f'{gid}: 续接配置需同步，运行 sync_continuity_refs.py --write / --prepare')
    return {'group_id': gid, **c, 'updated': changed}


def layout_only(before, after):
    """仅 video_prompt 段落空白不同(存量单行正文未 --write 成分段排版)不算续接配置未同步。"""
    return ({k: v for k, v in before.items() if k != 'video_prompt'} == {k: v for k, v in after.items() if k != 'video_prompt'}
            and same_layout_insensitive(before.get('video_prompt'), after.get('video_prompt')))


def validate_request(output, prompt, refs, videos, cfg, first='', last=''):
    """Fail before billing if a managed group has stale or omitted continuation."""
    path = Path(output).resolve()
    if path.parent.parent.name != 'clips' or path.parent.parent.parent.name != 'assets':
        return
    base, ep, gid = path.parents[3], path.parent.name, path.stem
    if '.' in gid:  # explicit subclip/fallback outputs are not whole groups
        return
    if not (base/'settings.json').is_file():
        return
    settings = read(base/'settings.json', {}) or {}
    pj = read(base/f'assets/prompts/{ep}/{gid}.json', {}) or {}
    if (settings.get('duration') or {}).get('long_take') is not True and not pj.get('continuity_ref'):
        return
    c = plan(base, ep, gid)
    saved = pj.get('continuity_ref') or {}
    if c['mode'] == 'tail_video' and c.get('meta_fingerprint') != saved.get('meta_fingerprint'):
        raise ValueError('前组切点已改变；重新运行 sync_continuity_refs.py --prepare')
    if c['mode'] != saved.get('mode') or c['from_group'] != saved.get('from_group'):
        raise ValueError('续接计划未同步；先运行 sync_continuity_refs.py --prepare 并重新读取组 prompt')
    if c['mode'] != 'none':
        source = base/f'assets/clips/{ep}/{c["from_group"]}.mp4'
        if not saved.get('ready') or not source.exists() or saved.get('source_fingerprint') != fingerprint(source):
            raise ValueError('续接素材未准备或前组已重生成；运行 sync_continuity_refs.py --prepare')
        if first or last:
            raise ValueError('组级自动续接与首尾帧兜底互斥；拆段兜底请使用独立子片段输出路径')
        if c['mode'] == 'tail_video' and not video_caps(cfg.get('model') or '', cfg.get('provider'), cfg):
            raise ValueError('当前实际模型不支持视频续接，请重新准备续接素材')
    def paths(values):
        return [(local(base, v) if str(v).startswith(('assets/', 'directing/')) else Path(v).resolve())
                for v in values or []]
    if any(not p.is_file() for p in paths(refs) + paths(videos)):
        raise ValueError('参考素材文件缺失；重新准备后再生成')
    if (prompt != pj.get('video_prompt') or paths(refs) != paths(pj.get('refs'))
            or paths(videos) != paths(pj.get('video_refs'))):
        raise ValueError('生成请求与已同步组 prompt 不一致；重新读取 JSON 并按顺序提交参考素材')
