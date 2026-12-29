"""画板(2026-10-10,docs/image_canvas.md):对一张已有图片做圈选编辑 / 放大 / 裁剪翻转旋转缩放,保留全部历史版本,选一张作最终版。

入口:场景预览(场景图、分镜背景图)、人物预览(人物图、服装图)、生物 / 道具预览、故事板草图、成片发布页封面,各自「✏️ 修改」后的
「🖌 画板」按钮;参考文件页(refs/ 里的图片)在文件名右侧 → /preview/canvas?project=&file=<项目内相对路径>。

存放:assets/canvas/<原图相对路径压平>.<sha8>/
    history.json            版本台账(schema image_canvas/1.0)+ 参考图托盘 + 最近任务号
    v000.png …              各版本(扩展名随原图;内容按文件头,本库 .png 多为 JPEG 字节,见 code/image_edit.py)
    v003.raw.png            圈外锁定前模型返回的整图(「改用整图」时取它)
    v003.thumb.jpg          历史列表缩略图
    refs/                   用户上传的参考图
    jobs/<任务号>/          job.json + source / marked.jpg(带圈标注图)/ mask.png / markup.png(标注层,GPT Image 2.6 用)/
                            region_N.jpg(各区域裁切,给 Agent 看)
    motion/mNNN.mp4         「动图」页以某个版本为参考图生成的视频(+ mNNN.poster.jpg 封面帧),台账 motions[]
不放在资产目录里:预览页递归列出 assets/concepts/<类>/<id>/ 下所有图片,历史版本放进去会混进页面与参考图检查。

要点:
- 编辑、放大的结果只进历史;「设为最终版」(adopt)才动生产链路——固定路径的图(人物 / 服装 / 生物 / 道具 / 场景图 / 草图 / 封面)
  把该版本写回原路径;分镜背景图(下游按库 key 引用)登记为 <key>_revN 并把引用原图的分镜改指过去(modules/shot_plates.adopt_canvas_plate)。
- 第一次打开把当前图存为 v000;之后原路径上的图被别处改过(Agent 重出、页面裁剪翻转),打开时自动收为一个「外部更新」版本。
- 圈选区域由页面传几何(归一化坐标),蒙版与带圈标注图在这里用 PIL 画,不信任页面像素。
- 圈选怎么交给图像模型按渠道分(region_mode,2026-12-03):有原生局部编辑通道的模型发蒙版 / 标注层 / 坐标框
  (genmedia.image_region_support),其余照旧把带圈标注图当第二张图发。
- 圈外锁定:出图后只取圈内(边缘羽化)贴回原图,圈外像素保持不变;圈外漂移过大(模型把整张图挪了位置)时记 drift,页面提示可改用整图。
- 同一张图同时只跑一个任务(active_job);写盘统一按原图编码(JPEG 字节配 .png 名),不落 4 MB 的真 PNG。
  任务分三条通道各管各的(LANES):编辑 / 放大一条,动图(生成视频,一跑几分钟)一条,「让语言模型写一段」视频提示词一条——
  出视频期间照样能编辑、能先写下一段提示词。
- 动图只进这张图自己的台账(motions[]),不碰生产链路;「设为最终版」与它无关。
"""
from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import io
import json
import os
import re
import shutil
import time
from pathlib import Path

from modules import file_lock

SCHEMA = 'image_canvas/1.0'
ROOT_REL = 'assets/canvas'
IMG_EXTS = ('.png', '.jpg', '.jpeg', '.webp')
KINDS = ('scene', 'plate', 'character', 'costume', 'creature', 'prop', 'sketch', 'cover', 'ref', 'image')
ACTIVE = ('queued', 'drafting', 'awaiting_confirm', 'running')
STALE_S = {'queued': 15 * 60, 'drafting': 45 * 60, 'running': 30 * 60, 'awaiting_confirm': 24 * 3600}
# 任务通道:op → 台账里记任务号的列表。每条通道同时只跑一个任务,通道之间互不阻塞
LANES = {'edit': 'jobs', 'upscale': 'jobs', 'motion': 'motion_jobs', 'motion_prompt': 'prompt_jobs'}
MAX_REGIONS = 12
MAX_REFS = 8                      # 一次编辑带的用户参考图上限(原图与标注图另算)
MAX_TEXT = 2000
MAX_STYLE_NAME = 80               # 风格测试记下的风格名(风格库条目名,页面按界面语言取)
MAX_EDGE = 8192                   # 手动缩放 / 放大目标的单边上限
JPEG_QUALITY = 95
PNG_MAX_BYTES = 2 * 1024 * 1024   # 无透明的 PNG 超过这个体积改存 JPEG 字节(方舟内联参考图上限,见 genmedia REF_INLINE_MAX_BYTES)
THUMB_EDGE = 360
MARKED_EDGE = 2048
DRIFT_WARN = 0.06                 # 圈外平均差(0..1)超过它提示「模型改动了圈外」;启发式,见 docs
# 圈选交给图像模型的方式(job.region_mode;genmedia.image_region_support 按渠道 / 模型定,发送时记进任务):
#   marked  没有原生通道:带圈标注图作 [Image 2] 随原图发(参考图从 [Image 3] 起)
#   bbox    火山 / BytePlus Seedream 5.0 Pro / Flash / 5.5:各区域外接矩形写成 `图 1 <bbox>x1 y1 x2 y2</bbox>`(0–999)进提示词
#   mask    Fal GPT Image 2 / 2.5、Ideogram V4.5 / V4.6:发蒙版(Ideogram 由 genmedia 反色);Ideogram 可勾「精确局部编辑」(precise)
#   markup  Fal GPT Image 2.6:发只画圈和编号的透明标注层(markup.png,原图尺寸)
#   boxes   Fal FLUX.3:各区域外接矩形 + 说明作 bounding_boxes,提示词用 <region_N> 对上
# 后四种不发带圈标注图(省一个图位,参考图从 [Image 2] 起);marked.jpg 照样画,给修图 Agent 看位置
REGION_MODES = ('marked', 'bbox', 'mask', 'markup', 'boxes')
REGION_COLORS = ('#ff3b30', '#34c759', '#0a84ff', '#ffd60a', '#bf5af2', '#ff9f0a', '#64d2ff', '#ff375f')
MENTION_RE = re.compile(r'@\s*(?:图|ref|img|image)\s*(\d+)', re.I)
# 动图(2026-10-21):两种生成方式(image_mode)——
#   ref(默认)  正在查看的版本作参考图 @Image 1(可再加一个版本作 @Image 2),走多参考图模式(genmedia refs);
#               ComfyUI MiniMax-H3 Ref2VA 等参考生视频工作流只收这种。提示词里用 @Image N 指参考图(ComfyUI H3 边界转成 <Picture N>)
#   frames      正在查看的版本作首帧、另选一个版本作尾帧(genmedia first_frame / last_frame),须配支持首尾帧的视频模型
#   orbit       360° 环绕(2026-10-27):正在查看的版本同时作首帧与尾帧,配 360 Orbit LoRA 的 MiniMax-H3 FL2VA,镜头绕主体一圈回到原画面。
#               只认 ORBIT_CHANNELS 两个视频模型;LoRA 只用正方形图、训练原句、3 秒训练过,所以图须是正方形,提示词 / 时长写死,
#               不出声音、不经 Agent、不走 🔞 路由(comfy/video-minimax-h3-fl2va-360orbit-api.md)
# 时长 / 分辨率由用户在页面上选,各渠道就近取或报错
MOTION_IMAGE_MODES = ('ref', 'frames', 'orbit')
ORBIT_VIDEOAGENTS_PROFILE = 'minimax-h3-int8-360orbit'
ORBIT_COMFY_WORKFLOW = 'comfy/video-minimax-h3-fl2va-360orbit-api.json'
ORBIT_CHANNELS = (('videoagents', ORBIT_VIDEOAGENTS_PROFILE), ('comfyui', 'local'))
ORBIT_DURATION = 3                # 3 秒 = 73 帧,LoRA 的训练长度
ORBIT_RESOLUTION = '720p'         # 只是记录用的档位:两条工作流都按 768×768 出
ORBIT_SQUARE_TOL = 0.01           # 宽高差在长边 1% 以内算正方形(FL2VA 首帧拉伸、尾帧居中裁切,差这么点首尾仍接得上)
ORBIT_PROMPT = ('One frozen instant. Only the camera moves. In a continuous 360 orbit. Preserve every person and object in exactly the '
                'same world position, orientation, shape and pose throughout the shot. Airborne objects remain suspended at the captured '
                'height and angle: no wobbling, shaking, spinning, drifting, falling or continued action. Keep faces, hands, clothing, '
                'liquids and the background motionless while retaining their natural appearance. Camera parallax is the only source of '
                'apparent movement. No cuts, zoom, morphing or added objects.')
MOTION_DIR = 'motion'
MOTION_RESOLUTIONS = ('480p', '720p', '1080p')
MOTION_MIN_S, MOTION_MAX_S = 2, 30
MOTION_REF_EDGE = 2048            # 参考图送视频模型前的长边上限(任务目录里另存一份,版本文件不动)
MOTION_POSTER_EDGE = 480
MOTION_STALE_S = {'queued': 15 * 60, 'drafting': 45 * 60, 'running': 100 * 60, 'awaiting_confirm': 24 * 3600}
MOTION_ASPECTS = ('16:9', '9:16', '1:1', '4:3', '3:4', '21:9')
UPSCALE_PROMPT = ('Reproduce [Image 1] exactly at a higher resolution: the same composition, framing, subjects, faces, text, '
                  'colours and lighting. Add only fine detail and sharpness that is consistent with the original; do not add, '
                  'remove, move or restyle anything.')
# 设定卡归属:设为最终版时可勾选「把这次改动发给主创更新设定」的类别 → 修改单 kind(core.REVISION_KIND_AGENTS)
SETTING_KINDS = {'character': 'character', 'costume': 'costume', 'scene': 'scene', 'plate': 'scene',
                 'creature': 'creature', 'prop': 'prop'}
# 各类别默认沿用哪一栏的图像模型选择(预览页顶栏,state.json image_model_prefs);封面等没有对应栏的跟随全局
PREF_KINDS = {'scene': 'scenes', 'plate': 'scenes', 'character': 'characters', 'costume': 'characters',
              'creature': 'creatures', 'prop': 'props', 'sketch': 'sketch'}


class CanvasError(Exception):
    """用户可见的错误:message 中文,en 英文(宿主按界面语言取:中文界面出中文,其余一律英文)。"""

    def __init__(self, message: str, status: int = 400, en: str = ''):
        super().__init__(message)
        self.status = status
        self.en = en

    def text(self, zh: bool = True) -> str:
        return str(self) if zh or not self.en else self.en


def now_iso() -> str:
    return dt.datetime.now().isoformat(timespec='seconds')


# ---------------------------------------------------------------- 图片读写(编码约定同 code/image_edit.py)
def encoding_of(data: bytes) -> str:
    return 'JPEG' if data[:3] == b'\xff\xd8\xff' else 'PNG' if data[:8] == b'\x89PNG\r\n\x1a\n' else 'WEBP' if data[:4] == b'RIFF' else 'OTHER'


def _pil():
    try:
        from PIL import Image
    except ImportError:  # pragma: no cover
        raise CanvasError('缺少 Pillow,无法处理图片:pip install Pillow', 501, en='Pillow is missing; cannot process images: pip install Pillow') from None
    return Image


def has_alpha(im) -> bool:
    return im.mode in ('RGBA', 'LA') or (im.mode == 'P' and 'transparency' in im.info)


def load_image(data: bytes):
    Image = _pil()
    im = Image.open(io.BytesIO(data))
    im.load()
    return im


def encode_image(im, like: str = 'JPEG') -> bytes:
    """按原图编码写:带透明通道的保持 PNG;原图是 PNG 且结果不大的仍存 PNG;其余存 JPEG 字节(扩展名由调用方定,不随编码变)。"""
    from PIL import ImageFile
    buf = io.BytesIO()
    if has_alpha(im):
        im.save(buf, 'PNG')
        return buf.getvalue()
    if like == 'PNG':
        im.save(buf, 'PNG')
        if buf.tell() <= PNG_MAX_BYTES:
            return buf.getvalue()
        buf = io.BytesIO()
    if like == 'WEBP':
        im.save(buf, 'WEBP', quality=JPEG_QUALITY)
        return buf.getvalue()
    ImageFile.MAXBLOCK = max(ImageFile.MAXBLOCK, im.size[0] * im.size[1] * 4)   # optimize=True 对高熵大图会撑爆默认缓冲
    im.convert('RGB').save(buf, 'JPEG', quality=JPEG_QUALITY, optimize=True, subsampling=0)
    return buf.getvalue()


def file_info(path: Path) -> dict:
    """分辨率 / 体积 / 实际编码 / 创建时间 / 修改时间(创建时间取文件系统 birthtime,没有的平台退回 ctime 与 mtime 里较早的)。"""
    data = path.read_bytes()
    st = path.stat()
    im = load_image(data)
    born = getattr(st, 'st_birthtime', None) or min(st.st_ctime, st.st_mtime)
    return {'width': im.size[0], 'height': im.size[1], 'bytes': len(data), 'encoding': encoding_of(data),
            'alpha': has_alpha(im), 'created': int(born), 'modified': int(st.st_mtime),
            'sha256': hashlib.sha256(data).hexdigest()}


