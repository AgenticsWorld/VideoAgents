"""场景全景锚点(scene panos,2026-09-10):按白模几何在场景内少数「锚点」出 360° 等距柱状全景,分镜背景图一律由全景按本镜机位
重投影后二次生成,不再直接基于白模帧 + 俯视图出图(那样多张背景图互相不一致)。规则见 docs/scene_panos.md。

数据(场景级资产,跨组跨集复用):assets/concepts/scenes/<sid>/panos/
  index.json                 schema scene_panos.v1:anchors[]{anchor_id, position[x,y,z], yaw_deg, source auto|manual, locked,
                             serves[](镜号/角色), panos{<scheme_id>: {file, mode fresh|relight(存量另有 chain), parent, channel, seed, size, …}}},
                             indoor, planned_at, blocked{reason, provider, model, at}(图像模型不支持全景时写入,预览页据此提示用户换模型)
  <anchor_id>/whitebox_pano.jpg   白模彩色全景(出全景的第一参考图)          depth_pano.npy / depth_pano.json  径向深度(米)+ 相机记录
  <anchor_id>/<scheme>.png        该光照方案的真实全景(2:1)                <scheme>.json  提示词/参考图/渠道

锚点规划(问题「不想每个分镜位置都出全景」):全景数量由机位覆盖决定——锚点 a 可服务机位 c 须同时满足
  ① 水平距离 ≤ max(SERVE_MIN_M, SERVE_RATIO × 机位到主体距离) 且 ≤ SERVE_MAX_M(视差可接受,重投影空洞少);
  ② 锚点到机位、锚点到主体两条线段不穿过白模实体(白模包围盒,按高度判);
贪心集合覆盖:候选点 = 场景 0.5 m 网格上不在实体内、离高实体 ≥ ANCHOR_CLEARANCE_M 的点(贴墙全景一半是墙,信息量低),
每轮取能服务最多未覆盖机位的候选,直到全覆盖;仍落网的机位以自身机位为锚点(全景与一张背景图成本相同,不会更贵)。
手动:index.json 里 locked=true 的锚点规划时原样保留(CLI --anchor x,z 添加),只为未覆盖机位补锚点。

每张全景独立出图(2026-10-04 去掉「链式补洞」):每个锚点只以本锚点白模全景 + 俯视图 + 文字出图,不再拿其它锚点的已成全景
重投影当参考——父图画偏时子图整张照抄(fengshen3 SCN-0036:城内高处锚点 A5 抄成了父图 A1 的城外水面视角),图幅外无几何的
方向又是按方向原样照搬,等于把父图转个角度再出一遍。多张全景的一致性靠白模几何 + 逐物清单文字 + 同一光照方案 / 材质段保证。
时段变化(白天/夜晚):同一锚点已有其它方案的全景时走「保结构重打光」(以已成全景为第一参考图、白模全景第二,只改光照),
不重画内容;`mode` 记在索引里(fresh / relight;存量索引里的 chain 是旧版链式补洞出的图)。

全景中心(问题「自动还是手动」):默认自动(上述规划),预览页「全景图」板块显示每个锚点在俯视图中的坐标;用户要改就
`code/render_scene_panos.py --anchor x,z --force` 或直接改 index.json 后 --force 重出。
预览页「创建全景图」(2026-09-13):俯视图上点一个坐标 → add_manual_anchor 加锁定锚点 → ensure_scene_panos(only=[新锚点], schemes={所选方案})
只出这一张(独立出图;同锚点已有其它方案时重打光),其它锚点与背景图不动;后台任务 = CLI --anchor x,z[,yaw[,y]] --only-new --scheme <slug>
(「3D 白模」板块的「创建全景图」= 按当前旋转视角的相机位置与朝向出:加 --camera-y,第 4 项 y 即相机本身的高度)
(y = 相机脚下平面海拔,2026-09-29;预览页默认 0 = 地面,相机 = y + 眼高;不带 y 照旧自动找站立面)。
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import math
import os
import re
from pathlib import Path

from modules.whitebox import component, read

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'apps/web/static'
SCHEMA = 'scene_panos.v1'
PANOS_DIR = 'panos'
PANO_SIZE = '2880x1440'          # 图像模型出图尺寸(严格 2:1)
DEPTH_SIZE = (2048, 1024)        # 白模深度全景尺寸(重投影时按全景尺寸重采样)
DEPTH_CUBE = 1024
SERVE_RATIO = 0.5                # 锚点—机位距离 ≤ 机位到主体距离的 50%(重投影只作参考,模型重绘,中等视差可接受)
SERVE_MIN_M = 3.0
SERVE_MAX_M = 10.0
ANCHOR_CLEARANCE_M = 1.2         # 锚点离高实体(墙/柱/货架)的最小水平距离
ANCHOR_LOW_CLEARANCE_M = 0.8     # 锚点离任何实体(含座椅等矮家具)的最小水平距离:贴着矮家具的全景里它们成大片拉伸,模型会重新解释
GRID_STEP_M = 0.5
ASPECT_TOLERANCE = 0.03          # 返回全景宽高比偏离 2:1 超过此值 = 模型不按全景尺寸出图
HOLE_INPAINT_MAX = 0.6
PLATE_HOLE_MAX = 0.5             # 分镜重投影空洞超过此值 → 换锚点/加锚点

# 2026-11-07 提示词瘦身(P1):全景提示词原先中位 1.05 万、最长 3.1 万字符(inlove SCN-0005 90 个块逐块一句占 2.4 万),整段发给
# Seedream,文字盖过白模参考图,模型退回「按题材画一张代表性构图」——断桥画成湖面看桥的正立面、jidi 塔顶平台画成俯瞰整圈。
# 下面各条规则逐条压短,保留每条当初修过的约束(广角照片 / 天底 / 接缝 / 引导线 / 水陆 / 室内顶),总长见 PANO_PROMPT_MAX。
PANO_PROJECTION_RULES = (
    "Output one seamless 360-degree equirectangular panorama, exactly 2:1, covering the full sphere: zenith smeared along the top edge, "
    "the floor right under the camera (nadir) along the bottom edge, horizon along the middle row, left and right edges the same "
    "direction joining seamlessly. "
)
# 开阔外景的成图先验是「一张 2:1 的广角风景照」(fengshen3 SCN-0110):外景用这一条代替上一条(含上一条全部约束),末尾再复述一次
EXTERIOR_PROJECTION_RULES = (
    "Output one seamless 360-degree equirectangular panorama, exactly 2:1 — NOT a wide-angle landscape photograph, no single viewing "
    "direction: the width is the full turn, the horizon runs straight across the middle row, and what is behind the camera sits at both "
    "outer edges, which join seamlessly. The top rows are the sky straight overhead and the bottom rows the ground right under the camera, "
    "both smeared soft across the full width, never a sharp foreground. Straight edges bend into curves exactly as the blocks do. The sun "
    "or moon sits in one compass direction only. "
)
GROUND_PLAN_RULE = (
    "The ground of [Image {n}] carries the top-down plan re-projected from this camera: it shows what the ground is under and around the "
    "camera (water, sand, grass, paving, paths) and where each shoreline or edge runs — keep them there; it is a map, so paint real "
    "ground and ignore the object top views printed on it. "
)
# 脚下是不是陆地由宿主按俯视图判(ground_cover),不让模型自己从贴图颜色猜:俯视图里背阴的林地 / 山岩与水面常是同一种暗青色
# (fengshen3 SCN-0036:林地 (65,72,72)、海面 (93,113,120)),旧规则又只写了「脚下是水」一种情形 → 陆上锚点脚下被画成水面。
# 颜色纹理判水会把蓝灰石板地、背阴山岩误判成水(实测 fengshen3 153 张俯视图里几十张),所以**只在判为陆地时下断言**;
# 判为水 / 岸边 / 拿不准时沿用旧的条件句(由模型按贴图读),误判不会让别的场景凭空多出水面。
GROUND_NADIR_LAND_RULE = (
    "Right under the camera is dry land: the nadir and near foreground are solid ground, never a water surface; dark or blue-grey "
    "patches there are shaded vegetation or rock. "
)
GROUND_NADIR_READ_RULE = (
    "Where it shows water right under the camera, the camera stands in the water: the nadir and near foreground are water surface, "
    "never dry land. "
)
GROUND_OFFMAP_LAND_RULE = (
    "Plain earth-toned ground without plan texture is unmapped dry land: continue the neighbouring terrain there to the horizon, never "
    "open water. "
)
GUIDES_REF_RULE = (
    "The curved grid lines and horizon ticks in [Image {n}] are projection guides only: copy that curvature into the real ground and sky, "
    "never draw them. "
)
PANO_PROJECTION_TAIL = (
    "Final check: full-sphere equirectangular, zenith along the top edge, nadir along the bottom edge, horizon on the middle row across "
    "the whole width, left and right edges match pixel for pixel."
)
# 风格段里的单镜头构图 / 布光 / 人物用语:全景没有「主体」和「前中后景」,留着会把模型推回单视角电影画面
STYLE_COMPOSITION_WORDS = ('subject', 'layers of depth', 'depth of field', 'foreground', 'middle ground', 'midground', 'background',
                           'backlight', 'rim-lit', 'rim light', 'rimming', 'god ray', 'composition', 'framing', 'framed', 'close-up',
                           'bokeh', 'lens', 'silhouette', 'hair', 'skin', 'face', 'costume', 'hemp', 'silk', 'gauze', 'leather',
                           'colossal structure', 'sea of clouds')


def pano_style(style: str) -> str:
    """全景用的风格段:只留材质 / 色调 / 颗粒等与视角无关的分句。"""
    keep = [c.strip() for c in re.split(r'[;,。;,]', style or '') if c.strip()
            and not any(w in c.lower() for w in STYLE_COMPOSITION_WORDS)]
    return ', '.join(keep)
# 第一参考图的规则就是任务句,放在提示词最前:「把这张白模全景变成照片」——编辑指令式,而不是一段文生图描述(文生图式长描述下
# Seedream 只把参考图当灵感)
WHITEBOX_REF_RULE = (
    "Turn [Image {n}] — a plain untextured 3D blockout render of exactly this panorama from exactly this camera — into the finished "
    "picture of the same place, in the look described at the end: keep its projection, horizon height and camera position, and keep every "
    "block exactly where it is, at the same size and outline; only its surface becomes the real thing named below. Never draw its grey "
    "blocks, flat shading, grid or labels. "
)
LAYOUT_REF_RULE = (
    "[Image {n}] is a top-down plan of the same place, only for telling what each block is; never copy the map, its top-down viewpoint, "
    "its framing, colours or graphics. "
)
# 重打光时白模是第二参考图,只管几何(任务句是 RELIGHT_RULE)
WHITEBOX_GEOMETRY_RULE = (
    "[Image {n}] is the plain 3D blockout render of exactly this panorama from exactly this camera: every block stays exactly where it is. "
)
RELIGHT_RULE = (
    "[Image {n}] is the finished panorama of exactly this location and camera at a different time of day: reproduce it "
    "pixel-aligned — identical geometry, objects, set dressing, materials and layout — and change only the lighting, sky, "
    "shadows, practicals and colour grade to the lighting described below. "
)
NEGATIVE = ('people, person, human figure, crowd, vehicles in motion, text, watermark, logo, grid lines, wireframe, grey untextured '
            'blocks, 3D render look, CGI, map, floor plan, split screen, collage, black borders, fisheye circle, cropped panorama, '
            'cube map, tiled grid')


class PanoError(RuntimeError):
    pass


class PanoProjectionError(PanoError):
    """成图不是等距柱状投影(2:1 的广角照片),或没有跟白模(画成了别的视点 / 建筑外观)→ 成图已改名 .rejected,本批停下。"""


class PanoUnsupported(PanoError):
    """当前图像模型不支持 2:1 全景 → 调用方停下并通知用户换模型。"""


class PanoSparseError(PanoError):
    """悬空高视点、白模全景里地面以上的体块又太少(sparse_view)→ 出图前停下,等用户确认(--allow-sparse)后才花钱。"""


def _now():
    return dt.datetime.now().isoformat(timespec='seconds')


# ---------------------------------------------------------------- paths / index
def panos_dir(base: Path, sid: str) -> Path:
    return base / 'assets/concepts/scenes' / component(sid) / PANOS_DIR


def load_index(base: Path, sid: str) -> dict:
    idx = read(panos_dir(base, sid) / 'index.json', None)
    if not isinstance(idx, dict) or idx.get('schema_version') != SCHEMA:
        idx = {'schema_version': SCHEMA, 'scene_id': component(sid), 'anchors': []}
    idx['anchors'] = [a for a in idx.get('anchors', []) if isinstance(a, dict) and a.get('anchor_id')]
    for a in idx['anchors']:
        a.setdefault('panos', {}); a.setdefault('serves', [])
    return idx


def save_index(base: Path, sid: str, idx: dict):
    d = panos_dir(base, sid); d.mkdir(parents=True, exist_ok=True)
    idx['written_at'] = _now()
    tmp = d / 'index.json.tmp'
    tmp.write_text(json.dumps(idx, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(tmp, d / 'index.json')


def scheme_slug(scheme_id: str | None, time_of_day: str | None = None) -> str:
    s = re.sub(r'[^A-Za-z0-9_-]+', '-', str(scheme_id or '').strip())
    if s:
        return s
    t = re.sub(r'[^A-Za-z0-9_-]+', '-', str(time_of_day or '').strip())
    return t or 'default'


# ---------------------------------------------------------------- geometry
def _inside(p, obj, margin=0.0) -> bool:
    x, y, z = p
    cx, cy, cz = obj['position']; sx, sy, sz = obj['size_m']
    yaw = float(obj.get('yaw') or 0)
    dx, dz = x - cx, z - cz
    c, s = math.cos(-yaw), math.sin(-yaw)
    lx, lz = dx * c - dz * s, dx * s + dz * c
    return abs(lx) <= sx / 2 + margin and abs(lz) <= sz / 2 + margin and abs(y - cy) <= sy / 2 + margin


def _inside_shape(p, obj) -> bool:
    """点是否在物体的真实形状里(球 = 内接椭球、圆柱 = 竖直椭圆柱,同 raycast / 白模渲染);_inside 按包围盒,
    贴着树冠飞的白模视角会被误判成「在实体块里」。"""
    if not _inside(p, obj):
        return False
    shape = obj.get('shape') or 'box'
    if shape == 'box':
        return True
    cx, cy, cz = obj['position']; hx, hy, hz = (max(float(v) / 2, 1e-9) for v in obj['size_m'])
    yaw = float(obj.get('yaw') or 0)
    dx, dz = p[0] - cx, p[2] - cz
    c, sn = math.cos(-yaw), math.sin(-yaw)
    lx, lz = dx * c - dz * sn, dx * sn + dz * c
    flat = (lx / hx) ** 2 + (lz / hz) ** 2
    return flat + ((p[1] - cy) / hy) ** 2 <= 1 if shape == 'sphere' else flat <= 1


def _clearance(p, objects) -> float:
    x, _, z = p
    best = float('inf')
    for o in objects:
        cx, _, cz = o['position']; sx, _, sz = o['size_m']
        yaw = float(o.get('yaw') or 0)
        dx, dz = x - cx, z - cz
        c, s = math.cos(-yaw), math.sin(-yaw)
        lx, lz = dx * c - dz * s, dx * s + dz * c
        best = min(best, math.hypot(max(abs(lx) - sx / 2, 0), max(abs(lz) - sz / 2, 0)))
    return best


def segment_blocked(a, b, objects, step=0.25) -> bool:
    """线段 a→b 是否穿过任一白模实体(按三维包围盒;两端各留 0.3 m 不算,机位/主体本身可能贴着实体)。"""
    length = math.dist(a, b)
    if length < 1e-6:
        return False
    n = max(2, int(length / step))
    for i in range(n + 1):
        t = i / n
        if t * length < .3 or (1 - t) * length < .3:
            continue
        p = [a[k] + (b[k] - a[k]) * t for k in range(3)]
        if any(_inside(p, o) for o in objects):
            return True
    return False


def tall_objects(scene: dict, height: float) -> list:
    """与全景相机同高的实体(墙/柱/货架…);矮家具不算「贴墙」。"""
    return [o for o in scene.get('objects', []) if (o['position'][1] + o['size_m'][1] / 2) > height - 0.3]


OUTDOOR_SERVE_SIDE_RATIO = 0.25  # 室外场景的最小服务半径 = 白模地面短边 × 此值,夹在 [SERVE_MIN_M, OUTDOOR_SERVE_MIN_MAX_M]
OUTDOOR_SERVE_MIN_MAX_M = 8.0


WALLED_MIN = 0.7                 # 地平线带里「最近命中是通顶高墙」的射线占比 ≥ 此值 = 这个点在屋里
_WALLED_CACHE: dict = {}


def point_walled(scene: dict, pos) -> float:
    """白模里某点四周被通顶高墙围住的程度 0–1:地平线上 0°/10°/20° 三圈各 48 条射线,最近命中是高墙
    (顶 ≥ max(0.6 × 场景高, 该点高 + 1.5 m))的占比。院墙、家具矮于此不算。内外混合场景逐点判室内外用(锚点、机位、规划候选点)。"""
    import numpy as np
    objs = scene.get('objects', [])
    key = (id(objs), len(objs), round(float(pos[0]), 2), round(float(pos[1]), 2), round(float(pos[2]), 2))
    if key in _WALLED_CACHE:
        return _WALLED_CACHE[key]
    az = np.linspace(0, 2 * np.pi, 48, endpoint=False)
    dirs = np.concatenate([np.stack([np.cos(e) * np.sin(az), np.full_like(az, np.sin(e)), -np.cos(e) * np.cos(az)], axis=1)
                           for e in np.radians([0.0, 10.0, 20.0])])
    origin = [float(v) for v in pos]
    tall_top = max(0.6 * float(scene['dimensions_m'][1]), origin[1] + 1.5)
    best = np.full(len(dirs), np.inf); tall_hit = np.zeros(len(dirs), dtype=bool)
    for o in objs:
        t = raycast(origin, dirs, [_obj_box(o)])
        nearer = t < best
        tall_hit = np.where(nearer, float(o['position'][1]) + float(o['size_m'][1]) / 2 >= tall_top, tall_hit)
        best = np.where(nearer, t, best)
    val = round(float(tall_hit.mean()), 3)
    if len(_WALLED_CACHE) > 20000:
        _WALLED_CACHE.clear()
    _WALLED_CACHE[key] = val
    return val


def _wall_clearance(scene: dict, pos) -> float:
    tall_top = max(0.6 * float(scene['dimensions_m'][1]), float(pos[1]) + 1.5)
    tall = [o for o in scene.get('objects', []) if float(o['position'][1]) + float(o['size_m'][1]) / 2 >= tall_top]
    return _clearance(pos, tall) if tall else 1e9


def serve_min_m(scene: dict, anchor_pos=None, cam_pos=None) -> float:
    """锚点最小服务半径。室内 3 m(近处家具多,锚点一偏遮挡关系就变)。室外按白模地面短边放宽(2026-09-20 用户定):场景越大越开阔、
    背景越远视差越小;地面是白模已知几何,重投影对地面精确;近处块体背后的空洞由 PLATE_HOLE_MAX 换锚点 / 加锚点兜底。
    取短边不取宽:狭长场景(街道 60×8)不被长边带偏。fengshen3 SCN-0110(40×22.5,63 机位)5.6 m:锚点 13 → 7;SCN-0121(320×180)8 m:9 → 4。
    内外混合场景(scene['_mixed'],如 SCN-0046 云台 + 洞内主室)逐点判:锚点与机位都在室外(point_walled < WALLED_MIN)才放宽,
    且不超过锚点到最近通顶高墙的距离——整块地面的短边含着室内那一半,开阔的只是墙外那片。
    室内外由调用方写在 scene['_outdoor'] / scene['_mixed'](ensure_scene_panos / add_manual_anchor),没写按室内。"""
    w, _, d = scene['dimensions_m']
    wide = round(min(OUTDOOR_SERVE_MIN_MAX_M, max(SERVE_MIN_M, OUTDOOR_SERVE_SIDE_RATIO * min(w, d))), 2)
    if scene.get('_outdoor'):
        return wide
    if scene.get('_mixed') and anchor_pos is not None and cam_pos is not None:
        if point_walled(scene, anchor_pos) < WALLED_MIN and point_walled(scene, [cam_pos[0], anchor_pos[1], cam_pos[2]]) < WALLED_MIN:
            return round(max(SERVE_MIN_M, min(wide, _wall_clearance(scene, anchor_pos))), 2)
    return SERVE_MIN_M


def can_serve(anchor_pos, cam: dict, scene: dict) -> bool:
    pos, tgt = cam['position'], cam['target']
    subject = math.hypot(tgt[0] - pos[0], tgt[2] - pos[2])
    # 机位在白模地面之外(远景 / 高空大全景,SCN-0110 有 17 个,最远 126 m):它的锚点本来就只能夹回地面边缘内 0.5 m,
    # 所以按夹回点算距离——否则这些机位谁也服务不了,各自落成一个 auto-self 锚点(各出一张全景),而夹回点彼此只隔几米。
    w, _, d = scene['dimensions_m']
    pos = [max(-w / 2 + .5, min(w / 2 - .5, pos[0])), pos[1], max(-d / 2 + .5, min(d / 2 - .5, pos[2]))]
    if math.hypot(anchor_pos[0] - pos[0], anchor_pos[2] - pos[2]) > SERVE_MAX_M:
        return False                        # 先按上限粗筛,混合场景的逐点围合判定只对够近的候选做
    limit = min(SERVE_MAX_M, max(serve_min_m(scene, anchor_pos, pos), SERVE_RATIO * subject))
    if math.hypot(anchor_pos[0] - pos[0], anchor_pos[2] - pos[2]) > limit:
        return False
    objs = scene.get('objects', [])
    if segment_blocked(anchor_pos, [pos[0], anchor_pos[1], pos[2]], objs):
        return False
    if abs(anchor_pos[1] - pos[1]) > SURFACE_LEVEL_TOL_M and segment_blocked(anchor_pos, pos, objs):
        return False                        # 不同层(墙下锚点 ↔ 墙顶机位):到机位本身的连线也不能穿实体
    return not segment_blocked(anchor_pos, tgt, objs)


# ---------------------------------------------------------------- standing surface (2026-09-21)
# 锚点高度 = 脚下站立面 + 眼高,不再按绝对 y 夹在 1.6–2.0 m:机位在城墙顶 / 高台 / 楼上时(fengshen3 SCN-0036 关墙顶 y≈15 m),
# 绝对 2 m 落在墙体实心体块里,白模全景渲的是体块内部、分镜背景重投影全空(「该机位看不到全景的任何内容」)。
SURFACE_MIN_M = 1.0              # 顶面低于此的体块(台基/矮凳/门槛)不算站立面,按地面算——眼高本来就高过它们
SURFACE_LEVEL_TOL_M = 1.0        # 候选点的站立面与某个机位的站立面相差 ≤ 此值才算同一层(规划只在有机位的那几层撒候选点)


def _top(o) -> float:
    return float(o['position'][1]) + float(o['size_m'][1]) / 2


def surfaces_at(scene: dict, x: float, z: float) -> list:
    """(x, z) 处自下而上的站立面高度:地面 0 + 水平盖住该点、顶面 ≥ SURFACE_MIN_M 的体块顶面。"""
    tops = {0.0}
    for o in scene.get('objects', []):
        if _top(o) >= SURFACE_MIN_M and _inside([x, o['position'][1], z], o):
            tops.add(round(_top(o), 3))
    return sorted(tops)


def standing_surface(scene: dict, pos) -> float:
    """机位 pos 脚下的站立面:它正下方最高的那个面(顶面不高于机位);机位下面没有体块 = 地面 0。"""
    below = [t for t in surfaces_at(scene, pos[0], pos[2]) if t <= float(pos[1]) + .05]
    return below[-1] if below else 0.0


def _free_at(scene: dict, p) -> bool:
    return not any(_inside(p, o) for o in scene.get('objects', []))


def default_anchor_height(cameras: list, scene: dict | None = None) -> float:
    """眼高(相对脚下站立面,不是绝对 y)。不低于 1.6 m:锚点高于座椅背/柜台等中高家具,遮挡少
    (重投影按机位射线求交,锚点高度不必等于机高)。不传 scene 时按地面 0 算(老口径)。"""
    hs = sorted(c['position'][1] - (standing_surface(scene, c['position']) if scene else 0.0) for c in cameras) or [1.6]
    return round(min(2.0, max(1.6, hs[len(hs) // 2])), 2)


def anchor_pos_at(scene: dict, x: float, z: float, cameras: list, eye: float) -> list:
    """(x, z) 处的锚点位置 [x, 站立面 + 眼高, z]:先取与最近机位同层的站立面,没有同层的自下而上取第一个不在实体内的;
    都不行(被体块包死)就用最近机位自己的高度——机位本身总在可见空间里。"""
    surfs = surfaces_at(scene, x, z)
    near = sorted(cameras or [], key=lambda c: math.hypot(c['position'][0] - x, c['position'][2] - z))
    for c in near:
        level = standing_surface(scene, c['position'])
        for s in surfs:
            p = [round(x, 3), round(s + eye, 3), round(z, 3)]
            if abs(s - level) <= SURFACE_LEVEL_TOL_M and _free_at(scene, p):
                return p
    for s in surfs:
        p = [round(x, 3), round(s + eye, 3), round(z, 3)]
        if _free_at(scene, p):
            return p
    y = near[0]['position'][1] if near else surfs[-1] + eye
    return [round(x, 3), round(float(y), 3), round(z, 3)]


def manual_anchor_pos(scene: dict, x: float, z: float, y: float, eye: float, *, indoor: bool = False) -> list:
    """用户指定脚下平面海拔 y 的锚点位置 [x, y + 眼高, z](不自动找站立面)。y < 0、相机落在实体块里、室内场景相机高过屋顶 → PanoError。"""
    if not math.isfinite(y) or y < 0:
        raise PanoError(f'y(脚下平面海拔)须 ≥ 0:{y}')
    p = [round(x, 3), round(y + eye, 3), round(z, 3)]
    top = float(scene['dimensions_m'][1])
    if indoor and p[1] >= top - .2:
        raise PanoError(f'({x}, {z}) y={y:g} m:相机高 {p[1]} m 已到室内屋顶({top:g} m)之外,请把 y 调低到 {max(0.0, round(top - eye - .3, 1)):g} m 以内')
    if not _free_at(scene, p):
        free = [t for t in surfaces_at(scene, x, z) if _free_at(scene, [x, t + eye, z])]
        raise PanoError(f'({x}, {z}) y={y:g} m:相机高 {p[1]} m 处在白模实体块里,出不了全景;'
                        + (f"该点可站的平面海拔:{' / '.join(f'{t:g}' for t in free)} m" if free else '该点被体块包死,请换一个位置'))
    return p


def camera_anchor_pos(scene: dict, x: float, z: float, camera_y: float, *, indoor: bool = False) -> list:
    """白模视口取位的锚点位置 [x, camera_y, z](2026-10-05 预览页「3D 白模」板块的「创建全景图」):相机位置照用,不加眼高、不找站立面、
    不夹回地面。相机在白模地面范围外(留 0.5 m 边)/ 不高于地面 / 落在实体块里 / 室内高过屋顶 → PanoError,不悄悄挪位。"""
    w, top, d = (float(v) for v in scene['dimensions_m'])
    if not all(math.isfinite(v) for v in (x, z, camera_y)):
        raise PanoError(f'相机位置须为有限数:({x}, {camera_y}, {z})')
    if abs(x) > w / 2 - .5 or abs(z) > d / 2 - .5:
        raise PanoError(f'相机 ({x:g}, {z:g}) 在白模地面范围之外(x ±{w / 2 - .5:g} m、z ±{d / 2 - .5:g} m 以内才能出全景),请把白模视角移到场景内')
    if camera_y <= 0:
        raise PanoError(f'相机高度须高于地面:{camera_y:g} m')
    p = [round(x, 3), round(camera_y, 3), round(z, 3)]
    if indoor and p[1] >= top - .2:
        raise PanoError(f'相机高 {p[1]} m 已到室内屋顶({top:g} m)之外,请把白模视角降到 {round(top - .3, 1):g} m 以下')
    hit = next((o['id'] for o in scene.get('objects', []) if _inside_shape(p, o)), None)
    if hit:
        raise PanoError(f'相机 ({x:g}, {camera_y:g}, {z:g}) 处在白模实体块 {hit} 里,出不了全景,请把白模视角移到空处')
    return p


def candidate_points(scene: dict, height: float, levels: list | None = None) -> list:
    """网格候选点。height = 眼高;levels = 各机位的站立面(缺省只有地面):每个网格点在与某层机位同层的站立面上各出一个候选。
    贴墙/贴家具的间距只看高出本站立面的实体(脚下的墙体、低处的房子不算)。"""
    w, _, d = scene['dimensions_m']
    levels = sorted(set(levels or [0.0]))
    objs = scene.get('objects', [])
    elevated = any(l > 0 for l in levels)
    pts = []
    nx, nz = int(w / GRID_STEP_M), int(d / GRID_STEP_M)
    for i in range(1, nx):
        for j in range(1, nz):
            x, z = round(-w / 2 + i * GRID_STEP_M, 3), round(-d / 2 + j * GRID_STEP_M, 3)
            for s in (surfaces_at(scene, x, z) if elevated else [0.0]):
                if not any(abs(s - l) <= SURFACE_LEVEL_TOL_M for l in levels):
                    continue
                p = [x, round(s + height, 3), z]
                if any(_inside(p, o) for o in objs):
                    continue
                around = [o for o in objs if _top(o) > s + .05]
                tall = [o for o in around if _top(o) > p[1] - 0.3]
                if _clearance(p, tall) < ANCHOR_CLEARANCE_M or _clearance(p, around) < ANCHOR_LOW_CLEARANCE_M:
                    continue
                pts.append(p)
    return pts


def _cam_key(c):
    return f"{c.get('ep', '')}/{c['shot_id']}:{c.get('role', 'start')}"


# ---------------------------------------------------------------- which part of the pano the served cameras actually use
# 分镜背景图按母图(垂直 55°、16:9 下水平 ≈85°)从全景重投影:一个机位用到的全景范围 ≈ 朝向 ±50°(含母图朝向取平均与锚点视差的余量)、
# 俯仰 ±32°。接缝(画面左右缘 = 镜头身后)是图像模型最容易画坏的一列;天底是第二处。
USE_HALF_H_DEG = 50.0
USE_HALF_V_DEG = 32.0
NADIR_USE_LAT_DEG = -45.0        # 机位视域下沿低于此纬度 = 用到天底带(全景最下 ~25%)


def _cam_angles(cam: dict) -> tuple[float, float, float, float]:
    """(方位角°, 俯仰角°, 水平半视角°, 垂直半视角°);方位角 0 = 世界 -Z(俯视图上方),顺时针 90 = +X(图右)。"""
    dx, dy, dz = (cam['target'][i] - cam['position'][i] for i in range(3))
    az = math.degrees(math.atan2(dx, -dz)) % 360
    el = math.degrees(math.atan2(dy, max(math.hypot(dx, dz), 1e-6)))
    fov = float(cam.get('fov') or cam.get('fov_v_deg') or 0)
    return az, el, max(USE_HALF_H_DEG, fov * 16 / 9 / 2 + 8), max(USE_HALF_V_DEG, fov / 2 + 5)


def _ang_dist(a: float, b: float) -> float:
    return abs((a - b + 180) % 360 - 180)


def seam_azimuth(yaw_deg: float) -> float:
    """接缝(镜头身后)的世界方位角。画面中心 = 局部 -Z 绕 Y 转 yaw → 世界 (-sin yaw, -cos yaw);身后反向。"""
    y = math.radians(yaw_deg)
    return math.degrees(math.atan2(math.sin(y), -math.cos(y))) % 360


def pick_seam_yaw(cams: list) -> float:
    """在 0/90/180/270 里选 yaw(四向文字按 90° 取整,不取任意角),让接缝落在服务机位最少看到的方向。
    代价 = Σ 机位视域与接缝的重叠深度;并列时让画面中心(模型画得最好的一列)尽量朝机位最集中的方向,再并列取 0。"""
    if not cams:
        return 0.0
    angles = [_cam_angles(c) for c in cams]
    best = None
    for yaw in (0.0, 90.0, 180.0, 270.0):
        seam = seam_azimuth(yaw); centre = (seam + 180) % 360
        cost = sum(max(0.0, 1 - _ang_dist(az, seam) / half) for az, _el, half, _v in angles)
        facing = sum(1 for az, _el, half, _v in angles if _ang_dist(az, centre) <= 45)
        key = (round(cost, 3), -facing, yaw)
        if best is None or key < best[0]:
            best = (key, yaw)
    return best[1]


def anchor_usage(anchor: dict, cams: list) -> dict:
    """本锚点服务的机位里,哪些的视域碰到接缝、哪些用到天底带。cams 里没有它服务的机位时返回 known=False(不知道就按碰到算)。"""
    serves = set(anchor.get('serves', []))
    mine = [c for c in cams or [] if _cam_key(c) in serves]
    if not mine:
        return {'known': False, 'cameras': 0, 'seam': [], 'nadir': []}
    seam = seam_azimuth(float(anchor.get('yaw_deg') or 0))
    out = {'known': True, 'cameras': len(mine), 'seam': [], 'nadir': []}
    for c in mine:
        az, el, half_h, half_v = _cam_angles(c)
        if _ang_dist(az, seam) <= half_h:
            out['seam'].append(_cam_key(c))
        if el - half_v <= NADIR_USE_LAT_DEG:
            out['nadir'].append(_cam_key(c))
    return out


def plan_anchors(scene: dict, cameras: list, existing: list | None = None, height: float | None = None) -> list:
    """贪心集合覆盖 → anchors[]{anchor_id, position, yaw_deg, source, locked, serves}。existing 里 locked 的锚点原样保留。
    height = 眼高(相对脚下站立面);锚点绝对高度逐点 = 站立面 + 眼高(城墙顶/高台/楼上的机位,锚点跟着上去)。"""
    height = height or default_anchor_height(cameras, scene)
    levels = [standing_surface(scene, c['position']) for c in cameras]
    anchors = [dict(a, serves=[]) for a in (existing or []) if a.get('locked')]
    uncovered = list(cameras)
    for a in anchors:
        a['position'][1] = a['position'][1] if a.get('position') and len(a['position']) == 3 else height
        served = [c for c in uncovered if can_serve(a['position'], c, scene)]
        a['serves'] = [_cam_key(c) for c in served]
        uncovered = [c for c in uncovered if c not in served]
    cands = candidate_points(scene, height, levels)
    # 机位本身也作候选(空旷处网格点可能都太远);机位在白模地面之外时夹回地面边缘内 0.5 m(白模外半球没有几何,全景只能瞎补)
    w, _, d = scene['dimensions_m']

    def at_camera(c):
        return anchor_pos_at(scene, max(-w / 2 + .5, min(w / 2 - .5, c['position'][0])),
                             max(-d / 2 + .5, min(d / 2 - .5, c['position'][2])), [c], height)
    for c in cameras:
        p = at_camera(c)
        if _free_at(scene, p):
            cands.append(p)
    while uncovered and cands:
        best = None
        for p in cands:
            served = [c for c in uncovered if can_serve(p, c, scene)]
            if not served:
                continue
            spread = sum(math.hypot(p[0] - c['position'][0], p[2] - c['position'][2]) for c in served) / len(served)
            score = (len(served), -spread, _clearance(p, tall_objects(scene, p[1])))
            if best is None or score > best[0]:
                best = (score, p, served)
        if best is None:
            break
        _, p, served = best
        anchors.append({'anchor_id': '', 'position': [round(v, 3) for v in p], 'yaw_deg': pick_seam_yaw(served), 'source': 'auto',
                        'locked': False, 'serves': [_cam_key(c) for c in served]})
        uncovered = [c for c in uncovered if c not in served]
    for c in uncovered:   # 仍无法覆盖(被实体包死的机位):以机位自身为锚点(同样夹回地面范围;高度随机位那一层,不落进实体)
        anchors.append({'anchor_id': '', 'position': at_camera(c),
                        'yaw_deg': pick_seam_yaw([c]), 'source': 'auto-self', 'locked': False, 'serves': [_cam_key(c)]})
    used = {a['anchor_id'] for a in anchors if a.get('anchor_id')}
    n = 1
    for a in anchors:
        if not a.get('anchor_id'):
            while f'A{n}' in used:
                n += 1
            a['anchor_id'] = f'A{n}'; used.add(a['anchor_id']); n += 1
    return anchors


# ---------------------------------------------------------------- cameras across episodes
def scene_cameras(base: Path, sid: str, eps: list | None = None) -> list:
    """本场景在各集白模里的全部机位(镜首 + 镜尾各一条)+ 组光照方案。"""
    return cameras_by_scene(base, eps).get(sid, [])


def cameras_by_scene(base: Path, eps: list | None = None) -> dict[str, list]:
    """一次读完各集白模 episode.json + shot_list.json,按 scene_id 分组返回机位。
    场景预览页要给每个场景算方案候选,逐场景调 scene_cameras 会把整集 JSON 反复解析(场景数 × 集数),须先调本函数再传 cameras=。"""
    from modules.shot_plates import plate_roles
    out: dict[str, list] = {}
    for f in sorted((base / 'directing').glob('ep*/whitebox/episode.json')):
        ep = f.parent.parent.name
        if eps and ep not in eps:
            continue
        episode = read(f, {}) or {}
        source = read(base / 'directing' / ep / 'shot_list.json', {}) or {}
        raw = {g['group_id']: g for g in source.get('generation_groups', [])}
        for g in episode.get('groups', []):
            sid = g.get('scene_id')
            if not sid:
                continue
            rg = raw.get(g['group_id'], {})
            scheme = scheme_slug(rg.get('lighting_scheme_id'), rg.get('time_of_day'))
            for cam in g.get('cameras', []):
                roles = plate_roles(cam)['roles']
                for role in roles:
                    key = cam['keyframes'][0] if role == 'start' else cam['keyframes'][-1]
                    out.setdefault(sid, []).append({'ep': ep, 'group_id': g['group_id'], 'shot_id': cam['shot_id'], 'role': role,
                                'position': list(key['position']), 'target': list(key['target']), 'fov': float(key['fov']),
                                'scheme': scheme, 'time_of_day': rg.get('time_of_day')})
    return out


_INDOOR_WORDS = ('室内', '内景', 'indoor', 'interior')
_OUTDOOR_NAME_WORDS = ('室外', '外景', 'outdoor', 'exterior', 'street')
_MIXED_WORDS = ('内外交替', '半室外', '半室内', '内外各半', 'int/ext', 'ext/int')


def _json_values(o) -> str:
    """JSON 里所有**值**拼成的文本(不含键名)。2026-09-20:旧判定对整份 lighting.json 做子串搜索,搜到的是字段名 "indoor" 自己——
    fengshen3 65 个场景里 57 个明写 "indoor": false 的室外场景(陈塘关全城、战场、山道…)全被判成室内、补了天花板。"""
    if isinstance(o, dict):
        return ' '.join(_json_values(v) for v in o.values())
    if isinstance(o, list):
        return ' '.join(_json_values(v) for v in o)
    return '' if isinstance(o, bool) or o is None else str(o)


def scene_indoor(base: Path, sid: str, _depth: int = 0) -> bool | None:
    """场景级室内外:True 室内 / False 室外 / None 内外混合或判不出(→ 逐锚点按白模围合判,见 anchor_indoor)。依据按可信度:
    ① 场景登记 index.json#int_ext(INT / EXT;INT/EXT = 混合)② lighting.json 显式 indoor 布尔 + enclosure(写「内外交替 / 半室外」= 混合)
    ③ 场景名里的「内景 / 外景」(子场景常只有 whitebox.json)④ 旧版设定沿用旧口径(值里有室内词、形制没有室外词)⑤ 什么设定都没有 → 跟上级场景。"""
    sid = component(sid)
    bdir = base / 'bible/scenes' / sid
    entry = {}
    idx = read(base / 'bible/scenes/index.json', {}) or {}
    for it in (idx.get('scenes') if isinstance(idx, dict) else idx) or []:
        if isinstance(it, dict) and it.get('id') == sid:
            entry = it
    int_ext = str(entry.get('int_ext') or '').upper().replace(' ', '')
    if int_ext:
        if 'INT' in int_ext and 'EXT' in int_ext:
            return None
        return int_ext.startswith('INT')
    lighting = read(bdir / 'lighting.json', {}) or {}
    if isinstance(lighting.get('indoor'), bool):
        if any(w in str(lighting.get('enclosure') or '').lower() for w in _MIXED_WORDS):
            return None
        return lighting['indoor']
    layout = read(base / 'assets/concepts/scenes' / sid / 'layout.json', {}) or {}
    name = f"{entry.get('name') or ''} {layout.get('scene_name') or ''}".lower()
    if any(w in name for w in _INDOOR_WORDS) != any(w in name for w in _OUTDOOR_NAME_WORDS):
        return any(w in name for w in _INDOOR_WORDS)
    # 旧版 lighting.json(dzg6 / liaozhai3:没有 indoor 字段)沿用旧口径——整份光照设定的**值**里有室内词、且建筑形制没有室外词
    form = _json_values((read(bdir / 'architecture.json', {}) or {}).get('form'))
    blob = (_json_values(lighting) + ' ' + form).lower()
    if lighting or form:
        if any(w in _json_values(lighting.get('enclosure')).lower() for w in _MIXED_WORDS):
            return None
        return any(w in blob for w in _INDOOR_WORDS if w != '内景') and not any(w in form.lower() for w in _OUTDOOR_NAME_WORDS)
    # 只有白模的子场景(fengshen3 SCN-0110 ← SCN-0037):名字也看不出 → 跟上级;上级也没有定论 → None,逐锚点按围合判
    if _depth < 5:
        for owner in scene_ancestors(base, sid)[1:2]:
            return scene_indoor(base, owner, _depth + 1)
    return None


def is_indoor(base: Path, sid: str) -> bool:
    """场景级布尔口径(世界模型、服务半径等不分锚点的地方用):混合 / 判不出按室外。分锚点的地方用 anchor_indoor。"""
    return scene_indoor(base, sid) is True


def anchor_indoor(base: Path, sid: str, scene: dict, anchor: dict, override: bool | None = None) -> bool:
    """这个锚点出全景时要不要补天花板 / 按室内写提示词。场景级有定论就用它;内外混合(fengshen3 SCN-0046 云台 + 洞内主室、
    SCN-0127 宫门前 + 正殿)按白模围合逐锚点判:四周最近命中大多是通顶高墙(顶 ≥ max(0.6 × 场景高, 镜头高 + 1.5 m))= 室内;
    院墙矮于此,不算。override = CLI --indoor / --outdoor。"""
    if override is not None:
        return bool(override)
    flag = scene_indoor(base, sid)
    if flag is not None:
        return flag
    return point_walled(scene, anchor['position']) >= WALLED_MIN      # 与服务半径的逐点判定同一口径


# ---------------------------------------------------------------- whitebox depth pano (Playwright)
GUIDES_VERSION = 4               # 外景白模全景投影引导线版本(3 = 图幅外地面按水陆分别画,2026-10-04;4 = 低于 y=0 的地形块也贴俯视图 + 网格,2026-10-05);depth_pano.json 的 guides 低于此值 → 出全景前重渲白模(本机、不花钱)
SKY_PLANE_M = 25.0               # 虚拟天空网格平面离镜头的高度


WATER_MASK_W = 256               # 水陆判定的工作分辨率(宽)
WATER_BLUE_MIN = 0.19            # (B−R)/均值:海面 0.21–0.27、河面 0.3–0.7;云海 0.10–0.16、暖色沙土为负
WATER_TEX_MAX = 0.05             # 9×9 邻域亮度标准差 / 均值:水面 0.02–0.04;林地 0.13–0.16(林地同样偏青,靠纹理分开)
WATER_DEEP_BLUE = 0.35           # 很蓝的深色河面带波纹(fengshen3 SCN-0110 水中锚点处 蓝 0.52–0.67、纹理 0.06–0.08):纹理上限放宽
WATER_DEEP_TEX_MAX = 0.10
WATER_LUM = (20.0, 160.0)        # 亮度窗:排除黑边(≈11)与云海 / 白玉地面(165–225)
WATER_MIN_AREA = 0.015           # 小于图幅 1.5% 的连通块不算水体
WATER_OVERRIDE = 'ground_water.png'   # 场景目录下放这张图(白 = 水,与俯视图同幅)即覆盖自动判定
NADIR_LAND_MAX = 0.15            # 脚下那一圈水占比 ≤ 此值才断言「脚下是陆地」
EDGE_WATER_MIN = 0.35            # 图幅边缘沿边 ±1/12 边长内水占比 ≥ 此值 → 这段边缘之外按水画(判水有漏洞,沿边抹平)
OFFMAP_LAND_RGB = (165.0, 150.0, 125.0)
_water_cache: dict = {}


def water_mask(plan):
    """俯视图 → 水面掩码(bool,宽 WATER_MASK_W)。颜色 + 纹理启发式:偏蓝、平滑、亮度居中的大块 = 水。
    已知误判:黄昏 / 夜景俯视图里成片的暗青色屋面街巷会判成水(fengshen3 SCN-0141 关内一侧),与暗色河面在颜色纹理上分不开;
    云海、白玉地面靠亮度窗排除。判错时在场景目录放 WATER_OVERRIDE 覆盖。"""
    import cv2
    import numpy as np
    from PIL import Image
    im = plan.convert('RGB')
    W = WATER_MASK_W; H = max(1, round(W * im.height / im.width))
    a = np.asarray(im.resize((W * 2, H * 2), Image.LANCZOS), dtype=np.float32)
    lum = a.mean(axis=2)
    mu = cv2.blur(lum, (9, 9)); sd = np.sqrt(np.maximum(cv2.blur(lum * lum, (9, 9)) - mu * mu, 0))
    tex = cv2.resize(sd / np.maximum(mu, 20), (W, H), interpolation=cv2.INTER_AREA)
    s = cv2.resize(a, (W, H), interpolation=cv2.INTER_AREA)
    mean = s.mean(axis=2)
    blue = (s[..., 2] - s[..., 0]) / np.maximum(mean, 10)
    smooth = ((blue > WATER_BLUE_MIN) & (tex < WATER_TEX_MAX)) | ((blue > WATER_DEEP_BLUE) & (tex < WATER_DEEP_TEX_MAX))
    m = (smooth & (mean > WATER_LUM[0]) & (mean < WATER_LUM[1])).astype(np.uint8)
    k = np.ones((5, 5), np.uint8)
    m = cv2.morphologyEx(cv2.morphologyEx(m, cv2.MORPH_OPEN, k), cv2.MORPH_CLOSE, k)
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, 8)
    keep = [i for i in range(1, n) if st[i, cv2.CC_STAT_AREA] >= WATER_MIN_AREA * m.size]
    return np.isin(lab, keep)


def scene_water_mask(base: Path, sid: str):
    """(掩码, 来源 'file' | 'auto');没有俯视图 → (None, None)。按文件 mtime 缓存。"""
    import numpy as np
    from PIL import Image
    sdir = base / 'assets/concepts/scenes' / component(sid)
    override = sdir / WATER_OVERRIDE
    plan_file = sdir / ((read(sdir / 'layout.json', {}) or {}).get('layout_top') or 'layout_top.png')
    src, kind = (override, 'file') if override.is_file() else (plan_file, 'auto')
    if not src.is_file():
        return None, None
    key = (str(src), src.stat().st_mtime_ns)
    if key not in _water_cache:
        im = Image.open(src)
        if kind == 'file':
            H = max(1, round(WATER_MASK_W * im.height / im.width))
            _water_cache[key] = np.asarray(im.convert('L').resize((WATER_MASK_W, H), Image.BOX)) > 127
        else:
            _water_cache[key] = water_mask(im)
    return _water_cache[key], kind


def edge_water(mask):
    """水面掩码 → 只把最外一圈换成沿边抹平后的判定(图幅外地面按它归类):自动判水在暗河面上常有漏洞,
    漏洞那一段边缘之外会被画成陆地、把河切断。"""
    import numpy as np
    out = mask.copy()

    def smooth(line):
        k = max(3, len(line) // 6) | 1
        return np.convolve(np.pad(line.astype(np.float64), k // 2, mode='edge'), np.ones(k) / k, mode='valid') >= EDGE_WATER_MIN
    out[0, :] = smooth(mask[0, :]); out[-1, :] = smooth(mask[-1, :])
    out[:, 0] = smooth(mask[:, 0]); out[:, -1] = smooth(mask[:, -1])
    return out


def ground_cover(mask, floor_wd, position) -> dict:
    """锚点脚下的水陆:{'nadir': land|water|shore, 'nadir_water': 脚下那一圈水占比, 'offmap_land': 图幅外有按陆地画的一段,
    'water_fraction'}。图幅外按最近的图幅边缘归类。"""
    import numpy as np
    fw, fd = float(floor_wd[0]), float(floor_wd[1])
    edge = edge_water(mask)
    H, W = mask.shape
    r = max(2.0, 0.5 * float(position[1]))                                  # 「脚下」= 天底附近那一圈:镜头越高范围越大
    g = np.linspace(-r, r, 21); gx, gz = np.meshgrid(g, g); disc = gx * gx + gz * gz <= r * r
    u = np.clip((float(position[0]) + gx[disc]) / fw + .5, 0, 1 - 1e-6); v = np.clip((float(position[2]) + gz[disc]) / fd + .5, 0, 1 - 1e-6)
    frac = float(edge[(v * H).astype(int), (u * W).astype(int)].mean())
    nadir = 'land' if frac <= NADIR_LAND_MAX else 'water' if frac >= .7 else 'shore'
    border = np.concatenate([edge[0, :], edge[-1, :], edge[:, 0], edge[:, -1]])
    return {'nadir': nadir, 'nadir_water': round(frac, 2), 'offmap_land': bool((~border).any()), 'water_fraction': round(float(mask.mean()), 3)}


def ground_cover_rule(cover: dict) -> str:
    """地面水陆句:判为陆地才断言;其余沿用「贴图显示脚下是水就画水」的条件句。图幅外有按陆地画的一段时补一句那是陆地。"""
    out = GROUND_NADIR_LAND_RULE if cover['nadir'] == 'land' else GROUND_NADIR_READ_RULE
    return out + (GROUND_OFFMAP_LAND_RULE if cover.get('offmap_land') else '')


def draw_projection_guides(color, valid, depth, cam_h: float, yaw_deg: float, *, ground_plan=None, cam_xz=(0.0, 0.0), floor_wd=None, water=None):
    """开阔外景白模只有几个小盒子贴着地平线,上半幅纯色、下半幅淡地面,看上去就是一张普通广角构图,图像模型读不出等距柱状投影
    (fengshen3 SCN-0110:2:1 成图是广角照片)。给无几何的天空与地面补世界直角网格:直线在等距柱状里弯成向天顶/天底汇聚的曲线,
    是这种投影最强的视觉签名;地平线补四向刻度。只画在无几何的天空与地面像素上,不盖白模块体;不动深度全景。
    ground_plan(俯视布局图)+ cam_xz + floor_wd=(宽, 深):把俯视图按地面世界坐标贴到白模地面上(v2,2026-09-20)。白模地面是一整块
    平面,不分水 / 沙 / 草 / 路——fengshen3 SCN-0110 站在水里的 A2 / A5 / A7 锚点,成图脚下全是砂砾滩,水只在远处。贴上俯视图后
    [Image 1] 直接给出这个锚点脚下与四周是什么、岸线在哪(已按等距柱状弯好)。按像素在地面上的跨度选降采样层,免掠射处闪烁。
    water(water_mask 的水面掩码,v3):图幅之外的地面按最近图幅边缘的水陆分别画——水边外照旧延伸边缘像素(还是水);陆地外改成
    偏暖的土色(边缘色与 OFFMAP_LAND_RGB 混合)。原先一律延伸边缘像素,地图角上的锚点四周 3/4 是图幅外,边缘又是背阴林地的暗青色,
    一直铺到地平线,模型读成水面(fengshen3 SCN-0036 A5)。不传 water = 旧画法。
    下沉地形(v4,2026-10-05):命中点低于 y=0 的体块(下山的坡面 / 低一级的台地 / 下坡的路)也是地面,同样按命中点的 (x, z) 贴俯视图
    + 网格。原先贴图只认 y=0 平面,这些块保持白模原色——悬在东坡上方的锚点(fengshen3 SCN-0109 A2)天底带一半是纯白空洞,
    提示词却说「[Image 1] 的地面贴着俯视图」,模型脚下没有投影线索,出成航拍广角照片。陡面(崖壁)只贴图不画网格。"""
    import numpy as np
    from PIL import Image
    h, w = depth.shape
    img = np.asarray(color.convert('RGB').resize((w, h)), dtype=np.float64).copy()
    dirs = _equirect_rays(yaw_deg, w, h).reshape(h, w, 3)
    dy = dirs[..., 1]
    pix = math.pi / h                                        # 每像素弧度
    cam_h = max(float(cam_h), 0.3)

    def grid(t, spacing):
        """平面上世界直角网格的线覆盖度 0–1:线宽恒 ~1.6 px,格子小于 ~6 px 时淡出(免地平线处摩尔纹)。"""
        x = dirs[..., 0] * t; z = dirs[..., 2] * t
        foot = np.maximum(t * pix / np.maximum(np.abs(dy), 1e-3), 1e-6)   # 一像素在该平面上的跨度(含掠射拉长)
        # 网格线落在相对镜头 (k+½)·spacing 处:镜头在格心,没有线穿过天顶/天底(穿过的线会成整幅高的竖直线,反而像分屏)
        d = np.minimum(np.abs(x / spacing % 1 - .5), np.abs(z / spacing % 1 - .5)) * spacing
        line = np.clip(1.6 - d / foot, 0, 1)
        return line * np.clip((spacing / foot - 6) / 10, 0, 1)

    with np.errstate(divide='ignore', invalid='ignore'):
        t_ground = np.where(dy < -1e-4, cam_h / -dy, np.inf)
        t_sky = np.where(dy > 1e-4, SKY_PLANE_M / dy, np.inf)
    # 地面像素 = 下半球且(无几何 或 深度落在 y=0 平面上 或 命中点低于 y=0 的下沉地形);天空像素 = 上半球无几何
    sunk = valid & (dy < 0) & (depth > 1.03 * t_ground + 0.05)
    ground = (dy < 0) & (~valid | (np.abs(depth - t_ground) < 0.03 * t_ground + 0.05) | sunk)
    sky = (dy > 0) & ~valid
    tg = np.where(sunk, depth, np.where(np.isfinite(t_ground), t_ground, 1e9)); ts = np.where(np.isfinite(t_sky), t_sky, 1e9)
    level_ground = ground
    if sunk.any():
        # 网格是世界 x / z 等值线的竖直投影:恰好落在某条等值线上的竖直崖壁会整面涂成线色 → 只画在朝上的面(法线离竖直 < 60°)
        pts = dirs * depth[..., None]
        nrm = np.cross(np.gradient(pts, axis=1), np.gradient(pts, axis=0))
        level_ground = ground & (~sunk | (np.abs(nrm[..., 1]) > 0.5 * np.linalg.norm(nrm, axis=2)))
    if ground_plan is not None and floor_wd:
        fw, fd = float(floor_wd[0]), float(floor_wd[1])
        gx = cam_xz[0] + dirs[..., 0] * tg; gz = cam_xz[1] + dirs[..., 2] * tg
        u = gx / fw + .5; v = gz / fd + .5                                 # 俯视图:上缘 = -Z,左缘 = -X,整幅铺满白模地面
        inside = ground                                                    # 图幅之外按边缘延伸(水边外还是水),不留一圈「白地」被读成陆地
        off_map = (u < 0) | (u >= 1) | (v < 0) | (v >= 1)
        u = np.clip(u, 0, 1 - 1e-6); v = np.clip(v, 0, 1 - 1e-6)
        foot = tg * pix / np.maximum(np.abs(dy), 1e-3)                     # 一像素在地面上的跨度(米)
        plan = ground_plan.convert('RGB')
        m_per_px = fw / plan.width
        level = np.clip(np.floor(np.log2(np.maximum(foot / m_per_px, 1.0))), 0, 6).astype(int)
        for lv in range(7):
            sel = inside & (level == lv)
            if not sel.any():
                continue
            small = np.asarray(plan.resize((max(1, plan.width >> lv), max(1, plan.height >> lv)), Image.BOX), dtype=np.float64)
            yy = np.clip((v[sel] * small.shape[0]).astype(int), 0, small.shape[0] - 1)
            xx = np.clip((u[sel] * small.shape[1]).astype(int), 0, small.shape[1] - 1)
            img[sel] = img[sel] * .15 + small[yy, xx] * .85
        if water is not None:
            mh, mw = water.shape
            land_out = ground & off_map & ~edge_water(water)[(v * mh).astype(int), (u * mw).astype(int)]
            img[land_out] = img[land_out] * .4 + np.array(OFFMAP_LAND_RGB) * .6
    a_ground = np.maximum(grid(tg, 1.0) * .8, grid(tg, 5.0)) * level_ground   # 5 = 奇数倍,粗线与细线重合
    if ground_plan is not None:
        a_ground = a_ground * .45                                           # 地面已有俯视图纹理:网格只留淡淡一层示意投影
    a_sky = np.maximum(grid(ts, 10.0) * .8, grid(ts, 50.0)) * sky
    for alpha, rgb in ((a_ground, (70, 96, 70)), (a_sky, (96, 108, 128))):
        img += (np.array(rgb, dtype=np.float64) - img) * (alpha * .85)[..., None]
    # 地平线四向刻度(无文字,免模型照抄标签):前/右/后/左各一道竖线,只落在天空/地面像素
    free = ground | sky
    mid = h // 2
    for frac in (0.0, .25, .5, .75, 1.0):
        c = min(w - 1, int(round(frac * (w - 1))))
        band = np.zeros((h, w), dtype=bool); band[mid - h // 24: mid + h // 24, max(0, c - 1): c + 2] = True
        img[band & free] = (60, 60, 60)
    return Image.fromarray(np.clip(img, 0, 255).astype('uint8'))


def render_whitebox_pano(base: Path, sid: str, anchor: dict, *, indoor: bool, log=print, out_dir: Path | None = None) -> dict:
    """无头 Chromium 渲径向深度全景 + 白模彩色全景到 panos/<anchor>/(out_dir 指定则写到该目录,
    世界模型链 modules/worldlabs.py 在场景没有锚点时把自动机位的全景渲进 world/,不进 panos 索引)。"""
    try:
        import numpy as np
        from PIL import Image
        from playwright.sync_api import sync_playwright
    except ImportError as e:
        raise PanoError('缺少 numpy / Pillow / Playwright,请安装项目依赖并运行 python -m playwright install chromium') from e
    from modules.whitebox import load_scene
    scene = load_scene(base, sid)
    out = out_dir if out_dir is not None else panos_dir(base, sid) / anchor['anchor_id']
    out.mkdir(parents=True, exist_ok=True)
    width, height = DEPTH_SIZE
    camera = [float(v) for v in anchor['position']]
    yaw = math.radians(float(anchor.get('yaw_deg') or 0))
    payload = {'scene': scene, 'ceiling': bool(indoor)}
    with sync_playwright() as p:
        kwargs = {'headless': True, 'args': ['--enable-webgl', '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--allow-file-access-from-files']}
        if os.environ.get('VIDEOAGENTS_CHROMIUM'):
            kwargs['executable_path'] = os.environ['VIDEOAGENTS_CHROMIUM']
        browser = p.chromium.launch(**kwargs)
        try:
            page = browser.new_page(viewport={'width': 256, 'height': 128})
            errors = []
            page.on('pageerror', lambda e: errors.append(str(e)))
            page.add_init_script('window.whiteboxPanoData = ' + json.dumps(payload, ensure_ascii=False) + ';')
            page.goto((STATIC / 'whitebox-pano-export.html').as_uri())
            page.wait_for_function('window.whiteboxPanoReady === true', timeout=60000)
            page.evaluate('() => window.whiteboxPano.load()')
            log(f"   渲白模全景 {anchor['anchor_id']} @ {camera} yaw {anchor.get('yaw_deg', 0)}° {'室内(补顶)' if indoor else '室外'} …")
            result = page.evaluate('(o) => window.whiteboxPano.render(o)',
                                   {'position': camera, 'yaw': yaw, 'cube': DEPTH_CUBE, 'width': width, 'height': height})
            if errors:
                raise PanoError('渲染页报错:' + ' | '.join(errors)[:1500])
        finally:
            browser.close()
    depth = np.frombuffer(base64.b64decode(result['depth_base64']), dtype='<f4').reshape(height, width).copy()
    valid = depth > 0
    raw_depth = depth.copy()
    if valid.mean() < 0.1:   # 开放场景(室外/机位在白模地面外)天地本就无几何,只拦「什么都没渲出来」
        raise PanoError(f"{anchor['anchor_id']}: 深度全景有效像素只有 {valid.mean():.0%},场景几何可能没渲染出来")
    z_max = float(depth[valid].max())
    depth[~valid] = z_max * 4      # 无几何(漏天/漏地)按远处理
    np.save(out / 'depth_pano.npy', depth)
    color_jpeg = base64.b64decode(result['color_jpeg'])
    if indoor:
        (out / 'whitebox_pano.jpg').write_bytes(color_jpeg)
    else:
        import io
        sdir = base / 'assets/concepts/scenes' / component(sid)
        plan_file = sdir / ((read(sdir / 'layout.json', {}) or {}).get('layout_top') or 'layout_top.png')
        plan = Image.open(plan_file) if plan_file.is_file() else None
        draw_projection_guides(Image.open(io.BytesIO(color_jpeg)), valid, raw_depth, camera[1], float(anchor.get('yaw_deg') or 0),
                               ground_plan=plan, cam_xz=(camera[0], camera[2]),
                               floor_wd=(scene['dimensions_m'][0], scene['dimensions_m'][2]),
                               water=scene_water_mask(base, sid)[0]).save(out / 'whitebox_pano.jpg', quality=92)
    # 镜头正下方实际地面的海拔(天底那几行的深度;正下方没有几何 = y=0):下沉地形上方的锚点,提示词的离地高度按它写
    nadir = raw_depth[-max(2, height // 256):]
    ground_y = round(camera[1] - float(np.median(nadir[nadir > 0])), 2) + 0.0 if (nadir > 0).mean() > .5 else 0.0
    record = {'schema_version': SCHEMA, 'scene_id': sid, 'anchor_id': anchor['anchor_id'], 'written_at': _now(),
              'camera': {'position': camera, 'yaw_deg': float(anchor.get('yaw_deg') or 0), 'height_m': camera[1], 'ground_y': ground_y},
              'size': [width, height], 'cube': DEPTH_CUBE, 'indoor': indoor, 'guides': 0 if indoor else GUIDES_VERSION, 'valid_fraction': round(float(valid.mean()), 4),
              'z_max': round(z_max, 3)}
    (out / 'depth_pano.json').write_text(json.dumps(record, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    return record


def whitebox_pano_stale(base: Path, sid: str, anchor: dict) -> bool:
    return whitebox_pano_stale_at(panos_dir(base, sid) / anchor['anchor_id'], anchor)


def whitebox_pano_stale_at(out: Path, anchor: dict) -> bool:
    """目录 out 下的白模深度全景是否缺失/与锚点位置、yaw 不符。"""
    rec = read(out / 'depth_pano.json', None)
    if not rec or not (out / 'depth_pano.npy').is_file() or not (out / 'whitebox_pano.jpg').is_file():
        return True
    cam = rec.get('camera') or {}
    return (math.dist(cam.get('position', [9e9] * 3), anchor['position']) > .05
            or abs(float(cam.get('yaw_deg') or 0) - float(anchor.get('yaw_deg') or 0)) > .5)


# ---------------------------------------------------------------- image model capability
def pano_support(cfg: dict) -> tuple[bool, str]:
    """当前图像渠道能否按任意宽高(2880×1440,2:1)出图。不能 → 全景链停下,让用户换模型(不自行换)。"""
    provider = str(cfg.get('provider') or '')
    model = str(cfg.get('model') or '')
    m = model.lower()
    if provider in ('volcengine', 'byteplus'):
        return True, 'Seedream 系列接受任意 size'
    if provider in ('comfyui', 'videoagents'):
        return True, '按 width/height 传入工作流'
    if provider == 'fal':
        if 'nano-banana' in m or 'kontext' in m:
            return False, 'Fal 该家族只接受固定宽高比枚举(无 2:1)'
        if 'hunyuan-image' in m:
            return False, 'Fal HunyuanImage 无参考图端点'
        if 'flux-3' in m:
            return True, 'aspect_ratio 枚举含 2:1'
        return True, 'image_size {width,height}'      # 含 GPT Image(2026-10-10 起按请求宽高出图,2880x1440 合规)
    if provider in ('minimax', 'openrouter'):
        return False, f'{provider} 图像模型只接受固定宽高比,不支持 2:1 全景'
    return False, f'{provider} 渠道未验证支持 2:1 全景'


def mark_blocked(base: Path, sid: str, idx: dict, cfg: dict, reason: str):
    idx['blocked'] = {'reason': 'pano_unsupported', 'provider': cfg.get('provider'), 'model': cfg.get('model'),
                      'detail': reason, 'at': _now()}
    save_index(base, sid, idx)


def check_pano_support(base: Path, sid: str, idx: dict, log=print) -> dict:
    from modules.genmedia import get_config, image_pref_env
    with image_pref_env('panos'):   # 场景预览页「🌐 全景模型」的选择(空=全局,不回退到本页「🎨 图像模型」)
        cfg = get_config('image')
    ok, reason = pano_support(cfg)
    if not ok:
        mark_blocked(base, sid, idx, cfg, reason)
        raise PanoUnsupported(f"当前图像模型 {cfg.get('provider')}/{cfg.get('model')} 不支持 2:1 等距柱状全景({reason});"
                              "全景图与分镜背景图已暂停。请用户切换图像模型(如火山 Seedream 5.0 pro)后重跑:场景预览页顶部「🌐 全景模型」有选则改那里,否则改控制台「🎨 生成模型」。")
    if idx.get('blocked'):
        idx.pop('blocked', None); save_index(base, sid, idx)
    return cfg


# ---------------------------------------------------------------- prompt
def _flat(v):
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, list):
        return '; '.join(x for x in (_flat(i) for i in v) if x)
    if isinstance(v, dict):
        return '; '.join(x for x in (_flat(i) for i in v.values()) if x)
    return ''


def scene_ancestors(base: Path, sid: str) -> list[str]:
    """[sid, 父, 祖父 …]:子场景(index.json#parent)常常只有 whitebox.json,光照方案 / 建筑设定挂在上级
    (fengshen3 SCN-0140 → SCN-0108 → SCN-0036,机位用的方案就叫 LGT-SCN-0036-DAY-B)。"""
    idx = read(base / 'bible/scenes/index.json', {}) or {}
    parents = {it.get('id'): it.get('parent') or it.get('parent_id')
               for it in ((idx.get('scenes') if isinstance(idx, dict) else idx) or []) if isinstance(it, dict)}
    chain = [sid]
    while parents.get(chain[-1]) and parents[chain[-1]] not in chain and len(chain) < 6:
        chain.append(parents[chain[-1]])
    return chain


def scene_name_of(base: Path, sid: str) -> str:
    idx = read(base / 'bible/scenes/index.json', {}) or {}
    for it in (idx.get('scenes') if isinstance(idx, dict) else idx) or []:
        if isinstance(it, dict) and it.get('id') == sid:
            return str(it.get('name') or '')
    return ''


def lighting_scheme(base: Path, sid: str, scheme: str) -> dict:
    for owner in scene_ancestors(base, sid):
        doc = read(base / 'bible/scenes' / component(owner) / 'lighting.json', {}) or {}
        for s in doc.get('schemes', []):
            if scheme_slug(s.get('scheme_id') or s.get('id')) == scheme:
                return s
    return {}


# ---------------------------------------------------------------- 窗/门洞口(只供视频提示词接线 sync_shot_plates 的【场景】段用;
# 2026-09-14 曾接入全景提示词/全景透光机检与母图提示词/母图保真机检,两处实测效果不佳均已回退,只保留视频提示词里的洞口暗面句。)
NIGHT_WORDS = ('夜', '晚', 'night', 'midnight')
WINDOW_SOURCE_WORDS = ('窗', 'window', 'daylight', 'sunlight', 'sun ', '日光', '月光', 'moon', 'skylight', '天光', 'outside', '门外')


def opening_apertures(scene: dict, layout: dict) -> list[dict]:
    """白模里的窗/门洞口盒:墙段命名 room-<side>-<地标>-lintel(过梁)/-sill(窗台)→ 洞口 = 窗台顶到过梁底(无窗台的门洞自地面起),
    平面范围取过梁段;名称/kind 取布局地标(opening / entrance)。返回 [{id, name, kind, position, size_m}]。"""
    objs = {o['id']: o for o in scene.get('objects', []) if isinstance(o, dict) and o.get('id')}
    landmarks = {lm['id']: lm for lm in layout.get('landmarks', []) if isinstance(lm, dict) and lm.get('id')}
    out = []
    for oid, o in objs.items():
        m = re.fullmatch(r'room-([nsew])-(.+)-lintel', oid)
        if not m:
            continue
        side, lid = m.groups()
        sill = objs.get(f'room-{side}-{lid}-sill')
        lx, ly, lz = o['position']; sx, sy, sz = o['size_m']
        top = ly - sy / 2
        bottom = (sill['position'][1] + sill['size_m'][1] / 2) if sill else 0.0
        if top - bottom < 0.2:
            continue
        lm = landmarks.get(lid) or {}
        out.append({'id': lid, 'name': lm.get('name_en') or lm.get('name') or lid.replace('_', ' '),
                    'kind': lm.get('kind') or ('opening' if sill else 'entrance'),
                    'position': [lx, (top + bottom) / 2, lz], 'size_m': [sx, top - bottom, sz]})
    return out


def openings_rule(scheme: dict, apertures: list, time_of_day: str | None = None) -> tuple[str, str]:
    """(提示词句, 负面词):夜间方案且主光不是窗/门外来光 → 全部洞口写成不透光暗面;否则 ('', '')。"""
    tod = str(((scheme.get('condition') or {}).get('time_of_day')) or time_of_day or '').lower()
    blob = ' '.join(str(scheme.get(k) or '') for k in ('key_source', 'direction')).lower()
    blob = blob.replace("日光灯", "")
    if not apertures or not any(w in tod for w in NIGHT_WORDS) or any(w in blob for w in WINDOW_SOURCE_WORDS):
        return '', ''
    names = ', '.join(dict.fromkeys(a['name'] for a in apertures))
    sentence = (f"Every window and door opening of this location ({names}) is dark and unlit: paper or lattice windows read as dull, "
                "opaque surfaces darker than the surrounding wall, door openings show only unlit darkness beyond, and no light of any kind "
                "glows through or comes in from any window or doorway — the only light is the practical source named in the lighting sentence.")
    negative = ('glowing window, light shining through window, backlit window, moonlight through window, daylight, sunlight, sky light, '
                'bright doorway, light from outside')
    return sentence, negative


def openings_rule_zh(scheme: dict, apertures: list, time_of_day: str | None = None) -> str:
    """同 openings_rule 的中文句(Seedance 2.5 中文提示词的【场景】段用)。"""
    if not openings_rule(scheme, apertures, time_of_day)[0]:
        return ''
    names = '、'.join(dict.fromkeys(a['name'] for a in apertures))
    return f"本场为夜景，所有窗户与门口（{names}）都是不透光的暗面，没有任何光从窗或门透进来；画内唯一光源按本组光照描述。"


def openings_for(base: Path, sid: str, scheme_id: str | None, time_of_day: str | None = None) -> dict:
    """场景洞口 + 本方案的洞口光照规则:{'apertures', 'rule', 'rule_zh', 'negative', 'scheme'}。scheme_id 可为 id 或 slug。"""
    from modules.whitebox import load_scene
    sid = component(sid)
    try:
        scene = load_scene(base, sid)
    except Exception:  # noqa: BLE001
        scene = read(base / 'assets/concepts/scenes' / sid / 'whitebox.scene.json', {}) or {}
    layout = read(base / 'assets/concepts/scenes' / sid / 'layout.json', {}) or {}
    sch = lighting_scheme(base, sid, scheme_slug(scheme_id, time_of_day))
    apertures = opening_apertures(scene, layout)
    rule, negative = openings_rule(sch, apertures, time_of_day)
    return {'apertures': apertures, 'rule': rule, 'rule_zh': openings_rule_zh(sch, apertures, time_of_day), 'negative': negative, 'scheme': sch}


# ---------------------------------------------------------------- what this anchor can actually see
# 一个 SCN 同时含室内外(fengshen3 SCN-0046:云台 + 洞内主室)时,按整场景写的四向文字 / 物体清单 / 全域说明 / 俯视图会把墙外的
# 东西全喂给模型,洞内锚点被画成洞府外观定场图。以下按锚点对白模几何逐射线判可见性,提示词只写看得见的。
VIS_SIZE = (720, 360)
VIS_MIN_PX = 10                  # 少于此像素(720×360)= 看不见,不进清单
VIS_PROMINENT = 0.35             # 可见像素 / 无遮挡时应占像素 ≥ 此值 = 看得清;否则只是「从开口里瞥见」
SECTOR_OPEN_MAX = 0.10           # 某向地平线带里「看得出去」的像素占比低于此值 = 该向被墙挡死
OPEN_DISTANCE_M = 25.0
SECTOR_WALL_MIN = 0.5            # 某向地平线带里最近命中是通顶高墙(盒体)的占比 ≥ 此值 = 挡着的是墙;否则照实写挡着的物体
SECTOR_BLOCKER_MIN = 0.15        # 物体占该向地平线带 ≥ 此比例才写进「近处挡着」
OUTDOOR_WORDS = ('云海', '云面', '云台', '台外', '山道', '星月', '星空', '月光', '月色', '天空', '天幕', '日光', '阳光', '崖前', '下不见底',
                 'sky', 'cloud', 'moon', 'star', 'sunlight', 'terrace', 'horizon', 'outdoor', 'exterior')
INDOOR_RULE = (
    "The camera is INSIDE a roofed room: the dark band across the top of the blockout is the solid ceiling overhead and the tall blocks "
    "are solid walls. Sky or outdoor scenery appears only through the blockout's door and window openings, at exactly their position "
    "and size. "
)
ENCLOSED_RULE = (
    "The camera is INSIDE an enclosed room: solid walls on every side and a solid ceiling overhead, exactly as the blockout shows. Not an "
    "exterior or establishing view: never show the outside of the building, open sky or a distant landscape, except the little visible "
    "through the blockout's door or window openings. "
)
_VIEW_CACHE: dict = {}
_FUNCTION_CHARS = set('的那这一处根株片座排块与和在被向自其之上下里内外旁侧边前后左右东西南北')
_EN_STOP = {'that', 'this', 'with', 'from', 'side', 'into', 'near', 'wall', 'room', 'main', 'inner', 'outer', 'stone', 'door'}


def anchor_view(scene: dict, anchor: dict, indoor: bool) -> dict:
    """锚点处对白模几何逐射线求最近命中 → 每物体可见像素 / 无遮挡应占像素,以及前右后左四向「看得出去」的占比。"""
    import numpy as np
    key = (json.dumps(scene.get('objects', []), sort_keys=True, default=str), tuple(anchor['position']), float(anchor.get('yaw_deg') or 0), indoor)
    if key in _VIEW_CACHE:
        return _VIEW_CACHE[key]
    w, h = VIS_SIZE
    dirs = _equirect_rays(float(anchor.get('yaw_deg') or 0), w, h)
    origin = [float(v) for v in anchor['position']]
    boxes = scene_boxes(scene, indoor)
    n_fixed = len(boxes) - len(scene.get('objects', []))          # 地板(+ 天花板)
    ts = np.stack([raycast(origin, dirs, [b]) for b in boxes], axis=0)
    nearest = np.argmin(ts, axis=0); tmin = ts.min(axis=0)
    nearest = np.where(np.isfinite(tmin), nearest, -1)
    # 贴地的薄块(水池面、铺装、门槛线;顶面 ≤ 8 cm)与地板同高,射线最近命中会判给地板:按地板命中点落在其占地内归还给它
    hitp = np.asarray(origin)[None, :] + dirs * np.where(np.isfinite(ts[0]), ts[0], 0.0)[:, None]
    down = np.isfinite(ts[0])
    for i, o in enumerate(scene.get('objects', [])):
        cy_, sy_ = float(o['position'][1]), float(o['size_m'][1])
        if cy_ + sy_ / 2 > 0.08:
            continue
        c, sn = math.cos(-float(o.get('yaw') or 0)), math.sin(-float(o.get('yaw') or 0))
        dx = hitp[:, 0] - float(o['position'][0]); dz = hitp[:, 2] - float(o['position'][2])
        inside = down & (np.abs(c * dx + sn * dz) <= float(o['size_m'][0]) / 2) & (np.abs(-sn * dx + c * dz) <= float(o['size_m'][2]) / 2)
        ts[n_fixed + i] = np.where(inside, ts[0], np.inf)
        nearest = np.where(inside & (nearest == 0), n_fixed + i, nearest)
    objects = {}
    for i, o in enumerate(scene.get('objects', [])):
        full = int(np.isfinite(ts[n_fixed + i]).sum()); seen = int((nearest == n_fixed + i).sum())
        objects[o['id']] = {'px': seen, 'full': full, 'fraction': round(seen / full, 3) if full else 0.0,
                            'cols': np.nonzero((nearest == n_fixed + i).reshape(h, w).any(axis=0))[0]}
    ids = nearest.reshape(h, w); t = tmin.reshape(h, w)
    band = slice(int(h * (90 - 20) / 180), int(h * (90 + 3) / 180))   # 地平线上 20° 到下 3°:越过矮家具、不看脚下地面
    tall_top = max(0.6 * float(scene['dimensions_m'][1]), origin[1] + 1.5)
    # 墙只认盒体:树冠(球)、树干 / 柱(圆柱)再高也不是墙
    tall_ids = [n_fixed + i for i, o in enumerate(scene.get('objects', []))
                if (o.get('shape') or 'box') == 'box' and float(o['position'][1]) + float(o['size_m'][1]) / 2 >= tall_top]
    walled = np.isin(ids, tall_ids)
    oids = [o['id'] for o in scene.get('objects', [])]
    sectors = {}
    for name, c0 in (('centre', .5), ('right', .75), ('behind', 0.0), ('left', .25)):
        cols = (np.arange(int((c0 - .125) * w), int((c0 + .125) * w)) % w)
        tt = t[band][:, cols]; ii = ids[band][:, cols]
        near = np.isfinite(tt) & (tt <= OPEN_DISTANCE_M) & (ii >= n_fixed)
        # 该向近处挡着视线的物体:[物体 id, 占该向地平线带的比例, 距离中位数],占比大的在前(测试与机检用;2026-11-07 起提示词改按物体组写列段,见 view_groups)
        blockers = sorted(([oids[int(k) - n_fixed], round(float((near & (ii == k)).mean()), 3), round(float(np.median(tt[near & (ii == k)])), 1)]
                           for k in np.unique(ii[near])), key=lambda b: -b[1])
        sectors[name] = {'open': round(float((~np.isfinite(tt) | (tt > OPEN_DISTANCE_M)).mean()), 3),
                         'walled': round(float(walled[band][:, cols].mean()), 3),
                         'wall_m': round(float(np.median(tt[np.isfinite(tt)])), 1) if np.isfinite(tt).any() else None,
                         'blockers': blockers,
                         'cols': set(cols.tolist())}
    # band_t:地平线带每列的最近命中距离(行 × 列),pano_prompt 按任意方位(俯视图四边按真实 yaw 落到的列)判该向看不看得出去
    view = {'objects': objects, 'sectors': sectors, 'band_t': t[band],
            'enclosed': bool(indoor and all(v['open'] < SECTOR_OPEN_MAX for v in sectors.values()))}
    _VIEW_CACHE[key] = view
    return view


def _object_name(oid: str, landmarks: dict, names: dict) -> tuple[str, str | None]:
    """(显示名, 地标 id 或 None)。只有物体基名与地标 id 同名/互为前缀才借用地标名(curtain_column 不该叫成 curtain_wall)。"""
    from modules.shot_plates import base_name, resolve_landmark
    bn = base_name(oid)
    lid = resolve_landmark(bn, landmarks)
    if lid and (lid == bn or lid.startswith(bn) or bn.startswith(lid)):
        return names[lid], lid
    return bn.replace('_', ' '), None


def visible_landmark_words(scene: dict, layout: dict, view: dict) -> tuple[set, set]:
    """(看得清的地标的中文名/英文名, 看不清或看不见的地标名),给材质 / 光照分句过滤用。"""
    landmarks = {lm['id']: lm for lm in layout.get('landmarks', []) if 'xy' in lm}
    names = {lid: lm.get('name_en') or lm.get('name') or lid for lid, lm in landmarks.items()}
    seen = set()
    for o in scene.get('objects', []):
        v = view['objects'].get(o['id']) or {}
        lid = _object_name(o['id'], landmarks, names)[1]
        if lid and v.get('px', 0) >= VIS_MIN_PX and v.get('fraction', 0) >= VIS_PROMINENT:
            seen.add(lid)
    with_objects = {_object_name(o['id'], landmarks, names)[1] for o in scene.get('objects', [])} - {None}
    def words(lids):
        out = set()
        for lid in lids:
            for text in (landmarks[lid].get('name'), landmarks[lid].get('name_en')):
                text = str(text or '')
                for run in re.findall(r'[\u4e00-\u9fff]+', text):      # 中文:相邻二字(去掉带虚字的),「莲花池」→ 莲花 / 花池
                    out |= {run[i:i + 2] for i in range(len(run) - 1) if not set(run[i:i + 2]) & _FUNCTION_CHARS}
                out |= {w for w in re.findall(r'[a-z]{4,}', text.lower()) if w not in _EN_STOP}
        return out
    vis = words(seen)
    return vis, words(with_objects - seen) - vis


def indoor_clauses(text: str, visible: set, hidden: set, *, fine: bool = False) -> str:
    """封闭室内锚点:材质 / 光照段里讲墙外的分句剔掉——分句里看不见的地标用词 + 室外词的命中数 > 看得清的地标用词命中数。
    fine=True 连逗号也切(光照段一句里常是「洞内炉火,洞外星月云海」并列)。"""
    keep = []
    for clause in re.split(r'(?<=[;;。,,])' if fine else r'(?<=[;;。])', text or ''):
        c = clause.strip()
        if not c:
            continue
        low = c.lower()
        outside = sum(1 for w in hidden if w in low) + sum(1 for w in OUTDOOR_WORDS if w in low)
        if outside > sum(1 for w in visible if w in low):
            continue
        keep.append(c)
    return ' '.join(keep).strip(' ;;,,')


# ---------------------------------------------------------------- 全景提示词:可见物体分组清单 + 设定文字净化(2026-11-07 P1)
# 旧版逐块一句(inlove SCN-0005 90 块 / 34 级台阶一级一句)、列位按物体中心算、四向文字按 90° 取整且取自「主机位」口径的俯视图说明、
# 材质段原样带进出处 / 原文引语 / 镜头意图(jidi「越栏俯视拍」)——文字长且与白模打架,模型照文字题材画了地标的代表性外观。
# 长度按「单位」计:英文 1 字符 = 1,汉字 = 3(一个汉字的信息量约等于一个英文词的一半多,中文光照 / 材质段 600 字按字符算只占 600,
# 实际相当于 3000+ 英文字符)。上限不含负面词。超了按 清单尾项 → 远景 → 风格 → 材质 → 光照 的顺序裁(_fit_prompt)。
PANO_PROMPT_MAX = 4500
GROUPS_MAX = 12                  # 可见物体清单最多几组(按白模全景里的可见像素排)
GROUPS_MIN = 5                   # 裁长度时清单至少留几组
GROUP_SOFT = 8                   # 裁长度时清单先裁到几组
COL_GAP = 0.02                   # 同组物体的可见列相隔不到图宽 2% 并成一段
LIGHTING_MAX = 600
MATERIALS_MAX = 600
ERA_MAX = 200
LOOK_MAX = 300
EDGE_TEXT_MAX = 160
# 物体 id 里表示部件 / 侧别 / 编号的词:同一件东西的各部件、同一类的各个(rail_far_post_1 / rail_near_panel_3、step_l01…step_r16、
# willow_left_canopy / willow_right_trunk)并成一组。只去掉这些词后一个不剩时保留第一个词(wall_n → wall)。
PART_WORDS = {'l', 'r', 'n', 's', 'e', 'w', 'a', 'b', 'c', 'd', 'left', 'right', 'north', 'south', 'east', 'west', 'near', 'far',
              'inner', 'outer', 'front', 'back', 'rear', 'side', 'top', 'bottom', 'base', 'cap', 'end', 'post', 'panel', 'leg', 'legs',
              'arm', 'haunch', 'crown', 'canopy', 'trunk', 'upper', 'lower', 'mid', 'middle', 'centre', 'center', 'part', 'piece',
              'segment', 'seg', 'block', 'body'}
# 设定 JSON 里的出处 / 推断说明字段:只取正文 v,这些一概不进提示词(jidi materials 每条都带 source.quote / culture_ref / screenplay_ref)
BIBLE_META_KEYS = {'source', 'sources', 'source_chapter', 'quote', 'reason', 'inferred', 'culture_ref', 'screenplay_ref', 'ref_images',
                   'provenance', 'element_sources', 'element_provenance', 'revisions', 'chapter', 'note', 'notes', 'by', 'at'}
_REF_RE = re.compile(r'(?i)\bch\d{2,4}\b(?:#\S*)?|\b(?:SCN|LGT|BIB|DEF|CHAR|CUL|EV|TIER|RUN|BEAT)-[\w.#-]*\d[\w.#-]*'
                     r'|\bep\d+(?:\s*S\d+)?\b|\b(?:refs|runs|assets|bible|docs)/\S+|[\w./-]+\.(?:json|md)(?:#[\w.-]+)?'
                     r'|[\w./-]+\.(?:png|jpe?g|webp)\b')
_QUOTE_RE = re.compile(r'「([^」]*)」|『([^』]*)』|“([^”]*)”')
# 分句里出现这些词 = 讲的是镜头 / 构图 / 俯视图坐标,不是这个地方本身:整句不发(俯视、仰看这类会把模型推到外部视点)
SHOT_WORDS_ZH = ('主机位', '机位', '镜头', '画左', '画右', '图左', '图右', '图上', '图下', '图外', '图内', '图幅', '画面', '构图',
                 '屏侧', '坐标', '地标词', '实图', '俯视', '仰视', '仰看', '俯瞰', '俯拍', '仰拍', '特写', '分镜', '拍摄')
_SHOT_EN = re.compile(r'(?i)\b(?:map|plan view|views?\s*\[\]|camera|cameras|shot|shots|screen[- ](?:left|right)|frame[- ](?:left|right)'
                      r'|close-?ups?|establishing|name_en|(?:top|bottom) edge)\b')
_SIDE_EN = re.compile(r'(?i)\b(?:left|right)\b')     # 俯视图四边说明里的左 / 右是看地图的左右,与锚点无关
# 人物 / 牲口:全景是空场景(光照段常写「石阶上的人和马逆光压成剪影」「人物迎光一侧镀上暖金」)
PEOPLE_WORDS_ZH = ('人物', '人马', '人和马', '人与马', '角色', '游客', '行人', '人群', '人影', '人们', '众人', '人会', '人站', '剪影',
                   '马匹', '马鼻')
_PEOPLE_EN = re.compile(r'(?i)\b(?:people|person|persons|figures?|characters?|crowds?|actors?|pedestrians?|visitors?|tourists?'
                        r'|silhouett\w*|horses?|riders?)\b')
_PEOPLE_CACHE: dict = {}


def _bible_text(v) -> str:
    """设定字段压成文字:{v: 正文, source/reason/culture_ref…} 只取 v;dict 去掉出处类键;list 逐条以「; 」相连。"""
    if isinstance(v, str):
        return v.strip()
    if isinstance(v, (list, tuple)):
        return '; '.join(x for x in (_bible_text(i) for i in v) if x)
    if isinstance(v, dict):
        if 'v' in v:
            return _bible_text(v['v'])
        return '; '.join(x for x in (_bible_text(i) for k, i in v.items()
                                      if k not in BIBLE_META_KEYS and not str(k).startswith('_')) if x)
    return ''


def people_words(base: Path) -> tuple:
    """项目角色名与别名(bible/characters/index.json):含这些名字的分句不进全景提示词(全景是空场景)。"""
    f = base / 'bible/characters/index.json'
    key = (str(f), f.stat().st_mtime if f.is_file() else 0)
    if key in _PEOPLE_CACHE:
        return _PEOPLE_CACHE[key]
    doc = read(f, {}) or {}
    names = set()
    for it in (doc.get('characters') if isinstance(doc, dict) else doc) or []:
        if not isinstance(it, dict):
            continue
        for n in [it.get('canonical_name'), it.get('name'), it.get('name_en')] + [
                a.get('name') if isinstance(a, dict) else a for a in (it.get('aliases') or [])]:
            if isinstance(n, str) and len(n.strip()) >= 2:
                names.add(n.strip())
    out = tuple(sorted(names, key=len, reverse=True))
    _PEOPLE_CACHE[key] = out
    return out


_CJK_RE = re.compile(r'[\u3000-\u303f\u3400-\u9fff\uff00-\uffef]')


def prompt_units(text: str) -> int:
    """提示词长度单位:英文字符 1、汉字(含全角标点)3。"""
    return len(text or '') + 2 * len(_CJK_RE.findall(text or ''))


def _clip(text: str, limit: int | None) -> str:
    """按分句截到 limit 单位以内(prompt_units;一句都放不下时只留第一句的前段)。"""
    text = (text or '').strip()
    if limit is None or prompt_units(text) <= limit:
        return text
    if limit <= 0:
        return ''
    out = ''
    for c in re.split(r'(?<=[;;。.,,])', text):
        if prompt_units(out + c) > limit:
            break
        out += c
    if not out:
        for ch in text:
            if prompt_units(out + ch) > limit:
                break
            out += ch
    return out.strip().rstrip(',,;;、:: ')


def clean_text(text: str, *, people=(), fine: bool = False, parens: bool = True, drop_sides: bool = False, need_first: bool = False,
               limit: int | None = None) -> str:
    """设定 / 俯视图说明进全景提示词前的净化:去出处编号与文件路径、去原文引语(短的「地名」只去括号)、
    丢讲镜头 / 构图 / 俯视图坐标的分句、丢提到人物的分句;parens=False 连括号补充一起去(俯视图说明的括号多是给主机位的注);
    drop_sides 再丢写着 left / right 的分句;fine=True 按逗号切分句(光照段一句里常并列好几件事);need_first:首句(讲「这边是什么」的
    主句)被丢就整段不要,只剩补充分句会没头没尾(「with no wall … runs straight into both of them」)。只有数字 / 百分比的分句不要。"""
    t = _REF_RE.sub('', text or '')
    t = _QUOTE_RE.sub(lambda m: '' if (lambda s: len(s) >= 8 or re.search(r'[,,。;;!!??]', s))(next(g for g in m.groups() if g is not None))
                      else next(g for g in m.groups() if g is not None), t)
    if not parens:
        t = re.sub(r'[((][^(())]*[))]', '', t)
    t = re.sub(r'[((][\s,,;;、]*[))]', '', t)
    keep = []
    for c in re.split(r'(?<=[;;。,,])' if fine else r'(?<=[;;。])', t):
        core = c.strip(' \t\n;;。,,、::—-')
        if len(core) < 2 or not re.search(r'[A-Za-z\u4e00-\u9fff]{2,}', core):
            continue
        if (any(w in c for w in SHOT_WORDS_ZH) or _SHOT_EN.search(c) or any(w in c for w in PEOPLE_WORDS_ZH)
                or _PEOPLE_EN.search(c) or any(n in c for n in people) or (drop_sides and _SIDE_EN.search(c))):
            if need_first and not keep:
                return ''
            continue
        keep.append(c)
    out = re.sub(r'\s{2,}', ' ', ''.join(keep)).strip(' \t\n;;,,、::—-')
    return _clip(out, limit)


def _group_name(oid: str) -> str:
    toks = [t for t in (re.sub(r'\d+$', '', t) for t in oid.lower().split('_')) if t]
    keep = [t for t in toks if t not in PART_WORDS]
    return ' '.join(keep or toks[:1]) or oid


NAMING_SKIP_KINDS = ('spot', 'direction', 'space', 'zone')   # 这几类地标是「位置」不是物体,不借给物体组当名字


def block_name(oid: str, landmarks: dict, names: dict) -> tuple[str, str]:
    """(分组键, 显示名)。物体与地标同名 / 互为前缀 → 地标;否则按 _group_name 并组。组名的首词(≥4 字母)正好是**唯一一个**地标 id 的
    末词(中心词)时归到那个地标:kiosk_wall / kiosk_roof / kiosk_door_lintel → lift_kiosk「中央电梯亭」并成一组。只认中心词——
    bridge_rail 不会因为有 bridge_center 就叫成「桥中央」;两侧各一的 left_willow / right_willow 对不上唯一,不借,免得两棵都叫左岸垂柳。"""
    name, lid = _object_name(oid, landmarks, names)
    if lid:
        return 'lm:' + lid, name
    key = _group_name(oid)
    head = key.split()[0]
    hits = [l for l, lm in landmarks.items() if lm.get('kind') not in NAMING_SKIP_KINDS and len(head) >= 4 and l.split('_')[-1] == head]
    if len(hits) == 1 and names.get(hits[0]):
        return 'lm:' + hits[0], names[hits[0]]
    return 'obj:' + key, key


def _col_ranges(cols, w: int) -> list:
    """白模全景的列号 → 连续列段 [起, 止](止可 ≥ w = 跨过接缝,接到左缘)。"""
    c = sorted({int(x) for x in cols})
    if not c:
        return []
    gap = max(1, int(COL_GAP * w))
    segs = [[c[0], c[0]]]
    for x in c[1:]:
        if x - segs[-1][1] > gap:
            segs.append([x, x])
        else:
            segs[-1][1] = x
    if len(segs) > 1 and segs[0][0] <= gap and segs[-1][1] >= w - 1 - gap:
        segs[0] = [segs[-1][0], segs[0][1] + w]
        segs.pop()
    return segs


def where_cols(cols, w: int) -> str:
    """可见列 → 「from 38% to 52% (ahead)」;跨接缝写明在身后两缘;占满一圈写 all around。最多写两段(最宽的)。"""
    segs = _col_ranges(cols, w)
    if not segs:
        return ''
    if sum(b - a + 1 for a, b in segs) >= .85 * w:
        return 'all around the camera'
    out = []
    for a, b in sorted(segs, key=lambda s: s[0] - s[1])[:2]:
        pa, pb = round(a / w * 100), round((b + 1) / w * 100)
        mid = ((pa + pb) / 2) % 100
        side = 'ahead' if abs(mid - 50) <= 12.5 else 'right' if 62.5 < mid <= 87.5 else 'left' if 12.5 <= mid < 37.5 else 'behind'
        if pb > 100:
            out.append(f'across both outer edges, behind the camera (from {pa}% to the right edge and from the left edge to {pb - 100}%)')
        elif pb - pa <= 3:
            out.append(f'at about {round(mid)}% ({side})')
        else:
            out.append(f'from {pa}% to {pb}% ({side})')
    return ' and '.join(out)


def view_groups(scene: dict, layout: dict, anchor: dict, view: dict, people=()) -> list[dict]:
    """锚点白模全景里看得见的物体并组(同一地标 / 同一类部件),按可见像素从多到少:
    {name, px, fraction, cols(白模全景列,anchor_view 按真实 yaw 求交所得), dist(到占地最近的水平距离), top, under(镜头在它正上方),
    axis(长条物体的走向), facing(有 _back 靠背块的座椅朝向), hidden}。"""
    from modules.shot_plates import bearing_deg, compass, orientation_axes
    ex, ez, _texts = orientation_axes(layout)
    landmarks = {lm['id']: lm for lm in layout.get('landmarks', []) if 'xy' in lm}
    names = {lid: clean_text(str(lm.get('name_en') or lm.get('name') or lid), people=people, parens=False) or lid.replace('_', ' ')
             for lid, lm in landmarks.items()}
    objs = {o['id']: o for o in scene.get('objects', [])}
    ax, ay, az = (float(v) for v in anchor['position'])
    groups: dict = {}
    for oid, o in objs.items():
        if oid.endswith('_back') and oid[:-5] in objs:
            continue
        v = view['objects'].get(oid) or {}
        back = view['objects'].get(oid + '_back') or {}
        px = int(v.get('px', 0)) + int(back.get('px', 0))
        if px < VIS_MIN_PX:
            continue                                            # 被墙 / 别的块体完全挡住:不写,写了模型就会画出来
        key, name = block_name(oid, landmarks, names)
        g = groups.setdefault(key, {'name': name, 'px': 0, 'full': 0, 'cols': set(),
                                    'dist': math.inf, 'top': -math.inf, 'under': False, 'rep': None, 'rep_px': -1})
        g['px'] += px
        g['full'] += int(v.get('full', 0)) + int(back.get('full', 0))
        g['cols'] |= {int(c) for c in v.get('cols', [])} | {int(c) for c in back.get('cols', [])}
        top = _top(o)
        g['top'] = max(g['top'], top)
        if _inside([ax, o['position'][1], az], o) and top <= ay + .05:
            g['under'] = True
        g['dist'] = min(g['dist'], _clearance([ax, ay, az], [o]))
        if px > g['rep_px']:
            g['rep'], g['rep_px'] = oid, px
    out = []
    for g in sorted(groups.values(), key=lambda g: -g['px']):
        o = objs[g['rep']]
        cx, _, cz = o['position']; sx, _, sz = o['size_m']
        b = bearing_deg(cx - ax, cz - az, ex, ez)
        axis = facing = ''
        if not g['under'] and max(sx, sz) >= 3 * min(sx, sz) and max(sx, sz) >= 2:
            oyaw = float(o.get('yaw') or 0)
            vec = [math.cos(oyaw), -math.sin(oyaw)] if sx >= sz else [math.sin(oyaw), math.cos(oyaw)]
            b1 = bearing_deg(vec[0], vec[1], ex, ez)
            rel = abs(((b1 - b + 180) % 360) - 180); rel = min(rel, 180 - rel)
            axis = (f"running {compass(b1)}–{compass((b1 + 180) % 360)}"
                    + (' across the view' if rel > 60 else ' away from the camera' if rel < 30 else ''))
        back = objs.get(g['rep'] + '_back')
        if back:
            fb = bearing_deg(cx - back['position'][0], cz - back['position'][2], ex, ez)
            facing = (f"facing {compass(fb)}"
                      + (' toward the camera' if abs(((fb - (b + 180)) % 360 + 180) % 360 - 180) < 45
                         else ' away from the camera' if abs(((fb - b) % 360 + 180) % 360 - 180) < 45 else ''))
        fraction = g['px'] / g['full'] if g['full'] else 1.0
        out.append({'name': g['name'], 'px': g['px'], 'fraction': round(fraction, 3), 'cols': g['cols'],
                    'dist': round(g['dist'], 2), 'top': round(g['top'], 2), 'under': g['under'], 'axis': axis, 'facing': facing,
                    'hidden': fraction < VIS_PROMINENT and g['full'] > 4 * VIS_MIN_PX and g['top'] > .3 and not g['under']})
    return out


def group_sentence(g: dict, w: int = VIS_SIZE[0]) -> str:
    bits = [where_cols(g['cols'], w)]
    if g['under']:
        bits.append('right under the camera')
    elif g['dist'] < 1:
        bits.append(f"right beside the camera ({g['dist']:.1f} m)")
    else:
        bits.append(f"{g['dist']:.0f} m away" if g['dist'] >= 10 else f"{g['dist']:.1f} m away")
    bits.append(f"top {g['top']:.1f} m")
    bits += [g['axis'], g['facing']]
    if g['hidden']:
        bits.append('only partly visible past nearer blocks, exactly as [Image 1] shows')
    return f"{g['name']}: " + ', '.join(b for b in bits if b) + '.'


EDGE_DIRS = (('top_of_map', 0.0, -1.0), ('left_of_map', -1.0, 0.0), ('bottom_of_map', 0.0, 1.0), ('right_of_map', 1.0, 0.0))


def dir_column(yaw_deg: float, dx: float, dz: float) -> float:
    """世界水平方向 (dx, dz) 在该 yaw 的全景里落在第几列(0–1;0.5 = 画面中心)。与 _equirect_rays 同一套旋转的逆。"""
    yaw = math.radians(float(yaw_deg or 0))
    lx = math.cos(yaw) * dx - math.sin(yaw) * dz; lz = math.sin(yaw) * dx + math.cos(yaw) * dz
    return ((math.atan2(lx, -lz) + math.pi) / (2 * math.pi)) % 1.0


def _toward(view: dict, frac: float) -> dict:
    """白模全景第 frac 列方向 ±45° 的地平线带:看得出去的占比、近处命中距离中位数。"""
    import numpy as np
    t = view['band_t']; w = t.shape[1]
    cols = np.arange(int((frac - .125) * w), int((frac + .125) * w)) % w
    tt = t[:, cols]; fin = np.isfinite(tt)
    return {'open': float((~fin | (tt > OPEN_DISTANCE_M)).mean()), 'wall_m': float(np.median(tt[fin])) if fin.any() else None}


def edge_scenery(scene: dict, layout: dict, anchor: dict, view: dict, people=()) -> list[str]:
    """俯视图四边说明(orientation.*_of_map)按锚点真实 yaw 落到列位,写成「toward the north (about 72% across): …」。
    该向被墙挡死、且墙外还有一大截地图(墙距 < 到图边距离的 60%)时说明讲的是墙外看不见的东西,不写(单间房墙即图边,照写)。
    说明里讲主机位 / 地图左右 / 坐标 / 人物的分句与括号注一律去掉。"""
    from modules.shot_plates import bearing_deg, compass, orientation_axes, strip_compass
    o = layout.get('orientation') if isinstance(layout.get('orientation'), dict) else {}
    ex, ez, _texts = orientation_axes(layout)
    sw, _, sd = scene['dimensions_m']; ax, _, az = (float(v) for v in anchor['position'])
    to_edge = {'top_of_map': az + sd / 2, 'left_of_map': ax + sw / 2, 'bottom_of_map': sd / 2 - az, 'right_of_map': sw / 2 - ax}
    out = []
    for key, dx, dz in EDGE_DIRS:
        raw = strip_compass(str(o.get(key) or '')).lstrip('—-:: ')
        # 「north; the backwater is at the west, …」:首句只有方位词 = 这是整张图的图例,不是「这一边有什么」(alices 各场景),不按方向写
        if re.match(r'(?i)\s*(?:north|south|east|west|[东南西北])(?:[- ]?(?:north|south|east|west|[东南西北]))*\s*(?:[;;,,(（]|$)', raw):
            continue
        text = clean_text(raw, people=people, fine=True, parens=False, drop_sides=True, need_first=True, limit=EDGE_TEXT_MAX)
        if not text:
            continue
        frac = dir_column(anchor.get('yaw_deg') or 0, dx, dz)
        sec = _toward(view, frac)
        if sec['open'] < SECTOR_OPEN_MAX and sec['wall_m'] is not None and sec['wall_m'] < 0.6 * max(to_edge[key], 0.1):
            continue
        col = round(frac * 100) % 100
        at = 'at both outer edges, behind the camera' if col <= 3 or col >= 97 else f'about {col}% across'
        out.append(f"toward the {compass(bearing_deg(dx, dz, ex, ez))} ({at}): {text}")
    return out


def support_object(scene: dict, pos) -> str | None:
    """镜头正下方的物体(占地盖住镜头 xz、顶面不高于镜头,取最高的那个)。"""
    best = None
    for o in scene.get('objects', []):
        if _inside([pos[0], o['position'][1], pos[2]], o) and _top(o) <= float(pos[1]) + .05:
            if best is None or _top(o) > best[0]:
                best = (_top(o), o['id'])
    return best[1] if best else None


def location_name(layout: dict, scene: dict, sid: str, people=()) -> str:
    name = str(layout.get('scene_name_en') or layout.get('scene_name') or scene.get('name') or '')
    name = clean_text(re.sub(r'[((].*?[))]', '', name), people=people)
    if not name or name == sid or re.match(r'(?i)^(?:scn|scene)[-_ ]', name):
        return ''
    return name


ELEVATED_EYE_M = 3.0             # 镜头高出脚下站立面超过此值 = 悬空高视点(预览页手填 y 的锚点;人 / 脚架到不了)


SUNK_GROUND_M = 0.5              # 脚下实际地面低于 y=0 超过此值 = 下沉地形(下山的坡面 / 低一级的台地),离地高度按实际地面算


def _sunk(ground_y) -> bool:
    return ground_y is not None and float(ground_y) < -SUNK_GROUND_M


def _elevated(scene: dict, pos, ground_y: float | None = None) -> bool:
    floor = float(ground_y) if _sunk(ground_y) else standing_surface(scene, pos)
    return float(pos[1]) - floor > ELEVATED_EYE_M


def _lens_height_words(scene: dict, pos, ground_y: float | None = None) -> str:
    """ground_y = 镜头正下方实际地面的海拔(白模深度全景的天底,depth_pano.json#camera.ground_y)。脚下是下沉地形时离地高度按它写:
    站立面只认 y ≥ 0 的顶面,悬在下山坡面上方的锚点(fengshen3 SCN-0109 A2:y 16.67、坡面 −7.58)原先写成「离地 16.67 m」,实际 24.25 m。
    清单里各块的高度仍以 y=0 为基准,所以两个数都写明。"""
    if _sunk(ground_y):
        drop = round(-float(ground_y), 1)
        eye = round(float(pos[1]) - float(ground_y), 2)
        level = (f'the terrain right under the camera lies {drop} m below the main ground level that every height below is measured from, '
                 f'so the lens is {round(float(pos[1]), 2)} m above that main ground level')
        if eye > ELEVATED_EYE_M:
            return (f'{eye} m above the ground directly beneath it ({level}) — an elevated crane-height viewpoint with nothing under the camera: '
                    f'the ground lies far below, and anything lower than {round(float(pos[1]), 1)} m above the main ground level '
                    f'(roofs, walls, treetops) is seen from above, never from underneath')
        return f'{eye} m above the ground directly beneath it ({level})'
    floor = standing_surface(scene, pos)
    eye = round(float(pos[1]) - floor, 2)
    if eye > ELEVATED_EYE_M:
        # 手填 y 抬到半空的锚点:不写明的话模型按「站在地上」理解,11.6 m 的树冠 / 屋脊该在眼前却画到头顶(SCN-0109 A1)
        below = 'the floor' if floor < SURFACE_MIN_M else f'the surface beneath it, which is itself raised {round(floor, 1)} m above the ground below'
        return (f'{eye} m above {below} — an elevated crane-height viewpoint with nothing under the camera: the ground lies far below, '
                f'and anything lower than {round(float(pos[1]), 1)} m (roofs, walls, treetops) is seen from above, never from underneath')
    if floor < SURFACE_MIN_M:
        return f'{eye} m above the floor'
    return f'{eye} m above the surface it stands on, which is itself raised {round(floor, 1)} m above the ground below'


# ---------------------------------------------------------------- sparse elevated viewpoint gate (2026-10-05)
# 悬空高视点 + 白模全景里地面以上的体块太少 → 出图前停下等用户确认。前科 fengshen3 SCN-0109 A2(白模视口取位:悬在东坡上方、离地 24 m、
# 离行宫 47–78 m):地面以上体块只占球面 1.6%,参考图里几乎没有「这是全景」的线索,成图是一张航拍广角照片,投影机检拒收,白花一次出图费。
# 标定(全部项目 103 个外景锚点):体块占比单独不成判据——贴地的稀疏锚点(河滩 / 田野,1.3–4%)24 个里 23 个一次出成;
# 悬空锚点 6 个里只有占比 1.6% 的这一个翻车(其余 5.7% / 8.7% / 22.6% / 33%)。所以两条同时满足才拦。悬空锚点全是手动加的
# (预览页手填 y / 白模视口取位);自动规划的锚点是「站立面 + 眼高」,没有翻车样本,ensure_scene_panos 只拦 source == 'manual' 的。
SPARSE_BLOCKS_MIN = 0.03         # 悬空锚点地面以上体块占球面比例低于此值 → 先提示
SPARSE_BLOCK_Y_M = 0.3           # 命中点高于此才算「地面以上的体块」(铺装 / 门槛线 / 地形顶面不算)
SPARSE_SIZE = (360, 180)


def ground_below(scene: dict, pos) -> float:
    """镜头正下方实际地面的海拔。脚下有 ≥ 1 m 的站立面(墙顶 / 高台)= 该面;开底场景(floor == 'none')里再往 y=0 以下找下沉地形
    (射线对白模物体求交;盒体的 roll 不计,倾斜坡面按未倾斜近似——只供闸门粗判,提示词用深度全景的天底实测 anchor_ground_y);
    正下方什么都没有 = 0。"""
    import numpy as np
    surf = standing_surface(scene, pos)
    if surf > 0 or scene.get('floor') != 'none':
        return surf
    t = float(raycast([float(v) for v in pos], np.array([[0.0, -1.0, 0.0]]), [_obj_box(o) for o in scene.get('objects', [])])[0])
    return min(0.0, round(float(pos[1]) - t, 3)) if math.isfinite(t) else 0.0


def blocks_coverage(scene: dict, pos) -> float:
    """锚点处地面以上的白模体块占全景球面的比例(按立体角;射线对白模物体求最近命中,命中点 y > SPARSE_BLOCK_Y_M 才算)。"""
    import numpy as np
    w, h = SPARSE_SIZE
    dirs = _equirect_rays(0.0, w, h)
    origin = [float(v) for v in pos]
    t = raycast(origin, dirs, [_obj_box(o) for o in scene.get('objects', [])])
    above = np.isfinite(t) & (origin[1] + dirs[:, 1] * np.where(np.isfinite(t), t, 0.0) > SPARSE_BLOCK_Y_M)
    weight = np.repeat(np.sin((np.arange(h) + .5) / h * np.pi), w)          # 射线按行排:每行的立体角权重 = sin(极角)
    return float((above * weight).sum() / weight.sum())


def sparse_view(scene: dict, pos, *, indoor: bool = False) -> dict | None:
    """悬空高视点且体块稀少 → {'blocks': 占比, 'height_m': 离地高度, 'limit': SPARSE_BLOCKS_MIN};否则 None(室内不判)。"""
    if indoor:
        return None
    height = float(pos[1]) - ground_below(scene, pos)
    if height <= ELEVATED_EYE_M:
        return None
    blocks = blocks_coverage(scene, pos)
    if blocks >= SPARSE_BLOCKS_MIN:
        return None
    return {'blocks': round(blocks, 4), 'height_m': round(height, 1), 'limit': SPARSE_BLOCKS_MIN}


def anchor_sparse(base: Path, sid: str, anchor: dict, indoor: bool | None = None) -> dict | None:
    """sparse_view 的场景级入口(CLI / 预览接口出图前预检):按这个锚点的室内外判定。"""
    from modules.whitebox import load_scene
    scene = load_scene(base, sid)
    return sparse_view(scene, anchor['position'], indoor=anchor_indoor(base, sid, scene, anchor, indoor))


def sparse_message(sid: str, anchor_id: str, sv: dict) -> str:
    return (f"{sid}/{anchor_id}: 悬空高视点(镜头离地 {sv['height_m']:g} m),白模全景里地面以上的体块只占球面 {sv['blocks']:.1%}"
            f"(低于 {sv['limit']:.0%}):这样的参考图几乎没有等距柱状投影的线索,图像模型多半出成航拍广角照片、被投影机检拒掉,白花一次出图费;"
            "主体在全景里只占很小一块,重投影成分镜背景图也糊。未出图。建议把锚点挪近 / 放低后重建;"
            "用户确认仍要出时加 --allow-sparse(Agent 不得自行加)。")


def anchor_ground_y(base: Path, sid: str, anchor: dict) -> float | None:
    """该锚点白模深度全景记下的脚下实际地面海拔;没渲过 / 位姿已变 / 存量记录没有该字段 → None(按站立面口径)。"""
    out = panos_dir(base, sid) / str(anchor.get('anchor_id') or '')
    cam = (read(out / 'depth_pano.json', None) or {}).get('camera') or {}
    if cam.get('ground_y') is None or math.dist(cam.get('position', [9e9] * 3), anchor['position']) > .05:
        return None
    return float(cam['ground_y'])


def pano_prompt(base: Path, sid: str, scheme: str, anchor: dict, *, indoor: bool, mode: str, time_of_day: str | None = None,
                ref_rules: list | None = None, budget: int = PANO_PROMPT_MAX) -> str:
    """全景提示词(2026-11-07 P1 重写):编辑指令在前 —— ref_rules[0](把 [Image 1] 白模全景变成照片 / 重打光)→ 镜头在哪(第一人称:
    站在 / 悬在什么上面,是从这里环视、不是从外面看这个地方)→ 投影 → 其余参考图规则 → 白模里看得见的物体分组清单(名称 + 白模全景的
    实际列段 + 距离 / 高度 / 走向 / 朝向)→ 俯视图四边的远景(按真实 yaw 落列)→ 光照 → 材质年代 → 风格 → 空场景 → 投影复述。
    设定文字一律经 clean_text 净化(出处 / 引语 / 镜头用语 / 人物);只取材质与样式年代,不发描述地标整体外观的形制 / 尺度 / 细部。
    全长不超过 budget 字符,超了按 清单尾项 → 远景 → 材质 → 风格 → 光照 的顺序裁。"""
    from modules.shot_plates import standing_on
    from modules.whitebox import load_scene
    sdir = base / 'assets/concepts/scenes' / component(sid)
    bdir = base / 'bible/scenes' / component(sid)
    layout = read(sdir / 'layout.json', {}) or {}
    people = people_words(base)
    arch = read(bdir / 'architecture.json', {}) or {}
    if not arch:      # 子场景没有建筑设定:只从上级继承与空间无关的样式 / 年代 / 材质
        for owner in scene_ancestors(base, sid)[1:]:
            up = read(base / 'bible/scenes' / component(owner) / 'architecture.json', {}) or {}
            if up:
                # 上级的材质表是整个大场景的(陈塘关:关墙 / 河滩 / 渔村 / 行宫 / 总兵府…):只留与本场景名或本场景地标同词的分句
                own = ' '.join([str(layout.get('scene_name') or ''), str(scene_name_of(base, sid))]
                               + [str(lm.get('name') or '') for lm in layout.get('landmarks', [])])
                own_words = {run[i:i + 2] for run in re.findall(r'[\u4e00-\u9fff]+', own) for i in range(len(run) - 1)
                             if not set(run[i:i + 2]) & _FUNCTION_CHARS}
                mats = [c.strip() for c in re.split(r'[;;。]', _bible_text(up.get('materials')) or '') if c.strip()
                        and any(w in c for w in own_words)]
                arch = {'arch_style': up.get('arch_style'), 'era_region': up.get('era_region'), 'materials': '; '.join(mats)}
                break
    style = (read(base / 'bible/style.json', {}) or {}).get('style_fragment_en') or ''
    sch = lighting_scheme(base, sid, scheme)
    scene = load_scene(base, sid)
    view = anchor_view(scene, anchor, indoor)
    enclosed = view['enclosed']
    vis_words, hid_words = visible_landmark_words(scene, layout, view) if enclosed else (set(), set())
    pos = [float(v) for v in anchor['position']]

    # 镜头在哪:站在 / 悬在哪个块上(该块就在脚下四周),否则离最近地标多远
    ground_y = anchor_ground_y(base, sid, anchor)
    landmarks = {lm['id']: lm for lm in layout.get('landmarks', []) if 'xy' in lm}
    lm_names = {lid: clean_text(str(lm.get('name_en') or lm.get('name') or lid), people=people, parens=False) or lid.replace('_', ' ')
                for lid, lm in landmarks.items()}
    sup = support_object(scene, pos)
    elevated = _elevated(scene, pos, ground_y)
    lens = _lens_height_words(scene, pos, ground_y)
    if sup:
        sname = block_name(sup, landmarks, lm_names)[1]
        where = f"hangs in mid-air above the {sname}" if elevated else f"stands on the {sname}"
        around = f", with the {sname} under and around it"
    else:
        near = standing_on(scene, {'landmarks': [dict(lm, name_en=lm_names.get(lm['id'])) for lm in layout.get('landmarks', [])
                                                  if lm.get('id') in lm_names]}, {'position': pos, 'target': pos})
        where = ('hangs in mid-air ' if elevated else 'stands ') + near
        around = ''
    name = location_name(layout, scene, sid, people)
    camera = (f"The camera {where}, lens {lens}, level horizon. It is a spot " + (f"at {name}" if name else 'inside this place') + around
              + ", looking all the way round from there — not a view of the place from outside, from above or from a distance.")

    rules = list(ref_rules or [])
    projection = [EXTERIOR_PROJECTION_RULES.strip() if not indoor else PANO_PROJECTION_RULES.strip()]
    if enclosed:
        projection.append(ENCLOSED_RULE.strip())
    elif indoor:
        projection.append(INDOOR_RULE.strip())
    projection += [r.strip() for r in rules[1:]]

    groups = [group_sentence(g) for g in view_groups(scene, layout, anchor, view, people)][:GROUPS_MAX]
    scenery = [] if enclosed else edge_scenery(scene, layout, anchor, view, people)

    lighting = clean_text(sch.get('prompt_fragment_en') or '', people=people, fine=True)
    if enclosed:
        lighting = indoor_clauses(lighting, vis_words, hid_words, fine=True)
    tod = (sch.get('condition') or {}).get('time_of_day') or time_of_day or ''
    materials = clean_text('; '.join(x for x in (_bible_text(arch.get(k)) for k in ('materials', 'colors', 'color')) if x), people=people)
    era = clean_text('; '.join(x for x in (_bible_text(arch.get(k)) for k in ('arch_style', 'era_region')) if x), people=people)
    if enclosed:
        materials = indoor_clauses(materials, vis_words, hid_words)
        era = indoor_clauses(era, vis_words, hid_words)
    look = pano_style(style)
    tail = ['Empty location: no people, no animals, no moving vehicles, no text or watermark, one single seamless equirectangular image.',
            PANO_PROJECTION_TAIL]

    def render(k):
        # 顺序:任务句 → 镜头在哪 → 看得见的物体在哪 → 远景 → 投影 / 室内 / 其余参考图规则 → 光照 → 材质 → 风格 → 收尾
        parts = rules[:1] + [camera]
        if k['groups']:
            parts.append('What each block of [Image 1] is and where it stands (image columns: 0% = left edge, 50% = centre, 100% = right '
                         'edge; distances from the camera, heights above the main ground level): ' + ' '.join(groups[:k['groups']]))
        if k['scenery']:
            parts.append('Farther out, ' + '; '.join(scenery[:k['scenery']]) + '.')
        parts += projection
        light = _clip(lighting, k['light'])
        if light or tod:
            parts.append('Lighting' + (f' ({tod})' if tod else '') + (': ' + light.rstrip('.。') if light else '') + '.')
        mat = _clip('; '.join(x for x in (materials, _clip(era, ERA_MAX)) if x), k['mat'])
        if mat:
            parts.append('Materials and era: ' + mat.rstrip('.。;; ') + '.')
        lk = _clip(look, k['look'])
        if lk:
            parts.append('Look (materials, palette and grain only): ' + lk.rstrip('.') + '.')
        return ' '.join(x.strip() for x in parts + tail if x and x.strip())

    return _fit_prompt(render, {'groups': len(groups), 'scenery': len(scenery), 'light': LIGHTING_MAX, 'mat': MATERIALS_MAX,
                                'look': LOOK_MAX}, budget)


def _fit_prompt(render, k: dict, budget: int) -> str:
    """按 清单裁到 GROUP_SOFT 组 → 远景 → 材质减半 → 清单裁到 GROUPS_MIN → 光照减半 → 风格减半 → 材质 → 光照 → 风格 的顺序裁到 budget 以内。
    风格段(项目画风)最后才动:2026-11-07 inlove SCN-0005 A2 首版把它最先裁掉,2D 青绿山水纸艺的项目出成了写实照片。"""
    steps = ([('groups', n) for n in range(k['groups'] - 1, GROUP_SOFT - 1, -1)] + [('scenery', n) for n in range(k['scenery'] - 1, -1, -1)]
             + [('mat', MATERIALS_MAX // 2)] + [('groups', n) for n in range(min(k['groups'], GROUP_SOFT) - 1, GROUPS_MIN - 1, -1)]
             + [('light', LIGHTING_MAX // 2), ('look', LOOK_MAX // 2), ('mat', 0), ('light', 0), ('look', 0)])
    text = render(k)
    for key, val in steps:
        if prompt_units(text) <= budget:
            break
        k = {**k, key: val}
        text = render(k)
    return text


# ---------------------------------------------------------------- reprojection (numpy, backward warp)
# 目标视图每个像素先对白模几何射线求交得 3D 点(密集、无散射空洞),再回到源全景取色,并用源深度全景做遮挡判定;
# 只有真被遮挡处才是空洞。几何 = 白模 objects(盒 / 椭球 / 椭圆柱,与白模渲染同形)+ 地板(外扩 20 m,机位可在白模地面外)+ 室内天花板。
# 球/柱原先按包围盒近似(2026-10-05 改):盒比真实形状大,贴着树冠的锚点(fengshen3 SCN-0109 A1,离树冠 1.1 m)整座行宫被
# 「盒角」挡掉——物体清单里一个庙体都没有、四向说明写成「正前方 2.4 m 是围墙」,而白模全景里庙就在两个树冠之间。
# reach = 目标机位坐标:地板再外扩到机位脚下。超长焦远景机位(fengshen3 SCN-0052 ep06 sh001,场外 178 m)的下半幅射线否则从地板盒
# 底下穿过算成空洞(54.7% 里占 43%),白白触发 auto-self 兜底锚点。
def scene_boxes(scene: dict, indoor: bool, reach=None) -> list:
    w, h, d = scene['dimensions_m']
    gw, gd = w + 40.0, d + 40.0
    if reach is not None:
        gw, gd = max(gw, 2 * abs(float(reach[0])) + 40.0), max(gd, 2 * abs(float(reach[2])) + 40.0)
    boxes = [((0.0, -0.05, 0.0), (gw, 0.05, gd), 0.0)]
    if indoor:
        boxes.append(((0.0, h + 0.025, 0.0), (w, 0.05, d), 0.0))
    for o in scene.get('objects', []):
        boxes.append(_obj_box(o))
    return boxes


def _obj_box(o: dict) -> tuple:
    """白模物体 → raycast 的求交体 (中心, 尺寸, yaw, 形状)。"""
    return (tuple(float(v) for v in o['position']), tuple(float(v) for v in o['size_m']), float(o.get('yaw') or 0), o.get('shape') or 'box')


def raycast(origin, dirs, boxes):
    """origin (3,), dirs (N,3) 单位向量 → 每条射线最近命中距离 t (N,),无命中 inf。
    boxes 每项 (中心, 尺寸, yaw[, 形状]):形状缺省 box;sphere = 内接椭球、cylinder = 竖直椭圆柱(与 whitebox-renderer.js 同形)。"""
    import numpy as np
    o = np.asarray(origin, dtype=np.float64)
    best = np.full(dirs.shape[0], np.inf)

    def quadric(p, d):
        """|p + t·d|² = 1 的进出区间(p、d 已按半轴归一);方向在该截面上无分量时:起点在内 = 全程,在外 = 不相交。"""
        a = (d * d).sum(axis=1); b = 2 * (d * p).sum(axis=1); cq = float((p * p).sum()) - 1.0
        with np.errstate(divide='ignore', invalid='ignore'):
            root = np.sqrt(b * b - 4 * a * cq)                    # 判别式 < 0 → nan → 下面的比较全 False = 不命中
            lo_, hi_ = (-b - root) / (2 * a), (-b + root) / (2 * a)
        flat = a < 1e-12
        return np.where(flat, -np.inf if cq <= 0 else np.nan, lo_), np.where(flat, np.inf if cq <= 0 else np.nan, hi_)

    for (c, size, yaw, *shape) in boxes:
        shape = shape[0] if shape else 'box'
        cy, sy = math.cos(-yaw), math.sin(-yaw)
        ox, oy, oz = o[0] - c[0], o[1] - c[1], o[2] - c[2]
        lo = np.array([cy * ox + sy * oz, oy, -sy * ox + cy * oz])
        ld = np.stack([cy * dirs[:, 0] + sy * dirs[:, 2], dirs[:, 1], -sy * dirs[:, 0] + cy * dirs[:, 2]], axis=1)
        half = np.maximum(np.array(size, dtype=np.float64) / 2, 1e-9)
        if shape == 'sphere':
            tmin, tmax = quadric(lo / half, ld / half)
        else:
            with np.errstate(divide='ignore', invalid='ignore'):
                inv = 1.0 / ld
                t1 = (-half - lo) * inv; t2 = (half - lo) * inv
            if shape == 'cylinder':                               # 侧面(xz 椭圆)∩ 上下底(y 向夹层)
                smin, smax = quadric((lo / half)[[0, 2]], (ld / half)[:, [0, 2]])
                tmin = np.maximum(smin, np.minimum(t1, t2)[:, 1]); tmax = np.minimum(smax, np.maximum(t1, t2)[:, 1])
            else:
                tmin = np.max(np.minimum(t1, t2), axis=1); tmax = np.min(np.maximum(t1, t2), axis=1)
        hit = (tmax >= np.maximum(tmin, 0.02)) & (tmax > 0.02)
        t = np.where(tmin > 0.02, tmin, tmax)
        best = np.where(hit & (t < best), t, best)
    return best


def _load_pano(base: Path, sid: str, anchor: dict, scheme: str):
    import cv2
    import numpy as np
    out = panos_dir(base, sid) / anchor['anchor_id']
    pano_path = out / f'{scheme}.png'
    if not pano_path.is_file():
        raise PanoError(f"{sid}/{anchor['anchor_id']}: 缺少全景 {pano_path.name}")
    rec = read(out / 'depth_pano.json', None) or {}
    if not rec or not (out / 'depth_pano.npy').is_file():
        raise PanoError(f"{sid}/{anchor['anchor_id']}: 缺少白模深度全景")
    pano = cv2.cvtColor(cv2.imread(str(pano_path), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
    depth = np.load(out / 'depth_pano.npy').astype(np.float32)
    H, W = pano.shape[:2]
    if depth.shape != (H, W):
        depth = cv2.resize(depth, (W, H), interpolation=cv2.INTER_NEAREST)
    cam0 = np.array(rec['camera']['position'], dtype=np.float64)
    yaw0 = math.radians(float(rec['camera'].get('yaw_deg') or 0))
    return pano, depth, cam0, yaw0, bool(rec.get('indoor')), float(rec.get('z_max') or depth.max() / 4)


def _sample_pano(points, infinite, pano, depth0, cam0, yaw0, far):
    """3D 点 (N,3) → 源全景颜色 (N,3) 与可见掩码。infinite(目标射线无几何)按纯方向取色,但源在该方向若有几何(深度 < far)
    即被遮挡——否则机位越过货架看到的远处会被抹成货架颜色。"""
    import numpy as np
    H, W = depth0.shape
    v = points - cam0
    dist = np.linalg.norm(v, axis=1) + 1e-9
    cy, sy = math.cos(yaw0), math.sin(yaw0)
    lx = cy * v[:, 0] - sy * v[:, 2]; lz = sy * v[:, 0] + cy * v[:, 2]; ly = v[:, 1]
    theta = np.arctan2(lx, -lz); phi = np.arccos(np.clip(ly / dist, -1, 1))
    u = np.clip(((theta + np.pi) / (2 * np.pi) * W).astype(np.int64), 0, W - 1)
    r = np.clip((phi / np.pi * H).astype(np.int64), 0, H - 1)
    d0 = depth0[r, u].astype(np.float64)
    visible = np.where(infinite, d0 > far, d0 >= dist * 0.97 - 0.15)
    return pano[r, u], visible


def _view_rays(camera: dict, bw: int, bh: int):
    import numpy as np
    pos = np.array(camera['position'], dtype=np.float64); tgt = np.array(camera['target'], dtype=np.float64)
    f = tgt - pos; f /= np.linalg.norm(f)
    up = np.array([0, 1, 0], dtype=np.float64)
    if abs(np.dot(f, up)) > .999:
        up = np.array([0, 0, -1], dtype=np.float64)
    rgt = np.cross(f, up); rgt /= np.linalg.norm(rgt); u = np.cross(rgt, f)
    tan_half = math.tan(math.radians(float(camera['fov_v_deg'])) / 2); aspect = bw / bh
    xs = ((np.arange(bw) + .5) / bw * 2 - 1) * tan_half * aspect
    ys = (1 - (np.arange(bh) + .5) / bh * 2) * tan_half
    gx, gy = np.meshgrid(xs, ys)
    dirs = gx[..., None] * rgt + gy[..., None] * u + f
    dirs /= np.linalg.norm(dirs, axis=2, keepdims=True)
    return pos, dirs.reshape(-1, 3)


def _equirect_rays(yaw_deg: float, bw: int, bh: int):
    import numpy as np
    c = (np.arange(bw, dtype=np.float64) + .5) / bw * 2 * np.pi - np.pi
    r = (np.arange(bh, dtype=np.float64) + .5) / bh * np.pi
    theta, phi = np.meshgrid(c, r)
    dx = np.sin(phi) * np.sin(theta); dy = np.cos(phi); dz = -np.cos(theta) * np.sin(phi)
    yaw = math.radians(yaw_deg); cy, sy = math.cos(yaw), math.sin(yaw)
    wx = cy * dx + sy * dz; wz = -sy * dx + cy * dz
    return np.stack([wx.ravel(), dy.ravel(), wz.ravel()], axis=1)


def _warp(base, sid, anchor, scheme, origin, dirs, bw, bh):
    import numpy as np
    from modules.whitebox import load_scene
    pano, depth0, cam0, yaw0, indoor, z_max = _load_pano(base, sid, anchor, scheme)
    boxes = scene_boxes(load_scene(base, sid), indoor, reach=origin)
    t = raycast(origin, dirs, boxes)
    infinite = ~np.isfinite(t)
    tt = np.where(infinite, 1e4, t)
    points = np.asarray(origin, dtype=np.float64) + dirs * tt[:, None]
    cols, visible = _sample_pano(points, infinite, pano, depth0, cam0, yaw0, z_max * 2)
    img = np.where(visible[:, None], cols, 0).astype(np.uint8).reshape(bh, bw, 3)
    hit = visible.astype(np.uint8).reshape(bh, bw)
    return img, hit, cam0


def _finish(img, hit, out_w, out_h, output: Path, *, inpaint=True):
    import cv2
    import numpy as np
    holes = (hit == 0).astype(np.uint8)
    hole_frac = float(holes.mean())
    if inpaint and 0 < hole_frac < HOLE_INPAINT_MAX:
        img = cv2.inpaint(cv2.cvtColor(img, cv2.COLOR_RGB2BGR), holes, 5, cv2.INPAINT_TELEA)
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    if img.shape[1] != out_w or img.shape[0] != out_h:
        img = cv2.resize(img, (out_w, out_h), interpolation=cv2.INTER_CUBIC)
    output.parent.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(output), cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 92])
    return hole_frac


def reproject_to_camera(base: Path, sid: str, anchor: dict, scheme: str, camera: dict, width: int, height: int, output: Path) -> dict:
    """全景按分镜机位重投影成透视图(白模几何射线求交 + 源深度遮挡判定 + 空洞 inpaint)。camera={position,target,fov_v_deg}。"""
    import numpy as np
    bw = min(width, 960); bw -= bw % 2
    bh = int(round(bw * height / width)); bh -= bh % 2
    origin, dirs = _view_rays(camera, bw, bh)
    img, hit, cam0 = _warp(base, sid, anchor, scheme, origin, dirs, bw, bh)
    if not hit.any():
        raise PanoError(f"{sid}/{anchor['anchor_id']}: 该机位看不到全景的任何内容")
    hole_frac = _finish(img, hit, width, height, output)
    return {'file': str(output), 'anchor_id': anchor['anchor_id'], 'scheme': scheme, 'hole_fraction': round(hole_frac, 3),
            'buffer': [bw, bh], 'distance_from_anchor_m': round(float(np.linalg.norm(np.asarray(origin) - cam0)), 2)}


# ---------------------------------------------------------------- pano generation
def generate_pano(base: Path, sid: str, idx: dict, anchor: dict, scheme: str, *, indoor: bool, seed: int | None = None,
                  time_of_day: str | None = None, log=print, cameras: list | None = None) -> dict:
    """出一张 (锚点, 光照方案) 全景。模式:relight(同锚点已有其它方案)> fresh(独立出图;不参考其它锚点的全景)。"""
    from PIL import Image
    from modules.genmedia import generate_image, get_config, image_pref_env
    with image_pref_env('panos'):   # 场景预览页「🌐 全景模型」的选择(空=全局,不回退到本页「🎨 图像模型」)
        cfg = get_config('image')
    out = panos_dir(base, sid) / anchor['anchor_id']
    out.mkdir(parents=True, exist_ok=True)
    wb = out / 'whitebox_pano.jpg'
    if not wb.is_file():
        raise PanoError(f"{anchor['anchor_id']}: 先渲白模全景")
    wb_rec = read(out / 'depth_pano.json', {}) or {}
    if bool(wb_rec.get('indoor')) != bool(indoor) or (not indoor and int(wb_rec.get('guides') or 0) < GUIDES_VERSION):
        render_whitebox_pano(base, sid, anchor, indoor=indoor, log=log)   # 室内外判定变了 / 存量外景白模没有投影引导线:本机重渲,不作废已有全景
    refs, rules, parent, mode, cover = [], [], None, 'fresh', None
    others = {s: p for s, p in anchor.get('panos', {}).items() if s != scheme and (out / p.get('file', '')).is_file()}
    if others:
        s0, p0 = next(iter(others.items()))
        mode, parent = 'relight', {'anchor_id': anchor['anchor_id'], 'scheme': s0}
        refs.append(out / p0['file']); rules.append(RELIGHT_RULE.format(n=1))
        refs.append(wb); rules.append(WHITEBOX_GEOMETRY_RULE.format(n=2))
    else:
        refs.append(wb); rules.append(WHITEBOX_REF_RULE.format(n=1))
        layout = base / 'assets/concepts/scenes' / sid / ((read(base / 'assets/concepts/scenes' / sid / 'layout.json', {}) or {}).get('layout_top') or 'layout_top.png')
        from modules.whitebox import load_scene
        enclosed = anchor_view(load_scene(base, sid), anchor, indoor)['enclosed']
        if enclosed:
            log('   封闭室内锚点:不挂整场景俯视图(航拍里的墙外内容会被画进来),四向 / 清单 / 材质 / 光照只写本锚点看得见的')
        if layout.is_file() and not enclosed and idx.get('layout_ref') is False:
            # index.json#layout_ref=false:俯视图是成品插画式、会被照抄构图的场景(inlove SCN-0005 断桥),只挂白模
            log('   index.json layout_ref=false:不挂俯视图,只以白模全景为参考')
        elif layout.is_file() and not enclosed:
            refs.append(layout); rules.append(LAYOUT_REF_RULE.format(n=len(refs)))
    if not indoor:
        rules.append(GUIDES_REF_RULE.format(n=refs.index(wb) + 1))
        if int((read(out / 'depth_pano.json', {}) or {}).get('guides') or 0) >= 2:
            rules.append(GROUND_PLAN_RULE.format(n=refs.index(wb) + 1))
            water, water_src = scene_water_mask(base, sid)
            if water is not None:                                             # 脚下 / 四向的水陆由宿主判好写明,不让模型从贴图颜色猜
                from modules.whitebox import load_scene as _load_scene
                dims = _load_scene(base, sid)['dimensions_m']
                cover = {**ground_cover(water, (dims[0], dims[2]), anchor['position']), 'source': water_src}
                log(f"   地面水陆({'手工掩码' if water_src == 'file' else '按俯视图颜色纹理自动判'}):脚下 {cover['nadir']}(水占 {cover['nadir_water']:.0%}),"
                    f"图幅水面占 {cover['water_fraction']:.0%}")
            rules.append(ground_cover_rule(cover) if cover else GROUND_NADIR_READ_RULE)
    # rules[0] 是任务句(白模变照片 / 重打光),pano_prompt 把它放最前,其余参考图规则排在镜头位置与投影之后
    prompt = pano_prompt(base, sid, scheme, anchor, indoor=indoor, mode=mode, time_of_day=time_of_day, ref_rules=rules)
    if seed is None:
        import random
        seed = random.randint(1, 2 ** 31 - 1)
    target = out / f'{scheme}.png'
    log(f"   出全景 {anchor['anchor_id']}/{scheme} [{mode}] {cfg.get('provider')}/{cfg.get('model')} {PANO_SIZE},参考图 {len(refs)} 张 …")
    generate_image(prompt, str(target), negative=NEGATIVE, refs=[str(r) for r in refs], size=PANO_SIZE, seed=seed)
    im = Image.open(target); rw, rh = im.size
    if abs(rw / rh - 2.0) > ASPECT_TOLERANCE:
        target.rename(target.with_suffix('.rejected.png'))
        mark_blocked(base, sid, idx, cfg, f'返回 {rw}x{rh},不是 2:1 全景')
        raise PanoUnsupported(f"当前图像模型 {cfg.get('provider')}/{cfg.get('model')} 返回 {rw}x{rh},不是 2:1 全景;"
                              "全景图与分镜背景图已暂停。请用户切换图像模型后重跑:场景预览页顶部「🌐 全景模型」有选则改那里,否则改控制台「🎨 生成模型」。")
    rec = {'file': target.name, 'scheme': scheme, 'mode': mode, 'parent': parent, 'time_of_day': time_of_day,
           'channel': {'provider': cfg.get('provider'), 'model': cfg.get('model')}, 'size': [rw, rh], 'seed': seed,
           'refs': [str(r.relative_to(base)) if str(r).startswith(str(base)) else str(r) for r in refs],
           'prompt': prompt, 'prompt_chars': len(prompt), 'negative': NEGATIVE, 'anchor': {'position': anchor['position'], 'yaw_deg': anchor.get('yaw_deg', 0)},
           'ground_cover': cover, 'written_at': _now()}
    rec['projection_check'] = proj = projection_check(target, usage=anchor_usage(anchor, cameras if cameras is not None else scene_cameras(base, sid)))
    rec['conformity_check'] = conf = conformity_check(target, out / 'depth_pano.npy')
    for kind, res, what in (('projection', proj, '成图不是等距柱状全景'), ('conformity', conf, '成图没有跟白模')):
        if res and res['verdict'] == 'FAIL':
            rejected = target.with_suffix(f'.rejected-{kind}-' + dt.datetime.now().strftime('%Y%m%d-%H%M%S') + '.png')
            target.rename(rejected)
            # 被拒图也留 sidecar(提示词 / seed / 机检数值):判据有误拒时用户目视认可后 --adopt 免费认领,不必再花钱重出
            rejected.with_suffix('.json').write_text(json.dumps({**rec, 'file': rejected.name, 'rejected': kind}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            raise PanoProjectionError(
                f"{sid}/{anchor['anchor_id']}/{scheme}: {what}({res['reason']}),已改名 {rejected.name},本批停下。"
                f"重出:render_scene_panos.py --redo {anchor['anchor_id']}(换 seed),重出次数计入用户设定的重跑次数,用尽即上报用户,不得无限重出;"
                f"用户目视认可这张时:render_scene_panos.py --adopt {anchor['anchor_id']}(不花钱;Agent 不得自行认领)。")
        if res and res['verdict'] == 'WARN':
            log(f"   WARN {'投影机检' if kind == 'projection' else '白模一致性'}:{res['reason']}")
    _commit_pano(base, sid, idx, anchor, scheme, rec)
    log(f"saved: {target.relative_to(base)}")
    return rec


def _commit_pano(base: Path, sid: str, idx: dict, anchor: dict, scheme: str, rec: dict):
    out = panos_dir(base, sid) / anchor['anchor_id']
    (out / f'{scheme}.json').write_text(json.dumps(rec, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    anchor.setdefault('panos', {})[scheme] = {k: rec.get(k) for k in ('file', 'mode', 'parent', 'channel', 'seed', 'size', 'time_of_day', 'written_at')}
    save_index(base, sid, idx)


ARCHIVED_PANO_RE = re.compile(r'\.(?:rejected-[a-z]+|redo)-')   # 归档成图文件名:<scheme>.rejected-<判据>-<时间>.png / <scheme>.redo-<时间>.png


def _pose_differs(side: dict, anchor: dict) -> bool:
    """归档图 sidecar 记下的出图位姿与锚点当前位姿不符(出图后锚点挪过 / 改过 yaw)。sidecar 没记位姿的存量图按相符算。"""
    rec = side.get('anchor') or {}
    if not rec.get('position'):
        return False
    return (math.dist(rec['position'], anchor['position']) > .05
            or abs(float(rec.get('yaw_deg') or 0) - float(anchor.get('yaw_deg') or 0)) > .5)


def adopt_rejected(base: Path, sid: str, anchor_id: str, scheme: str | None = None, log=print, pick: str | None = None) -> dict:
    """用户目视认可后把该锚点最新一张归档成图认领为正式全景(不花钱):既认 .rejected-*(判据拒掉的),也认 .redo-*
    (--redo 重出时归档的上一版正式全景——重出反而更差时用户可以要回旧的)。仍过一遍 2:1 与当前判据,结果照实记入 sidecar
    (adopted.checks_at_adopt);已有正式全景时不覆盖。存量归档图没有 sidecar 时 seed / 提示词记空。
    pick = 文件名片段(如时间戳 20260921-084915)时只认领那一张。按别的位姿出的归档图不认领:列位随 yaw 平移,认领后重投影的
    分镜背景图整体转向(fengshen3 SCN-0110 A2:yaw 270 / 180 两种被拒图并存,最新一张恰是试过又撤回的 180)。"""
    from PIL import Image
    idx = load_index(base, sid)
    anchor = next((a for a in idx['anchors'] if a['anchor_id'] == anchor_id), None)
    if not anchor:
        raise PanoError(f'{sid}: 锚点不存在:{anchor_id}')
    out = panos_dir(base, sid) / anchor_id
    files = sorted((f for f in out.glob('*.png') if ARCHIVED_PANO_RE.search(f.name)
                    and (scheme is None or f.name.startswith(scheme + '.')) and (not pick or pick in f.name)),
                   key=lambda f: f.stat().st_mtime)
    if not files:
        raise PanoError(f'{sid}/{anchor_id}: 没有可认领的归档成图(.rejected-* / .redo-*)' + (f'(文件名含 {pick})' if pick else ''))
    moved = [f for f in files if _pose_differs(read(f.with_suffix('.json'), {}) or {}, anchor)]
    files = [f for f in files if f not in moved]
    if moved:
        log(f"   跳过按别的位姿出的被拒图 {[f.name for f in moved]}(锚点当前 yaw {anchor.get('yaw_deg', 0)}°)")
    if not files:
        raise PanoError(f'{sid}/{anchor_id}: 被拒成图都是按别的锚点位姿出的,不能认领(锚点当前 yaw {anchor.get("yaw_deg", 0)}°)')
    src = files[-1]
    scheme = scheme or ARCHIVED_PANO_RE.split(src.name)[0]
    target = out / f'{scheme}.png'
    if target.is_file():
        raise PanoError(f'{sid}/{anchor_id}/{scheme}: 已有正式全景 {target.name},不覆盖(要换先 --redo 或手工挪走)')
    rw, rh = Image.open(src).size
    if abs(rw / rh - 2.0) > ASPECT_TOLERANCE:
        raise PanoError(f'{src.name}: {rw}x{rh} 不是 2:1,不能认领')
    side = read(src.with_suffix('.json'), {}) or {}
    if (out / 'depth_pano.json').is_file() and whitebox_pano_stale_at(out, anchor):                 # 白模深度是按别的位姿渲的(改过 yaw 又撤回):一致性判据与之后的重投影都会错位
        render_whitebox_pano(base, sid, anchor, indoor=bool(anchor.get('indoor', (read(out / 'depth_pano.json', {}) or {}).get('indoor'))), log=log)
    checks = {'projection_check': projection_check(src), 'conformity_check': conformity_check(src, out / 'depth_pano.npy')}
    rec = {'mode': 'fresh', 'parent': None, 'time_of_day': None, 'channel': None, 'seed': None, 'refs': [], 'prompt': None, 'negative': None,
           **{k: v for k, v in side.items() if k not in ('rejected',)}, **checks,
           'file': target.name, 'scheme': scheme, 'size': [rw, rh], 'anchor': {'position': anchor['position'], 'yaw_deg': anchor.get('yaw_deg', 0)},
           'adopted': {'from': src.name, 'by': 'user', 'at': _now(),
                       'rejected_as': side.get('rejected') or (src.name.split('.rejected-')[1].split('-')[0] if '.rejected-' in src.name else 'redo')},
           'written_at': _now()}
    src.rename(target)
    if src.with_suffix('.json').is_file():
        src.with_suffix('.json').unlink()
    _commit_pano(base, sid, idx, anchor, scheme, rec)
    log(f"   已认领 {src.name} → {target.name};当前判据:投影 {(checks['projection_check'] or {}).get('verdict')} / 白模一致性 {(checks['conformity_check'] or {}).get('verdict')}")
    return rec


# 机检 reason 结构化(2026-09-25):reason_code + reason_params 随中文 reason 一起写进 sidecar / 索引,页面按 code 走 i18n 词典拼句,
# CLI 日志与 Agent 上报仍用中文 reason。模板与 apps/web/static/preview_scenes.html 的 CHECK_REASON_TPL 同一份(改一处须同步另一处)。
# 机位名列表参数统一为 cams(list)+ n(总数),中文拼法「a、b、c、d 等 n 个」由 _names_zh 完成,页面按语言各自拼。
CHECK_REASON_TPL_ZH = {
    'nadir_aniso_fail': '天底未拉伸:底部纹理横/纵细节比 {aniso} > {limit}(像广角照片的清晰前景)',
    'poles_seam_fail': '天顶/天底不成色带(行方差 {top}/{bot})且左右缘接不上(接缝比 {seam})',
    'seam_fail': '左右缘接不上(接缝比 {seam} > {limit}),且机位 {cams} 的视域跨过接缝,接缝会落进背景图',
    'nadir_detail_warn': '近地前景偏实(底部/中段横向细节比 {nadir})',
    'nadir_detail_warn_cams': '近地前景偏实(底部/中段横向细节比 {nadir}),俯拍机位 {cams} 的背景图留意地面纹理尺度',
    'seam_warn': '左右缘接不上(接缝比 {seam} > {limit})',
    'seam_warn_cams': '左右缘接不上(接缝比 {seam} > {limit}),机位 {cams} 的视域跨过接缝,其背景图留意接缝',
    'check_in_preview': '请在预览页核对',
    'edges_too_dense': '成图边缘过密,对齐度指标失效',
    'low_alignment': '白模轮廓只有 {aligned} 在成图里找得到(错位基线 {null}):若成图是别的视点 / 建筑外观请重出;暗场、岩洞等墙顶墙角不成线的空间属正常,目视对照白模全景即可',
    'alignment_not_above_null': '成图与白模轮廓对齐度不高于错位基线(对齐 {aligned} / 基线 {null}),请在预览页对照白模全景核对',
}


def _names_zh(cams: list[str], n: int | None = None) -> str:
    n = len(cams) if n is None else n
    return '、'.join(cams[:4]) + (f' 等 {n} 个' if n > 4 else '')


def check_reason(code: str, **params) -> dict:
    """返回 {'reason': 中文句, 'reason_code': code, 'reason_params': params};params 里的 cams 列表在中文句里按「a、b、c、d 等 n 个」拼,
    params 原样(列表 + n)保留给页面。"""
    fmt = {k: (_names_zh(v, params.get('n')) if k == 'cams' else v) for k, v in params.items()}
    return {'reason': CHECK_REASON_TPL_ZH[code].format(**fmt), 'reason_code': code, 'reason_params': params}


def parse_reason_zh(reason: str) -> dict:
    """存量 sidecar 只有中文 reason 没有 code 时反向解析(2026-09-25 之前出的图):按模板转正则逐段匹配,机位串「a、b、c、d 等 n 个」
    还原为 cams + n。解析不出的段落丢弃,整句都解析不出返回 {}(页面回退显示原句)。"""
    if not reason:
        return {}
    pats = []
    for code, tpl in CHECK_REASON_TPL_ZH.items():
        rx = re.escape(tpl)
        rx = re.sub(r'\\\{(\w+)\\\}', lambda m: r'(?P<cams>.+?)(?: 等 (?P<n>\d+) 个)?' if m.group(1) == 'cams' else rf'(?P<{m.group(1)}>[^,;,;()()]+?)', rx)
        pats.append((code, re.compile('^' + rx + '$')))
    def match(seg: str):
        for code, rx in pats:
            m = rx.match(seg.strip())
            if m:
                params = {k: v for k, v in m.groupdict().items() if v is not None}
                if 'cams' in params:
                    params['cams'] = [c.strip() for c in params['cams'].split('、')]
                    params['n'] = int(params.pop('n')) if 'n' in params else len(params['cams'])
                return {'code': code, 'params': params}
        return None
    whole = match(reason)                                # 先整句匹配(low_alignment 模板自带「;」,不能先切)
    parts = [whole] if whole else [x for x in (match(seg) for seg in re.split(r'[;;]', reason.replace(',请在预览页核对', ';请在预览页核对'))) if x]
    if not parts:
        return {}
    if len(parts) == 1:
        return {'reason_code': parts[0]['code'], 'reason_params': parts[0]['params']}
    return {'reason_codes': parts}


def check_reasons(items: list[tuple[str, dict]]) -> dict:
    """多条并列(WARN 汇总):中文句用「;」连接,结构化为 reason_codes=[{code, params}, …]。"""
    parts = [check_reason(c, **p) for c, p in items]
    return {'reason': ';'.join(x['reason'] for x in parts), 'reason_codes': [{'code': x['reason_code'], 'params': x['reason_params']} for x in parts]}


NADIR_ANISO_FAIL = 0.65          # 天底带 横向细节 / 纵向细节:等距柱状里天底被横向拉伸,纹理成横向拉丝 → 实测合格 0.34–0.58、广角照片 0.71–0.76
NADIR_ANISO_SOFT = 0.55
NADIR_DETAIL_WARN = 0.7          # 底部横向细节 / 中段横向细节:中段是水面 / 雾 / 纯墙时会被放大(SCN-0110 重出图 1.37 却是合格全景,误拒)→ 只作 WARN
SEAM_RATIO_WARN = 3.0            # 左右缘色差 / 相邻列色差基线;接缝不上只 WARN(合格全景也常见),与极区指标同时超限才 FAIL


SEAM_RATIO_FAIL = 5.0            # 接缝比超过此值、且确有服务机位的视域跨过接缝 → FAIL(接缝会落进背景图正中)


def projection_check(path: Path, usage: dict | None = None) -> dict | None:
    """成图是不是等距柱状:① 天底带各向异性(主判据,自归一,不受中段内容影响)② 天顶/天底行方差 ③ 左右缘接缝。
    标定样本:dzg6 SCN-0002 / liaozhai3 SCN-0005 / fengshen3 SCN-0140、0046(合格)对 fengshen3 SCN-0110 首批 A1–A12(2:1 广角照片);
    2026-09-20 重出的 SCN-0110 A1(地平线居中、直线已弯、天底已拉丝,但中段是平滑水面)曾被旧主判据「底部/中段横向细节比」误拒。"""
    try:
        import numpy as np
        from PIL import Image
        im = Image.open(path).convert('RGB')
        g = np.asarray(im.convert('L').resize((1024, 512), Image.BOX), dtype=np.float64)
        dx = np.abs(np.diff(g, axis=1))
        mid = max(float(dx[154:358].mean()), 1e-3)
        nadir, zenith = float(dx[-26:].mean()) / mid, float(dx[:26].mean()) / mid
        band = g[-40:-4]
        aniso = float(np.abs(np.diff(band, axis=1)).mean()) / max(float(np.abs(np.diff(band, axis=0)).mean()), 1e-3)
        s = np.asarray(im.resize((256, 128), Image.BOX), dtype=np.float64)
        seam = float(np.abs(s[:, 0] - s[:, -1]).mean())
        inner = float(np.mean([np.abs(s[:, c] - s[:, c + 1]).mean() for c in range(8, 247, 8)]))
        seam_ratio = seam / max(inner, 2.0)
        top_std, bot_std = float(s[:3].std(axis=1).mean()), float(s[-3:].std(axis=1).mean())
    except Exception:  # noqa: BLE001
        return None
    rec = {'nadir_aniso': round(aniso, 2), 'nadir_detail': round(nadir, 2), 'zenith_detail': round(zenith, 2), 'seam_ratio': round(seam_ratio, 1),
           'top_row_std': round(top_std, 1), 'bottom_row_std': round(bot_std, 1)}
    if aniso > NADIR_ANISO_FAIL:
        return {**rec, 'verdict': 'FAIL', **check_reason('nadir_aniso_fail', aniso=f'{aniso:.2f}', limit=NADIR_ANISO_FAIL)}
    if aniso > NADIR_ANISO_SOFT and top_std > 25 and bot_std > 15 and seam_ratio > SEAM_RATIO_WARN:
        return {**rec, 'verdict': 'FAIL', **check_reason('poles_seam_fail', top=f'{top_std:.0f}', bot=f'{bot_std:.0f}', seam=f'{seam_ratio:.1f}')}
    # 局部缺陷按服务机位的实际视域判:没有机位碰到的只记 notes 不拦不警;碰到的才 WARN / FAIL。usage 未知(没传机位)按碰到算。
    # 注意主判据(天底各向异性)不在此列:它超限说明整张图不是等距柱状,哪个方向重投影都是错的。
    known = bool(usage and usage.get('known'))
    seam_hit = (usage or {}).get('seam') or []; nadir_hit = (usage or {}).get('nadir') or []
    if known:
        rec['usage'] = {'cameras': usage['cameras'], 'seam': seam_hit, 'nadir': nadir_hit}
    warns, notes = [], []
    if nadir > NADIR_DETAIL_WARN:
        if known and not nadir_hit:
            notes.append(f"近地前景偏实({nadir:.2f}),但没有服务机位俯拍到天底带,不影响")
        elif nadir_hit:
            warns.append(('nadir_detail_warn_cams', {'nadir': f'{nadir:.2f}', 'cams': nadir_hit[:4], 'n': len(nadir_hit)}))
        else:
            warns.append(('nadir_detail_warn', {'nadir': f'{nadir:.2f}'}))
    if seam_ratio > SEAM_RATIO_WARN:
        if known and not seam_hit:
            notes.append(f"左右缘接不上(接缝比 {seam_ratio:.1f}),但接缝方向没有服务机位看到,不影响")
        elif known and seam_ratio > SEAM_RATIO_FAIL:
            return {**rec, 'verdict': 'FAIL', **check_reason('seam_fail', seam=f'{seam_ratio:.1f}', limit=SEAM_RATIO_FAIL, cams=seam_hit[:4], n=len(seam_hit))}
        elif seam_hit:
            warns.append(('seam_warn_cams', {'seam': f'{seam_ratio:.1f}', 'limit': SEAM_RATIO_WARN, 'cams': seam_hit[:4], 'n': len(seam_hit)}))
        else:
            warns.append(('seam_warn', {'seam': f'{seam_ratio:.1f}', 'limit': SEAM_RATIO_WARN}))
    if warns:
        r = check_reasons(warns)
        r['reason'] += ',请在预览页核对'
        r['reason_codes'].append({'code': 'check_in_preview', 'params': {}})
        return {**rec, 'verdict': 'WARN', **r, 'notes': notes}
    return {**rec, 'verdict': 'PASS', 'reason': '', 'notes': notes}


CONFORMITY_BUSY_NULL = 0.75      # 成图处处是边缘(机场大厅)时错位也能对上,指标失效 → 不判
CONFORMITY_FAIL_S0 = 0.30
CONFORMITY_WARN_Z = 2.0


def conformity_check(result: Path, depth_npy: Path) -> dict | None:
    """成图有没有跟白模:白模深度全景的轮廓线(墙脚 / 墙角 / 门洞 / 家具外缘)在成图里 3 px 内找得到边缘的比例 s0,
    与把轮廓横向错开后的比例(null)比。跟了白模:s0 明显高于 null(liaozhai3 SCN-0005 0.88 对 0.31、fengshen3 SCN-0140 A1 0.86 对 0.53);
    画成了别的视点(fengshen3 SCN-0046 A1 洞内锚点画成洞府外观):s0 0.13、低于 null。
    **只出 WARN / PASS / N/A,不出 FAIL**(见函数内说明)。"""
    try:
        import cv2
        import numpy as np
        w, h = 512, 256
        depth = cv2.resize(np.load(depth_npy), (w, h), interpolation=cv2.INTER_NEAREST)
        ld = np.log(np.clip(depth, 0.1, 200))
        edges = (np.abs(np.diff(ld, axis=1, append=ld[:, :1])) > 0.25) | (np.abs(np.diff(ld, axis=0, append=ld[-1:])) > 0.25)
        edges[:20] = False; edges[-40:] = False            # 两极拉伸区不计
        if edges.sum() < 150:
            return None                                     # 白模几乎没有轮廓(开阔外景)
        img = cv2.imread(str(result), cv2.IMREAD_COLOR)
        gray = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(img, (w, h), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY), (3, 3), 0)
        dist = cv2.distanceTransform(255 - cv2.Canny(gray, 40, 110), cv2.DIST_L2, 3)
        score = lambda shift: float((dist[np.roll(edges, shift, axis=1)] <= 3).mean())
        s0 = score(0); null = [score(k) for k in range(40, w - 40, 24)]
        mean, std = float(np.mean(null)), max(float(np.std(null)), 0.02)
    except Exception:  # noqa: BLE001
        return None
    z = (s0 - mean) / std
    rec = {'aligned': round(s0, 2), 'null': round(mean, 2), 'z': round(z, 1)}
    if mean >= CONFORMITY_BUSY_NULL:
        return {**rec, 'verdict': 'N/A', **check_reason('edges_too_dense')}
    # 只警不拦(2026-09-20 晚订正):本指标看的是白模轮廓在成图里有没有边缘,而白模轮廓大头是墙顶线 / 墙角线——岩洞、暗场、
    # 有机形体里模型把它们画成连续岩面是对的,没有边缘;暗图 Canny 也提不出边。实测 SCN-0046 A1 两张同样跟了白模的洞内全景
    # (法宝架、丹炉逐块对位)对齐度 27% 与 26%,只因错位基线 22% / 15% 的噪声一张被拒一张放行。不足以当花钱重出的闸门。
    if s0 < CONFORMITY_FAIL_S0 and z < 1.0:
        return {**rec, 'verdict': 'WARN', **check_reason('low_alignment', aligned=f'{s0:.0%}', null=f'{mean:.0%}')}
    if z < CONFORMITY_WARN_Z:
        return {**rec, 'verdict': 'WARN', **check_reason('alignment_not_above_null', aligned=f'{s0:.0%}', null=f'{mean:.0%}')}
    return {**rec, 'verdict': 'PASS', 'reason': ''}


def pano_ready(base: Path, sid: str, anchor: dict, scheme: str) -> bool:
    p = anchor.get('panos', {}).get(scheme)
    return bool(p) and (panos_dir(base, sid) / anchor['anchor_id'] / p.get('file', '')).is_file() and not whitebox_pano_stale(base, sid, anchor)


def _scheme_text(v, limit: int) -> str:
    """方案字段压成下拉里放得下的短语:列表取各项相连,去掉括号里的补充说明,仍超长就截到第一个分句,再超长截断加省略号。"""
    if isinstance(v, (list, tuple)):
        v = '、'.join(str(x) for x in v if x)
    t = re.sub(r'[((][^(())]*[))]', '', str(v or ''))
    t = re.split(r'[((]', t)[0].strip(' ,,;;。·')
    if len(t) > limit:
        t = re.split(r'——|[;;。,,]', t)[0].strip()
    return t if len(t) <= limit else t[:limit - 1].rstrip() + '…'


def scheme_summary(scheme: dict, scheme_id: str = '', time_of_day: str | None = None) -> dict:
    """光照方案的人读摘要(预览页「创建全景图」下拉用,不让用户只对着 LGT-SCN-0036-DUSK-EAST-A 这类编号选):
    label = 时段 · 所属空间 — 主光 / 光向 / 色温;code = 编号去掉 LGT-<场景号>- 前缀的尾段(DUSK-EAST-A),同时段多套方案靠它区分;
    weather / azimuth / contrast 供选中后的说明行。lighting.json 两种写法(key_light{} 与平铺 key_source/direction/color_temp)都认;
    查不到方案(scheme={})时 label 只剩时段,再没有就为空,由页面退回显示编号。"""
    cond = scheme.get('condition') if isinstance(scheme.get('condition'), dict) else {}
    kl = scheme.get('key_light') if isinstance(scheme.get('key_light'), dict) else {}
    head = [x for x in (_scheme_text(cond.get('time_of_day') or scheme.get('time_of_day') or time_of_day, 10),
                        _scheme_text(cond.get('space') or cond.get('sub_space'), 18)) if x]
    light = [x for x in (_scheme_text(kl.get('source') or scheme.get('key_source'), 18),
                         _scheme_text(kl.get('direction') or scheme.get('direction'), 12),
                         _scheme_text(kl.get('color_temp') or scheme.get('color_temp'), 10)) if x]
    label = ' — '.join(x for x in (' · '.join(head), ' / '.join(light)) if x)
    code = re.sub(r'^LGT-(?:SCN-)?[A-Za-z0-9]+-', '', scheme_id or '')
    return {'label': label, 'code': code if code != scheme_id else '',
            'weather': _scheme_text(cond.get('weather'), 30), 'azimuth': _scheme_text(kl.get('azimuth'), 48),
            'contrast': _scheme_text(scheme.get('contrast'), 16)}


def scene_scheme_options(base: Path, sid: str, cameras: list | None = None) -> list[dict]:
    """可出全景的光照方案候选:各集机位实际用到的方案在前,其后补 bible lighting.json 里其余方案;都没有则 default。
    每项 {scheme, time_of_day, in_use} + scheme_summary 的人读摘要(label / code / weather / azimuth / contrast)。
    预览页「创建全景图」下拉与 CLI --scheme 校验共用。"""
    sid = component(sid)
    cams = scene_cameras(base, sid) if cameras is None else cameras
    out, seen = [], set()
    for c in cams:
        if c['scheme'] not in seen:
            seen.add(c['scheme'])
            out.append({'scheme': c['scheme'], 'time_of_day': c.get('time_of_day'), 'in_use': True,
                        **scheme_summary(lighting_scheme(base, sid, c['scheme']), c['scheme'], c.get('time_of_day'))})
    doc = read(base / 'bible/scenes' / sid / 'lighting.json', {}) or {}
    for s in doc.get('schemes', []) if isinstance(doc, dict) else []:
        slug = scheme_slug(s.get('scheme_id') or s.get('id'), s.get('time_of_day'))
        if slug not in seen:
            seen.add(slug)
            out.append({'scheme': slug, 'time_of_day': s.get('time_of_day'), 'in_use': False, **scheme_summary(s, slug)})
    if not out:
        out.append({'scheme': scheme_slug(None), 'time_of_day': None, 'in_use': False, **scheme_summary({})})
    return out


def probe_anchor_height(base: Path, sid: str, x: float, z: float, *, cameras: list | None = None) -> dict:
    """预览页「创建全景图」点位后自动填 y(2026-09-29):(x, z) 处按自动口径(anchor_pos_at:与最近机位同层的站立面,没有就自下而上
    第一个相机不落在实体里的面)会站在哪个平面上。返回 {x, z(夹回地面内 0.5 m), y 脚下平面海拔, eye 眼高, camera_y, surfaces 该点可站的各平面海拔}。只读。"""
    from modules.whitebox import load_scene
    sid = component(sid)
    scene = load_scene(base, sid)
    cams = scene_cameras(base, sid) if cameras is None else cameras
    w, _, d = scene['dimensions_m']
    px = round(max(-w / 2 + .5, min(w / 2 - .5, float(x))), 3)
    pz = round(max(-d / 2 + .5, min(d / 2 - .5, float(z))), 3)
    eye = default_anchor_height(cams, scene)
    pos = anchor_pos_at(scene, px, pz, cams, eye)
    surfaces = [t for t in surfaces_at(scene, px, pz) if _free_at(scene, [px, t + eye, pz])]
    return {'x': px, 'z': pz, 'y': round(max(0.0, pos[1] - eye), 3), 'eye': eye, 'camera_y': pos[1], 'surfaces': surfaces}


def add_manual_anchor(base: Path, sid: str, x: float, z: float, yaw_deg: float = 0.0, *, cameras: list | None = None,
                      persist: bool = True, y: float | None = None, camera_y: float | None = None) -> dict:
    """手动加一个锁定锚点(预览页俯视图点选 / CLI --anchor):坐标夹回白模地面内 0.5 m,高度 = 该点站立面 + 眼高(城墙顶/楼上随最近机位那一层),
    serves = 尚无锚点服务且它能服务的机位(不抢已有锚点的机位,不改动其它锚点)。写回 index.json,返回新锚点。
    persist=False(CLI --dry-run):只算出这个锚点会是什么样,不写索引。
    y(2026-09-29 预览页「创建全景图」的 y 输入):相机脚下平面的海拔(米,0 = 地面),相机高度 = y + 眼高,不再自动找站立面;
    落在实体块里 / 室内场景高过屋顶 → PanoError(报出该点可站的平面海拔)。y=None 照旧自动。
    camera_y(2026-10-05「3D 白模」板块的「创建全景图」):相机本身的高度,位置 (x, camera_y, z) 照用(camera_anchor_pos:不加眼高、不夹回地面,
    出界 / 落在实体里报错);与 y 同给时以 camera_y 为准。"""
    from modules.whitebox import load_scene
    sid = component(sid)
    scene = load_scene(base, sid)
    scene['_outdoor'] = scene_indoor(base, sid) is False
    scene['_mixed'] = scene_indoor(base, sid) is None
    cams = scene_cameras(base, sid) if cameras is None else cameras
    idx = load_index(base, sid)
    w, _, d = scene['dimensions_m']
    px = round(max(-w / 2 + .5, min(w / 2 - .5, float(x))), 3)
    pz = round(max(-d / 2 + .5, min(d / 2 - .5, float(z))), 3)
    if camera_y is not None:
        px, pz = float(x), float(z)       # 白模视口取位:不夹回,出界由 camera_anchor_pos 报错
    used = {a['anchor_id'] for a in idx['anchors']}
    n = len(idx['anchors']) + 1
    while f'A{n}' in used:
        n += 1
    served = {k for a in idx['anchors'] for k in a.get('serves', [])}
    eye = default_anchor_height(cams, scene)
    if camera_y is not None:
        pos = camera_anchor_pos(scene, px, pz, float(camera_y), indoor=scene_indoor(base, sid) is True)
    elif y is None:
        pos = anchor_pos_at(scene, px, pz, cams, eye)   # 该点站立面 + 眼高(与最近机位同层)
    else:
        pos = manual_anchor_pos(scene, px, pz, float(y), eye, indoor=scene_indoor(base, sid) is True)
    serves = sorted(_cam_key(c) for c in cams if _cam_key(c) not in served and can_serve(pos, c, scene))
    anchor = {'anchor_id': f'A{n}', 'position': pos, 'yaw_deg': float(yaw_deg or 0.0), 'source': 'manual', 'locked': True,
              'serves': serves, 'panos': {}}
    if persist:
        idx['anchors'].append(anchor)
        save_index(base, sid, idx)
    return anchor


def ensure_scene_panos(base: Path, sid: str, *, cameras: list | None = None, schemes: dict | None = None, dry_run=False,
                       force=False, replan=False, indoor: bool | None = None, seed=None, redo: list | None = None,
                       only: list | None = None, allow_sparse: bool = False, log=print) -> dict:
    """本场景全景齐备:规划锚点(增量)→ 渲白模全景 → 逐 (锚点, 方案) 出图。schemes={scheme: time_of_day};缺省取各集机位所用方案。
    返回 {'anchors', 'new', 'pending', 'indoor'}。dry_run 只规划 + 渲白模全景,不调图像模型。
    only=[anchor_id…](2026-09-13 预览页「创建全景图」):不规划/不补锚点,只给这些锚点出图(不看它们服务哪些机位),
    没有机位也允许(方案须显式传 schemes)。
    allow_sparse(2026-10-05):待出图的手动锚点里有悬空且体块稀少的(sparse_view)→ 出图前抛 PanoSparseError,一张都不出;用户确认后带
    allow_sparse 重跑,确认记在锚点 sparse_ok 上(以后补其它方案 / 重出不再问)。带 only / redo 时只确认那几个锚点。"""
    from modules.whitebox import load_scene
    sid = component(sid)
    scene = load_scene(base, sid)
    cams = cameras if cameras is not None else scene_cameras(base, sid)
    if not cams and not (only and schemes):
        raise PanoError(f'{sid}: 没有任何白模机位(先 render_whitebox.py --compile-only)')
    idx = load_index(base, sid)
    override = indoor
    flag = scene_indoor(base, sid) if override is None else bool(override)
    idx['indoor'] = flag                     # None = 内外混合,逐锚点见 anchors[].indoor
    scene['_outdoor'] = flag is False
    scene['_mixed'] = flag is None           # 混合场景的服务半径逐点判(锚点与机位都在室外才放宽)
    idx['serve_min_m'] = serve_min_m(scene)
    served = {k for a in idx['anchors'] for k in a.get('serves', [])}
    new_cams = [c for c in cams if _cam_key(c) not in served]
    if only:
        missing = sorted(set(only) - {a['anchor_id'] for a in idx['anchors']})
        if missing:
            raise PanoError(f'{sid}: 锚点不存在:{missing}')
    elif replan or not idx['anchors']:
        idx['anchors'] = plan_anchors(scene, cams, existing=idx['anchors'])
        idx['planned_at'] = _now()
    elif new_cams:
        # 增量:先看已有锚点能否服务新机位,剩下的再补锚点
        for a in idx['anchors']:
            add = [c for c in new_cams if can_serve(a['position'], c, scene)]
            a['serves'] = sorted(set(a['serves']) | {_cam_key(c) for c in add})
            new_cams = [c for c in new_cams if c not in add]
        if new_cams:
            extra = plan_anchors(scene, new_cams, existing=[])
            used = {a['anchor_id'] for a in idx['anchors']}
            n = 1
            for a in extra:
                while f'A{n}' in used:
                    n += 1
                a['anchor_id'] = f'A{n}'; used.add(a['anchor_id'])
            idx['anchors'].extend(extra)
    # 存量自动锚点 yaw 都是 0:还没出过任何图(含被拒待认领的)的,按服务机位重选接缝朝向——只重渲白模,不花钱;出过图的不动
    by_key = {_cam_key(c): c for c in cams}
    for a in idx['anchors']:
        adir = panos_dir(base, sid) / a['anchor_id']
        if a.get('locked') or not str(a.get('source') or '').startswith('auto') or a.get('panos') or (adir.is_dir() and any(adir.glob('*.png'))):
            continue
        yaw = pick_seam_yaw([by_key[k] for k in a.get('serves', []) if k in by_key])
        if abs(yaw - float(a.get('yaw_deg') or 0)) > .5:
            log(f"   {a['anchor_id']}: 接缝朝向改到机位最少看到的一侧,yaw {a.get('yaw_deg', 0)}° → {yaw}°")
            a['yaw_deg'] = yaw
    for a in idx['anchors']:
        if redo and a['anchor_id'] in redo:
            for rec in a.get('panos', {}).values():
                f = panos_dir(base, sid) / a['anchor_id'] / str(rec.get('file') or '')
                if f.is_file():
                    f.rename(f.with_suffix('.redo-' + dt.datetime.now().strftime('%Y%m%d-%H%M%S') + '.png'))
            a['panos'] = {}
    save_index(base, sid, idx)
    need = dict(schemes or {})
    if not need:
        for c in cams:
            need.setdefault(c['scheme'], c.get('time_of_day'))
    stats = {'anchors': [a['anchor_id'] for a in idx['anchors']], 'new': 0, 'pending': [], 'indoor': flag, 'scene_id': sid}   # indoor: None = 内外混合(逐锚点判)
    for a in idx['anchors']:
        if only and a['anchor_id'] not in only:
            continue
        a['indoor'] = anchor_indoor(base, sid, scene, a, override)
        if force or whitebox_pano_stale(base, sid, a):
            render_whitebox_pano(base, sid, a, indoor=a['indoor'], log=log)
            # 锚点位置/朝向变了或强制重出:旧全景与新几何不再对应,作废(文件改名保留)
            for rec in a.get('panos', {}).values():
                f = panos_dir(base, sid) / a['anchor_id'] / str(rec.get('file') or '')
                if f.is_file():
                    f.rename(f.with_suffix('.stale-' + dt.datetime.now().strftime('%Y%m%d-%H%M%S') + '.png'))
            a['panos'] = {}
            save_index(base, sid, idx)
    # 只出本次机位用到的锚点(传了 cameras 时);顺序:先出服务机位最多的锚点;每张独立出图
    keys = {_cam_key(c) for c in cams}
    if only:
        order = [a for a in idx['anchors'] if a['anchor_id'] in only]
    else:
        order = sorted((a for a in idx['anchors'] if cameras is None or set(a.get('serves', [])) & keys),
                       key=lambda a: -len(a.get('serves', [])))
    todo = [(a, s, t) for s, t in need.items() for a in order if force or not pano_ready(base, sid, a, s)]
    scope = set(only or redo or [])
    for a in {a['anchor_id']: a for a, _, _ in todo}.values():
        sv = None if a.get('sparse_ok') or a.get('source') != 'manual' else sparse_view(scene, a['position'], indoor=a['indoor'])
        if not sv:
            continue
        if dry_run:
            log(f"   WARN {sparse_message(sid, a['anchor_id'], sv)}")
        elif allow_sparse and (not scope or a['anchor_id'] in scope):
            log(f"   {a['anchor_id']}: 悬空高视点、地面以上体块只占球面 {sv['blocks']:.1%}——用户已确认仍要出(--allow-sparse)")
            a['sparse_ok'] = True
            save_index(base, sid, idx)
        else:
            raise PanoSparseError(sparse_message(sid, a['anchor_id'], sv))
    if todo and not dry_run:
        check_pano_support(base, sid, idx, log=log)
    for a, s, t in todo:
        if dry_run:
            stats['pending'].append(f"{a['anchor_id']}/{s}")
            continue
        generate_pano(base, sid, idx, a, s, indoor=a['indoor'], seed=seed, time_of_day=t, log=log, cameras=cams)
        stats['new'] += 1
    return stats


def anchor_for_camera(base: Path, sid: str, idx: dict, cam: dict, scheme: str) -> list:
    """按优先级返回可用于该机位的锚点列表:规划里服务它的 → 其余按距离(且有该方案全景)。"""
    key = _cam_key(cam)
    ready = [a for a in idx['anchors'] if pano_ready(base, sid, a, scheme)]
    primary = [a for a in ready if key in a.get('serves', [])]
    rest = sorted((a for a in ready if a not in primary), key=lambda a: math.dist(a['position'], cam['position']))
    return primary + rest


def preview_summary(base: Path, sid: str) -> dict | None:
    """预览 API 用:锚点坐标(白模米制 + 俯视图归一化 xy)+ 各方案全景文件 + blocked。"""
    idx = read(panos_dir(base, sid) / 'index.json', None)
    if not isinstance(idx, dict) or idx.get('schema_version') != SCHEMA:
        return None
    scene = read(base / 'assets/concepts/scenes' / component(sid) / 'whitebox.scene.json', {}) or {}
    dims = scene.get('dimensions_m') or [1, 1, 1]
    anchors = []
    for a in idx.get('anchors', []):
        p = a.get('position') or [0, 0, 0]
        anchors.append({'anchor_id': a.get('anchor_id'), 'position': p, 'yaw_deg': a.get('yaw_deg', 0), 'source': a.get('source'),
                        'locked': bool(a.get('locked')), 'serves': a.get('serves', []),
                        'xy': [round(p[0] / dims[0] + .5, 4), round(p[2] / dims[2] + .5, 4)],
                        'panos': {s: {k: v for k, v in (rec or {}).items() if k in ('file', 'mode', 'parent', 'time_of_day', 'written_at', 'channel')}
                                  for s, rec in (a.get('panos') or {}).items()},
                        'archived': archived_panos(base, sid, a)})
    return {'anchors': anchors, 'indoor': idx.get('indoor'), 'planned_at': idx.get('planned_at'), 'blocked': idx.get('blocked'),
            'dimensions_m': dims}


def archived_panos(base: Path, sid: str, anchor: dict) -> list[dict]:
    """预览页「归档图」子行(2026-09-25):该锚点目录下不入索引的成图——机检拒掉的 <scheme>.rejected-<判据>-<时间>.png、
    --redo 时归档的上一版 <scheme>.redo-<时间>.png、非 2:1 的 <scheme>.rejected.png。用户目视判断误拒与否要看得到这些图
    (SCN-long-hall A1 接缝比 5.4 被拒,页面上却无处可看)。sidecar 有就带出拒因 / 机检数值 / 渠道 / seed;adoptable = --adopt
    会认领(归档正则匹配 + 位姿与锚点当前一致 + 2:1)。按时间倒序,最新在前。"""
    out = panos_dir(base, sid) / str(anchor.get('anchor_id') or '')
    if not out.is_dir():
        return []
    rows = []
    for f in out.glob('*.png'):
        archived = bool(ARCHIVED_PANO_RE.search(f.name))
        aspect_rejected = f.name.endswith('.rejected.png')
        if not (archived or aspect_rejected):
            continue
        side = read(f.with_suffix('.json'), {}) or {}
        m = re.search(r'\.(rejected-([a-z]+)|redo)-(\d{8}-\d{6})\.png$', f.name)
        kind = 'aspect' if aspect_rejected else (side.get('rejected') or (m.group(2) if m and m.group(2) else 'redo'))
        scheme = ARCHIVED_PANO_RE.split(f.name)[0] if archived else f.name[:-len('.rejected.png')]
        checks = {k: {kk: side[k][kk] for kk in ('verdict', 'reason', 'reason_code', 'reason_params', 'reason_codes') if kk in side[k]}
                  for k in ('projection_check', 'conformity_check') if isinstance(side.get(k), dict)}
        for c in checks.values():                       # 存量 sidecar 没 code:按中文原句反向解析,页面才能按语言拼句
            if 'reason_code' not in c and 'reason_codes' not in c:
                c.update(parse_reason_zh(c.get('reason') or ''))
        size = side.get('size')
        rows.append({'file': f.name, 'scheme': scheme, 'kind': kind, 'stamp': m.group(3) if m else None,
                     'mtime': int(f.stat().st_mtime), 'written_at': side.get('written_at'),
                     'channel': side.get('channel'), 'seed': side.get('seed'), 'size': size, 'mode': side.get('mode'),
                     'checks': checks, 'pose_differs': _pose_differs(side, anchor),
                     'adoptable': archived and not _pose_differs(side, anchor)
                                  and not (isinstance(size, list) and len(size) == 2 and size[1] and abs(size[0] / size[1] - 2.0) > ASPECT_TOLERANCE)})
    rows.sort(key=lambda r: r['mtime'], reverse=True)
    return rows


DISCARDED_DIR = 'discarded'   # 用户「弃用」的归档图挪到 <锚点>/discarded/:归档图子行与 --adopt 都只扫锚点目录一层,挪进来即不再显示 / 不再认领


def discard_archived(base: Path, sid: str, anchor_id: str, fname: str, log=print) -> dict:
    """预览页归档图「弃用」(2026-09-28):把这一张归档图连同 sidecar 挪进 <锚点>/discarded/,页面不再列出、--adopt 也不再认它。
    不删文件(用户反悔可手工挪回锚点目录);只受理归档图(.rejected-* / .redo-* / .rejected.png),正式全景与白模全景不动。"""
    out = panos_dir(base, sid) / component(anchor_id)
    src = out / fname
    if Path(fname).name != fname or not (ARCHIVED_PANO_RE.search(fname) or fname.endswith('.rejected.png')) or not src.is_file():
        raise PanoError(f'{sid}/{anchor_id}: 没有可弃用的归档图 {fname}')
    dst_dir = out / DISCARDED_DIR
    dst_dir.mkdir(exist_ok=True)
    dst = dst_dir / fname
    if dst.exists():                                    # 非 2:1 的 <scheme>.rejected.png 文件名不带时间,重名时补时间戳
        dst = dst_dir / f"{fname[:-len('.png')]}-{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}.png"
    src.rename(dst)
    side = src.with_suffix('.json')
    if side.is_file():
        side.rename(dst.with_suffix('.json'))
    log(f"   已弃用 {fname} → {DISCARDED_DIR}/{dst.name}")
    return {'file': fname, 'moved_to': f'{DISCARDED_DIR}/{dst.name}'}