# ---------------------------------------------------------------- 定位
def safe_rel(base: Path, rel: str) -> str:
    """项目内相对路径 → 规范化;越出项目目录、不是图片、指向画板自己的目录都拒收。"""
    rel = str(rel or '').replace('\\', '/').strip().lstrip('/')
    if not rel or '\0' in rel:
        raise CanvasError('缺少图片路径(file)', en='Missing image path (file)')
    base_r = base.resolve()
    p = (base_r / rel).resolve()
    try:
        norm = p.relative_to(base_r).as_posix()
    except ValueError:
        raise CanvasError('图片路径越出项目目录', en='The image path is outside the project directory') from None
    if norm.startswith(ROOT_REL + '/'):
        raise CanvasError('不能对画板历史目录里的文件开画板', en='Files inside the canvas history folder cannot be opened in the canvas')
    if p.suffix.lower() not in IMG_EXTS:
        raise CanvasError(f'不支持的图片格式:{p.suffix or "(无扩展名)"}', en=f'Unsupported image format: {p.suffix or "(no extension)"}')
    if not p.is_file():
        raise CanvasError(f'图片不存在:{norm}', 404, en=f'Image not found: {norm}')
    return norm


_PLATE_RE = re.compile(r'^assets/concepts/scenes/([^/]+)/plates/([^/]+)\.(?:png|jpe?g|webp)$', re.I)
_CONCEPT_RE = re.compile(r'^assets/concepts/(scenes|characters|creatures|props)/([^/]+)/')
_SKETCH_RE = re.compile(r'^assets/storyboard/([^/]+)/([^/_][^/]*)\.(?:png|jpe?g|webp)$', re.I)
_COVER_RE = re.compile(r'^edit/([^/]+)/(?:[^/]+/)*[^/]*thumb[^/]*\.(?:png|jpe?g|webp)$', re.I)   # 成片发布页的封面:edit/<ep>/ 下文件名带 thumb 的图
_REF_RE = re.compile(r'^refs/')                                                                  # 参考文件页的图片(用户上传的参考素材)
_CONCEPT_KINDS = {'scenes': 'scene', 'characters': 'character', 'creatures': 'creature', 'props': 'prop'}


def locate(rel: str, kind: str = '') -> dict:
    """路径 → {storage: plate|sketch|fixed, kind, sid?, key?, ep?, id?}。
    storage 只按路径判(决定最终版怎么落);kind 是给页面显示与设定归属用的类别,页面可传 costume / cover 细化。"""
    m = _PLATE_RE.match(rel)
    if m and not m.group(2).endswith(('.pano', '.whitebox', '.plan', '.template', '.orig')):
        return {'storage': 'plate', 'kind': 'plate', 'sid': m.group(1), 'key': m.group(2), 'id': m.group(1)}
    m = _SKETCH_RE.match(rel)
    if m:
        return {'storage': 'sketch', 'kind': 'sketch', 'ep': m.group(1), 'key': m.group(2)}
    m = _COVER_RE.match(rel)
    if m:
        return {'storage': 'fixed', 'kind': 'cover', 'ep': m.group(1)}
    if _REF_RE.match(rel):
        return {'storage': 'fixed', 'kind': 'ref'}
    m = _CONCEPT_RE.match(rel)
    if m:
        k = _CONCEPT_KINDS[m.group(1)]
        if k == 'character' and kind == 'costume':
            k = 'costume'
        return {'storage': 'fixed', 'kind': k, 'id': m.group(2)}
    return {'storage': 'fixed', 'kind': kind if kind in KINDS and kind not in ('plate', 'sketch', 'ref') else 'image'}


def canvas_root(base: Path) -> Path:
    return base / ROOT_REL


def doc_name(rel: str) -> str:
    flat = re.sub(r'[^\w\-.]+', '_', rel.replace('/', '__'))[-110:]
    return f"{flat}.{hashlib.sha1(rel.encode('utf-8')).hexdigest()[:8]}"


def _aliases(base: Path) -> dict:
    try:
        d = json.loads((canvas_root(base) / 'index.json').read_text(encoding='utf-8'))
        return d.get('aliases') or {}
    except Exception:  # noqa: BLE001
        return {}


def _set_alias(base: Path, rel: str, root_rel: str) -> None:
    """分镜背景图设为最终版后新登记的 <key>_revN 文件 → 记到原图的画板,之后从 _revN 打开看到的是同一份历史。"""
    root = canvas_root(base)
    root.mkdir(parents=True, exist_ok=True)
    with file_lock.locked(root / 'index.lock'):
        al = _aliases(base)
        al[rel] = root_rel
        tmp = root / 'index.json.tmp'
        tmp.write_text(json.dumps({'schema': SCHEMA, 'aliases': al}, ensure_ascii=False, indent=1), encoding='utf-8')
        os.replace(tmp, root / 'index.json')


def doc_dir_of(base: Path, rel: str) -> Path:
    return canvas_root(base) / doc_name(rel)


# ---------------------------------------------------------------- 台账
@contextlib.contextmanager
def _locked(doc: Path):
    doc.mkdir(parents=True, exist_ok=True)
    with file_lock.locked(doc / 'history.lock'):
        yield


def load_history(doc: Path) -> dict:
    try:
        h = json.loads((doc / 'history.json').read_text(encoding='utf-8'))
    except Exception:  # noqa: BLE001
        h = {}
    if not isinstance(h, dict) or h.get('schema') != SCHEMA:
        h = {'schema': SCHEMA, 'versions': [], 'refs': [], 'jobs': [], 'ref_seq': 0, 'final_log': []}
    for k, v in (('versions', []), ('refs', []), ('jobs', []), ('final_log', []), ('motions', []), ('motion_jobs', []), ('prompt_jobs', [])):
        if not isinstance(h.get(k), list):
            h[k] = v
    return h


def _save_history(doc: Path, h: dict) -> None:
    h['updated_at'] = now_iso()
    tmp = doc / 'history.json.tmp'
    tmp.write_text(json.dumps(h, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, doc / 'history.json')


def mutate(doc: Path, fn):
    """加锁读-改-写台账(宿主线程与 Agent 起的 CLI 进程可并发);fn(hist) 的返回值原样返回。"""
    with _locked(doc):
        h = load_history(doc)
        before = json.dumps(h, ensure_ascii=False, sort_keys=True)
        out = fn(h)
        if json.dumps(h, ensure_ascii=False, sort_keys=True) != before:   # 页面轮询每次都会走到这里:没变就不重写文件
            _save_history(doc, h)
        return out


def version_of(h: dict, vid: str, deleted: bool = False) -> dict:
    v = next((x for x in h['versions'] if x.get('id') == vid and (deleted or not x.get('deleted'))), None)
    if not v:
        raise CanvasError(f'没有这个版本:{vid or "(空)"}', 404, en=f'No such version: {vid or "(empty)"}')
    return v


def _next_vid(h: dict) -> str:
    n = max([int(v['id'][1:]) for v in h['versions'] if re.fullmatch(r'v\d+', str(v.get('id') or ''))] + [-1])
    return f'v{n + 1:03d}'


def _write_thumb(doc: Path, vid: str, im) -> str:
    Image = _pil()
    t = im.convert('RGBA' if has_alpha(im) else 'RGB')
    t.thumbnail((THUMB_EDGE, THUMB_EDGE), Image.LANCZOS)
    if t.mode == 'RGBA':
        bg = Image.new('RGB', t.size, (255, 255, 255))
        bg.paste(t, mask=t.split()[-1])
        t = bg
    name = f'{vid}.thumb.jpg'
    t.save(doc / name, 'JPEG', quality=82)
    return name


def _add_version(doc: Path, h: dict, data: bytes, *, op: str, parent: str | None, **meta) -> dict:
    """写一个新版本文件并登记(调用方须在 mutate 里)。data 是最终要落盘的字节。"""
    im = load_image(data)
    vid = _next_vid(h)
    suffix = Path(h.get('source') or 'x.png').suffix.lower() or '.png'
    name = f'{vid}{suffix}'
    (doc / name).write_bytes(data)
    rec = {'id': vid, 'file': name, 'thumb': _write_thumb(doc, vid, im), 'op': op, 'parent': parent, 'created_at': now_iso(),
           'width': im.size[0], 'height': im.size[1], 'bytes': len(data), 'encoding': encoding_of(data),
           'sha256': hashlib.sha256(data).hexdigest()}
    rec.update({k: v for k, v in meta.items() if v not in (None, '', [], {})})
    h['versions'].append(rec)
    return rec


def open_doc(base: Path, rel: str, kind: str = '', create: bool = True) -> tuple[Path, dict]:
    """打开(必要时新建)一张图的画板:首次把当前图存为 v000;原路径上的图与所有版本都对不上时收为「外部更新」版本。
    返回 (画板目录, 台账)。rel 是 <key>_revN 这类由画板登记出去的文件时,回到原图的那份画板。"""
    rel = safe_rel(base, rel)
    opened = rel
    rel = _aliases(base).get(rel, rel)
    if rel != opened and not (base / rel).is_file():
        rel = opened                                   # 原图已不在:就地另起一份
    doc = doc_dir_of(base, rel)
    if not (doc / 'history.json').is_file() and not create:
        raise CanvasError('这张图还没有画板记录', 404, en='This image has no canvas record yet')

    def _sync(h: dict):
        loc = locate(rel, kind or h.get('kind') or '')   # 页面没带类别(如 CLI)时沿用上次记下的(服装 / 封面这类路径判不出的细分)
        if not h.get('source'):
            h.update({'source': rel, 'created_at': now_iso()})
        h.update({'storage': loc['storage'], 'kind': loc['kind'],
                  'meta': {k: v for k, v in loc.items() if k not in ('storage', 'kind')}})
        data = (base / rel).read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        hit = next((v for v in h['versions'] if v.get('sha256') == sha and not v.get('deleted')), None)
        if hit is None:
            first = not h['versions']
            hit = _add_version(doc, h, data, op='original' if first else 'external', parent=None if first else h.get('disk'),
                               source_mtime=int((base / rel).stat().st_mtime))
        h['disk'] = hit['id']
        if h['storage'] != 'plate' or not h.get('final'):
            h['final'] = hit['id']                     # 固定路径的图:原路径上的那一版就是最终版
        return h

    h = mutate(doc, _sync)
    if opened != rel:
        h['opened'] = opened
    return doc, h


# ---------------------------------------------------------------- 圈选区域 → 蒙版 / 带圈标注图
def _clamp01(v) -> float:
    try:
        return min(1.0, max(0.0, float(v)))
    except (TypeError, ValueError):
        return 0.0


def norm_regions(raw) -> list[dict]:
    """页面传来的区域清单 → 校验后的 [{n, shape, x, y, w, h | points, width, text}](坐标全是 0..1 归一化)。"""
    out = []
    for r in (raw if isinstance(raw, list) else [])[:MAX_REGIONS]:
        if not isinstance(r, dict):
            continue
        shape = str(r.get('shape') or '')
        rec = {'n': len(out) + 1, 'shape': shape, 'text': str(r.get('text') or '').strip()[:MAX_TEXT]}
        if shape in ('rect', 'ellipse'):
            x, y, w, h = (_clamp01(r.get(k)) for k in ('x', 'y', 'w', 'h'))
            w, h = min(w, 1 - x), min(h, 1 - y)
            if w < 0.004 or h < 0.004:
                continue
            rec.update({'x': x, 'y': y, 'w': w, 'h': h})
        elif shape in ('lasso', 'brush'):
            pts = [[_clamp01(p[0]), _clamp01(p[1])] for p in (r.get('points') or [])
                   if isinstance(p, (list, tuple)) and len(p) >= 2][:4000]
            if len(pts) < (3 if shape == 'lasso' else 1):
                continue
            rec['points'] = pts
            if shape == 'brush':
                rec['width'] = min(0.3, max(0.004, float(r.get('width') or 0.03)))
        else:
            continue
        out.append(rec)
    return out


def region_bbox(r: dict) -> tuple[float, float, float, float]:
    if r['shape'] in ('rect', 'ellipse'):
        return r['x'], r['y'], r['x'] + r['w'], r['y'] + r['h']
    xs, ys = [p[0] for p in r['points']], [p[1] for p in r['points']]
    pad = r.get('width', 0) / 2 if r['shape'] == 'brush' else 0
    return max(0.0, min(xs) - pad), max(0.0, min(ys) - pad), min(1.0, max(xs) + pad), min(1.0, max(ys) + pad)


def region_where(r: dict) -> str:
    """区域位置的文字说法(写进提示词,模型看不清圈时兜底):upper left, about x 12–38%, y 20–55% of the frame。"""
    x0, y0, x1, y1 = region_bbox(r)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    col = 'left' if cx < 0.36 else 'right' if cx > 0.64 else 'centre'
    row = 'upper' if cy < 0.36 else 'lower' if cy > 0.64 else 'middle'
    where = 'centre' if (row, col) == ('middle', 'centre') else f'{row} {col}'
    return f'{where} of the frame, about x {round(x0 * 100)}–{round(x1 * 100)}%, y {round(y0 * 100)}–{round(y1 * 100)}%'


def _draw_region(draw, r: dict, size: tuple[int, int], fill: int, grow: float = 0.0) -> None:
    """把一个区域画进 L 蒙版;grow(像素)把形状向外扩一圈(画描边的外沿用)。"""
    W, H = size
    if r['shape'] in ('rect', 'ellipse'):
        box = [r['x'] * W - grow, r['y'] * H - grow, (r['x'] + r['w']) * W + grow, (r['y'] + r['h']) * H + grow]
        (draw.rectangle if r['shape'] == 'rect' else draw.ellipse)(box, fill=fill)
        return
    pts = [(p[0] * W, p[1] * H) for p in r['points']]
    if r['shape'] == 'lasso':
        draw.polygon(pts, fill=fill)
        if grow:
            draw.line(pts + [pts[0]], fill=fill, width=max(1, int(grow * 2)), joint='curve')
        return
    width = max(2, int(r.get('width', 0.03) * min(W, H) + grow * 2))
    if len(pts) > 1:
        draw.line(pts, fill=fill, width=width, joint='curve')
    rad = width / 2
    for x, y in (pts[0], pts[-1]) if len(pts) > 1 else pts:
        draw.ellipse([x - rad, y - rad, x + rad, y + rad], fill=fill)


def render_mask(size: tuple[int, int], regions: list[dict]):
    """区域并集的 L 蒙版(255 = 可改)。"""
    from PIL import Image, ImageDraw
    m = Image.new('L', size, 0)
    d = ImageDraw.Draw(m)
    for r in regions:
        _draw_region(d, r, size, 255)
    return m


def _font(px: int):
    from PIL import ImageFont
    try:
        return ImageFont.load_default(size=px)
    except TypeError:  # pragma: no cover  Pillow < 10.1
        return ImageFont.load_default()


def render_marked(im, regions: list[dict]):
    """带圈标注图:原图上按区域画彩色描边(只描边、不盖住圈内内容)+ 编号圆标。长边压到 MARKED_EDGE。"""
    from PIL import Image
    out = im.convert('RGB').copy()
    if max(out.size) > MARKED_EDGE:
        out.thumbnail((MARKED_EDGE, MARKED_EDGE), Image.LANCZOS)
    return _paint_marks(out, regions)


def render_markup(size: tuple[int, int], regions: list[dict]):
    """标注层(GPT Image 2.6 的 markup):与原图同尺寸的透明 PNG,只有彩色描边 + 编号圆标,其余全透明。"""
    from PIL import Image
    return _paint_marks(Image.new('RGBA', size, (0, 0, 0, 0)), regions)


def _paint_marks(out, regions: list[dict]):
    """在 out(RGB 或 RGBA)上按区域画彩色描边 + 编号圆标,返回 out。"""
    from PIL import Image, ImageChops, ImageDraw
    W, H = out.size
    lw = max(3, min(W, H) // 220)
    for r in regions:
        color = REGION_COLORS[(r['n'] - 1) % len(REGION_COLORS)]
        inner, outer = Image.new('L', (W, H), 0), Image.new('L', (W, H), 0)
        _draw_region(ImageDraw.Draw(inner), r, (W, H), 255)
        _draw_region(ImageDraw.Draw(outer), r, (W, H), 255, grow=lw)
        out.paste(color, mask=ImageChops.subtract(outer, inner))
    d = ImageDraw.Draw(out)
    rad = max(13, min(W, H) // 42)
    font = _font(int(rad * 1.25))
    for r in regions:
        color = REGION_COLORS[(r['n'] - 1) % len(REGION_COLORS)]
        x0, y0, _, _ = region_bbox(r)
        cx = min(max(x0 * W, rad + 2), W - rad - 2)
        cy = min(max(y0 * H, rad + 2), H - rad - 2)
        d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], fill=color, outline='white', width=2)
        try:
            d.text((cx, cy), str(r['n']), fill='white', font=font, anchor='mm', stroke_width=1, stroke_fill='black')
        except (ValueError, TypeError):  # pragma: no cover  旧版 Pillow 的位图默认字体不支持 anchor
            d.text((cx - rad / 3, cy - rad / 2), str(r['n']), fill='white', font=font)
    return out


def lock_outside(src, out, regions: list[dict]):
    """圈外锁定:模型返回的整图只取圈内(边缘羽化)贴回原图。返回 (合成图, drift, applied)。
    drift = 圈外(扩了一圈之后)原图与模型返回图的平均差(0..1);返回图与原图画幅差超过 3% 时无法对位,不合成(applied=False)。"""
    from PIL import Image, ImageChops, ImageFilter, ImageStat
    W, H = src.size
    if abs(out.size[0] / out.size[1] - W / H) / (W / H) > 0.03:
        return out, None, False
    res = out.convert('RGB')
    if res.size != (W, H):
        res = res.resize((W, H), Image.LANCZOS)
    mask = render_mask((W, H), regions)
    # 蒙版在缩小的图上扩边 + 羽化再放回原尺寸:4K 图上直接跑 MaxFilter / GaussianBlur 要好几秒
    sw = min(1024, W)
    small = mask.resize((sw, max(1, round(H * sw / W))), Image.BILINEAR)
    k = max(3, (min(small.size) // 60) | 1)
    grown = small.filter(ImageFilter.MaxFilter(k))
    soft = grown.filter(ImageFilter.GaussianBlur(max(1.5, min(small.size) / 140))).resize((W, H), Image.BILINEAR)
    base = src.convert('RGB')
    comp = Image.composite(res, base, soft)
    outside = ImageChops.invert(grown.filter(ImageFilter.MaxFilter(k)))
    drift = None
    if ImageStat.Stat(outside).sum[0] > 0:
        diff = ImageChops.difference(base.resize(small.size, Image.BILINEAR).convert('L'),
                                     res.resize(small.size, Image.BILINEAR).convert('L'))
        drift = round(ImageStat.Stat(diff, mask=outside.point(lambda v: 255 if v > 127 else 0)).mean[0] / 255, 4)
    if has_alpha(src):
        comp = comp.convert('RGBA')
        comp.putalpha(src.convert('RGBA').split()[-1])
    return comp, drift, True


# ---------------------------------------------------------------- 参考图托盘
def add_ref(base: Path, doc: Path, *, data: bytes | None = None, filename: str = '', library_rel: str = '', note: str = '') -> dict:
    """上传一张参考图(data)或从项目库里选一张(library_rel,不复制,只记路径)进托盘。返回 {n, file, name, note, source}。"""
    if data is not None:
        if len(data) > 30 * 1024 * 1024:
            raise CanvasError('参考图超过 30 MB', en='The reference image is larger than 30 MB')
        if encoding_of(data) == 'OTHER':
            raise CanvasError('参考图不是 PNG / JPEG / WebP', en='The reference image is not PNG / JPEG / WebP')
        load_image(data)

    def _do(h: dict):
        if sum(1 for r in h['refs'] if not r.get('removed')) >= 24:
            raise CanvasError('参考图托盘已满(24 张),先删掉不用的', en='The reference tray is full (24 images); remove the ones you no longer need')
        n = int(h.get('ref_seq') or 0) + 1
        h['ref_seq'] = n
        if data is not None:
            stem = re.sub(r'[^\w\-.]+', '_', Path(filename or 'ref.png').name)[-60:] or 'ref.png'
            if Path(stem).suffix.lower() not in IMG_EXTS:
                stem += '.png'
            (doc / 'refs').mkdir(exist_ok=True)
            out = doc / 'refs' / f'{n:02d}_{stem}'
            out.write_bytes(data)
            rel, source, name = out.relative_to(base).as_posix(), 'upload', Path(filename or stem).name
        else:
            rel = safe_rel(base, library_rel)
            source, name = 'library', rel
        rec = {'n': n, 'file': rel, 'name': name, 'note': str(note or '').strip()[:300], 'source': source, 'added_at': now_iso()}
        h['refs'].append(rec)
        return rec
    return mutate(doc, _do)


def update_ref(doc: Path, n: int, *, note: str | None = None, remove: bool = False) -> dict:
    def _do(h: dict):
        rec = next((r for r in h['refs'] if r.get('n') == int(n) and not r.get('removed')), None)
        if not rec:
            raise CanvasError(f'没有这张参考图:{n}', 404, en=f'No such reference image: {n}')
        if remove:
            rec['removed'] = True      # 编号不回收:历史任务里的 @图N 仍然指得清
        elif note is not None:
            rec['note'] = str(note).strip()[:300]
        return rec
    return mutate(doc, _do)


def library_images(base: Path, query: str = '', limit: int = 300) -> list[dict]:
    """「从项目库选」的候选:人物 / 生物 / 道具 / 场景概念图(不含 candidates 等子目录与全景、世界模型)+ 分镜背景图 + refs/ 里的图片。"""
    q = (query or '').strip().lower()
    groups = []
    for sub, label in (('characters', 'characters'), ('creatures', 'creatures'), ('props', 'props'), ('scenes', 'scenes')):
        d = base / 'assets' / 'concepts' / sub
        items = []
        for ent in (sorted(p for p in d.iterdir() if p.is_dir()) if d.is_dir() else []):
            files = sorted(f for f in ent.iterdir() if f.is_file() and f.suffix.lower() in IMG_EXTS)
            if sub == 'scenes' and (ent / 'plates').is_dir():
                files += sorted(f for f in (ent / 'plates').iterdir() if f.is_file() and f.suffix.lower() == '.png')
            for f in files:
                rel = f.relative_to(base).as_posix()
                if not q or q in rel.lower():
                    items.append({'file': rel, 'name': f'{ent.name}/{f.relative_to(ent).as_posix()}'})
        if items:
            groups.append({'group': label, 'items': items})
    rd = base / 'refs'
    items = [{'file': f.relative_to(base).as_posix(), 'name': f.relative_to(rd).as_posix()}
             for f in (sorted(rd.rglob('*')) if rd.is_dir() else [])
             if f.is_file() and f.suffix.lower() in IMG_EXTS and (not q or q in f.as_posix().lower())]
    if items:
        groups.append({'group': 'refs', 'items': items})
    left = limit
    for g in groups:
        g['total'] = len(g['items'])
        g['items'] = g['items'][:max(0, left)]
        left -= len(g['items'])
    return [g for g in groups if g['items']]


# ---------------------------------------------------------------- 任务
def _job_dir(doc: Path, jid: str) -> Path:
    if not re.fullmatch(r'j[0-9a-z\-]{6,40}', jid or ''):
        raise CanvasError('任务号不合法', en='Invalid job id')
    return doc / 'jobs' / jid


def load_job(doc: Path, jid: str) -> dict:
    try:
        j = json.loads((_job_dir(doc, jid) / 'job.json').read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise CanvasError(f'没有这个任务:{jid}', 404, en=f'No such job: {jid}') from None
    return j


def save_job(doc: Path, job: dict) -> dict:
    job['updated_at'] = now_iso()
    job['updated_ts'] = time.time()
    d = _job_dir(doc, job['id'])
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / 'job.json.tmp'
    tmp.write_text(json.dumps(job, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, d / 'job.json')
    return job


def set_job(doc: Path, jid: str, **patch) -> dict:
    job = load_job(doc, jid)
    job.update(patch)
    return save_job(doc, job)


def recent_jobs(doc: Path, h: dict, n: int = 6, lane: str = 'jobs') -> list[dict]:
    out = []
    for jid in list(h.get(lane) or [])[-n:]:
        try:
            out.append(load_job(doc, jid))
        except CanvasError:
            continue
    return out


def active_job(doc: Path, h: dict, run_ended=None, lane: str = 'jobs') -> dict | None:
    """这张图在某条通道(LANES)上还在跑的任务(每条通道同时只跑一个)。顺手收拾已经死掉的:长时间没更新的,以及 Agent 已结束却没交提示词的
    (run_ended(run_id) → None 未结束 / 结束原因文本,由宿主按运行记录判断)。"""
    stale = MOTION_STALE_S if lane == 'motion_jobs' else STALE_S
    for job in reversed(recent_jobs(doc, h, 4, lane)):
        st = job.get('status')
        if st not in ACTIVE:
            continue
        age = time.time() - float(job.get('updated_ts') or 0)
        if st == 'drafting' and run_ended and job.get('run_id'):
            why = run_ended(job['run_id'])
            if why is not None:
                set_job(doc, job['id'], status='failed', error=f'Agent 已结束但没有提交提示词:{why}'[:500],
                        error_en=f'The agent finished without submitting a prompt: {why}'[:500])
                continue
        if age > stale.get(st, 1800):
            waiting = st == 'awaiting_confirm'
            set_job(doc, job['id'], status='cancelled' if waiting else 'failed',
                    error='待确认的提示词超过一天未确认,已取消' if waiting else '任务长时间没有进展,已按失败处理',
                    error_en='The prompt was not confirmed within a day; cancelled' if waiting else 'The job made no progress for a long time; marked as failed')
            continue
        return job
    return None


def _new_job(doc: Path, h: dict, payload: dict) -> dict:
    jid = f"j{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}-{os.urandom(2).hex()}"
    job = {'id': jid, 'created_at': now_iso(), 'source': h['source'], 'doc': doc.name, **payload}
    save_job(doc, job)
    lane = LANES[job['op']]
    h[lane] = (h.get(lane) or [])[-40:] + [jid]
    return job


def resolve_mentions(text: str, image_no: dict[int, int]) -> str:
    """@图1 / @ref1 → [Image N](托盘里没有或本次没带的参考图保留原文,模型至少能看到用户写了什么)。"""
    return MENTION_RE.sub(lambda m: f'[Image {image_no[int(m.group(1))]}]' if int(m.group(1)) in image_no else m.group(0), text or '')


def compose_prompt(job: dict) -> str:
    """直接发送用的提示词,也是给 Agent 的骨架:图序固定 [Image 1] 原图、[Image 2] 带圈标注图(有圈选时)、其后是参考图;
    用户文字里的 @图N 按 job.images_by_ref(参考图编号 → 图序)换成 [Image N]。"""
    regions = job.get('regions') or []
    image_no = {int(k): v for k, v in (job.get('images_by_ref') or {}).items()}
    fix = lambda s: resolve_mentions(s, image_no).strip()   # noqa: E731
    # 风格测试(job.style,用户从风格库挑了一种画风写进整体说明):开头不再要求保持原图风格,改成「构图不动、按下文换画风」
    keep = ('Keep the framing, composition, camera angle, subjects and their positions exactly as in [Image 1], but change the visual style '
            'as instructed below (the requested style replaces the original rendering, colour treatment and lighting mood); '
            'leave everything else that is not mentioned below unchanged.' if job.get('style') else
            'Keep the framing, composition, camera angle, lighting, colour and style exactly as in [Image 1], '
            'and leave everything that is not mentioned below unchanged.')
    lines = [f'Edit [Image 1]. {keep} Return the complete image.']
    mode = job.get('region_mode') or 'marked'
    if regions:
        lines.append(REGION_INTRO[mode])
        for r in regions:
            lines.append(f"Region {r['n']}{region_tag(r, mode)} ({region_where(r)}): {fix(r.get('text')) or 'apply the overall instruction here.'}")
    overall = fix(job.get('text'))
    if overall:
        lines.append(('Overall instruction: ' if regions else 'Instruction: ') + overall)
    for i in job.get('images') or []:
        if i.get('role') == 'ref':
            lines.append(f"[Image {i['n']}] is a reference image" + (f": {i['note']}" if i.get('note') else '') + '.')
    if regions and job.get('lock'):
        lines.append(REGION_TAIL[mode])
    return '\n'.join(lines)


# 各传法在提示词里怎么交代圈选(compose_prompt);marked 一档与 2026-12-03 之前的模板逐字相同
REGION_INTRO = {
    'marked': '[Image 2] is a copy of [Image 1] with numbered coloured outlines marking where to edit. '
              'The outlines and numbers are guides only and must not appear in the result.',
    'bbox': 'Each region below is a box on 图 1 (that is [Image 1]), written as <bbox>x1 y1 x2 y2</bbox> on a 0–999 grid '
            'with 0,0 at the top left.',
    'mask': 'The edit mask covers the regions below.',
    'markup': 'The markup layer drawn over [Image 1] shows numbered coloured outlines marking where to edit. '
              'The outlines and numbers are guides only and must not appear in the result.',
    'boxes': 'Each region below is tied to the bounding box with the same tag.',
}
REGION_TAIL = {'marked': 'Change only the marked regions.', 'bbox': 'Change only the boxed regions.',
               'mask': 'Change only the masked area.', 'markup': 'Change only the marked regions.', 'boxes': 'Change only the boxed regions.'}


def ark_bbox(r: dict) -> str:
    """区域外接矩形 → 方舟 Seedream 交互编辑的坐标框(0–999 归一化,左上 0,0;官方示例写法「图 1 <bbox>…</bbox>」)。"""
    def c(v: float) -> int:
        return min(999, max(0, round(v * 1000)))
    x0, y0, x1, y1 = region_bbox(r)
    return f'图 1 <bbox>{c(x0)} {c(y0)} {c(x1)} {c(y1)}</bbox>'


def box_label(r: dict) -> str:
    return f"region_{r['n']}"


def region_tag(r: dict, mode: str) -> str:
    """区域行里紧跟「Region N」的定位标签:bbox = 坐标框,boxes = <region_N>;其余传法没有。"""
    if mode == 'bbox':
        return ' at ' + ark_bbox(r)
    if mode == 'boxes':
        return f' <{box_label(r)}>'
    return ''


def ensure_region_tags(job: dict, prompt: str) -> str:
    """坐标框靠提示词里的标签对上区域:修图 Agent 或用户改提示词时丢了哪个区域的标签,就在开头补一行(坐标不变),不让框失效。"""
    mode = job.get('region_mode')
    if mode not in ('bbox', 'boxes'):
        return prompt
    missing = [r for r in job.get('regions') or []
               if (ark_bbox(r).split(' ', 2)[-1] if mode == 'bbox' else f'<{box_label(r)}>') not in prompt]
    if not missing:
        return prompt
    lead = [f"Region {r['n']} is at {ark_bbox(r)}." if mode == 'bbox' else f"Region {r['n']} is <{box_label(r)}>." for r in missing]
    return '\n'.join(lead + [prompt])


def region_boxes(job: dict) -> list[dict]:
    """FLUX.3 的 bounding_boxes:每个区域一框(0–1),description = 该区域说明(没写就用整体说明)。"""
    image_no = {int(k): v for k, v in (job.get('images_by_ref') or {}).items()}
    overall = resolve_mentions(job.get('text') or '', image_no).strip()
    out = []
    for r in job.get('regions') or []:
        x0, y0, x1, y1 = region_bbox(r)
        desc = resolve_mentions(r.get('text') or '', image_no).strip() or overall or 'the requested change'
        out.append({'label': box_label(r), 'description': desc[:500],
                    'box': {'x_min': round(x0, 4), 'y_min': round(y0, 4), 'x_max': round(x1, 4), 'y_max': round(y1, 4)}})
    return out


def region_support(provider: str, model: str) -> dict:
    """本次编辑的图像渠道怎么接收圈选({mode, precise, max_images},见 genmedia.image_region_support);
    渠道配置读不到时按没有原生通道处理(发带圈标注图),出图时 run_edit 会再报渠道不可用。"""
    try:
        return dict(channel_facts(provider, model).get('region') or {})
    except CanvasError:
        return {}


def norm_style(raw) -> dict | None:
    """风格测试标记 {id, name}:页面在整体说明里还留着从风格库选的那段风格描述时才带;只影响这一次编辑,不碰项目设定的画面风格。"""
    if not isinstance(raw, dict):
        return None
    name = str(raw.get('name') or '').strip()[:MAX_STYLE_NAME]
    return {'id': str(raw.get('id') or '').strip()[:64], 'name': name} if name else None


def create_edit_job(base: Path, doc: Path, payload: dict, *, run_ended=None) -> dict:
    """建一个编辑任务:校验 → 画蒙版 / 带圈标注图 / 各区域裁切图 → 写 job.json(状态由调用方按发送方式定)。
    payload: {parent, regions, text, refs:[n…], provider, model, lock, mode: agent|direct, preview, nsfw, style, precise}。
    nsfw = 用户在画板工具栏打开了 🔞(宿主已把 provider / model 换成 NSFW 备用图像渠道),记进任务供派单 / 出图子进程路由。
    style = 风格测试 {id, name}(norm_style),提示词开头改成换画风的说法,任务与版本记下风格名。
    有圈选时按渠道定圈选传法 region_mode(REGION_MODES);precise = Ideogram「精确局部编辑」,只在该传法支持时记下。"""
    from PIL import Image
    regions = norm_regions(payload.get('regions'))
    text = str(payload.get('text') or '').strip()[:MAX_TEXT]
    if not text and not any(r['text'] for r in regions):
        raise CanvasError('写一下要改什么(整体说明或某个区域的说明)', en='Describe what to change (overall instruction or a region instruction)')
    mode = 'direct' if payload.get('mode') == 'direct' else 'agent'
    style = norm_style(payload.get('style'))
    support = region_support(str(payload.get('provider') or ''), str(payload.get('model') or '')) if regions else {}
    region_mode = (support.get('mode') or 'marked') if regions else ''
    precise = bool(payload.get('precise')) and region_mode == 'mask' and bool(support.get('precise'))

    def _do(h: dict):
        busy = active_job(doc, h, run_ended)
        if busy:
            raise CanvasError(f"这张图有任务还在进行({busy['id']}),等它结束再发", 409, en=f"A job is still running on this image ({busy['id']}); wait for it to finish")
        parent = version_of(h, str(payload.get('parent') or h.get('final') or ''))
        want = [int(n) for n in (payload.get('refs') or []) if str(n).isdigit()]
        refs = [r for r in h['refs'] if not r.get('removed') and r['n'] in want]
        if len(refs) > MAX_REFS:
            raise CanvasError(f'一次最多带 {MAX_REFS} 张参考图,现在勾了 {len(refs)} 张', en=f'At most {MAX_REFS} reference images per edit; {len(refs)} are ticked')
        missing = [r['file'] for r in refs if not (base / r['file']).is_file()]
        if missing:
            raise CanvasError('参考图文件不存在:' + '、'.join(missing), en='Reference image file not found: ' + ', '.join(missing))
        preview = bool(payload.get('preview'))
        # 直接发送:要先看提示词就停在待确认(提示词 = 模板),否则排队出图;经 Agent:等 Agent 交提示词
        status = 'drafting' if mode == 'agent' else ('awaiting_confirm' if preview else 'queued')
        job = _new_job(doc, h, {'op': 'edit', 'status': status, 'parent': parent['id'], 'mode': mode, 'preview': preview,
                                'lock': bool(payload.get('lock')) and bool(regions), 'text': text, 'regions': regions,
                                'provider': str(payload.get('provider') or ''), 'model': str(payload.get('model') or ''),
                                **({'region_mode': region_mode} if region_mode else {}), **({'precise': True} if precise else {}),
                                **({'region_max_images': support['max_images']} if region_mode and support.get('max_images') else {}),
                                **({'nsfw': True} if payload.get('nsfw') else {}), **({'style': style} if style else {})})
        jd = _job_dir(doc, job['id'])
        src = doc / parent['file']
        suffix = src.suffix
        shutil.copy2(src, jd / f'source{suffix}')
        rel = lambda p: p.relative_to(base).as_posix()   # noqa: E731
        images = [{'n': 1, 'role': 'source', 'file': rel(jd / f'source{suffix}')}]
        if regions:
            im = load_image(src.read_bytes())
            render_marked(im, regions).save(jd / 'marked.jpg', 'JPEG', quality=90)   # 不发给模型时也画:修图 Agent 靠它看位置
            render_mask(im.size, regions).save(jd / 'mask.png')
            if region_mode == 'marked':
                images.append({'n': 2, 'role': 'marked', 'file': rel(jd / 'marked.jpg')})
            else:
                job['marked'] = rel(jd / 'marked.jpg')
                job['mask'] = rel(jd / 'mask.png')
            if region_mode == 'markup':
                render_markup(im.size, regions).save(jd / 'markup.png')
                job['markup'] = rel(jd / 'markup.png')
            W, H = im.size
            for r in regions:
                x0, y0, x1, y1 = region_bbox(r)
                px, py = (x1 - x0) * 0.15 + 0.01, (y1 - y0) * 0.15 + 0.01
                crop = im.convert('RGB').crop((int(max(0, x0 - px) * W), int(max(0, y0 - py) * H),
                                               int(min(1, x1 + px) * W), int(min(1, y1 + py) * H)))
                crop.thumbnail((1024, 1024), Image.LANCZOS)
                crop.save(jd / f"region_{r['n']}.jpg", 'JPEG', quality=88)
                r['crop'] = rel(jd / f"region_{r['n']}.jpg")
        for r in refs:
            images.append({'n': len(images) + 1, 'role': 'ref', 'ref': r['n'], 'file': r['file'], 'note': r.get('note') or '', 'name': r.get('name')})
        job['images'] = images
        job['images_by_ref'] = {str(i['ref']): i['n'] for i in images if i['role'] == 'ref'}
        job['template_prompt'] = compose_prompt(job)
        if status == 'awaiting_confirm':
            job['prompt'] = job['template_prompt']
        job['parent_size'] = [parent['width'], parent['height']]
        return save_job(doc, job)
    return mutate(doc, _do)


def create_upscale_job(base: Path, doc: Path, payload: dict, *, run_ended=None) -> dict:
    """建一个放大任务。payload: {parent, mode: redraw|fidelity, provider, model, upscaler, width, height, nsfw}(nsfw 只对重绘放大)。
    目标宽高按原图画幅校正(高由宽推),必须比原图大;保真超分另核对该模型的最大倍数。"""
    mode = 'fidelity' if payload.get('mode') == 'fidelity' else 'redraw'

    def _do(h: dict):
        busy = active_job(doc, h, run_ended)
        if busy:
            raise CanvasError(f"这张图有任务还在进行({busy['id']}),等它结束再发", 409, en=f"A job is still running on this image ({busy['id']}); wait for it to finish")
        parent = version_of(h, str(payload.get('parent') or h.get('final') or ''))
        sw, sh = parent['width'], parent['height']
        try:
            w = int(payload.get('width') or 0)
        except (TypeError, ValueError):
            w = 0
        if w <= 0:
            raise CanvasError('缺少目标宽度', en='Missing target width')
        hgt = max(2, int(round(w * sh / sw / 2)) * 2)
        w = max(2, w // 2 * 2)
        if max(w, hgt) > MAX_EDGE:
            raise CanvasError(f'目标尺寸 {w}x{hgt} 超过单边上限 {MAX_EDGE}', en=f'Target size {w}x{hgt} exceeds the per-side limit of {MAX_EDGE}')
        if w * hgt < sw * sh * 1.05:
            raise CanvasError(f'目标尺寸 {w}x{hgt} 没有比当前 {sw}x{sh} 大', en=f'Target size {w}x{hgt} is not larger than the current {sw}x{sh}')
        rec = {'op': 'upscale', 'status': 'queued', 'parent': parent['id'], 'mode': mode, 'target': [w, hgt], 'parent_size': [sw, sh],
               'provider': str(payload.get('provider') or ''), 'model': str(payload.get('model') or ''),
               **({'nsfw': True} if payload.get('nsfw') and mode == 'redraw' else {})}
        if mode == 'fidelity':
            from modules import genmedia
            up = next((u for u in genmedia.image_upscalers() if u['id'] == str(payload.get('upscaler') or '')), None)
            if not up:
                raise CanvasError('没有选保真超分的模型', en='No fidelity upscaler selected')
            if not up['configured']:
                raise CanvasError(f"{up['label']} 需要 Fal API Key(「生成模型」页图像或视频的 Fal 标签页)", en=f"{up['id']} needs a Fal API key (Fal tab of image or video on the Generation Models page)")
            if max(w / sw, hgt / sh) > up['max_factor'] + 1e-6:
                raise CanvasError(f"{up['label']} 最多放大 {up['max_factor']} 倍", en=f"{up['id']} upscales at most {up['max_factor']}x")
            rec.update({'upscaler': up['id'], 'provider': up['provider'], 'model': up['id']})
        job = _new_job(doc, h, rec)
        jd = _job_dir(doc, job['id'])
        src = doc / parent['file']
        shutil.copy2(src, jd / f'source{src.suffix}')
        job['images'] = [{'n': 1, 'role': 'source', 'file': (jd / f'source{src.suffix}').relative_to(base).as_posix()}]
        return save_job(doc, job)
    return mutate(doc, _do)


# ---------------------------------------------------------------- 出图(code/canvas_edit.py 在子进程里调;generate / upscale 可注入,测试不联网)
@contextlib.contextmanager
def image_env(provider: str, model: str):
    """本次出图用指定的图像渠道 / 模型(空 = 全局);与 `genmedia image --provider/--model` 同一机制,只作用于当前进程。"""
    keys = ('VIDEOAGENTS_IMAGE_PROVIDER', 'VIDEOAGENTS_IMAGE_MODEL')
    saved = {k: os.environ.get(k) for k in keys}
    try:
        if provider:
            os.environ['VIDEOAGENTS_IMAGE_PROVIDER'] = provider
            if model:
                os.environ['VIDEOAGENTS_IMAGE_MODEL'] = model
            else:
                os.environ.pop('VIDEOAGENTS_IMAGE_MODEL', None)
        yield
    finally:
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


def channel_facts(provider: str, model: str) -> dict:
    """指定(或全局)图像渠道的生效配置摘要:{provider, model, limits, ref_capacity, region};配置读不到时抛 CanvasError。
    region = 圈选的原生传法(genmedia.image_region_support)。"""
    from modules import genmedia
    try:   # 显式传渠道 / 模型,不动环境变量:这个函数也在服务进程里被调(「放大」页查上限),改环境变量会串到同进程别的出图
        cfg = genmedia.get_config('image', provider, model)
    except Exception as e:  # noqa: BLE001
        raise CanvasError(f'图像渠道不可用:{e}', en=f'Image channel unavailable: {e}') from None
    if cfg.get('provider') in ('videoagents', 'rhapi'):
        name = str(cfg.get('model') or cfg.get('i2i') or '')
    else:
        name = str(cfg.get('model') or '')
    try:
        limits = genmedia.image_size_limits(cfg)
    except Exception:  # noqa: BLE001
        limits = {'mode': 'unknown'}
    return {'provider': cfg.get('provider') or '', 'model': name, 'limits': limits,
            'ref_capacity': genmedia.image_ref_capacity(cfg), 'region': genmedia.image_region_support(cfg)}


def _default_generate(prompt: str, output: str, refs: list[str], size: str, seed: int | None, region: dict | None = None) -> None:
    from modules import genmedia
    genmedia.generate_image(prompt, output, refs=refs, size=size, seed=seed, region=region)


def region_payload(base: Path, job: dict) -> dict | None:
    """随提示词一起交给 genmedia 的圈选附件(蒙版 / 标注层 / 坐标框);marked 与 bbox 只靠参考图 / 提示词,返回 None。"""
    mode = job.get('region_mode')
    if not job.get('regions') or mode not in ('mask', 'markup', 'boxes'):
        return None
    out: dict = {'mode': mode}
    if mode == 'mask':
        out['mask'] = str(base / job['mask'])
        if job.get('precise'):
            out['precise'] = True
    elif mode == 'markup':
        out['markup'] = str(base / job['markup'])
    else:
        out['boxes'] = region_boxes(job)
    return out


def _job_usage(jd: Path) -> dict | None:
    """本次出图的用量:genmedia 把接口返回的 usage 追加在输出目录的 usage_ledger.jsonl(目前只有火山 / BytePlus 图像接口返回),取最后一条。"""
    try:
        rec = json.loads((jd / 'usage_ledger.jsonl').read_text(encoding='utf-8').strip().splitlines()[-1])
    except Exception:  # noqa: BLE001
        return None
    out = {k: rec.get(k) for k in ('total_tokens', 'completion_tokens', 'generated_images') if rec.get(k)}
    return out or None


def _same_aspect(a: tuple[int, int], b: tuple[int, int], tol: float = 0.03) -> bool:
    return abs(a[0] / a[1] - b[0] / b[1]) / (b[0] / b[1]) <= tol


def _fail(doc: Path, jid: str, err: Exception):
    # error 中文、error_en 英文(有的话),宿主按界面语言取;渠道侧的报错原文没有英文版,原样给
    set_job(doc, jid, status='failed', error=str(err)[:800], error_en=str(getattr(err, 'en', '') or '')[:800])


def run_edit(base: Path, doc: Path, jid: str, prompt: str, *, generate=None, log=print) -> dict:
    """按提示词出一张编辑结果并落成新版本(编辑不改分辨率:模型返回的图按原图尺寸对位)。返回版本记录;失败把任务记 failed 后原样抛出。"""
    from PIL import Image
    job = load_job(doc, jid)
    if job.get('op') != 'edit':
        raise CanvasError(f'{jid} 不是编辑任务', en=f'{jid} is not an edit job')
    prompt = (prompt or '').strip()
    if not prompt:
        raise CanvasError('提示词为空', en='The prompt is empty')
    prompt = ensure_region_tags(job, prompt)
    job = set_job(doc, jid, status='running', prompt=prompt, error='', error_en='')
    try:
        import random
        jd = _job_dir(doc, jid)
        images = sorted(job['images'], key=lambda i: i['n'])
        refs = [str(base / i['file']) for i in images]
        src_bytes = (base / images[0]['file']).read_bytes()
        src = load_image(src_bytes)
        W, H = src.size
        with image_env(job.get('provider') or '', job.get('model') or ''):
            facts = channel_facts('', '')
            cap = facts['ref_capacity']
            if cap == 0:
                raise CanvasError(f"当前图像渠道 {facts['provider']} 没有配置图生图,无法以原图为参考编辑", en=f"The current image channel {facts['provider']} has no image-to-image configured, so it cannot edit with the original as reference")
            want_mode = job.get('region_mode') or 'marked'
            now_mode = ((facts.get('region') or {}).get('mode') or 'marked') if 'region' in facts else want_mode
            if job.get('regions') and want_mode != 'marked' and now_mode != want_mode:
                raise CanvasError(f"发送后图像渠道变了(现在是 {facts['provider']} {facts['model']}),这次圈选按「{want_mode}」方式准备,"
                                  "新渠道收不了;请重新发送",
                                  en=f"The image channel changed after sending (now {facts['provider']} {facts['model']}); this edit was "
                                     f"prepared for '{want_mode}' regions, which the new channel does not take. Send it again")
            rmax = job.get('region_max_images')
            if rmax and (cap is None or rmax < cap):
                cap = rmax
            if cap is not None and cap < len(refs):
                parts = '原图' + ('、带圈标注图' if any(i['role'] == 'marked' for i in images) else '') + f"、参考图 {sum(1 for i in images if i['role'] == 'ref')} 张"
                raise CanvasError(f"当前图像渠道 {facts['provider']} 的图生图一次只收 {cap} 张图,本次要带 {len(refs)} 张({parts});"
                                  "减少参考图或换一个模型",
                                  en=f"The current image channel {facts['provider']} accepts {cap} images per image-to-image request, but this edit "
                                     f"carries {len(refs)}; use fewer reference images or pick another model")
            from modules import genmedia
            rw, rh = genmedia.fit_image_request(facts['limits'], W, H)
            seed = random.randint(1, 2 ** 31 - 1)
            raw = jd / 'result.png'
            region = region_payload(base, job)
            log(f"[canvas] 编辑 {job['source']} ← {job['parent']}:{facts['provider']} {facts['model'] or '(默认模型)'},请求 {rw}x{rh},图 {len(refs)} 张"
                + (f",圈选按 {job.get('region_mode')} 传" if job.get('regions') else ''))
            (generate or _default_generate)(prompt, str(raw), refs, f'{rw}x{rh}', seed, **({'region': region} if region else {}))
        out = load_image(raw.read_bytes())
        model_size = list(out.size)
        regions = job.get('regions') or []
        lock = {'applied': False}
        raw_im = None
        if _same_aspect(out.size, (W, H)):
            if out.size != (W, H):
                out = out.resize((W, H), Image.LANCZOS)
            if job.get('lock') and regions:
                raw_im = out
                out, drift, applied = lock_outside(src, out, regions)
                lock = {'applied': applied, 'drift': drift, 'warn': bool(drift is not None and drift > DRIFT_WARN)}
        like = encoding_of(src_bytes)

        def _do(h: dict):
            v = _add_version(doc, h, encode_image(out, like), op='edit', parent=job['parent'], job=jid, mode=job.get('mode'),
                             provider=facts['provider'], model=facts['model'], prompt=prompt, text=job.get('text'),
                             regions=[{k: r[k] for k in r if k != 'crop'} for r in regions],
                             refs=[{'n': i['ref'], 'file': i['file'], 'note': i.get('note') or ''} for i in images if i['role'] == 'ref'],
                             seed=seed, model_size=model_size, lock=lock, usage=_job_usage(jd), nsfw=job.get('nsfw') or None,
                             region_mode=job.get('region_mode') or None, precise=job.get('precise') or None,
                             style=job.get('style') or None, aspect_changed=not _same_aspect(tuple(model_size), (W, H)) or None)
            if lock.get('applied') and raw_im is not None:
                name = f"{v['id']}.raw{Path(v['file']).suffix}"
                (doc / name).write_bytes(encode_image(raw_im, like))
                v['lock'] = {**lock, 'raw': name}
            return v
        ver = mutate(doc, _do)
        set_job(doc, jid, status='done', version=ver['id'])
        log(f"[canvas] 已存为 {ver['id']}({ver['width']}x{ver['height']})"
            + (f",圈外锁定,圈外差 {lock['drift']}" if lock.get('applied') else ''))
        return ver
    except Exception as e:
        _fail(doc, jid, e)
        raise


def run_upscale(base: Path, doc: Path, jid: str, *, generate=None, upscale=None, log=print) -> dict:
    """跑一个放大任务并落成新版本。重绘放大 = 图像模型以原图为唯一参考按固定提示词重出;保真超分 = genmedia.upscale_image。
    模型返回的图没有比原图大就判失败,不拿插值凑数。"""
    from PIL import Image
    job = load_job(doc, jid)
    if job.get('op') != 'upscale':
        raise CanvasError(f'{jid} 不是放大任务', en=f'{jid} is not an upscale job')
    job = set_job(doc, jid, status='running', error='', error_en='')
    try:
        from modules import genmedia
        jd = _job_dir(doc, jid)
        src_path = base / job['images'][0]['file']
        src_bytes = src_path.read_bytes()
        sw, sh = load_image(src_bytes).size
        tw, th = job['target']
        raw = jd / 'result.png'
        info = {'mode': job['mode'], 'target': [tw, th]}
        if job['mode'] == 'fidelity':
            res = (upscale or genmedia.upscale_image)(str(src_path), str(raw), job['upscaler'], tw, th)
            provider, model = res.get('provider') or job.get('provider'), res.get('model') or job.get('upscaler')
            info.update({'upscaler': job['upscaler'], 'model_size': res.get('model_size'), 'factor': res.get('factor')})
            out = load_image(raw.read_bytes())
        else:
            import random
            with image_env(job.get('provider') or '', job.get('model') or ''):
                facts = channel_facts('', '')
                if facts['ref_capacity'] == 0:
                    raise CanvasError(f"当前图像渠道 {facts['provider']} 没有配置图生图,无法以原图为参考放大", en=f"The current image channel {facts['provider']} has no image-to-image configured, so it cannot upscale with the original as reference")
                rw, rh = genmedia.fit_image_request(facts['limits'], tw, th)
                if facts['limits'].get('mode') == 'pixels' and rw * rh < sw * sh * 1.05:
                    raise CanvasError(f"{facts['provider']} {facts['model']} 在这个画幅下最大 {rw}x{rh},放不大当前的 {sw}x{sh}", en=f"{facts['provider']} {facts['model']} tops out at {rw}x{rh} for this aspect ratio, which is not larger than the current {sw}x{sh}")
                seed = random.randint(1, 2 ** 31 - 1)
                log(f"[canvas] 重绘放大 {job['source']} ← {job['parent']}:{facts['provider']} {facts['model'] or '(默认模型)'},{sw}x{sh} → 请求 {rw}x{rh}")
                (generate or _default_generate)(UPSCALE_PROMPT, str(raw), [str(src_path)], f'{rw}x{rh}', seed)
            provider, model = facts['provider'], facts['model']
            out = load_image(raw.read_bytes())
            info.update({'model_size': list(out.size), 'requested': [rw, rh], 'seed': seed})
            if _same_aspect(out.size, (sw, sh)) and out.size[0] * out.size[1] > rw * rh * 1.02:
                out = out.resize((rw, rh), Image.LANCZOS)
        if out.size[0] * out.size[1] < sw * sh * 1.05:
            raise CanvasError(f'模型返回 {out.size[0]}x{out.size[1]},没有比原图 {sw}x{sh} 大(该模型没有按请求尺寸出图)', en=f'The model returned {out.size[0]}x{out.size[1]}, which is not larger than the original {sw}x{sh} (it did not honour the requested size)')
        info['factor'] = info.get('factor') or round(out.size[0] / sw, 3)
        data = encode_image(out, encoding_of(src_bytes))
        ver = mutate(doc, lambda h: _add_version(doc, h, data, op='upscale', parent=job['parent'], job=jid, provider=provider, model=model,
                                                 upscale=info, usage=_job_usage(jd), nsfw=job.get('nsfw') or None,
                                                 aspect_changed=not _same_aspect(out.size, (sw, sh)) or None))
        set_job(doc, jid, status='done', version=ver['id'])
        log(f"[canvas] 已存为 {ver['id']}({ver['width']}x{ver['height']})")
        return ver
    except Exception as e:
        _fail(doc, jid, e)
        raise


# ---------------------------------------------------------------- 非 AI 操作:裁剪 / 翻转 / 旋转 / 缩放(同样记为版本)
def transform(base: Path, doc: Path, parent_id: str, op: str, params: dict | None = None) -> dict:
    from PIL import Image
    params = params or {}
    h = load_history(doc)
    parent = version_of(h, parent_id)
    data = (doc / parent['file']).read_bytes()
    im = load_image(data)
    W, H = im.size
    if op == 'crop':
        x, y, w, hh = (_clamp01(params.get(k)) for k in ('x', 'y', 'w', 'h'))
        box = (int(round(x * W)), int(round(y * H)), int(round(min(1.0, x + w) * W)), int(round(min(1.0, y + hh) * H)))
        if box[2] - box[0] < 32 or box[3] - box[1] < 32:
            raise CanvasError('选区太小:裁切后每边至少 32 px', en='Selection too small: each side must be at least 32 px after cropping')
        if (box[2] - box[0], box[3] - box[1]) == (W, H):
            raise CanvasError('选区等于整图,无需裁剪', en='The selection equals the whole image; nothing to crop')
        out, detail = im.crop(box), {'box_px': list(box)}
    elif op == 'flip_h':
        out, detail = im.transpose(Image.FLIP_LEFT_RIGHT), {}
    elif op == 'flip_v':
        out, detail = im.transpose(Image.FLIP_TOP_BOTTOM), {}
    elif op == 'rotate':
        deg = int(params.get('deg') or 0)
        if deg not in (90, 180, 270):
            raise CanvasError('旋转角度只能是 90 / 180 / 270', en='Rotation must be 90 / 180 / 270')
        out = im.transpose({90: Image.ROTATE_270, 180: Image.ROTATE_180, 270: Image.ROTATE_90}[deg])   # 顺时针
        detail = {'deg': deg}
    elif op == 'resize':
        try:
            w, hh = int(params.get('width') or 0), int(params.get('height') or 0)
        except (TypeError, ValueError):
            w = hh = 0
        if w < 16 or hh < 16 or max(w, hh) > MAX_EDGE:
            raise CanvasError(f'缩放尺寸须在 16 到 {MAX_EDGE} 之间', en=f'Resize dimensions must be between 16 and {MAX_EDGE}')
        if (w, hh) == (W, H):
            raise CanvasError('尺寸没有变化', en='The size is unchanged')
        out, detail = im.resize((w, hh), Image.LANCZOS), {'from': [W, H]}
    else:
        raise CanvasError(f'未知操作:{op}', en=f'Unknown operation: {op}')
    payload = encode_image(out, encoding_of(data))
    return mutate(doc, lambda hist: _add_version(doc, hist, payload, op='transform', parent=parent['id'], transform={'op': op, **detail}))


def unlock_version(base: Path, doc: Path, vid: str) -> dict:
    """圈外锁定的版本「改用整图」:取锁定前模型返回的整图另存一个版本(原版本保留)。"""
    h = load_history(doc)
    v = version_of(h, vid)
    raw = (v.get('lock') or {}).get('raw')
    if not raw or not (doc / raw).is_file():
        raise CanvasError('这个版本没有可用的整图(不是圈外锁定出的)', en='This version has no full-image result (it was not produced with outside-lock)')
    data = (doc / raw).read_bytes()
    keep = {k: v.get(k) for k in ('job', 'mode', 'provider', 'model', 'prompt', 'text', 'regions', 'refs', 'seed', 'model_size', 'nsfw', 'style')}
    return mutate(doc, lambda hist: _add_version(doc, hist, data, op='edit', parent=v.get('parent'), from_raw=vid,
                                                 lock={'applied': False, 'from_raw': vid}, **keep))


def delete_version(base: Path, doc: Path, vid: str) -> dict:
    """从历史里移除一个版本(文件挪进 trash/,不真删)。原图、最终版、原路径上的那一版、正在用作任务底图的版本不能删。"""
    def _do(h: dict):
        v = version_of(h, vid)
        if v.get('op') == 'original' or vid in (h.get('final'), h.get('disk')):
            raise CanvasError('原图 / 最终版不能删除', en='The original / final version cannot be deleted')
        if v.get('plate_key'):
            raise CanvasError(f"这个版本已登记为背景图 {v['plate_key']},不能删除", en=f"This version is registered as plate {v['plate_key']} and cannot be deleted")
        busy = active_job(doc, h)
        if busy and busy.get('parent') == vid:
            raise CanvasError('有任务正在用这个版本作底图', en='A running job is using this version as its base')
        trash = doc / 'trash'
        trash.mkdir(exist_ok=True)
        for name in (v.get('file'), v.get('thumb'), (v.get('lock') or {}).get('raw')):
            if name and (doc / name).is_file():
                os.replace(doc / name, trash / name)
        v['deleted'] = now_iso()
        return {'ok': True, 'id': vid}
    return mutate(doc, _do)


# ---------------------------------------------------------------- 动图:以某个版本为参考图生成视频(code/canvas_edit.py motion 在子进程里跑)
MOTION_TAG_RE = re.compile(r'@\s*(?:image|picture)\s*\d|\[image\s*\d|<picture\s*\d', re.I)


def motion_aspect(w: int, h: int) -> str:
    """参考图画幅 → 最接近的常用视频画幅(按长宽比的对数距离取)。参考图模式下渠道不会自动跟随图的比例,所以由宿主定好传过去。"""
    import math
    r = math.log(w / h)
    return min(MOTION_ASPECTS, key=lambda a: abs(math.log(int(a.split(':')[0]) / int(a.split(':')[1])) - r))


def is_square(w: int, h: int) -> bool:
    return bool(w and h) and abs(w - h) <= max(w, h) * ORBIT_SQUARE_TOL


def motion_template(text: str, n_refs: int) -> str:
    """直接发送的提示词:用户写的原话;没用 @Image N 点名参考图时,开头补一句参考图说明(多参考图模式下模型靠它把图和文字对上)。"""
    text = (text or '').strip()
    if MOTION_TAG_RE.search(text):
        return text
    head = 'Use @Image 1 as the reference image: keep its subjects, their appearance, the setting and the visual style.'
    if n_refs > 1:
        head += ' @Image 2 is a second reference image.'
    return f'{head}\n{text}'


def _motion_ref_image(src: Path, stem: Path) -> Path:
    """参考图 / 首尾帧送视频模型前的那份:不大(长边 ≤ MOTION_REF_EDGE、≤ 2 MB)、无透明的 JPEG / PNG 原样复制;
    其余(4K 放大版、带透明的 PNG、WebP)压成长边 ≤ MOTION_REF_EDGE 的 JPEG(透明处垫白)。返回写出的路径。"""
    Image = _pil()
    data = src.read_bytes()
    im = load_image(data)
    enc = encoding_of(data)
    if enc in ('JPEG', 'PNG') and not has_alpha(im) and max(im.size) <= MOTION_REF_EDGE and len(data) <= PNG_MAX_BYTES:
        out = stem.with_suffix('.jpg' if enc == 'JPEG' else '.png')
        out.write_bytes(data)
        return out
    rgb = im.convert('RGBA') if has_alpha(im) else im.convert('RGB')
    if rgb.mode == 'RGBA':
        bg = Image.new('RGB', rgb.size, (255, 255, 255))
        bg.paste(rgb, mask=rgb.split()[-1])
        rgb = bg
    if max(rgb.size) > MOTION_REF_EDGE:
        rgb.thumbnail((MOTION_REF_EDGE, MOTION_REF_EDGE), Image.LANCZOS)
    out = stem.with_suffix('.jpg')
    rgb.save(out, 'JPEG', quality=92)
    return out


def create_motion_job(base: Path, doc: Path, payload: dict, *, run_ended=None) -> dict:
    """建一个动图任务。payload: {image_mode, parent, ref2, last, text, provider, model, duration, resolution, audio,
    mode: agent|direct, preview, nsfw, draft_only}。parent = 页面上正在查看的版本:
    image_mode=ref(默认)时作参考图 @Image 1,ref2 = 第二张参考图 @Image 2(可选);image_mode=frames 时作首帧,last = 尾帧(必选,另一个版本)。
    provider / model 空 = 跟随全局视频设置(宿主已校验 / 换成 NSFW 备用渠道)。
    直接发送:用户写的提示词发给视频模型(参考图模式没点名 @Image 1 时开头补一句参考图说明,motion_template;首尾帧模式原样);
    经 Agent:画板动图 Agent 看图(和用户的描述)写提示词,用户没写描述也行。
    draft_only(「🎲 让语言模型写一段」)= 只让 Agent 看图写一段提示词填回页面,不出视频(走单独的提示词通道)。
    image_mode=orbit(360° 环绕):parent 须是正方形、provider / model 须是 ORBIT_CHANNELS 之一;提示词 / 时长 / 声音按 LoRA 写死,直接发送,不收 🔞。"""
    text = str(payload.get('text') or '').strip()[:MAX_TEXT]
    draft = bool(payload.get('draft_only'))
    image_mode = str(payload.get('image_mode') or 'ref')
    if image_mode not in MOTION_IMAGE_MODES:
        raise CanvasError(f'生成方式只能是参考图、首尾帧或 360° 环绕,收到 {image_mode}',
                          en=f'The mode must be reference image, first/last frames or 360° orbit, got {image_mode}')
    orbit = image_mode == 'orbit'
    if orbit:
        if draft:
            raise CanvasError('360° 环绕的提示词是固定的,不用让语言模型写', en='The 360° orbit prompt is fixed; there is nothing for the language model to write')
        if (str(payload.get('provider') or ''), str(payload.get('model') or '')) not in ORBIT_CHANNELS:
            raise CanvasError(f'360° 环绕只能用 VideoAgents 的 {ORBIT_VIDEOAGENTS_PROFILE},或本地 ComfyUI 的 {Path(ORBIT_COMFY_WORKFLOW).name}',
                              en=f'360° orbit only runs on VideoAgents {ORBIT_VIDEOAGENTS_PROFILE} or local ComfyUI {Path(ORBIT_COMFY_WORKFLOW).name}')
    mode = 'direct' if orbit or (payload.get('mode') == 'direct' and not draft) else 'agent'
    if mode == 'direct' and not text and not orbit:
        raise CanvasError('直接发送要先写视频提示词(或取消勾选「直接发送」,交给 Agent 看图写)',
                          en='Write a video prompt before sending directly (or untick "send directly" and let the agent write one from the image)')
    try:
        duration = ORBIT_DURATION if orbit else int(round(float(payload.get('duration') or 0)))
    except (TypeError, ValueError):
        duration = 0
    if not MOTION_MIN_S <= duration <= MOTION_MAX_S:
        raise CanvasError(f'视频时长须在 {MOTION_MIN_S}–{MOTION_MAX_S} 秒之间', en=f'The video length must be {MOTION_MIN_S}–{MOTION_MAX_S} seconds')
    resolution = ORBIT_RESOLUTION if orbit else str(payload.get('resolution') or '').strip().lower()
    if resolution not in MOTION_RESOLUTIONS:
        raise CanvasError('分辨率只能是 ' + ' / '.join(MOTION_RESOLUTIONS), en='Resolution must be ' + ' / '.join(MOTION_RESOLUTIONS))
    lane = 'prompt_jobs' if draft else 'motion_jobs'

    def _do(h: dict):
        busy = active_job(doc, h, run_ended, lane)
        if busy:
            if draft:
                raise CanvasError(f"Agent 还在写上一段提示词({busy['id']}),等它写完再点", 409,
                                  en=f"The agent is still writing the previous prompt ({busy['id']}); wait for it to finish")
            raise CanvasError(f"这张图有动图任务还在进行({busy['id']}),等它结束再发", 409,
                              en=f"A video job is still running on this image ({busy['id']}); wait for it to finish")
        parent = version_of(h, str(payload.get('parent') or h.get('final') or ''))
        if orbit and not is_square(parent['width'], parent['height']):
            raise CanvasError(f"360° 环绕要正方形的图:当前版本 {parent['id']} 是 {parent['width']}×{parent['height']}。"
                              '先裁成正方形(1:1),存为新版本后再生成',
                              en=f"360° orbit needs a square image: version {parent['id']} is {parent['width']}×{parent['height']}. "
                                 'Crop it to a square (1:1) as a new version first')
        ref2 = version_of(h, str(payload['ref2'])) if payload.get('ref2') and image_mode == 'ref' else None
        last = version_of(h, str(payload['last'])) if payload.get('last') and image_mode == 'frames' else None
        if image_mode == 'frames' and not last:
            raise CanvasError('首尾帧模式要选一个版本作尾帧', en='First/last-frame mode needs a version picked as the last frame')
        if (ref2 or last) and (ref2 or last)['id'] == parent['id']:
            raise CanvasError('第二张图和正在查看的是同一个版本', en='The second image is the same version as the one being viewed')
        preview = bool(payload.get('preview')) and not draft and not orbit
        status = 'drafting' if mode == 'agent' else ('awaiting_confirm' if preview else 'queued')
        job = _new_job(doc, h, {'op': 'motion_prompt' if draft else 'motion', 'status': status, 'parent': parent['id'], 'mode': mode,
                                'preview': preview, 'text': '' if orbit else text,
                                'provider': str(payload.get('provider') or ''), 'model': str(payload.get('model') or ''),
                                'duration': duration, 'resolution': resolution, 'aspect': motion_aspect(parent['width'], parent['height']),
                                'audio': bool(payload.get('audio')) and not orbit, 'image_mode': image_mode,
                                **({'ref2': ref2['id']} if ref2 else {}), **({'last': last['id']} if last else {}),
                                **({'nsfw': True} if payload.get('nsfw') and not orbit else {})})
        jd = _job_dir(doc, job['id'])
        rel = lambda p: p.relative_to(base).as_posix()   # noqa: E731
        # 360° 环绕只存一张:出视频时按渠道决定它当首帧、尾帧还是参考图(orbit_inputs)
        pick = ([(parent, 'ref', 'ref1'), (ref2, 'ref', 'ref2')] if image_mode == 'ref' else [(parent, 'first', 'first')] if orbit
                else [(parent, 'first', 'first'), (last, 'last', 'last')])
        job['images'] = [{'n': n, 'role': role, 'version': v['id'], 'file': rel(_motion_ref_image(doc / v['file'], jd / stem))}
                         for n, (v, role, stem) in enumerate([x for x in pick if x[0]], 1)]
        job['parent_size'] = [parent['width'], parent['height']]
        if mode == 'direct':
            job['template_prompt'] = (ORBIT_PROMPT if orbit else motion_template(text, len(job['images'])) if image_mode == 'ref'
                                      else text)
            if preview:
                job['prompt'] = job['template_prompt']
        return save_job(doc, job)
    return mutate(doc, _do)


def submit_motion_prompt(doc: Path, jid: str, prompt: str) -> dict:
    """画板动图 Agent 交提示词(code/canvas_edit.py motion --prompt-file)。只存提示词、不出视频——几分钟的视频由宿主在 Agent 本轮结束后起进程出:
    「🎲 写一段」的任务 → done(页面把提示词填回输入框);勾了「发送前先看提示词」→ awaiting_confirm;其余 → queued(宿主接手出视频)。"""
    job = load_job(doc, jid)
    if job.get('op') not in ('motion', 'motion_prompt'):
        raise CanvasError(f'{jid} 不是动图任务', en=f'{jid} is not a video job')
    if job.get('status') != 'drafting':
        raise CanvasError(f"任务状态是 {job.get('status')},不再接收提示词(用户可能已取消,或已提交过)。不要重试,原样报告",
                          en=f"The job is {job.get('status')} and no longer accepts a prompt (cancelled or already submitted). Do not retry; report as is")
    prompt = (prompt or '').strip()[:8000]
    if not prompt:
        raise CanvasError('提示词为空', en='The prompt is empty')
    status = 'done' if job['op'] == 'motion_prompt' else 'awaiting_confirm' if job.get('preview') else 'queued'
    return set_job(doc, jid, status=status, prompt=prompt, by_agent=True)


def motion_channel_problem(provider: str, model: str, image_mode: str) -> tuple[str, str] | None:
    """发送前的渠道预检:ComfyUI 视频工作流的类型决定它收参考图还是首尾帧,对不上时返回 (中文, 英文) 提示,免得排队几分钟才报错。
    MiniMax-H3 Ref2VA / Seedance 云端参考生视频模板只收参考图;LTX-2.5 两种都收;其余(基础图生视频模板)只收首尾帧。
    其它渠道交给 genmedia 出视频时按模型报错;配置读不到也返回 None(同样留给出视频时报)。
    360° 环绕的渠道是写死的两个(宿主另行校验),不在这里判。"""
    from modules import genmedia
    if image_mode == 'orbit':
        return None
    try:
        cfg = genmedia.get_config('video', provider, model) if provider else genmedia.get_config('video')
        if cfg.get('provider') != 'comfyui' or genmedia._comfy_configured_workflow(cfg) is None:   # 工作流读不到:不猜类型
            return None
        ref_only = genmedia._is_h3_ref2va_workflow(cfg) or bool(genmedia._seedance_cloud_workflow_gen(cfg))
        both = genmedia._is_ltx25_workflow(cfg)
        wf = Path(str(cfg.get('workflow') or cfg.get('rh_workflow_id') or '')).name
    except Exception:  # noqa: BLE001
        return None
    if image_mode == 'frames' and ref_only:
        return (f'当前 ComfyUI 视频工作流({wf})是参考图生视频模板,不收首尾帧:换成「参考图」方式,或换一个支持首尾帧的视频模型'
                '(如 H3 FL2VA 工作流、火山 / BytePlus 的 Seedance、Fal 的 Kling)',
                f'The current ComfyUI video workflow ({wf}) is a reference-to-video template and does not take first/last frames: switch to '
                '"Reference image", or pick a video model that supports first/last frames (e.g. an H3 FL2VA workflow, Seedance on Volcano Engine / BytePlus, Kling on Fal)')
    if image_mode == 'ref' and not ref_only and not both:
        return (f'当前 ComfyUI 视频工作流({wf})是首尾帧 / 图生视频模板,不收参考图:换成「首尾帧」方式,或换一个支持参考图的视频模型(如 H3 Ref2VA 工作流、Seedance)',
                f'The current ComfyUI video workflow ({wf}) is a first/last-frame (image-to-video) template and does not take reference images: '
                'switch to "First/last frames", or pick a video model that supports reference images (e.g. an H3 Ref2VA workflow, Seedance)')
    return None


def orbit_inputs(provider: str, model: str, image: str) -> tuple[list[str], str, str]:
    """360° 环绕把同一张图交给视频模型的方式 → (refs, first, last)。ComfyUI 模板自己把 {{FIRST_FRAME}} 同时接首尾帧,只传首帧;
    VideoAgents profile 按它声明的附件字段传:收首帧 / 尾帧的都给这张图,两个都不收才作参考图;一个都不收就报错(不偷偷出别的视频)。"""
    if provider != 'videoagents':
        return [], image, ''
    from modules import genmedia
    files = (genmedia._videoagents_profile('video', model).get('token_schema') or {}).get('files') or {}
    first = image if 'first_frame' in files else ''
    last = image if 'last_frame' in files else ''
    refs = [image] if not (first or last) and 'reference_images' in files else []
    if not (first or last or refs):
        raise CanvasError(f'VideoAgents 视频模型 {model} 不收图片(没有首帧 / 尾帧 / 参考图字段),做不了 360° 环绕',
                          en=f'VideoAgents video model {model} takes no image (no first-frame / last-frame / reference field), so it cannot do a 360° orbit')
    return refs, first, last


def _default_generate_video(prompt: str, output: str, refs: list[str], first: str, last: str, duration: int, resolution: str,
                            aspect: str, audio: bool, provider: str, model: str, workflow: str = '', pin: bool = False) -> dict:
    """调 genmedia 出视频:参考图方式传 refs,首尾帧方式传 first / last(两者互斥);返回实际用的 {provider, model}
    (NSFW 路由换了渠道时取 meta.json 的记录)。
    声音关时传 generate_audio=False;ComfyUI 工作流(H3 Ref2VA 固定出原生音频、基础工作流不收这个参数)关着时不传,按工作流本身。
    workflow = 这次改用的 ComfyUI 工作流模板,pin = 渠道钉死不让 NSFW 路由 / 兜底换掉(360° 环绕)。"""
    from modules import genmedia
    cfg = genmedia.get_config('video', provider, model) if provider else genmedia.get_config('video')
    eff = cfg.get('provider') or ''
    genmedia.generate_video(prompt, output, first_frame=first, last_frame=last, refs=refs or None, duration=duration, resolution=resolution, aspect=aspect,
                            generate_audio=audio if (audio or eff != 'comfyui') else None, provider=provider, model=model,
                            resolution_gate=False, workflow=workflow, pin_channel=pin)
    used = {'provider': eff, 'model': str(cfg.get('mode') if eff == 'comfyui' else cfg.get('model') or '')}
    try:
        route = json.loads(Path(output).with_suffix('.meta.json').read_text(encoding='utf-8')).get('nsfw_route') or {}
        if route.get('provider'):
            used = {'provider': route['provider'], 'model': str(route.get('model') or '')}
    except Exception:  # noqa: BLE001
        pass
    return used


def probe_video(path: Path) -> dict:
    """ffprobe 实测时长 / 宽高 / 有无音轨;ffprobe 不可用返回 {}。"""
    import subprocess
    try:
        r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,width,height', '-show_entries', 'format=duration',
                            '-of', 'json', str(path)], capture_output=True, text=True, timeout=30)
        info = json.loads(r.stdout or '{}')
    except Exception:  # noqa: BLE001
        return {}
    out = {'has_audio': False}
    for st in info.get('streams') or []:
        if st.get('codec_type') == 'audio':
            out['has_audio'] = True
        elif st.get('codec_type') == 'video' and st.get('width'):
            out.update(width=int(st['width']), height=int(st.get('height') or 0))
    try:
        out['duration'] = round(float((info.get('format') or {}).get('duration')), 2)
    except (TypeError, ValueError):
        pass
    return out if out.get('width') else {}


def _motion_poster(video: Path, out: Path, fallback: Path, at: float) -> None:
    """封面帧:ffmpeg 取第 at 秒那一帧缩到长边 MOTION_POSTER_EDGE;ffmpeg 不可用 / 失败时用参考图的缩略图。"""
    import subprocess
    try:
        r = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', f'{at:.2f}', '-i', str(video), '-frames:v', '1',
                            '-vf', f"scale='min({MOTION_POSTER_EDGE},iw)':-2", '-q:v', '4', str(out)], capture_output=True, timeout=60)
        if r.returncode == 0 and out.is_file() and out.stat().st_size:
            return
    except Exception:  # noqa: BLE001
        pass
    Image = _pil()
    im = load_image(fallback.read_bytes()).convert('RGB')
    im.thumbnail((MOTION_POSTER_EDGE, MOTION_POSTER_EDGE), Image.LANCZOS)
    im.save(out, 'JPEG', quality=82)


def run_motion(base: Path, doc: Path, jid: str, prompt: str, *, generate=None, probe=None, log=print) -> dict:
    """按提示词出一段视频并记进这张图的动图台账(motions[])。返回动图记录;失败把任务记 failed 后原样抛出。
    generate(prompt, output, refs, first, last, duration, resolution, aspect, audio, provider, model) → {provider, model} 可注入(测试不联网)。"""
    job = load_job(doc, jid)
    if job.get('op') != 'motion':
        raise CanvasError(f'{jid} 不是动图任务', en=f'{jid} is not a video job')
    prompt = (prompt or '').strip()
    if not prompt:
        raise CanvasError('提示词为空', en='The prompt is empty')
    job = set_job(doc, jid, status='running', prompt=prompt, error='', error_en='')
    try:
        jd = _job_dir(doc, jid)
        images = sorted(job['images'], key=lambda i: i['n'])
        by_role = {i['role']: str(base / i['file']) for i in images}
        refs = [str(base / i['file']) for i in images if i['role'] == 'ref']
        first, last, extra = by_role.get('first', ''), by_role.get('last', ''), {}
        if job.get('image_mode') == 'orbit':
            refs, first, last = orbit_inputs(job.get('provider') or '', job.get('model') or '', str(base / images[0]['file']))
            extra = {'workflow': ORBIT_COMFY_WORKFLOW if job.get('provider') == 'comfyui' else '', 'pin': True}
        out = jd / 'result.mp4'
        channel = ' '.join(x for x in (job.get('provider'), job.get('model')) if x) or '全局视频渠道'
        what = (f"360° 环绕 {job['parent']}" if job.get('image_mode') == 'orbit'
                else f"首帧 {job['parent']} → 尾帧 {job.get('last')}" if job.get('image_mode') == 'frames'
                else f"参考图 {job['parent']}" + (f" + {job['ref2']}" if job.get('ref2') else ''))
        log(f"[canvas] 动图 {job['source']} {what}:{channel},{job['duration']}s {job['resolution']} {job['aspect']}"
            + (',带声音' if job.get('audio') else ''))
        used = (generate or _default_generate_video)(prompt, str(out), refs, first, last,
                                                     job['duration'], job['resolution'], job['aspect'], bool(job.get('audio')),
                                                     job.get('provider') or '', job.get('model') or '', **extra) or {}
        if not out.is_file() or not out.stat().st_size:
            raise CanvasError('视频模型没有返回视频文件', en='The video model returned no video file')
        actual = (probe or probe_video)(out)
        poster = jd / 'poster.jpg'
        _motion_poster(out, poster, base / images[0]['file'], min(1.0, (actual.get('duration') or 2) / 2))
        try:
            usage = json.loads(out.with_suffix('.meta.json').read_text(encoding='utf-8')).get('usage') or {}
        except Exception:  # noqa: BLE001
            usage = {}

        def _do(h: dict):
            n = int(h.get('motion_seq') or 0) + 1
            h['motion_seq'] = n
            mid = f'm{n:03d}'
            (doc / MOTION_DIR).mkdir(exist_ok=True)
            os.replace(out, doc / MOTION_DIR / f'{mid}.mp4')
            os.replace(poster, doc / MOTION_DIR / f'{mid}.poster.jpg')
            rec = {'id': mid, 'file': f'{MOTION_DIR}/{mid}.mp4', 'poster': f'{MOTION_DIR}/{mid}.poster.jpg', 'job': jid, 'parent': job['parent'],
                   'image_mode': job.get('image_mode') or 'ref', 'ref2': job.get('ref2'), 'last': job.get('last'),
                   'mode': job.get('mode'), 'prompt': prompt, 'text': job.get('text'),
                   'provider': used.get('provider') or job.get('provider'), 'model': used.get('model') or job.get('model'),
                   'duration': job['duration'], 'resolution': job['resolution'], 'aspect': job['aspect'], 'audio': bool(job.get('audio')),
                   'actual': actual, 'bytes': (doc / MOTION_DIR / f'{mid}.mp4').stat().st_size, 'created_at': now_iso(),
                   'nsfw': job.get('nsfw') or None, 'usage': {k: usage[k] for k in ('total_tokens', 'completion_tokens') if usage.get(k)} or None}
            rec = {k: v for k, v in rec.items() if v not in (None, '', [], {})}
            h['motions'].append(rec)
            return rec
        rec = mutate(doc, _do)
        set_job(doc, jid, status='done', motion=rec['id'])
        log(f"[canvas] 已存为动图 {rec['id']}" + (f"({actual.get('width')}x{actual.get('height')},{actual.get('duration')}s)" if actual else ''))
        return rec
    except Exception as e:
        _fail(doc, jid, e)
        raise


def delete_motion(doc: Path, mid: str) -> dict:
    """从动图列表里移除一段(视频与封面挪进 trash/,不真删)。"""
    def _do(h: dict):
        m = next((x for x in h['motions'] if x.get('id') == mid and not x.get('deleted')), None)
        if not m:
            raise CanvasError(f'没有这段动图:{mid or "(空)"}', 404, en=f'No such video: {mid or "(empty)"}')
        trash = doc / 'trash'
        trash.mkdir(exist_ok=True)
        for name in (m.get('file'), m.get('poster')):
            if name and (doc / name).is_file():
                os.replace(doc / name, trash / Path(name).name)
        m['deleted'] = now_iso()
        return {'ok': True, 'id': mid}
    return mutate(doc, _do)


# ---------------------------------------------------------------- 最终版
OP_LABELS = {'original': '原图', 'external': '外部更新', 'edit': '编辑', 'upscale': '放大', 'transform': '调整'}


def lineage(h: dict, vid: str) -> list[dict]:
    """从最近一个原图 / 外部更新版本到 vid 的修改链(旧 → 新),不含那个起点。"""
    by = {v['id']: v for v in h['versions']}
    chain, cur, seen = [], by.get(vid), set()
    while cur and cur['id'] not in seen and cur.get('op') not in ('original', 'external'):
        seen.add(cur['id'])
        chain.append(cur)
        cur = by.get(cur.get('parent'))
    return chain[::-1]


def describe_changes(h: dict, vid: str) -> str:
    """修改链的文字摘要(登记背景图的 change、发给主创同步设定用):每步一行,带用户原话。"""
    lines = []
    for v in lineage(h, vid):
        if v['op'] == 'edit':
            parts = [f"区域{r['n']}:{r['text']}" for r in v.get('regions') or [] if r.get('text')]
            if v.get('text'):
                parts.append(v['text'])
            refs = '、'.join(f"图{r['n']}={r['note']}" for r in v.get('refs') or [] if r.get('note'))
            lines.append(f"{v['id']} 编辑:" + (';'.join(parts) or '(未写说明)') + (f"(参考图:{refs})" if refs else ''))
        elif v['op'] == 'upscale':
            lines.append(f"{v['id']} 放大到 {v['width']}x{v['height']}")
        elif v['op'] == 'transform':
            t = v.get('transform') or {}
            lines.append(f"{v['id']} 调整:{t.get('op')}" + (f" {t.get('deg')}°" if t.get('deg') else ''))
    return '\n'.join(lines)


def adopt(base: Path, doc: Path, vid: str, *, repoint: bool = True, log=print) -> dict:
    """设为最终版。固定路径的图:把该版本写回原路径(原路径上的图若不在历史里先收为外部更新);草图同时更新台账。
    分镜背景图:登记为 <key>_revN(登记过的版本直接复用;选的是原路径上那一版 = 改回原图)并把引用的分镜改指过去。
    返回 {final, storage, target_file, replaced, plate_key, created}。"""
    h = load_history(doc)
    v = version_of(h, vid)
    rel, storage, meta = h['source'], h.get('storage') or 'fixed', h.get('meta') or {}
    src = base / rel
    if not src.is_file():
        raise CanvasError(f'原图已不在:{rel}', 404, en=f'The original image is gone: {rel}')
    result = {'final': vid, 'storage': storage, 'target_file': rel, 'replaced': [], 'created': False}
    if storage == 'plate':
        from modules import shot_plates
        is_disk = v['sha256'] == hashlib.sha256(src.read_bytes()).hexdigest()
        existing = meta['key'] if is_disk else (v.get('plate_key') or '')
        also = [x['plate_key'] for x in h['versions'] if x.get('plate_key')]
        try:
            res = shot_plates.adopt_canvas_plate(
                base, meta['sid'], meta['key'], None if existing else doc / v['file'], existing_key=existing, also_from=also,
                repoint=repoint, change=describe_changes(h, vid), note='',
                channel={'provider': v.get('provider'), 'model': v.get('model')} if v.get('provider') else None,
                canvas={'doc': doc.name, 'version': vid}, log=log)
        except (ValueError, LookupError) as e:
            raise CanvasError(str(e)) from None
        result.update({'target_file': res['file'], 'plate_key': res['key'], 'replaced': res['replaced'], 'created': res['created'],
                       'sync_errors': [e for s in res.get('syncs') or [] for e in (s.get('errors') or [])]})
        if res['created']:
            _set_alias(base, res['file'], rel)

        def _do(hist: dict):
            vv = version_of(hist, vid)
            if not is_disk:
                vv['plate_key'] = res['key']
            hist['final'] = vid
            hist['final_log'].append({'version': vid, 'at': now_iso(), 'plate_key': res['key'], 'replaced': res['replaced']})
        mutate(doc, _do)
        return result
    data = (doc / v['file']).read_bytes()
    open_doc(base, rel, h.get('kind') or '')          # 原路径上的图若被别处改过,先收进历史再覆盖
    tmp = src.with_name(src.name + '.canvas.tmp')
    tmp.write_bytes(data)
    os.replace(tmp, src)
    if storage == 'sketch':
        from modules import storyboard_board as sbb
        patch = {'status': 'done', 'error': '', 'mode': 'canvas', 'canvas_version': vid}
        if v.get('provider'):
            patch.update({'provider': v['provider'], 'model': v.get('model') or ''})
        sbb.update_index(base, meta['ep'], meta['key'], patch)

    def _do(hist: dict):
        hist['final'] = hist['disk'] = vid
        hist['final_log'].append({'version': vid, 'at': now_iso(), 'target_file': rel})
    mutate(doc, _do)
    return result


def impact(base: Path, h: dict) -> dict:
    """设为最终版之前给用户看的影响清单:{users: [谁在用这张图], notes: [提示代号]}(代号由页面翻成文字)。"""
    rel, storage, kind, meta = h['source'], h.get('storage'), h.get('kind'), h.get('meta') or {}
    users, notes = [], []
    if storage == 'plate':
        from modules import shot_plates
        keys = dict.fromkeys([meta.get('key'), *[x['plate_key'] for x in h['versions'] if x.get('plate_key')]])
        for k in keys:
            for u in shot_plates.plate_users(base, meta.get('sid') or '', k or ''):
                users.append(u['ep'] + '/' + u['shot_id'] + ('(end)' if u['role'] == 'end' else ''))
        notes.append('plate_new_key')
    else:
        for f in sorted((base / 'assets' / 'prompts').glob('ep*/grp*.json')):
            try:
                text = f.read_text(encoding='utf-8')
            except OSError:
                continue
            if rel not in text:
                continue
            try:
                d = json.loads(text)
            except ValueError:
                continue
            if rel in (d.get('refs') or []):
                users.append(f'{f.parent.name}/{f.stem}')
    if users:
        notes.append('videos_unchanged')
    if kind in ('character', 'costume'):
        notes.append('avatar')
    if kind == 'sketch' and (base / 'assets' / 'storyboard' / str(meta.get('ep') or '') / 'animatic.mp4').is_file():
        notes.append('animatic')
    if kind == 'cover' and any((base / 'publish').glob(f"*/package/{meta.get('ep') or '_'}")):
        notes.append('publish_copy')
    return {'users': list(dict.fromkeys(users)), 'notes': notes}


def provenance(base: Path, h: dict) -> dict:
    """原图的出处(能查到的才有):分镜背景图取库条目,草图取草图台账。"""
    meta = h.get('meta') or {}
    try:
        if h.get('storage') == 'plate':
            from modules import shot_plates
            e = next((x for x in shot_plates.load_library(base, meta['sid'])['plates'] if x.get('key') == meta['key']), None) or {}
            ch = e.get('channel') or {}
            return {k: v for k, v in {'provider': ch.get('provider'), 'model': ch.get('model'), 'prompt': e.get('prompt'), 'seed': e.get('seed'),
                                      'source_kind': (e.get('pano_ref') or {}).get('kind'), 'written_at': e.get('written_at')}.items() if v}
        if h.get('storage') == 'sketch':
            from modules import storyboard_board as sbb
            r = sbb.load_index(base, meta['ep'])['shots'].get(meta['key']) or {}
            return {k: r.get(k) for k in ('provider', 'model', 'prompt', 'note', 'mode', 'updated_at') if r.get(k)}
    except Exception:  # noqa: BLE001
        pass
    return {}


def public_job(job: dict | None) -> dict | None:
    if not job:
        return None
    keep = ('id', 'op', 'status', 'mode', 'preview', 'parent', 'created_at', 'updated_at', 'error', 'error_en', 'version', 'run_id', 'prompt',
            'template_prompt', 'provider', 'model', 'target', 'upscaler', 'lock', 'text', 'nsfw', 'refused', 'style',
            'duration', 'resolution', 'aspect', 'audio', 'image_mode', 'ref2', 'last', 'motion', 'region_mode', 'precise')
    return {k: job.get(k) for k in keep if job.get(k) not in (None, '')}


def state(base: Path, doc: Path, h: dict, *, run_ended=None) -> dict:
    """页面要的全部状态(路径都是项目内相对路径,URL 由宿主拼)。"""
    rel = h['source']
    droot = doc.relative_to(base).as_posix()
    lanes = {}
    for key, lane in (('job', 'jobs'), ('motion_job', 'motion_jobs'), ('prompt_job', 'prompt_jobs')):
        active = active_job(doc, h, run_ended, lane)
        jobs = recent_jobs(doc, h, 6, lane)           # active_job 可能刚把死任务改成 failed:之后再读
        last = next((j for j in reversed(jobs) if j.get('status') not in ACTIVE), None)
        lanes.update({key: public_job(active), f'last_{key}': public_job(last)})
    motions = [{**m, 'file_rel': f"{droot}/{m['file']}", 'poster_rel': f"{droot}/{m['poster']}" if m.get('poster') else ''}
               for m in h.get('motions') or [] if not m.get('deleted')]
    vers = []
    for v in h['versions']:
        if v.get('deleted'):
            continue
        d = dict(v)
        d['file_rel'] = f"{droot}/{v['file']}"
        d['thumb_rel'] = f"{droot}/{v['thumb']}" if v.get('thumb') else d['file_rel']
        raw = (v.get('lock') or {}).get('raw')
        if raw:
            d['raw_rel'] = f'{droot}/{raw}'
        vers.append(d)
    kind = h.get('kind') or 'image'
    return {'file': rel, 'opened': h.get('opened') or rel, 'doc': droot, 'kind': kind, 'storage': h.get('storage') or 'fixed',
            'meta': h.get('meta') or {}, 'info': {**file_info(base / rel), 'path': rel}, 'versions': vers,
            'final': h.get('final'), 'disk': h.get('disk'), 'refs': [r for r in h['refs'] if not r.get('removed')],
            **lanes, 'motions': motions, 'provenance': provenance(base, h),
            'setting_kind': SETTING_KINDS.get(kind) or '', 'pref_kind': PREF_KINDS.get(kind) or '',
            'drift_warn': DRIFT_WARN, 'max_refs': MAX_REFS,
            'motion_limits': {'min_s': MOTION_MIN_S, 'max_s': MOTION_MAX_S, 'resolutions': list(MOTION_RESOLUTIONS),
                              'orbit': {'square_tol': ORBIT_SQUARE_TOL, 'duration': ORBIT_DURATION}}}


def set_ui(doc: Path, label: str = '', oid: str = '') -> None:
    """页面打开时带来的对象名 / 对象编号(服装号、人物名这类路径里判不出的),只在变了的时候写。"""
    label, oid = str(label or '').strip()[:200], re.sub(r'[^\w\-.]', '', str(oid or ''))[:80]
    if not (label or oid):
        return
    h = load_history(doc)
    ui = h.get('ui') or {}
    if (label and ui.get('label') != label) or (oid and ui.get('oid') != oid):
        mutate(doc, lambda hist: hist.update({'ui': {'label': label or ui.get('label') or '', 'oid': oid or ui.get('oid') or ''}}))
