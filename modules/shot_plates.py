"""分镜背景图(shot plate,2026-09-09):按白模镜首/镜尾机位出「空场景」实拍感背景图,作组视频生成的参考图。

流程位置(workflow.yaml):p6-whitebox(白模调度,只编译不导出)→ g6w 用户签字「H3W-白模确认」→ p6-whitebox-export
(同一白模调度 Agent 导出 camera.mp4)→ p6-shot-plates(本模块)→ g6「H3A-分镜确认」→ p7-prompt(sync 把背景图接进组 refs)。

数据:
  - 库(母图制,2026-09-14;按机位建母图,不按分镜建图):assets/concepts/scenes/<sid>/plates/index.json + <key>.png(母图,长边 2880、
      面积 ≤ 4.6 MP)+ <key>.json + <key>.pano.jpg + <key>.whitebox.jpg
      key = <lighting_scheme_id>_b<朝向°>_h<机高档>_x<机位x>_z<机位z>_w<母图fov°>,由首个需要它的机位命名,条目 master=true;
      母图 = 该机位范围一张广角图(垂直视场 ≥ 55°≈23 mm,朝向取范围内待出各镜的平均方向,位置取它们机位的质心);
      **分镜直接引用母图整图作背景参考,不按本镜焦距裁窄**(2026-09-14 三订,用户裁定:裁窄后画面信息太少,视频模型会自行发挥
      不存在的元素;组 prompt 的 Shot plates 段写明「广角母图,镜头画面是其中更紧的一块」)。复用条件:同场景、同光照方案、
      同一机位范围(水平距 ≤ 2 m 且 ≤ 主体距离 80%、机高差 ≤ 0.5 m、贴地只与贴地合)、本镜视锥整个落在母图画幅内(view_fits);
      不满足另出母图。旧口径(朝向 ±20°/机位 6 m/fov ±15° 容差复用 + 中心裁切、逐镜按本镜焦距重投影直出)废止:
      窄焦距直接按全景重投影出图时参考图只剩一块纹理,模型把整间屋重造(liaozhai3 SCN-0005 反例)。
  - 集索引(分镜只记指纹):directing/<ep>/shot_plates.json —— 每镜 plates[]{role:start|end, key(母图), file(母图), reuse:new|library,
      view{master_key, master_fov, fov, fraction, bearing_delta_deg, pitch_delta_deg, distance_m}(本镜在母图里的位置,只记录;
      项目画幅不是 16:9 时另有 fraction_w = 占母图宽的比例,fraction 为占高的比例), camera(本镜)}
  - 运镜分档(按 camera.json movement + 白模机位几何):静态/推拉变焦/摇俯仰 = 只出镜首一张;横移跟拍 = 位移 < 机位到主体距离的
    10% 按静态、否则镜首 + 镜尾两张;复杂轨迹 = 镜首 + 镜尾。镜尾图以镜尾白模帧为第一参考图、镜首成图为第二参考图、同 seed。
  - 出图(2026-09-10 起全景制,2026-09-14 起只出母图):先保证场景全景齐备(modules/scene_panos.py:锚点规划 → 白模深度全景 →
    图像模型出 2:1 全景,按光照方案各一张),每张母图把全景按母图机位用白模深度重投影成透视图 <key>.pano.jpg 作 [Image 1]
    (镜尾母图再加镜首母图),提示词 = 空场景声明 + 光照方案 prompt_fragment_en + 机位事实(罗盘朝向/画左画右/机高/焦距与视场/
    水平线;镜头口径按视场写,不用人物景别词)+ 「重投影图是权威,视场不外扩、不添画外天花/家具,全幅深焦清晰」+ 画内自左向右清单
    (只擦到画幅边缘一线的几何不列)+ 风格串(剔除浅景深/虚化子句);白模干净帧仍渲(<key>.whitebox.jpg,预览/核对用)但不进 refs,
    俯视图不进 refs。库条目 pano_ref 记来源锚点/方案/空洞比;非母图的旧条目(legacy:无 pano_ref 的白模帧直出、或逐镜直出)
    不再被新决策复用,--repano 可把集内 legacy 记录整体重出。图像模型不支持 2:1 全景时整条链停下(PanoUnsupported,
    CLI 退出码 2),由 Agent 上报用户换模型。母图长边 2880 且面积 ≤ 4,600,000 px(方舟 Seedream 单图上限 4,624,220),画幅固定 16:9
    (PLATE_FMT,2026-10-09,不随项目画幅;九宫格/补图/世界模型截图/手工截取同此);渠道 = 控制台默认图像模型。
  - 背景图模式(2026-09-22,项目输出设置 output.plate_mode,白模开启时显示;场景级可在场景预览页覆盖,存库 index.json#mode):
    pano(默认)= 上面的全景制;world = 用户先在场景预览页按自选锚点创建全景图、再基于它生成世界模型(World Labs Marble,
    modules/worldlabs.py),出图时在 world 里按母图机位截图 <key>.world.jpg 作 [Image 1] 二次生成(modules/worldlabs.py#render_world_views,
    无头 Chromium + Spark);场景没有 world 时整条链停下(WorldMissing,CLI 退出码 4 [world_missing]),不自动生成世界模型(计费,用户决定)。
    库条目 pano_ref.kind = pano|world 记来源;两种模式的母图同库同键,复用判定不分模式。
    grid(九宫格,2026-09-25,用户方案)= 不出全景、不用 world、不出母图:每场景每光照方案按 layout.json#views(tile 1..9)以俯视图 +
    版式模板为参考出一张 3x3 宫格 <方案>_grid9.png,按版式拆成 9 张背景图 <方案>_grid9_tN.png 入库(pano_ref.kind='grid9',grid9=True,
    不是母图、不走 find_master/单应派生),每镜按白模机位事实与九格合成机位(地标 xy→白模坐标、机高按 angle、视场按 size)打分
    (pick_grid9_tile:朝向差/30° + 水平距/5 m + 机高档差×0.5 + 俯仰差/20° + 格比镜窄罚 0.5)自动选最近的一格;本镜白模帧另渲到
    directing/<ep>/whitebox/plate_frames/ 供预览核对。宫格整图按所选图像模型的最高分辨率出(grid_max_pixels,2026-10-06),版式/拆格框随之变;
    宫格整图不进视频 refs;文件名不用退役的 grid_9views* 前缀(三处机检黑名单)。
  - 接线(shot_plate_bound,code/sync_shot_plates.py):组 prompt refs 在角色/生物 sheet 之后挂本组各镜背景图(俯视图/九宫格
    不再进 refs,残留自动剔除并重排 [Image N]),`Shot 1:` 前固定段 `Shot plates:` 逐镜写明「[Image N] = Shot k 起点/终点背景图」;
    两张图都走 refs,不走首尾帧模式(多镜组里首尾帧与参考图互斥)。
"""
from __future__ import annotations

import base64
import copy
import datetime as dt
import json
import math
import os
import re
import time
from collections import Counter
from pathlib import Path

from modules import file_lock
from modules.prompt_layout import paragraphize
from modules.whitebox import component, read, render_format

SCHEMA_LIBRARY = 'shot_plate_library.v1'
SCHEMA_EPISODE = 'shot_plates.v1'
PLATES_DIR = 'plates'
BLOCK_KEY = 'Shot plates:'
GC_KEY = 'Global constraints:'
# 母图制(2026-09-14):每个机位只出一张广角母图,分镜图按本镜朝向/俯仰/焦距从母图纯旋转单应派生(同机位下任意转向/焦距的视图
# 都是母图的精确单应,不需要深度)。窄焦距直接按全景重投影出图的反例:liaozhai3 SCN-0005 b045 40 mm 重投影只剩一面白墙,
# 模型把整间屋(屋梁/坐榻/门帘/窗)凭空重造;b000 85 mm 变成烛台特写——参考图没有结构时模型只听场景描述,越窄越失控。
MASTER_FOV_V_DEG = 55.0           # 母图垂直视场(≈23 mm 等效;16:9 下水平 ≈85°;28 mm 级重投影实测模型能守住结构,12 mm 级守不住)
MASTER_FOV_MARGIN_DEG = 4.0       # 分镜本身比母图还宽时,母图视场 = 分镜视场 + 此余量
# 同一母图能服务的机位范围(2026-09-14 二订,用户按 liaozhai3 SCN-0005 实跑裁定:0.6 m 时 20 镜出 13 张母图,朝向一致、
# 相距 1 m 内的三个机位各出一张是浪费;派生是纯旋转不补视差,但背景板只作视频参考,中等视差可接受):
MASTER_POSITION_M = 2.0           # 分镜机位离母图机位的水平距 ≤ 此值
MASTER_POSITION_RATIO = 0.8       # 且 ≤ 本镜主体距离 × 此比例(贴着主体拍的近景不能拿 2 m 外的母图凑)
MASTER_HEIGHT_M = 0.5             # 机高差 ≤ 此值即可共用(不再要求同机高档;贴地机位 <0.5 m 只与贴地合,地面透视完全不同)
# 母图尺寸:长边 MASTER_LONG_SIDE,再按 MASTER_MAX_PIXELS 面积封顶——方舟 Seedream 5.0 pro 单图硬上限 4,624,220 px
# (2026-09-14 实跑 2880×1620=4,665,600 全部被拒 "image area must be at most 4624220 pixels");16:9 下落到 2858×1608
MASTER_LONG_SIDE = 2880
MASTER_MAX_PIXELS = 4_600_000
# 背景图画幅(2026-10-09 用户定):母图(全景重投影 / 世界模型截图)、九宫格整图与格子、九宫格补图、按意见重出、手工截取一律 16:9,
# 不随项目(视频)画幅变化。本镜机位事实(视场 / 画内清单 / 视频 prompt 的机器句)仍按项目画幅算;两者画幅不同时,
# 母图 / 补图的垂直视场放宽到装得下本镜(plate_fov_v),组 prompt 写明本镜占背景图宽 / 高各几成(view.fraction / fraction_w)。
PLATE_FMT = {'aspect_ratio': '16:9', 'width': 1920, 'height': 1080}
PLATE_ASPECT = PLATE_FMT['width'] / PLATE_FMT['height']
TRACK_STATIC_RATIO = 0.10         # 横移/跟拍位移 < 机位到主体距离的 10% 按静态

COMPASS16 = ['north', 'north-north-east', 'north-east', 'east-north-east', 'east', 'east-south-east',
             'south-east', 'south-south-east', 'south', 'south-south-west', 'south-west', 'west-south-west',
             'west', 'west-north-west', 'north-west', 'north-north-west']
CARD = {'north': (0, 1), 'east': (1, 0), 'south': (0, -1), 'west': (-1, 0)}
SIZE_WORDS = {'ECU': 'extreme close-up', 'CU': 'close-up', 'MCU': 'medium close-up', 'MS': 'medium',
              'MLS': 'medium long', 'FS': 'full', 'WS': 'wide', 'EWS': 'extreme wide'}
SYNONYMS = {'canopy': 'tree', 'crown': 'tree', 'trunk': 'tree', 'apartments': 'apartment', 'buildings': 'building'}
NEGATIVE_EXTRA = ('people, person, human figure, silhouette, crowd, pedestrian, grey boxes, untextured 3D blocks, wireframe, '
                  "top-down view, bird's-eye view, map, tiled grid, split screen, collage, contact sheet")
NEGATIVE_MASTER = 'shallow depth of field, bokeh, blurred background, out of focus, vignette, fisheye, barrel distortion'   # 母图须全幅清晰可裁


# ---------------------------------------------------------------- vector helpers
def sub(a, b): return [x - y for x, y in zip(a, b)]
def dot(a, b): return sum(x * y for x, y in zip(a, b))
def cross(a, b): return [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]]
def norm(a):
    n = math.sqrt(dot(a, a)) or 1e-9
    return [x / n for x in a]


def angle_diff(a, b):
    return abs((a - b + 180) % 360 - 180)


# ---------------------------------------------------------------- orientation / compass
def orientation_axes(layout):
    """布局图方位 → 白模 +x/+z 轴的罗盘向量(E,N)与四边说明文字。缺省 上北下南左西右东。"""
    o = layout.get('orientation') or {}
    def word(key, default):
        text = str(o.get(key) or '').strip().lower()
        for w in CARD:
            if text.startswith(w):
                return w
        return default
    right, bottom = word('right_of_map', 'east'), word('bottom_of_map', 'south')
    texts = {word(k, d): str(o.get(k) or '') for k, d in
             (('top_of_map', 'north'), ('bottom_of_map', 'south'), ('left_of_map', 'west'), ('right_of_map', 'east'))}
    return CARD[right], CARD[bottom], texts


def bearing_deg(dx, dz, ex, ez):
    e = dx*ex[0] + dz*ez[0]; n = dx*ex[1] + dz*ez[1]
    return (math.degrees(math.atan2(e, n)) + 360) % 360


def compass(deg): return COMPASS16[int((deg + 11.25) // 22.5) % 16]
def cardinal(deg): return ['north', 'east', 'south', 'west'][int((deg + 45) // 90) % 4]


def strip_compass(text):
    for sep in (' — ', ' - ', '—', ':'):
        if sep in text:
            return text.split(sep, 1)[1].strip()
    return text.strip()


def height_class(h):
    """机高档:0 贴地(<0.5m)、1 低机位(<1.2m)、2 人眼(<2.0m)、3 高机位。"""
    return 0 if h < .5 else 1 if h < 1.2 else 2 if h < 2.0 else 3


def lens_word(fov_h_deg: float) -> str:
    """按水平视场写镜头口径(不再用人物景别词:空场景图里「wide framing」会被读成广角整屋)。"""
    return ('wide-angle view' if fov_h_deg >= 75 else 'moderately wide view' if fov_h_deg >= 58 else
            'normal-lens view' if fov_h_deg >= 40 else 'long-lens view with a narrow field of view')


def strip_dof(style: str) -> str:
    """风格串里的浅景深/虚化子句对母图有害(母图要全画幅清晰以便裁窄镜),按分号/逗号剔除含 depth of field / bokeh 的子句。"""
    parts = re.split(r'(;)', style or '')
    keep = [p for p in parts if not re.search(r'depth of field|bokeh', p, re.I)]
    out = ''.join(keep)
    out = re.sub(r';\s*;', ';', out).strip(' ;')
    return out


# 空场景图(背景图/母图/场景视角图)里的人物用语。实证 fengshen3 SCN-0110 仰拍天空母图:参考图几乎全空时,
# 风格串的「hair solved strand by strand / hemp and leather / rimming the subject」与并进正文的人脸负面词
# (方舟等渠道没有独立负面通道,negative 以「避免出现:…」拼进 prompt)一起把一个白须老人画了出来。
_PLATE_STYLE_PERSON_RE = re.compile(
    r'\b(subject|character|figure|portrait|hair|skin|face|facial|eyes?|costume|garment|fabric|embroider\w*|'
    r'hemp|silk|gauze|leather)\b', re.I)
_PLATE_NEG_PERSON_RE = re.compile(
    r'\b(face|facial|skin|eyes?|iris|pupils?|sclera|hair|beard|wrinkles?|age spots?|elderly|old (man|woman)|baby|toddler|'
    r'child|cheeks?|nose|limbs?|organs?|anatomy|character|protagonist|figure|creature|selfie|id photo|passport photo|'
    r'paparazzi|bustier|swimwear|lingerie|clothing|chibi|proportions|super deformed|'
    r'scale reference|foreground)\b', re.I)   # 末两项:「须有前景/比例参照物」类条目对空场景图等于要求补一个主体


def plate_style(style: str) -> str:
    """空场景图用的风格串:按逗号分句剔除描述人物(主体/发丝/皮肤/服装面料)的子句,分号分组保留。"""
    groups = []
    # 方舟文本预检:下面剔除人物子句后,「shadows never crushed to black」与「four to six layers of depth」变成直接相邻,
    # 相邻即 InputTextSensitiveContentDetected(2026-09-21 fengshen3 SCN-0110 探针二分实证,单句均过;
    # 原串两句间隔着一条 subject 子句时一直过审,故不必改 bible/style.json),空场景图路径改写为同义句
    style = (style or '').replace('shadows never crushed to black', 'shadow areas always keep visible detail and colour')
    for grp in re.split(r'[;;]', style):
        keep = [c.strip() for c in re.split(r'[,,]', grp) if c.strip() and not _PLATE_STYLE_PERSON_RE.search(c)]
        if keep:
            groups.append(', '.join(keep))
    return '; '.join(groups)


def plate_negative(negative: str) -> str:
    """空场景图用的风格负面词:剔除人脸/人物/服装类条目,只留场景、画风与构图类。"""
    return ', '.join(c.strip() for c in re.split(r'[,,]', negative or '') if c.strip() and not _PLATE_NEG_PERSON_RE.search(c))


# ---------------------------------------------------------------- camera facts / projection
def camera_facts(key, fmt, ex, ez, texts):
    pos, tgt, fov = key['position'], key['target'], key['fov']
    d = sub(tgt, pos); horiz = math.hypot(d[0], d[2]) or 1e-6
    b = bearing_deg(d[0], d[2], ex, ez)
    pitch = math.degrees(math.atan2(d[1], horiz))
    aspect = fmt['width'] / fmt['height']
    hfov = 2*math.degrees(math.atan(math.tan(math.radians(fov/2))*aspect))
    mm = 24 / (2*math.tan(math.radians(fov/2)))
    h = pos[1]
    height_word = ('lens almost on the ground, ground-level view' if h < .5 else
                   'low angle below eye level' if h < 1.2 else
                   'eye level' if h < 2.0 else 'raised high vantage point')
    tilt_word = ('level horizon, no tilt' if abs(pitch) < 3 else
                 f'tilted {"down" if pitch < 0 else "up"} about {abs(round(pitch))} degrees')
    f = norm(d); r = norm(cross(f, [0, 1, 0])); u = cross(r, f)
    fh = norm([f[0], 0, f[2]]); far = [pos[0]+fh[0]*1000, pos[1], pos[2]+fh[2]*1000]
    dd = sub(far, pos); z = dot(dd, f); ndc_y = dot(dd, u)/(z*math.tan(math.radians(fov/2))) if z > 0 else 0
    return {'position': [round(x, 3) for x in pos], 'target': [round(x, 3) for x in tgt], 'fov_v_deg': round(fov, 2),
            'fov_h_deg': round(hfov, 1), 'lens_mm_equiv': round(mm, 1), 'height_m': round(h, 2), 'height_class': height_class(h),
            'pitch_deg': round(pitch, 1), 'bearing_deg': round(b, 1), 'facing': compass(b), 'facing_cardinal': cardinal(b),
            'frame_left': compass((b-90) % 360), 'frame_right': compass((b+90) % 360), 'behind': compass((b+180) % 360),
            'facing_desc': strip_compass(texts.get(cardinal(b), '')),
            'behind_desc': strip_compass(texts.get(cardinal((b+180) % 360), '')),
            'left_desc': strip_compass(texts.get(cardinal((b-90) % 360), '')),
            'right_desc': strip_compass(texts.get(cardinal((b+90) % 360), '')),
            'height_word': height_word, 'tilt_word': tilt_word,
            'horizon_pct_from_top': round(max(0, min(100, (1-ndc_y)/2*100))),
            'subject_distance_m': round(math.dist(pos, tgt), 2)}


def projector(key, fmt):
    pos, tgt = key['position'], key['target']
    f = norm(sub(tgt, pos)); r = norm(cross(f, [0, 1, 0])); u = cross(r, f)
    tv = math.tan(math.radians(key['fov']/2)); th = tv*fmt['width']/fmt['height']
    def project(p):
        d = sub(p, pos); z = dot(d, f)
        if z <= .05:
            return None
        return dot(d, r)/(z*th), dot(d, u)/(z*tv), z
    return project


def box_samples(obj):
    sx, sy, sz = obj['size_m']; cx, cy, cz = obj['position']; yaw = obj.get('yaw', 0) or 0
    c, s = math.cos(yaw), math.sin(yaw); pts = []
    nx, nz = (max(2, min(41, math.ceil(v/.5)+1)) for v in (sx, sz))
    for i in range(nx):
        for j in range(nz):
            ox, oz = (i/(nx-1)-.5)*sx, (j/(nz-1)-.5)*sz
            wx, wz = cx + ox*c + oz*s, cz - ox*s + oz*c
            for k in (0, .5, 1):
                pts.append([wx, cy - sy/2 + sy*k, wz])
    return pts


# 部件后缀(2026-09-26 alices2 反例:glass_table_top + glass_table_leg_1..3 被数成「the glass table (4 of them)」,补图画出四张桌子)
_PART_SUFFIX = re.compile(r'_(?:top|legs?|seat|back|arms?|base|frame|panel|rail|shelf|drawer|lid|cushion)(?:_\d+)?$')


def copy_count(objects) -> int:
    """同基名对象里「整件」的数量:部件(_top/_leg_1/_seat…)归到它的整件只算一件;chair_1/chair_2 这类编号副本各算一件。"""
    return len({_PART_SUFFIX.sub('', o) if _PART_SUFFIX.search(o) else o for o in objects})


def base_name(obj_id):
    name = re.sub(r'\d+$', '', obj_id).strip('_')
    name = re.sub(r'_(?:[a-z]|left|right|north|south|east|west|arm|top)$', '', name)
    return SYNONYMS.get(name, name)


def resolve_landmark(base, landmarks):
    if base in landmarks:
        return base
    for lid in landmarks:
        for tok in lid.split('_'):
            if len(tok) >= 3 and len(base) >= 3 and (tok.startswith(base) or base.startswith(tok)):
                return lid
    return None


def x_word(xmin, xmax, xmean):
    if xmin < -.8 and xmax > .8:
        return 'spanning the full width of the frame'
    if xmin < -.8 and xmax > .2:
        return 'from the left edge across to the centre-right'
    if xmax > .8 and xmin < -.2:
        return 'from the centre-left across to the right edge'
    x = xmean
    return ('at the far left edge' if x < -.66 else 'on the left' if x < -.2 else 'in the centre'
            if x <= .2 else 'on the right' if x <= .66 else 'at the far right edge')


def y_word(ymin, ymax):
    """竖向占幅:ndc_y → 自顶向下百分比,如 'filling the frame vertically from the top edge down to 65% of the height'。"""
    top = round((1 - ymax) / 2 * 100); bottom = round((1 - ymin) / 2 * 100)
    a = 'the top edge' if top <= 3 else f'{top}% of the height'
    b = 'the bottom edge' if bottom >= 97 else f'{bottom}% of the height'
    return f'filling the frame vertically from {a} down to {b}'


def dist_word(z):
    return 'in the near foreground' if z < 4 else 'in the middle distance' if z < 20 else 'far in the distance'


def inventory(scene, layout, key, fmt):
    """画内自左向右清单:白模几何按基名/地标归并 + 未被几何覆盖的布局点地标。"""
    project = projector(key, fmt)
    landmarks = {lm['id']: lm for lm in layout.get('landmarks', []) if 'xy' in lm}
    names = {lid: lm.get('name_en') or lm.get('name') or lid for lid, lm in landmarks.items()}
    dims = scene['dimensions_m']
    merged = {}
    for obj in scene.get('objects', []):
        hits = [p for p in (project(p) for p in box_samples(obj)) if p and abs(p[0]) <= 1.0 and abs(p[1]) <= 1.0]
        if not hits or min(h[0] for h in hits) >= .98 or max(h[0] for h in hits) <= -.98:
            continue   # 只擦到画幅最边缘一线的几何不算在画内(写进清单会诱导模型把画外家具拉进画面)
        b = base_name(obj['id']); lid = resolve_landmark(b, landmarks)
        entry = merged.setdefault(lid or b, {'id': lid or b, 'name': names.get(lid, b.replace('_', ' ')), 'landmark': lid,
                                             'objects': [], 'xs': [], 'xmin': 1, 'xmax': -1, 'ymin': 1, 'ymax': -1, 'z': 1e9})
        xs = [h[0] for h in hits]; ys = [h[1] for h in hits]
        entry['objects'].append(obj['id']); entry['xs'].extend(xs)
        entry['xmin'] = min(entry['xmin'], max(-1, min(xs))); entry['xmax'] = max(entry['xmax'], min(1, max(xs)))
        entry['ymin'] = min(entry['ymin'], max(-1, min(ys))); entry['ymax'] = max(entry['ymax'], min(1, max(ys)))
        entry['z'] = min(entry['z'], min(h[2] for h in hits))
    items = []
    view = norm([key['target'][0]-key['position'][0], 0, key['target'][2]-key['position'][2]])
    axis_of = {}
    for obj in scene.get('objects', []):
        sx, _, sz = obj['size_m']
        if max(sx, sz) >= 8 and max(sx, sz) >= 3*min(sx, sz):      # 细长地面物(马路/人行道/绿化带/围墙)
            yaw = obj.get('yaw', 0) or 0
            ax = [math.cos(yaw), 0, -math.sin(yaw)] if sx >= sz else [math.sin(yaw), 0, math.cos(yaw)]
            axis_of[obj['id']] = abs(math.degrees(math.acos(max(-1, min(1, abs(dot(ax, view)))))))
    for entry in merged.values():
        entry['x'] = sum(entry['xs'])/len(entry['xs']); entry['z'] = round(entry['z'], 1); entry.pop('xs')
        angles = [axis_of[o] for o in entry['objects'] if o in axis_of]
        if angles:
            a = min(angles)
            entry['orientation'] = ('crosses the frame from side to side, seen broadside — it does not recede into the distance' if a > 60
                                    else 'runs away from the camera into the depth of the frame' if a < 30
                                    else 'runs diagonally across the frame')
        items.append(entry)
    covered = {it['landmark'] for it in items if it['landmark']}
    for lid, lm in landmarks.items():
        if lid in covered or lm.get('kind') == 'space':
            continue
        p = project([(lm['xy'][0]-.5)*dims[0], 1.0, (lm['xy'][1]-.5)*dims[2]])
        if not p or abs(p[0]) > 1.05:
            continue
        items.append({'id': lid, 'name': names[lid], 'landmark': lid, 'objects': [], 'x': p[0], 'xmin': p[0], 'xmax': p[0],
                      'ymin': p[1], 'ymax': p[1], 'z': round(p[2], 1), 'direction': lm.get('kind') == 'direction'})
    items.sort(key=lambda it: it['x'])
    in_frame_ids = {it['landmark'] for it in items if it['landmark']}
    out_of_frame = []
    for lid, lm in landmarks.items():
        if lid in in_frame_ids or lm.get('kind') in ('space', 'direction', 'ground', 'path', 'vegetation', 'boundary'):
            continue   # 只列点状地标(门/建筑/灯杆/道具);面状的绿化带/围墙靠几何清单判断,避免与画内清单自相矛盾
        p = project([(lm['xy'][0]-.5)*dims[0], 1.0, (lm['xy'][1]-.5)*dims[2]])
        if not p or abs(p[0]) > 1.05:
            out_of_frame.append(names[lid])
    phrases = []
    for it in items:
        if it.get('direction'):
            if abs(it['x']) > .6:
                continue   # 视轴不沿马路时,路端地标只会落在画幅边缘,写成「路向远处延伸」反而诱导画出纵深马路
            phrases.append(f"the road runs away into the distance toward {it['name']} {x_word(it['xmin'], it['xmax'], it['x'])}")
        else:
            count = copy_count(it['objects'])
            plural = f" ({count} of them)" if count > 1 else ''
            phrases.append(f"{it['name']}{plural} {x_word(it['xmin'], it['xmax'], it['x'])}, {dist_word(it['z'])} (nearest {it['z']} m)"
                           + (f", {it['orientation']}" if it.get('orientation') else '')
                           + (f", {y_word(it['ymin'], it['ymax'])}" if it.get('objects') else ''))
    return items, phrases, out_of_frame


def standing_on(scene, layout, key):
    px, pz = key['position'][0], key['position'][2]
    names = {lm['id']: lm.get('name_en') or lm.get('name') or lm['id'] for lm in layout.get('landmarks', [])}
    best = None
    for obj in scene.get('objects', []):
        sx, _, sz = obj['size_m']; cx, _, cz = obj['position']; yaw = obj.get('yaw', 0) or 0
        c, s = math.cos(-yaw), math.sin(-yaw); dx, dz = px-cx, pz-cz
        lx, lz = dx*c + dz*s, -dx*s + dz*c
        if abs(lx) <= sx/2 and abs(lz) <= sz/2 and (best is None or sx*sz < best[1]):
            best = (names.get(obj['id'], obj['id'].replace('_', ' ')), sx*sz)
    if best:
        return f"on {best[0]}"
    dims = scene['dimensions_m']; near = None
    for lm in layout.get('landmarks', []):
        if 'xy' not in lm or lm.get('kind') in ('direction', 'space'):
            continue
        d = math.hypot((lm['xy'][0]-.5)*dims[0]-px, (lm['xy'][1]-.5)*dims[2]-pz)
        if near is None or d < near[1]:
            near = (names[lm['id']], d)
    return f"about {round(near[1], 1)} m from {near[0]}" if near else 'inside the location'


def sun_relative(sun_compass, cam_bearing):
    if sun_compass.lower() not in COMPASS16:
        raise ValueError(f'sun 须为 16 向罗盘词之一,如 west / north-west;收到 {sun_compass!r}')
    delta = (COMPASS16.index(sun_compass.lower())*22.5 - cam_bearing + 360) % 360
    where = ('ahead of the camera, the picture is shot into the low sun' if delta < 45 or delta >= 315 else
             'off to the right of frame' if delta < 135 else 'behind the camera' if delta < 225 else 'off to the left of frame')
    shadows = ('toward the camera' if delta < 45 or delta >= 315 else 'toward frame left' if delta < 135 else
               'away from the camera into the depth of the frame' if delta < 225 else 'toward frame right')
    return {'compass': sun_compass.lower(), 'relative': where, 'shadows': shadows}


# ---------------------------------------------------------------- movement tiers
def movement_category(movement: str, a: dict, b: dict) -> str:
    """static | push_pull | pan_tilt | track | complex;命名优先,未知命名按白模机位几何判。"""
    m = (movement or 'static').lower()
    if any(k in m for k in ('push', 'pull', 'dolly', 'zoom')):
        return 'push_pull'
    if any(k in m for k in ('pan', 'tilt')):
        return 'pan_tilt'
    if any(k in m for k in ('track', 'truck', 'follow', 'lateral', 'slide')):
        return 'track'
    if m in ('static', 'fixed', 'locked', 'none') or 'handheld' in m or 'micro' in m:
        return 'static'
    if any(k in m for k in ('crane', 'orbit', 'rise', 'arc', 'boom', 'jib')):
        return 'complex'
    disp = math.dist(a['position'], b['position'])
    da, db = sub(a['target'], a['position']), sub(b['target'], b['position'])
    turn = angle_diff(math.degrees(math.atan2(da[0], da[2])), math.degrees(math.atan2(db[0], db[2])))
    if disp < .05 and turn < 1 and abs(a['fov']-b['fov']) < .5:
        return 'static'
    if disp < .05:
        return 'pan_tilt'
    return 'complex'


def plate_roles(cam: dict) -> dict:
    """本镜要出几张背景图:{'category', 'roles': ['start'] | ['start','end'], 'reason'}。"""
    kf = cam['keyframes']; a, b = kf[0], kf[-1]
    cat = movement_category(cam.get('movement'), a, b)
    disp = math.dist(a['position'], b['position'])
    subject = math.dist(a['position'], a['target']) or 1e-6
    if cat in ('static', 'push_pull', 'pan_tilt'):
        return {'category': cat, 'roles': ['start'], 'displacement_m': round(disp, 2),
                'reason': {'static': '固定机位', 'push_pull': '推拉/变焦同一视轴,起止共用镜首图',
                           'pan_tilt': '摇/俯仰机位不动,起止共用镜首图'}[cat]}
    if cat == 'track':
        if disp < TRACK_STATIC_RATIO * subject:
            return {'category': cat, 'roles': ['start'], 'displacement_m': round(disp, 2),
                    'reason': f'横移/跟拍位移 {disp:.2f} m < 机位到主体距离 {subject:.1f} m 的 {int(TRACK_STATIC_RATIO*100)}%,按静态处理'}
        return {'category': cat, 'roles': ['start', 'end'], 'displacement_m': round(disp, 2),
                'reason': f'横移/跟拍位移 {disp:.2f} m ≥ 机位到主体距离 {subject:.1f} m 的 {int(TRACK_STATIC_RATIO*100)}%,出镜首 + 镜尾'}
    if disp < .05 and math.dist(a['target'], b['target']) < .05 and abs(a['fov']-b['fov']) < .5:
        return {'category': cat, 'roles': ['start'], 'displacement_m': round(disp, 2), 'reason': '复杂轨迹但起止机位一致'}
    return {'category': cat, 'roles': ['start', 'end'], 'displacement_m': round(disp, 2), 'reason': '复杂轨迹,出镜首 + 镜尾'}


# ---------------------------------------------------------------- library
def library_dir(base: Path, sid: str) -> Path:
    return base/'assets/concepts/scenes'/component(sid)/PLATES_DIR


def load_library(base: Path, sid: str) -> dict:
    lib = read(library_dir(base, sid)/'index.json', None)
    if not isinstance(lib, dict) or lib.get('schema_version') != SCHEMA_LIBRARY:
        lib = {'schema_version': SCHEMA_LIBRARY, 'scene_id': sid, 'plates': []}
    lib['plates'] = [p for p in lib.get('plates', []) if isinstance(p, dict) and p.get('key')]
    return lib


def save_library(base: Path, sid: str, lib: dict):
    d = library_dir(base, sid); d.mkdir(parents=True, exist_ok=True)
    tmp = d/'index.json.tmp'
    tmp.write_text(json.dumps(lib, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    os.replace(tmp, d/'index.json')


def upsert_library_entry(base: Path, sid: str, entry: dict, lib: dict | None = None) -> dict:
    """出图后入库:保存前重读磁盘上的库,只替换/追加这一条再写回。出图要几十秒到几分钟,期间别的进程(九宫格/补图/修改)
    可能已写过库;拿出图前读的旧库整份写回会把它们覆盖掉(2026-10-08 jidi 九宫格 9 格两次丢失)。
    传 lib 时同步更新这份内存副本,供本次运行后续查库。"""
    d = library_dir(base, sid); d.mkdir(parents=True, exist_ok=True)
    with file_lock.locked(d/'index.json.lock'):
        fresh = load_library(base, sid)
        fresh['plates'] = [e for e in fresh['plates'] if e.get('key') != entry['key']] + [entry]
        save_library(base, sid, fresh)
    if lib is not None:
        lib['plates'] = [e for e in lib['plates'] if e.get('key') != entry['key']] + [entry]
    return fresh


def plate_key(scheme: str, facts: dict) -> str:
    """母图库键:<方案>_b<朝向°>_h<机高档>_x<机位x>_z<机位z>_w<母图视场°>(w = wide master;2026-09-14 前逐镜直出的键用 _f<fov>)。"""
    scheme = re.sub(r'[^A-Za-z0-9_-]+', '-', scheme or 'nolight')
    p = facts['position']
    return f"{scheme}_b{int(round(facts['bearing_deg'])):03d}_h{facts['height_class']}_x{int(round(p[0]))}_z{int(round(p[2]))}_w{int(round(facts['fov_v_deg']))}"


def is_master(entry: dict) -> bool:
    return bool(entry.get('master'))


def is_legacy(entry: dict) -> bool:
    """不再被新决策复用的库条目:2026-09-10 前白模帧直出(无 pano_ref)、2026-09-14 前逐镜按全景重投影直出(非母图)。
    已落在集索引里的镜仍照旧引用(fresh),--repano 才整体按母图制重出。"""
    return not entry.get('pending') and not (entry.get('pano_ref') and (is_master(entry) or entry.get('grid9') or entry.get('grid9_fallback')
                                                                          or entry.get('revised') or entry.get('copy')))


# ---------------------------------------------------------------- 背景图模式(2026-09-22):全景图 | 世界模型 | 九宫格自动补图 | 九宫格手动补图
# grid = 九宫格自动补图(默认):选不到合适格子的镜自动按本镜机位单独出一张补图(计费);
# grid_manual = 九宫格手动补图(2026-10-04):选不到合适格子的镜不自动出图,等用户在场景预览页的全景 360° 视窗 / 世界模型视窗用
#   「💾 背景图」手工截取(库条目 manual=True);重跑时库里有合适的手工截图就自动选用,仍没有的镜在索引里记 view.manual_needed、
#   CLI 退出码 5 [manual_plate_needed]、--status 报 manual_needed。
PLATE_MODES = ('pano', 'world', 'grid', 'grid_manual')   # 项目输出设置 output.plate_mode(白模开启时显示;默认 grid;pano/world 界面隐藏)
SCENE_PLATE_MODES = ('inherit',) + PLATE_MODES            # 场景级覆盖:库 assets/concepts/scenes/<sid>/plates/index.json#mode(默认 inherit)
GRID_PLATE_MODES = ('grid', 'grid_manual')
DEFAULT_PLATE_MODE = 'grid'   # 2026-09-26 用户拍板:默认九宫格(含自动补图);pano/world 后端仍支持,界面隐藏


class WorldMissing(RuntimeError):
    """世界模型模式下场景还没有 world:整条链停下,由用户在场景预览页创建全景图 → 生成世界模型(计费)后重跑;不自动生成。"""

    def __init__(self, scenes: list):
        self.scenes = list(scenes)
        super().__init__('以下场景的背景图模式为「世界模型」但尚未生成世界模型:' + ', '.join(self.scenes)
                         + ';请在场景预览页该场景的「🌍 世界模型」板块选择全景来源生成世界模型(或把该场景/项目改回「全景图」模式)后重跑')


def project_plate_mode(base: Path) -> str:
    st = read(base / 'settings.json', {}) or {}
    m = str(((st.get('output') or {}).get('plate_mode')) or DEFAULT_PLATE_MODE).strip().lower()
    return m if m in PLATE_MODES else DEFAULT_PLATE_MODE


def scene_plate_mode(base: Path, sid: str) -> str:
    """场景级原始设置(inherit|pano|world|grid|grid_manual),存库 index.json#mode;没有库文件 = inherit。"""
    lib = read(library_dir(base, sid) / 'index.json', None)
    m = str((lib or {}).get('mode') or 'inherit').strip().lower() if isinstance(lib, dict) else 'inherit'
    return m if m in SCENE_PLATE_MODES else 'inherit'


def effective_plate_mode(base: Path, sid: str) -> str:
    m = scene_plate_mode(base, sid)
    return m if m in PLATE_MODES else project_plate_mode(base)


def set_scene_plate_mode(base: Path, sid: str, mode: str):
    if mode not in SCENE_PLATE_MODES:
        raise ValueError(f'mode must be one of {SCENE_PLATE_MODES}')
    lib = load_library(base, sid)
    if mode == 'inherit':
        lib.pop('mode', None)
    else:
        lib['mode'] = mode
    save_library(base, sid, lib)


# ---------------------------------------------------------------- 九宫格模式(2026-09-25,用户方案;2026-10-04 默认改为中心点九宫格)
# 出图方式 layout_kind:
#   center(默认,2026-10-04 用户拍板,alices ep01 SCN-long-hall 实测可直接用的镜 22 → 51 / 67):九格共用一个站位(像全景锚点那样原地转头),
#     站位 = 本集该场景该方案各镜机位的水平中位点,机高 = 机高中位数夹在 0.9–1.6 m,第 1–8 格每 45° 一格平视,第 9 格 = 仰拍镜最集中的
#     方向 + 仰角中位数(没有仰拍镜时朝机位最多的方向再出一格平视);参考图 = 标点俯视图(红点 + 八向箭头)+ 版式模板。见下方「中心点九宫格」。
#   views(原方案,--grid-layout views 备用):按 layout.json#views 的 9 个语义机位,见 grid9_views / build_grid9_prompt。
# 库里已有该方案的九格(不论哪种方式出的)且文件齐全时直接复用,不重出。
# ① 每场景每光照方案以俯视图为参考出一张 3x3 宫格;
# ② 按版式拆成 9 张背景图入库(pano_ref.kind='grid9',不是母图:不走 find_master/单应派生);
# ③ 每镜按白模机位事实与九格的合成机位(地标 xy → 白模坐标,机高按 angle、视场按 size)打分,自动选最近的一格作本镜背景图。
# 评审时提过的替代方案(格位取本集母图机位 + 白模联系表作参考)实测跨宫格不一致、空白模帧时格子雷同,用户拍板回到本方案。
# 宫格文件名 <方案>_grid9.png(不用退役的 grid_9views* 前缀:layout_map_bound / sync_shot_plates / scene_plates 三处机检对该前缀黑名单)。
GRID_GUTTER_PX = 24               # 格间白线像素(整图面积 = GRID_MAX_PIXELS 时;面积上限变了按边长比例同步放缩,见 grid_geometry)
# 宫格整图面积上限的默认值(方舟 Seedream 5.0 Pro 单图硬上限 4,624,220)。2026-10-06 用户指令:宫格整图按所选图像模型的最高分辨率出
# (grid_max_pixels:genmedia.image_max_pixels 给得出上限的模型用它的上限,如 Seedream 5.0 / 5.0 Lite / 4.5 / 4.0 = 4096x4096;
# 给不出的渠道/模型仍用这个默认值)。版式、白线、拆格框、单格存盘尺寸全部从同一份 geom 推,尺寸变了后面跟着变。
GRID_MAX_PIXELS = MASTER_MAX_PIXELS
GRID_INSET = 0.015                # 拆格时四边各内缩的比例(防白线渗入)
GRID_ASPECT_TOLERANCE = 0.03      # 模型返回尺寸与宫格版式宽高比偏差超此值视为未按版式出图
GRID_TILE_JPEG_QUALITY = 92       # 拆格另存的 JPEG 质量(文件名仍 .png,与库图约定一致)
GRID9_HEIGHT = {'low': 0.4, 'eye': 1.6, 'high_oblique': 5.0}        # 格机位机高(m),high_oblique 再按俯角 30° 抬高
GRID9_TARGET_HEIGHT = {'low': 0.6, 'eye': 1.4, 'high_oblique': 0.5}
GRID9_FOV = {'wide': 55.0, 'medium': 40.0, 'close': 28.0, 'detail': 20.0}   # 格垂直视场(°)按景别
GRID9_SIZE_WORDS = {'wide': 'wide establishing view', 'medium': 'medium shot', 'close': 'close shot', 'detail': 'detail close-up'}
GRID9_ANGLE_WORDS = {'low': 'lens close to the ground, low angle', 'eye': 'eye-level camera', 'high_oblique': 'raised camera looking down at about 30 degrees, walls and skyline still visible'}
NEGATIVE_GRID = ('people, person, human figure, silhouette, crowd, pedestrian, grey boxes, untextured 3D blocks, wireframe, '
                 "top-down view, bird's-eye view, plan view, map, text, letters, numbers, labels, watermark, merged tiles, uneven gutters, "
                 'tiles bleeding into each other')
_ROW_WORDS = {1: [''], 2: ['top', 'bottom'], 3: ['top', 'middle', 'bottom']}
_COL_WORDS = {1: [''], 2: ['left', 'right'], 3: ['left', 'centre', 'right']}


class Grid9LayoutError(RuntimeError):
    """九宫格模式要求场景 layout.json 有 tile 1..9 的 views 且 camera_from/looking_at 都是地标 id。"""


def grid_layout(n: int) -> tuple[int, int]:
    """格数 → (列数, 行数):1→1x1、2→2x1、3–4→2x2、5–6→3x2、7–9→3x3。"""
    n = max(1, min(9, int(n)))
    return (1, 1) if n <= 1 else (2, 1) if n == 2 else (2, 2) if n <= 4 else (3, 2) if n <= 6 else (3, 3)


def grid_max_pixels(cfg: dict | None) -> int:
    """宫格整图面积上限 = 所选图像模型的单图像素上限;cfg 为空或该渠道/模型上限未知时用 GRID_MAX_PIXELS。"""
    if not cfg:
        return GRID_MAX_PIXELS
    from modules.genmedia import image_max_pixels
    return image_max_pixels(cfg) or GRID_MAX_PIXELS


def grid_geometry(n: int, fmt: dict, max_pixels: int = GRID_MAX_PIXELS, gutter: int | None = None) -> dict:
    """宫格版式:格子按 fmt 画幅(出图一律传 PLATE_FMT = 16:9),整图面积 ≤ max_pixels(偶数边)。返回 cols/rows/tile_w/tile_h/gutter/width/height/slots。
    gutter 不传时按整图边长比例取(GRID_GUTTER_PX 对应 GRID_MAX_PIXELS,偶数):整图放大后白线占画面的比例不变。"""
    cols, rows = grid_layout(n)
    if gutter is None:
        gutter = max(2, int(round(GRID_GUTTER_PX * math.sqrt(max_pixels / GRID_MAX_PIXELS) / 2)) * 2)
    aspect = fmt['width'] / fmt['height']
    tw = int(math.sqrt(max_pixels * aspect / (cols * rows))) // 2 * 2
    while tw > 16:
        th = int(tw / aspect) // 2 * 2
        width, height = cols * tw + (cols + 1) * gutter, rows * th + (rows + 1) * gutter
        if width * height <= max_pixels:
            break
        tw -= 2
    return {'cols': cols, 'rows': rows, 'tile_w': tw, 'tile_h': th, 'gutter': gutter, 'width': width, 'height': height,
            'slots': cols * rows, 'inset': GRID_INSET}


def grid_tile_box(geom: dict, i: int) -> tuple[int, int, int, int]:
    """第 i 格(0 起,行优先)在宫格整图上的像素框 (x0, y0, x1, y1)。"""
    c, r = i % geom['cols'], i // geom['cols']
    x0 = geom['gutter'] + c * (geom['tile_w'] + geom['gutter'])
    y0 = geom['gutter'] + r * (geom['tile_h'] + geom['gutter'])
    return x0, y0, x0 + geom['tile_w'], y0 + geom['tile_h']


def grid_tile_word(geom: dict, i: int) -> str:
    """格位英文名:top-left / centre / bottom-right …(单行只写列名,单列只写行名)。"""
    c, r = i % geom['cols'], i // geom['cols']
    rw, cw = _ROW_WORDS[geom['rows']][r], _COL_WORDS[geom['cols']][c]
    if rw and cw:
        return 'centre' if rw == 'middle' and cw == 'centre' else f'{rw}-{cw}'
    return rw or cw or 'single'


def compose_grid_sheet(frames: list, geom: dict, output: Path) -> Path:
    """按版式拼联系表(白底白线;缺图/空格位留浅灰)。frames 为空即纯版式模板,作宫格出图的版式锚参考图。"""
    from PIL import Image
    sheet = Image.new('RGB', (geom['width'], geom['height']), (255, 255, 255))
    for i in range(geom['slots']):
        box = grid_tile_box(geom, i)
        src = frames[i] if i < len(frames) else None
        if src and Path(src).is_file():
            sheet.paste(Image.open(src).convert('RGB').resize((geom['tile_w'], geom['tile_h']), Image.LANCZOS), box[:2])
        else:
            sheet.paste((235, 235, 235), box)
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    sheet.save(output, quality=92)
    return Path(output)


def grid_tile_size(geom: dict, fmt: dict) -> tuple[int, int]:
    """拆格后单格的存盘尺寸:分镜图规格 plate_size(长边 1920);格子去掉内缩后的原生像素比它大时按原生存(fmt 画幅、偶数边),不往下缩。"""
    pw, ph = plate_size(fmt)
    keep = 1 - 2 * geom.get('inset', GRID_INSET)
    scale = min(geom['tile_w'] * keep / pw, geom['tile_h'] * keep / ph)
    return (pw, ph) if scale <= 1 else (int(pw * scale / 2) * 2, int(ph * scale / 2) * 2)


def split_grid_sheet(sheet: Path, geom: dict, outputs: list, size: tuple[int, int]) -> list[dict]:
    """按版式把模型出的宫格拆成各格(四边内缩 inset 去白线),缩放到 size 另存。模型返回尺寸不同时按比例换算格框;
    宽高比偏差超 GRID_ASPECT_TOLERANCE 抛 ValueError(视为未按版式出图,整张作废)。"""
    from PIL import Image
    im = Image.open(sheet).convert('RGB')
    want = geom['width'] / geom['height']
    if abs(im.width / im.height - want) > GRID_ASPECT_TOLERANCE * want:
        raise ValueError(f'宫格返回 {im.width}x{im.height},宽高比与版式 {geom["width"]}x{geom["height"]} 不符,无法按格拆分')
    sx, sy = im.width / geom['width'], im.height / geom['height']
    inset = geom.get('inset', GRID_INSET)
    results = []
    for i, out in enumerate(outputs):
        x0, y0, x1, y1 = grid_tile_box(geom, i)
        dx, dy = (x1 - x0) * inset, (y1 - y0) * inset
        box = (round((x0 + dx) * sx), round((y0 + dy) * sy), round((x1 - dx) * sx), round((y1 - dy) * sy))
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        # 与模型直出的库图同一约定:文件名 .png、内容 JPEG(2026-09-26 用户订正;PIL 按扩展名存 PNG 单格 1.8 MB,九格 16 MB)
        im.crop(box).resize(size, Image.LANCZOS).save(out, format='JPEG', quality=GRID_TILE_JPEG_QUALITY)
        results.append({'tile': i, 'box': list(box), 'native': [box[2] - box[0], box[3] - box[1]]})
    return results


def _landmark_xyz(lm: dict, dims, y: float) -> list:
    """布局图归一化 xy → 白模坐标(与 inventory() 同一映射:x 向右、y 向下 → +x / +z)。"""
    return [(lm['xy'][0] - .5) * dims[0], y, (lm['xy'][1] - .5) * dims[2]]


def _plan_pos_word(xy) -> str:
    col = 'left' if xy[0] < 1/3 else 'centre' if xy[0] <= 2/3 else 'right'
    row = 'top' if xy[1] < 1/3 else 'middle' if xy[1] <= 2/3 else 'bottom'
    return 'centre of the plan' if (col, row) == ('centre', 'middle') else f'{row} {col} of the plan'


def grid9_views(layout: dict, scene: dict) -> list[dict]:
    """layout.json#views(tile 1..9)→ 九格合成机位(白模坐标):机位 = camera_from 地标 + angle 机高,看向 = looking_at 地标,视场按 size。
    high_oblique 机位按俯角约 30° 抬高。缺 views / 不足 9 格 / 地标不存在 → Grid9LayoutError。"""
    lms = {l['id']: l for l in layout.get('landmarks', []) if isinstance(l, dict) and 'xy' in l}
    views = sorted([v for v in layout.get('views', []) if isinstance(v, dict) and v.get('tile')], key=lambda v: int(v['tile']))
    if [int(v['tile']) for v in views] != list(range(1, 10)):
        raise Grid9LayoutError(f"{layout.get('scene_id') or scene.get('scene_id')}: layout.json#views 须恰为 tile 1..9 各一条(现有 {[v.get('tile') for v in views]})")
    dims = scene['dimensions_m']
    out = []
    for v in views:
        a, b = lms.get(v.get('camera_from')), lms.get(v.get('looking_at'))
        if not a or not b:
            raise Grid9LayoutError(f"{layout.get('scene_id')}: tile {v['tile']} 的 camera_from/looking_at({v.get('camera_from')} → {v.get('looking_at')})不在 landmarks 里")
        angle = v.get('angle') if v.get('angle') in GRID9_HEIGHT else 'eye'
        size = v.get('size') if v.get('size') in GRID9_FOV else 'wide'
        pos, tgt = _landmark_xyz(a, dims, GRID9_HEIGHT[angle]), _landmark_xyz(b, dims, GRID9_TARGET_HEIGHT[angle])
        horiz = math.hypot(tgt[0] - pos[0], tgt[2] - pos[2])
        if horiz < .1:   # 机位与看向重合(views 规则禁止,兜底后退 1 m)
            pos[2] += 1.0; horiz = 1.0
        if angle == 'high_oblique':
            pos[1] = max(GRID9_HEIGHT[angle], tgt[1] + horiz * math.tan(math.radians(30)))
        out.append({'tile': int(v['tile']), 'position': pos, 'target': tgt, 'fov': GRID9_FOV[size], 'size': size, 'angle': angle,
                    'camera_from': v['camera_from'], 'looking_at': v['looking_at'],
                    'from_name': a.get('name_en') or a.get('name') or a['id'], 'to_name': b.get('name_en') or b.get('name') or b['id'],
                    'desc': str(v.get('desc_en') or '').strip()})
    return out


def build_grid9_prompt(layout: dict, scene: dict, views: list, geom: dict, facts_by_tile: dict, style: str, lighting: str, desc: str,
                       time_of_day: str, texts: dict) -> str:
    """宫格提示词(俯视图为参考):整图声明 + 俯视图用法与地标位置 + 逐格(景别/机位高度/从哪看向哪/罗盘朝向/desc_en)+ 禁项 + 风格。"""
    name = re.sub(r'[(（].*?[)）]', '', layout.get('scene_name_en') or layout.get('scene_name') or scene.get('name') or scene['scene_id']).strip()
    lines = [(f"One image that is a {geom['cols']} by {geom['rows']} grid of nine separate photographs of the exact same location seen from nine "
              f"different camera positions, laid out as three rows of three equal rectangular tiles with thin straight pure-white gutters between "
              f"them, exactly matching the blank tiling template in [Image 2]. Location: {name}. Time of day: {time_of_day or ''}."
              + (f" Lighting: {lighting}." if lighting else ''))]
    top = texts.get('north') or ''
    plan = ("[Image 1] is the top-down plan of this location. Use it only as the spatial layout reference: which wall, gate, column, stair, "
            "object and open ground is where and how they relate to each other. No tile may be drawn as a top-down, overhead, bird's-eye or "
            "plan view; every tile is a photograph taken from inside the location at the stated camera height.")
    if top:
        plan += f" The top edge of the plan is {strip_compass(top)}."
    lms = [f"{(lm.get('name_en') or lm.get('name') or lm['id'])} ({_plan_pos_word(lm['xy'])})" for lm in layout.get('landmarks', []) if 'xy' in lm]
    if lms:
        plan += " Landmarks on the plan: " + '; '.join(lms) + '.'
    lines.append(plan)
    lines.append("The architecture, materials, set dressing, weather, light direction and colour grade are identical in every tile; only the "
                 "camera position, direction and lens change from tile to tile. Finish every tile at full sharpness with deep focus, no shallow "
                 "depth of field, no bokeh, no vignetting.")
    for v in views:
        i = v['tile'] - 1
        f = facts_by_tile.get(v['tile']) or {}
        cam = (f"Tile {v['tile']} ({grid_tile_word(geom, i)}): {GRID9_SIZE_WORDS[v['size']]} from {v['from_name']} looking toward {v['to_name']}, "
               f"{GRID9_ANGLE_WORDS[v['angle']]}" + (f", facing {f['facing']}" if f.get('facing') else '') + '.')
        if v['desc']:
            cam += ' ' + v['desc'].rstrip('。.;') + '.'
        lines.append(cam)
    if desc:
        lines.append("General location description for materials and era: " + desc)
    lines.append("Every tile is an empty location plate: no people, no characters, no human figures or silhouettes, no animals, no moving "
                 "vehicles, no text, no numbers, no labels, no watermark. Keep the gutters thin, straight and pure white; never merge two "
                 "tiles into one picture and never draw anything across a gutter.")
    style = plate_style(strip_dof(style))
    if style:
        lines.append("Style: " + style)
    return '\n'.join(lines)


# ---------------------------------------------------------------- 中心点九宫格(2026-10-04,九宫格模式默认出图方式)
GRID9C_DIRS = ('north', 'north-east', 'east', 'south-east', 'south', 'south-west', 'west', 'north-west')   # 第 1–8 格,每 45° 一格
GRID9C_HEIGHT_RANGE = (0.9, 1.6)     # 站位机高 = 各镜机高中位数夹在此区间(m)
GRID9C_FOV_V = 55.0                  # 每格垂直视场(°)
GRID9C_TILT_MIN_DEG = 20.0           # 俯仰超过此值的镜算仰拍镜(第 9 格按它们定方向与仰角)
GRID9C_CLEARANCE_M = 0.6             # 站位离实体的最小净距
_PLAN_EDGES = ('top', 'right', 'bottom', 'left')
_EDGE_VEC = {'top': (0, -1), 'right': (1, 0), 'bottom': (0, 1), 'left': (-1, 0)}   # 布局图边 → 白模 (dx, dz)
_CARDINALS = ('north', 'east', 'south', 'west')
_OPPOSITE = {'north': 'south', 'south': 'north', 'east': 'west', 'west': 'east'}
_STRUCTURAL = re.compile(r'wall|lintel|masonry|vault|floor|ceiling|ground')


def plan_edges(layout: dict) -> dict:
    """布局图四条边各是哪个方向 → {'north': 'top', …}。认 layout.json#orientation 各边首词,以及说明文字里
    「north end is at the left edge」这类写法;缺的边按对边、再按顺时针(上北右东下南左西)补齐。只用于宫格提示词里的方位叫法,
    库里机位事实的 bearing 仍按 orientation_axes。"""
    o = layout.get('orientation') or {}
    edges = {}
    for edge in _PLAN_EDGES:
        text = str(o.get(f'{edge}_of_map') or '').strip().lower()
        word = next((c for c in _CARDINALS if text.startswith(c)), None)
        if word:
            edges[edge] = word
    prose = ' '.join(str(v) for v in o.values() if isinstance(v, str)).lower()
    for m in re.finditer(r'\b(north|east|south|west)\b[^.;,]*?\b(?:at|on|toward|towards)\s+the\s+(top|right|bottom|left)\s+edge', prose):
        edges.setdefault(m.group(2), m.group(1))
    for a, b in (('top', 'bottom'), ('left', 'right')):
        if a in edges and b not in edges:
            edges[b] = _OPPOSITE[edges[a]]
        if b in edges and a not in edges:
            edges[a] = _OPPOSITE[edges[b]]
    if len(edges) < 4 or len(set(edges.values())) < 4:
        top = edges.get('top') or (_OPPOSITE[edges['bottom']] if 'bottom' in edges else 'north')
        i = _CARDINALS.index(top)
        edges = {e: _CARDINALS[(i + k) % 4] for k, e in enumerate(_PLAN_EDGES)}
    return {card: edge for edge, card in edges.items()}


def grid9c_vectors(edges: dict) -> dict:
    """八个方向 → 白模 (dx, dz) 单位向量(按场景布局图自己的方位叫法)。"""
    out = {}
    for name in GRID9C_DIRS:
        vx = sum(_EDGE_VEC[edges[c]][0] for c in name.split('-')); vz = sum(_EDGE_VEC[edges[c]][1] for c in name.split('-'))
        n = math.hypot(vx, vz)
        out[name] = (vx / n, vz / n)
    return out


def _dir_name(vec, vectors: dict) -> str:
    return max(vectors, key=lambda k: vectors[k][0] * vec[0] + vectors[k][1] * vec[1])


def _plan_side(name: str, edges: dict) -> str:
    es = [edges[c] for c in name.split('-')]
    if len(es) == 1:
        return f'the {es[0]} edge'
    return f"the {next(e for e in es if e in ('top', 'bottom'))}-{next(e for e in es if e in ('left', 'right'))} corner"


def eye_band_solids(scene: dict, h: float) -> list:
    """挡住机高这一层的白模实体(吊灯这类悬空件、矮道具、带 yaw 的斜放件不算)。"""
    return [o for o in scene.get('objects', [])
            if o['position'][1] - o['size_m'][1] / 2 < h + 0.2 and o['position'][1] + o['size_m'][1] / 2 > h - 0.6 and not (o.get('yaw') or 0)]


def _in_box(x, z, o, margin=0.0) -> bool:
    return abs(x - o['position'][0]) <= o['size_m'][0] / 2 + margin and abs(z - o['position'][2]) <= o['size_m'][2] / 2 + margin


def _segment_hit(x0, z0, x1, z1, o):
    """线段 (x0,z0)→(x1,z1) 进入实体 o 平面包围盒的参数 t(0..1);不相交返回 None。"""
    t0, t1 = 0.0, 1.0
    for a, b, c, half in ((x0, x1, o['position'][0], o['size_m'][0] / 2), (z0, z1, o['position'][2], o['size_m'][2] / 2)):
        d = b - a
        if abs(d) < 1e-9:
            if abs(a - c) > half:
                return None
            continue
        lo, hi = sorted(((c - half - a) / d, (c + half - a) / d))
        t0, t1 = max(t0, lo), min(t1, hi)
        if t0 > t1:
            return None
    return t0


def visible_set_dressing(scene: dict, key: dict, fmt: dict) -> list[str]:
    """本格画内、没被机高层实体挡住的陈设(门/灯/桌…,结构件与小零件不列),按基名归并计数,自左向右。
    悬空件写明悬挂高度、矮物写明高度(2026-10-04 四宫格实测:吊灯被画成落地灯、0.6 m 矮帘被画成落地长帘)。"""
    pos = key['position']
    project = projector(key, fmt)
    solids = eye_band_solids(scene, pos[1])
    groups = {}
    for o in scene.get('objects', []):
        sx, sy, sz = o['size_m']; cx, cy, cz = o['position']
        if _STRUCTURAL.search(o['id']) or max(sx, sz) >= 6 or max(sx, sz) < 0.35:
            continue
        dist = math.hypot(cx - pos[0], cz - pos[2])
        q = project([cx, cy, cz]) if dist >= 0.6 else None
        if not q or abs(q[0]) > 1.0:
            continue
        hits = [_segment_hit(pos[0], pos[2], cx, cz, s) for s in solids if s is not o]
        if any(t is not None and t * dist < dist - 0.5 for t in hits):
            continue
        whole = _PART_SUFFIX.sub('', o['id'])
        name = re.sub(r'_[a-z]?\d+$', '', whole).replace('_', ' ')
        g = groups.setdefault(name, {'ids': set(), 'xs': [], 'd': [], 'bottom': 1e9, 'top': 0.0})
        g['ids'].add(whole); g['xs'].append(q[0]); g['d'].append(dist)
        g['bottom'] = min(g['bottom'], cy - sy / 2); g['top'] = max(g['top'], cy + sy / 2)
    out = []
    for name, g in sorted(groups.items(), key=lambda kv: sum(kv[1]['xs']) / len(kv[1]['xs'])):
        n = len(g['ids']); xs = g['xs']
        where = ('left and right of centre' if n > 1 and min(xs) < -.2 and max(xs) > .2 and not (min(xs) < -.8 and max(xs) > .8)
                 else x_word(min(xs), max(xs), sum(xs) / len(xs)))
        out.append(f"{n} {name}{'s' if n > 1 else ''} ({where}, {min(g['d']):.0f}"
                   + (f"–{max(g['d']):.0f}" if n > 1 and max(g['d']) - min(g['d']) >= 1 else '') + ' m away'
                   + (f", hanging from the ceiling at {g['bottom']:.1f} m, not standing on the floor" if g['bottom'] >= 1.8 else
                      f", low, only {g['top']:.1f} m tall" if g['top'] <= 1.0 else '') + ')')
    return out


def grid9c_station(scene: dict, cameras: list) -> tuple[list, str]:
    """站位 [x, y, z]:各镜机位水平中位点(落在实体净距内则吸附到最近的 0.25 m 空网格点),机高 = 机高中位数夹在 GRID9C_HEIGHT_RANGE。"""
    import statistics
    h = round(min(GRID9C_HEIGHT_RANGE[1], max(GRID9C_HEIGHT_RANGE[0], statistics.median(c['height_m'] for c in cameras))), 2)
    x = statistics.median(c['position'][0] for c in cameras); z = statistics.median(c['position'][2] for c in cameras)
    solids = eye_band_solids(scene, h)
    dx, _, dz = scene['dimensions_m']
    best = None
    for i in range(-int(dx * 2), int(dx * 2) + 1):
        for k in range(-int(dz * 2), int(dz * 2) + 1):
            px, pz = i * 0.25, k * 0.25
            if any(_in_box(px, pz, o, GRID9C_CLEARANCE_M) for o in solids):
                continue
            d = math.hypot(px - x, pz - z)
            if best is None or d < best[0]:
                best = (d, px, pz)
    if best is None:
        return [round(x, 2), h, round(z, 2)], f'{len(cameras)} 个机位的水平中位点(找不到空网格点,未吸附)'
    return [best[1], h, best[2]], f'{len(cameras)} 个机位的水平中位点 [{x:.1f}, {z:.1f}] → 最近空网格点;机高 = 机高中位数夹在 {GRID9C_HEIGHT_RANGE[0]}–{GRID9C_HEIGHT_RANGE[1]} m'


def grid9c_tilt(cameras: list, vectors: dict) -> dict:
    """第 9 格:仰拍镜(俯仰 > GRID9C_TILT_MIN_DEG)最集中的方向 + 这些镜的仰角中位数;没有仰拍镜看俯拍镜(俯仰 < −阈值,pitch 为负);
    都没有时朝机位最多的方向再出一格平视。"""
    import statistics
    def name_for(c):
        d = sub(c['target'], c['position']); n = math.hypot(d[0], d[2]) or 1
        return _dir_name((d[0] / n, d[2] / n), vectors)
    for word, tilted in (('仰拍', [c for c in cameras if c['pitch_deg'] > GRID9C_TILT_MIN_DEG]),
                         ('俯拍', [c for c in cameras if c['pitch_deg'] < -GRID9C_TILT_MIN_DEG])):
        if tilted:
            card, n = Counter(name_for(c) for c in tilted).most_common(1)[0]
            pitch = float(round(statistics.median(c['pitch_deg'] for c in tilted if name_for(c) == card)))
            return {'card': card, 'pitch': pitch, 'basis': f'{len(tilted)} 条{word}镜里 {n} 条朝 {card},俯仰中位 {pitch:g}°'}
    return {'card': Counter(name_for(c) for c in cameras).most_common(1)[0][0], 'pitch': 0.0, 'basis': '无仰拍/俯拍镜,取机位最多的方向'}


def grid9c_views(scene: dict, layout: dict, fmt: dict, axes, cameras: list) -> dict:
    """中心点九宫格的九个机位:{'station', 'basis', 'tilt', 'edges', 'views': [{tile, card, pitch, plan_side, key, facts, ahead_m, …}]}。"""
    ex, ez, texts = axes
    edges = plan_edges(layout)
    vectors = grid9c_vectors(edges)
    pos, basis = grid9c_station(scene, cameras)
    tilt = grid9c_tilt(cameras, vectors)
    landmarks = [lm for lm in layout.get('landmarks', []) if isinstance(lm, dict) and 'xy' in lm]
    dims = scene['dimensions_m']
    floor_scene = {**scene, 'objects': [o for o in scene.get('objects', []) if o['position'][1] - o['size_m'][1] / 2 <= 0.3]}   # 悬空件不算脚下
    solids = eye_band_solids(scene, pos[1])
    views = []
    for i, (card, pitch) in enumerate([(c, 0.0) for c in GRID9C_DIRS] + [(tilt['card'], tilt['pitch'])]):
        ux, uz = vectors[card]
        c = math.cos(math.radians(pitch))
        key = {'position': list(pos), 'target': [pos[0] + ux * 10 * c, pos[1] + 10 * math.sin(math.radians(pitch)), pos[2] + uz * 10 * c], 'fov': GRID9C_FOV_V}
        facts = camera_facts(key, fmt, ex, ez, texts)
        facts['standing'] = standing_on(floor_scene, layout, key)
        project = projector(key, fmt)
        seen = []
        for lm in landmarks:
            p = [(lm['xy'][0] - .5) * dims[0], 1.0, (lm['xy'][1] - .5) * dims[2]]
            dist = math.hypot(p[0] - pos[0], p[2] - pos[2])
            if dist < 1.0 or lm.get('kind') in ('zone', 'space', 'direction'):
                continue
            q = project(p)
            if q and abs(q[0]) <= 1.0 and abs(q[1]) <= 1.2:
                seen.append((q[0], f"{lm.get('name_en') or lm.get('name') or lm['id']} ({x_word(q[0], q[0], q[0])}, about {dist:.0f} m away)"))
        hits = [_segment_hit(pos[0], pos[2], pos[0] + ux * 100, pos[2] + uz * 100, o) for o in solids]
        hits = [t * 100 for t in hits if t is not None and t * 100 > 0.05]
        right = (-uz, ux)
        views.append({'tile': i + 1, 'card': card, 'pitch': pitch, 'plan_side': _plan_side(card, edges), 'key': key, 'facts': facts,
                      'ahead_m': round(min(hits), 1) if hits else None,
                      'left_card': _dir_name((-right[0], -right[1]), vectors), 'right_card': _dir_name(right, vectors),
                      'seen': [s for _, s in sorted(seen)], 'objects': visible_set_dressing(scene, key, fmt)})
    return {'station': pos, 'basis': basis, 'tilt': tilt, 'edges': edges, 'views': views}


def _label_font(size: int):
    from PIL import ImageFont
    for name in ('/System/Library/Fonts/Helvetica.ttc', 'arial.ttf', 'DejaVuSans.ttf'):
        try:
            return ImageFont.truetype(name, size)
        except Exception:  # noqa: BLE001
            continue
    try:
        return ImageFont.load_default(size)
    except TypeError:   # 旧版 Pillow 的 load_default 不收字号
        return ImageFont.load_default()


def mark_grid9c_plan(plan_file: Path, scene: dict, pos, edges: dict, output: Path) -> Path:
    """标点俯视图:俯视图叠站位红点 + 八向箭头与字母(N/NE/…,按本场景方位叫法),作中心点九宫格出图的 [Image 1]。"""
    from PIL import Image, ImageDraw
    im = Image.open(plan_file).convert('RGBA')
    W, H = im.size
    dx, _, dz = scene['dimensions_m']
    px, py = (pos[0] / dx + .5) * W, (pos[2] / dz + .5) * H
    ov = Image.new('RGBA', im.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(ov)
    font = _label_font(max(24, W // 60))
    L, r = min(W, H) * 0.10, max(8, W // 200)
    sx, sz = W / dx, H / dz
    for name, (ux, uz) in grid9c_vectors(edges).items():
        n = math.hypot(ux * sx, uz * sz); vx, vy = ux * sx / n, uz * sz / n     # 图上方向(俯视图非等比时按像素比例)
        ex_, ey_ = px + vx * L, py + vy * L
        dr.line([px, py, ex_, ey_], fill=(255, 30, 30, 235), width=5)
        nx, ny = -vy, vx
        dr.polygon([(ex_ + vx * 20, ey_ + vy * 20), (ex_ + nx * 11, ey_ + ny * 11), (ex_ - nx * 11, ey_ - ny * 11)], fill=(255, 30, 30, 235))
        ch = ''.join(w[0].upper() for w in name.split('-'))
        tx, ty = px + vx * (L + 52), py + vy * (L + 52)
        tw, th = dr.textbbox((0, 0), ch, font=font)[2:]
        dr.rectangle([tx - tw / 2 - 7, ty - th / 2 - 5, tx + tw / 2 + 7, ty + th / 2 + 7], fill=(255, 255, 255, 235))
        dr.text((tx - tw / 2, ty - th / 2), ch, fill=(220, 20, 20, 255), font=font)
    dr.ellipse([px - r, py - r, px + r, py + r], fill=(255, 20, 20, 255), outline=(255, 255, 255, 255), width=3)
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    Image.alpha_composite(im, ov).convert('RGB').save(output, quality=92)
    return Path(output)


def build_grid9c_prompt(layout: dict, scene: dict, plan: dict, geom: dict, style: str, lighting: str, desc: str, time_of_day: str) -> str:
    """中心点九宫格提示词([Image 1] 标点俯视图、[Image 2] 版式模板):整图声明 + 俯视图用法与地标 + 共用机位 + 逐格(方向/正前方距离/左右/画内地标与陈设)+ 禁项 + 风格。"""
    views, pos, edges = plan['views'], plan['station'], plan['edges']
    name = re.sub(r'[(（].*?[)）]', '', layout.get('scene_name_en') or layout.get('scene_name') or scene.get('name') or scene['scene_id']).strip()
    name = re.sub(r'^SCN-', '', name).replace('-', ' ')
    f0 = views[0]['facts']
    lines = [(f"One image that is a {geom['cols']} by {geom['rows']} grid of nine separate photographs of the exact same location, all taken from "
              f"one single camera standpoint: the camera stays on the same spot and only turns. Tiles 1 to 8 look level toward north, north-east, "
              f"east, south-east, south, south-west, west and north-west in turn, one photograph every 45 degrees, so that together they cover "
              f"the full 360-degree turn around that standpoint; tile 9 is the same standpoint looking {views[8]['card']}"
              + (", with the camera tilted upward" if views[8]['pitch'] > 0 else ", with the camera tilted downward" if views[8]['pitch'] < 0
                 else " once more") + ". Laid out as three "
              f"rows of three equal rectangular tiles with thin straight pure-white gutters between them, exactly matching the blank tiling "
              f"template in [Image 2]. Location: {name}. Time of day: {time_of_day or ''}." + (f" Lighting: {lighting}." if lighting else ''))]
    p = ("[Image 1] is the top-down plan of this location, with the camera standpoint marked as a red dot and eight red arrows lettered "
         "N, NE, E, SE, S, SW, W, NW showing the viewing directions. Use it only as the spatial layout reference: which wall, door, column, "
         "object and open floor lies in each direction, how far away it is and what is beside it. Never reproduce the plan, its top-down "
         "viewpoint, the red dot, the arrows or the letters; no tile may be a top-down, overhead, bird's-eye or plan view. On the plan, "
         + ', '.join(f"{c} is toward the {edges[c]} edge" for c in _CARDINALS) + '.')
    lms = [f"{(lm.get('name_en') or lm.get('name') or lm['id'])} ({_plan_pos_word(lm['xy'])})" for lm in layout.get('landmarks', []) if 'xy' in lm]
    if lms:
        p += " Landmarks on the plan: " + '; '.join(lms) + '.'
    lines.append(p)
    lines.append(f"Every tile uses the same camera: standing {f0['standing']}, lens {pos[1]:g} m above the floor ({f0['height_word']}), "
                 f"{f0['lens_mm_equiv']:g}mm-equivalent rectilinear wide-angle lens with about {f0['fov_h_deg']:g} degrees horizontal field of view. "
                 f"In tiles 1 to 8 the lens axis is perfectly horizontal — not looking up, not looking down, no roll — so the horizon is a level "
                 f"line at mid-height and every vertical edge stays vertical; straight edges stay straight, no fisheye. Neighbouring directions "
                 f"overlap: what is at the edge of one tile is near the centre of the next.")
    lines.append("The architecture, materials, set dressing, weather, light direction and colour grade are identical in every tile; only the "
                 "direction the camera faces changes from tile to tile. Finish every tile at full sharpness with deep focus, no shallow depth "
                 "of field, no bokeh, no vignetting.")
    for v in views:
        t = f"Tile {v['tile']} ({grid_tile_word(geom, v['tile'] - 1)}): looking {v['card']}, toward {v['plan_side']} of the plan"
        if v['pitch'] > 0:
            t += (f", with the camera tilted up about {v['pitch']:g} degrees: the frame is dominated by the upper part of the wall in that direction "
                  f"and the ceiling or sky above it, the floor is out of frame.")
        elif v['pitch'] < 0:
            t += (f", with the camera tilted down about {-v['pitch']:g} degrees: the frame is dominated by the floor or ground in that direction "
                  f"and the base of whatever stands on it, the horizon is above the frame.")
        else:
            t += '.' + (f" The nearest solid surface straight ahead is about {v['ahead_m']:g} m away." if v['ahead_m'] is not None else
                        " Nothing solid blocks the view straight ahead.")
        t += f" Frame left is {v['left_card']}, frame right is {v['right_card']}."
        if v['seen']:
            t += ' In view from left to right: ' + '; '.join(v['seen']) + '.'
        if v['objects']:
            t += ' Set dressing in this view: ' + '; '.join(v['objects']) + '.'
        lines.append(t)
    if desc:
        lines.append("General location description for materials and era: " + desc)
    lines.append("Every tile is an empty location plate: no people, no characters, no human figures or silhouettes, no animals, no moving "
                 "vehicles, no text, no numbers, no labels, no watermark. Keep the gutters thin, straight and pure white; never merge two "
                 "tiles into one picture and never draw anything across a gutter.")
    style = plate_style(strip_dof(style))
    if style:
        lines.append("Style: " + style)
    return '\n'.join(lines)


def grid9_entries(lib: dict, scheme_key: str) -> list[dict]:
    """库里该方案的九格条目(按格号排序)。"""
    es = [e for e in lib.get('plates', []) if e.get('grid9') and ((e.get('pano_ref') or {}).get('scheme') == scheme_key)]
    return sorted(es, key=lambda e: int((e.get('pano_ref') or {}).get('tile', 0)))


def plate_camera_fit(c: dict, facts: dict) -> dict:
    """一张库图的机位 c 对本镜机位 facts 的贴合度:score = 朝向差/30° + 机位水平距/5 m + 机高档差×0.5 + 俯仰差/20° + (图视场比本镜窄 5° 以上 ? 0.5 : 0)。"""
    db = angle_diff(c.get('bearing_deg', 0), facts['bearing_deg'])
    dist = math.hypot(c['position'][0] - facts['position'][0], c['position'][2] - facts['position'][2])
    dh = abs(int(c.get('height_class', 2)) - int(facts['height_class']))
    dp = abs(float(c.get('pitch_deg', 0)) - float(facts['pitch_deg']))
    narrow = 0.5 if float(c.get('fov_v_deg', 55)) < facts['fov_v_deg'] - 5 else 0.0
    return {'score': round(db / 30 + dist / 5 + dh * 0.5 + dp / 20 + narrow, 3), 'bearing_delta_deg': round(db, 1), 'distance_m': round(dist, 2),
            'height_class_delta': dh, 'pitch_delta_deg': round(dp, 1), 'narrower_than_shot': bool(narrow)}


def pick_grid9_tile(tiles: list[dict], facts: dict) -> tuple[dict | None, dict]:
    """按白模机位事实从九格里选最合适的一格(打分见 plate_camera_fit)。返回 (条目, 选格说明);说明含各分量,供预览/排查。"""
    best = None
    for e in tiles:
        info = {'tile': (e.get('pano_ref') or {}).get('tile', 0) + 1, 'key': e['key'], **plate_camera_fit(e.get('camera') or {}, facts)}
        if best is None or info['score'] < best[0]:
            best = (info['score'], e, info)
    if best is None:
        return None, {}
    return best[1], best[2]


def is_manual_capture(entry: dict) -> bool:
    """用户手工补的背景图:全景 360° 视窗 / 世界模型视窗「💾 背景图」截取,或 3D 白模面板按白模视图出的图(库条目 manual=True);副本不算。"""
    return bool(entry.get('manual')) and not entry.get('copy')


def find_manual_capture(entries: list, scheme_key: str, facts: dict, base: Path) -> tuple[dict | None, dict]:
    """九宫格手动补图模式:库里对本镜机位「合适」(同 GRID9_FIT 判据)的手工截图,多张取贴合度最好的;没有返回 (None, {})。
    手工截图不分光照方案的(scheme 为空 / nolight)对任何方案都可用。"""
    best = None
    for e in entries:
        if not is_manual_capture(e) or not e.get('camera') or not (base / e['file']).is_file():
            continue
        sch = str((e.get('pano_ref') or {}).get('scheme') or e.get('lighting_scheme_id') or '')
        if sch and sch != 'nolight' and sch != scheme_key:
            continue
        info = {'key': e['key'], **plate_camera_fit(e['camera'], facts)}
        if grid9_unfit_reasons(info):
            continue
        if best is None or info['score'] < best[0]:
            best = (info['score'], e, info)
    return (best[1], best[2]) if best else (None, {})


# ---------------------------------------------------------------- 九宫格补图(2026-09-26,alices2 SCN-long-hall 试验)
# 「先从九格里选,没有合适的再单独出图」:pick_grid9_tile 选出的最近格任一分量超过 GRID9_FIT 即视为不合适,
# 改为以俯视图 [Image 1] + 整张九宫格 [Image 2] 为参考、按本镜白模机位单独出一张背景图(grid9_fallback 条目入库,相近机位复用)。
# 2026-09-26 用户拍板:作为九宫格模式的默认流程(run_episode grid_fallback=True;CLI --no-grid-fallback 可关,仅调试/只重出宫格时用)。
GRID9_FIT = {'bearing_deg': 30.0, 'pitch_deg': 20.0, 'distance_m': 6.0, 'height_class_delta': 2}   # 超过(≥ 机高档差)即不合适
GRID9_FB_TOLERANCE = {'bearing_deg': 15.0, 'distance_m': 1.0, 'height_m': 0.3, 'pitch_deg': 10.0, 'fov_deg': 10.0}   # 补图复用容差
GRID9_FB_SUFFIX = '_g9fb'


def grid9_unfit_reasons(info: dict) -> list[str]:
    """选格说明 → 不合适的原因列表(空 = 合适)。"""
    if not info:
        return []
    out = []
    if float(info.get('bearing_delta_deg', 0)) > GRID9_FIT['bearing_deg']:
        out.append(f"朝向差 {info['bearing_delta_deg']}° > {GRID9_FIT['bearing_deg']:g}°")
    if float(info.get('pitch_delta_deg', 0)) > GRID9_FIT['pitch_deg']:
        out.append(f"俯仰差 {info['pitch_delta_deg']}° > {GRID9_FIT['pitch_deg']:g}°")
    if float(info.get('distance_m', 0)) > GRID9_FIT['distance_m']:
        out.append(f"机位距 {info['distance_m']} m > {GRID9_FIT['distance_m']:g} m")
    if int(info.get('height_class_delta', 0)) >= GRID9_FIT['height_class_delta']:
        out.append(f"机高档差 {info['height_class_delta']} ≥ {GRID9_FIT['height_class_delta']}")
    return out


def is_grid9_fallback(entry: dict) -> bool:
    return bool(entry.get('grid9_fallback')) or (entry.get('pano_ref') or {}).get('kind') == 'grid9_fallback'


def grid9_fallback_near(cam: dict, facts: dict) -> bool:
    """补图机位与本镜机位是否在复用容差内(朝向/水平距/机高/俯仰/视场)。"""
    t = GRID9_FB_TOLERANCE
    return (angle_diff(cam.get('bearing_deg', 0), facts['bearing_deg']) <= t['bearing_deg']
            and math.hypot(cam['position'][0] - facts['position'][0], cam['position'][2] - facts['position'][2]) <= t['distance_m']
            and abs(float(cam.get('height_m', cam['position'][1])) - float(facts['height_m'])) <= t['height_m']
            and abs(float(cam.get('pitch_deg', 0)) - float(facts['pitch_deg'])) <= t['pitch_deg']
            and abs(float(cam.get('fov_v_deg', 55)) - float(facts['fov_v_deg'])) <= t['fov_deg'])


def find_grid9_fallback(entries: list, scheme_key: str, facts: dict, base: Path, require_file: bool = True):
    """库里(含本次运行待出的 pending 条目)已有的相近机位补图,多个取朝向差 + 距离最小的。"""
    best = None
    for e in entries:
        if not is_grid9_fallback(e) or (e.get('pano_ref') or {}).get('scheme') != scheme_key:
            continue
        c = e.get('camera') or {}
        if not c or not grid9_fallback_near(c, facts):
            continue
        if require_file and not e.get('pending') and not (base / e['file']).is_file():
            continue
        score = angle_diff(c['bearing_deg'], facts['bearing_deg']) / 30 + math.dist(c['position'], facts['position'])
        if best is None or score < best[0]:
            best = (score, e)
    return best[1] if best else None


def build_grid9_fallback_prompt(facts, phrases, out_of_frame, scene, layout, style, lighting, desc, role, time_of_day, texts,
                                tiles: list, nearest: dict, geom_cols: int = 3, geom_rows: int = 3) -> str:
    """补图提示词:[Image 1] 俯视图只作空间布局参考,[Image 2] 整张九宫格是同一地点的材质/陈设/光线权威参考(九格都不是本机位,不得照抄任一格构图),
    按本镜机位事实出一张单幅空场景图;镜尾另给 [Image 3] = 本镜镜首成图。"""
    size = lens_word(facts['fov_h_deg'])
    name = re.sub(r'[(（].*?[)）]', '', layout.get('scene_name_en') or layout.get('scene_name') or scene.get('name') or scene['scene_id']).strip()
    head = f"Empty location background plate for one film shot, photographed with nobody present. Location: {name}."
    head += f" Time of day: {time_of_day or ''}."
    if lighting:
        head += f" Lighting: {lighting}."
    cam = (f"Camera ({'end of the camera move' if role == 'end' else 'start of the shot'}): {size}, "
           f"{facts['lens_mm_equiv']}mm-equivalent lens ({facts['fov_h_deg']} degrees horizontal field of view), "
           f"camera height {facts['height_m']} m ({facts['height_word']}), "
           f"{facts['tilt_word']}, standing {facts['standing']}, facing {facts['facing']}. ")
    if facts.get('facing_desc'):
        cam += f"Looking {facts['facing_cardinal']}: {facts['facing_desc']}. "
    cam += f"Frame left is {facts['frame_left']}, frame right is {facts['frame_right']}; behind the camera, out of frame, lies {facts['behind']}"
    cam += (f" ({facts['behind_desc']})" if facts.get('behind_desc') else '') + '.'
    if abs(float(facts['pitch_deg'])) >= 45:
        cam += (f" The lens is tilted {'up' if facts['pitch_deg'] > 0 else 'down'} about {abs(round(facts['pitch_deg']))} degrees, so the frame is "
                f"dominated by the {'ceiling and upper walls' if facts['pitch_deg'] > 0 else 'floor and the lower walls'}; the horizon line is "
                f"{'below' if facts['pitch_deg'] > 0 else 'above'} the frame.")
    top = texts.get('north') or ''
    plan = ("[Image 1] is the top-down plan of this location. Use it only as the spatial layout reference: which wall, door, column, object "
            "and open ground is where and how they relate to each other. The result must not be a top-down, overhead, bird's-eye or plan view; "
            "it is a photograph taken from inside the location at the stated camera height.")
    if top:
        plan += f" The top edge of the plan is {strip_compass(top)}."
    lms = [f"{(lm.get('name_en') or lm.get('name') or lm['id'])} ({_plan_pos_word(lm['xy'])})" for lm in layout.get('landmarks', []) if 'xy' in lm]
    if lms:
        plan += " Landmarks on the plan: " + '; '.join(lms) + '.'
    tile_words = []
    center = False
    for e in sorted(tiles, key=lambda e: int((e.get('pano_ref') or {}).get('tile', 0))):
        pr = e.get('pano_ref') or {}; v = pr.get('view') or {}; c = e.get('camera') or {}
        i = int(pr.get('tile', 0))
        word = grid_tile_word({'cols': geom_cols, 'rows': geom_rows}, i)
        if pr.get('layout') == 'center':     # 中心点九宫格:九格同一站位,只换方向(第 9 格可带仰角)
            center = True
            tile_words.append(f"tile {i + 1} ({word}): facing {c.get('facing', '?')}"
                              + (f", tilted {'up' if c['pitch_deg'] > 0 else 'down'} about {abs(round(c['pitch_deg']))} degrees"
                                 if abs(float(c.get('pitch_deg') or 0)) >= 3 else ''))
        else:
            tile_words.append(f"tile {i + 1} ({word}): {GRID9_SIZE_WORDS.get(v.get('size'), 'view')} "
                              f"from {v.get('camera_from', '?')} looking toward {v.get('looking_at', '?')}, facing {c.get('facing', '?')}")
    c0 = (tiles[0].get('camera') or {}) if tiles else {}
    how = (f"all taken from one common standpoint ({c0.get('standing', 'inside the location')}, lens {c0.get('height_m', '?')} m above the floor) "
           f"with the camera turned to nine directions" if center else "taken from nine other camera positions")
    sheet = (f"[Image 2] is a 3 by 3 contact sheet of nine photographs of this exact same location {how} "
             "(" + '; '.join(tile_words) + "). It is the authoritative reference for the architecture, materials, set dressing, colour grade, "
             "weather and light direction: the new image must look like it was photographed in exactly that place, in the same light. None of "
             "the nine tiles is this camera, so do not copy any tile's framing and do not reproduce the grid: construct the view from the camera "
             "described above.")
    if nearest:
        nc = nearest.get('camera') or {}
        sheet += (f" The nearest viewpoint is tile {int((nearest.get('pano_ref') or {}).get('tile', 0)) + 1}: start from what it shows, then move the "
                  f"camera to the stated position, height and tilt (this shot faces {facts['facing']} at {facts['height_m']} m with a "
                  f"{facts['lens_mm_equiv']}mm lens; that tile faces {nc.get('facing', '?')} at {nc.get('height_m', '?')} m with a "
                  f"{nc.get('lens_mm_equiv', '?')}mm lens).")
    lines = [head, cam, plan, sheet,
             "Finish every part of the frame at full sharpness: deep focus from the nearest object to the farthest, no shallow depth of field, "
             "no bokeh, no vignetting, no blur anywhere."]
    if role == 'end':
        lines.append("[Image 3] is the finished background plate of the same shot at the start of the camera move: keep exactly the same "
                     "location, materials, set dressing, weather, light direction and color grade, seen from this new camera; do not copy its framing.")
    if phrases:
        lines.append("In frame from left to right: " + '; '.join(phrases) + '.')
    if out_of_frame:
        lines.append("Not visible in this frame (behind or beside the camera, do not paint them in): " + '; '.join(out_of_frame) + '.')
    if facts.get('standing_hidden'):
        lines.append(f"The camera stands {facts['standing']}, but that surface lies below the bottom edge of the frame and is not visible; "
                     "do not put any ground in the foreground.")
    if desc:
        lines.append("General location description for materials and era only (only the elements listed above are in frame): " + desc)
    lines.append("Empty location plate: no people, no characters, no human figures or silhouettes, no animals, no moving vehicles, "
                 "no text, no watermark, no grid lines, no split screen, no contact sheet, one single full-frame photograph.")
    style = plate_style(strip_dof(style))
    if style:
        lines.append("Style: " + style)
    return '\n'.join(lines)


# ---------------------------------------------------------------- 同向手选复用 + 画板式补图(2026-11-07)
# 用户手动换图统计(5 个项目 171 次,2026-11-07):144 次换上的图按自动选格打分反而更远(格子标称朝向与画出的内容对不上,
# 中心点九宫格常把九格都画成地标的代表视角),155 次换上的图同场景还有别的镜在用;inlove 的选择与分镜写法「主机位 / 与主机位同向」
# 一致——同向的镜不论景别、焦距、机高、远近都共用一张,只有真不同的视角(从水面仰望近侧桥栏、站桥上回看)才另选。
# 自动补图(俯视图 + 九宫格整图 + 长提示词)在 inlove SCN-0005 补的 7 张只留用 1 张:每张各画一座桥、桥上机位仍画成侧立面;
# 用户在画板里拿一张格子经修图 Agent「改成站在桥最高处往上桥方向看」一次成功。据此(用户 2026-11-07 拍板,四条都复用 + 自动补图用画板):
#  ③ 九宫格模式选图先看同场景同光照方案里用户手选过(集索引 reuse=manual)的同向图,取机位最近的一张(reuse=user_pref),
#     不再按格子打分、也不补图(留一测:同场景其它手选镜按最近邻预测用户的选择,inlove 24/27、五项目 97/152);
#  ④ 自动补图改为画板式编辑(fill_method=canvas,默认;classic = 原俯视图 + 九宫格整图的补图):以一张库图为唯一参考 [Image 1],
#     按 Agent 看图写的改视角指令出图;同向(±45°、俯仰同档)的不合适镜共用一张补图;源图默认 = 本场景用户手选最多的图,
#     没有手选就用本场景用得最多的图(不算补图),再没有用最近格,Agent 可在工单列的候选里改选。
#     指令由跑本脚本的 Agent 写:没有指令的补图先写工单 directing/<ep>/plate_fill/<key>.request.json、本镜暂用最近格占位
#     (view.fill_pending),CLI 退出码 6 [plate_fill_prompt_needed];Agent 看图写好 <key>.prompt.json 后重跑同一命令即出图。
#  ①② 分镜预览换图弹窗按「同向镜在用」推荐排序、换图后列出同向镜可一起换(same_direction_peers / plate_direction_votes)。
SAME_DIR_BEARING_DEG = 45.0       # 同向:朝向差 ≤ 45°
SAME_DIR_PITCH_DEG = 20.0         # 且俯仰同档:仰 > 20° / 平 / 俯 < −20°
USER_PICK_REUSES = ('manual',)    # 算「用户手选」的集索引 reuse:分镜预览 🔁 换图 / code/swap_shot_plate.py
FILL_METHODS = ('canvas', 'classic')
GRID9_CANVAS_SUFFIX = '_g9cv'
PLATE_FILL_DIR = 'plate_fill'     # directing/<ep>/plate_fill/<key>.request.json(宿主写的工单)/ <key>.prompt.json(Agent 写的指令)
GRID9_CANVAS_UNCHANGED_CORR = 0.95   # 补图与源图构图相关 ≥ 此值 → 视角多半没改动(只报 WARN [plate_fill_unchanged],不拒收)
GRID9_CANVAS_HEAD = ("Edit [Image 1]. Keep the art style, medium, colour palette, materials, lighting and weather exactly as in [Image 1], "
                     "and keep it the same place: the same structures, landmarks, terrain and set dressing, built and placed the same way. "
                     "Only the camera moves to the new viewpoint described below. Return the complete image.")
GRID9_CANVAS_TAIL = ("The result is an empty location background plate: no people, no characters, no human figures or silhouettes, no animals, "
                     "no text, no watermark, no border, no split screen, one single full-frame picture.")


def pitch_class(cam: dict) -> str:
    p = float((cam or {}).get('pitch_deg') or 0)
    return 'up' if p > SAME_DIR_PITCH_DEG else ('down' if p < -SAME_DIR_PITCH_DEG else 'level')


def same_direction(a: dict, b: dict) -> bool:
    """两个机位是否同向(朝向差 ≤ SAME_DIR_BEARING_DEG 且俯仰同档);远近、机高、焦距不论(用户换图从不因这些另选)。"""
    if not a or not b or a.get('bearing_deg') is None or b.get('bearing_deg') is None:
        return False
    return angle_diff(a['bearing_deg'], b['bearing_deg']) <= SAME_DIR_BEARING_DEG and pitch_class(a) == pitch_class(b)


def direction_distance(a: dict, b: dict) -> float:
    """同向机位之间挑最像的一个:朝向差 / 45° + 俯仰差 / 20° + 机高档差 × 0.5。"""
    return (angle_diff(a.get('bearing_deg') or 0, b.get('bearing_deg') or 0) / SAME_DIR_BEARING_DEG
            + abs(float(a.get('pitch_deg') or 0) - float(b.get('pitch_deg') or 0)) / SAME_DIR_PITCH_DEG
            + abs(int(a.get('height_class') or 0) - int(b.get('height_class') or 0)) * 0.5)


def episode_plate_records(base: Path, *, current_ep: str = '', current_idx: dict | None = None):
    """各集集索引里每镜每个角色的背景图记录:逐条 yield (ep, shot_id, 镜记录, 背景图条目)。current_idx = 本次运行里的
    本集索引(内存版,优先于磁盘;本集还没有索引文件时也算上)。"""
    eps = {f.parent.name for f in (base / 'directing').glob('ep*/shot_plates.json')}
    if current_ep and current_idx is not None:
        eps.add(current_ep)
    for ep in sorted(eps):
        idx = current_idx if (current_idx is not None and ep == current_ep) else read(episode_index_path(base, ep), {})
        for shot_id, rec in ((idx or {}).get('shots') or {}).items():
            if not isinstance(rec, dict):
                continue
            for p in rec.get('plates') or []:
                if isinstance(p, dict) and p.get('key'):
                    yield ep, shot_id, rec, p


def user_plate_picks(base: Path, sid: str, scheme: str | None = None, *, current_ep: str = '', current_idx: dict | None = None) -> list[dict]:
    """本场景(scheme 给定时只算该光照方案)各集里用户手选的背景图:[{ep, shot_id, role, key, file, camera}];图文件不在的不算。"""
    out = []
    for ep, shot_id, rec, p in episode_plate_records(base, current_ep=current_ep, current_idx=current_idx):
        if rec.get('scene_id') != sid or (scheme and rec.get('lighting_scheme_id') != scheme):
            continue
        if p.get('reuse') in USER_PICK_REUSES and p.get('camera') and (base / str(p.get('file') or '')).is_file():
            out.append({'ep': ep, 'shot_id': shot_id, 'role': p.get('role') or 'start', 'key': p['key'], 'file': p['file'], 'camera': p['camera']})
    return out


def user_pref_plate(picks: list, facts: dict, entries: dict, *, exclude=None) -> tuple[dict | None, dict]:
    """③ 同向手选复用:picks 里与本镜同向、库里还在的手选图,取机位最像的一张(一样像时取手选次数多的)。
    entries = 库 key → 条目;exclude = (ep, shot_id, role) 本镜自己(重新决策时不拿自己上一次的选择当依据)。
    返回 (库条目, 说明 {key, like, votes, bearing_delta_deg, pitch_delta_deg}) 或 (None, {})。"""
    cands = [p for p in picks if (p['ep'], p['shot_id'], p['role']) != exclude and p['key'] in entries and same_direction(p['camera'], facts)]
    if not cands:
        return None, {}
    votes = Counter(p['key'] for p in cands)
    best = min(cands, key=lambda p: (round(direction_distance(p['camera'], facts), 3), -votes[p['key']]))
    c = best['camera']
    return entries[best['key']], {
        'key': best['key'], 'like': f"{best['ep']}/{best['shot_id']}" + ('(end)' if best['role'] == 'end' else ''), 'votes': votes[best['key']],
        'bearing_delta_deg': round(angle_diff(c['bearing_deg'], facts['bearing_deg']), 1),
        'pitch_delta_deg': round(abs(float(c.get('pitch_deg') or 0) - float(facts.get('pitch_deg') or 0)), 1)}


def is_canvas_fill(entry: dict | None) -> bool:
    pr = (entry or {}).get('pano_ref') or {}
    return pr.get('kind') == 'grid9_fallback' and pr.get('method') == 'canvas'


def scene_main_plate(picks: list, used: Counter, entries: dict) -> tuple[dict | None, str]:
    """④ 画板式补图的默认源图:本场景用户手选最多的图 → 没有手选就用本场景(本方案)用得最多的非补图库图 → 都没有 None(调用方用最近格)。"""
    c = Counter(p['key'] for p in picks if p['key'] in entries)
    if c:
        k, n = c.most_common(1)[0]
        return entries[k], f'本场景用户手选最多的图({n} 处在用)'
    c = Counter({k: n for k, n in used.items() if k in entries and not is_grid9_fallback(entries[k])})
    if c:
        k, n = c.most_common(1)[0]
        return entries[k], f'本场景用得最多的图({n} 处在用)'
    return None, ''


def find_canvas_fill(entries: list, scheme_key: str, facts: dict, base: Path, require_file: bool = True):
    """库里(或本次运行待出的)同方案、与本镜同向的画板式补图,多个取机位最像的一张。"""
    best = None
    for e in entries:
        if not is_canvas_fill(e) or (e.get('pano_ref') or {}).get('scheme') != scheme_key:
            continue
        c = e.get('camera') or {}
        if not same_direction(c, facts):
            continue
        if require_file and not e.get('pending') and not (base / e['file']).is_file():
            continue
        s = direction_distance(c, facts)
        if best is None or s < best[0]:
            best = (s, e)
    return best[1] if best else None


def camera_sentence_en(f: dict) -> str:
    """补图工单里的本组代表机位(英文一句,给写指令的 Agent 对照白模帧用)。"""
    return (f"camera {f.get('height_m')} m above the ground ({f.get('height_word')}), standing {f.get('standing') or 'inside the location'}, "
            f"facing {f.get('facing')} (compass bearing {round(float(f.get('bearing_deg') or 0))} degrees), {f.get('tilt_word')}, "
            f"{f.get('lens_mm_equiv')}mm-equivalent lens ({f.get('fov_h_deg')} degrees horizontal field of view); frame left is "
            f"{f.get('frame_left')}, frame right is {f.get('frame_right')}, behind the camera is {f.get('behind')}")


def build_canvas_fill_prompt(instruction: str) -> str:
    return '\n'.join([GRID9_CANVAS_HEAD, 'Instruction: ' + ' '.join(str(instruction or '').split()), GRID9_CANVAS_TAIL])


def plate_fill_dir(base: Path, ep: str) -> Path:
    return base / 'directing' / component(ep) / PLATE_FILL_DIR


def write_fill_request(base: Path, ep: str, req: dict) -> Path:
    d = plate_fill_dir(base, ep)
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{req['key']}.request.json"
    tmp = p.with_suffix('.tmp')
    tmp.write_text(json.dumps(req, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.replace(tmp, p)
    return p


def read_fill_prompt(base: Path, ep: str, key: str, *, sid: str, scheme_key: str, facts: dict) -> dict | None:
    """Agent 写好的补图指令 <key>.prompt.json({source_key?, source_reason?, instruction});本组代表机位随本次点名的镜略变、key 跟着变时,
    同场景同方案同向的其它工单的指令也认。没有 / 指令为空 → None。"""
    d = plate_fill_dir(base, ep)
    cands = [d / f'{key}.prompt.json']
    for rq in sorted(d.glob('*.request.json')) if d.is_dir() else []:
        k = rq.name[:-len('.request.json')]
        r = read(rq, {}) or {}
        if k != key and r.get('scene_id') == sid and r.get('scheme') == scheme_key and same_direction(r.get('camera') or {}, facts):
            cands.append(d / f'{k}.prompt.json')
    for p in cands:
        data = read(p, None) if p.is_file() else None
        if isinstance(data, dict) and str(data.get('instruction') or '').strip():
            return {**data, 'instruction': str(data['instruction']).strip(), 'prompt_file': str(p.relative_to(base))}
    return None


def render_canvas_fill(base: Path, sid: str, *, source: dict, prompt: str, out_rel: str, seed: int, negative: str = '',
                       generate=None, log=print) -> dict:
    """④ 画板式补图出图:以源图为唯一参考 [Image 1] 按提示词出一张;画幅 16:9,尺寸取源图与背景图规格中较大者(按模型上限收)。
    源图是还没放大的九宫格插值格也直接用、不先放大:编辑本身就按全尺寸重画,先放大只多花一次出图(原补图参考的也是约 880px 的宫格)。
    出图失败抛异常(调用方记 errors)。返回 {channel, size, drift(相对源图), unchanged(视角多半没改)}。"""
    from PIL import Image
    from modules import genmedia
    from modules.image_canvas import channel_facts
    out = {}
    src_path = base / source['file']
    with Image.open(src_path) as im:
        src = im.convert('RGB')
    pw, ph = plate_size()
    w = max(src.width, pw)
    h = round(w * ph / pw)
    with genmedia.image_pref_env('scenes'):
        ch = channel_facts('', '')
        if ch.get('ref_capacity') == 0:
            raise RuntimeError(f"场景图像渠道 {ch.get('provider') or '(未知)'} 没有配置图生图,无法以源图为参考补图")
        rw, rh = genmedia.fit_image_request(ch.get('limits') or {}, w, h)
        log(f"   画板式补图:{ch.get('provider')} {ch.get('model') or '(默认模型)'},源图 {source['key']}({src.width}x{src.height})→ 请求 {rw}x{rh}")
        (generate or genmedia.generate_image)(prompt, str(base / out_rel), negative=negative, refs=[str(src_path)],
                                               size=f'{rw}x{rh}', seed=seed)
    with Image.open(base / out_rel) as im:
        got = im.convert('RGB')
    drift = grid9_upscale_drift(src, got)
    out.update({'channel': {'provider': ch.get('provider') or '', 'model': ch.get('model') or ''}, 'size': [got.width, got.height],
                'drift': drift, 'unchanged': drift['corr'] >= GRID9_CANVAS_UNCHANGED_CORR})
    return out


def plate_direction_votes(base: Path, sid: str, scheme: str | None, cam: dict, *, exclude=None) -> dict:
    """① 换图弹窗推荐:本场景各集里与 cam 同向的镜各在用哪张图 → {key: {'same_dir': n, 'manual': m}}(exclude = (ep, shot_id, role) 本镜)。"""
    out = {}
    for ep, shot_id, rec, p in episode_plate_records(base):
        if rec.get('scene_id') != sid or (scheme and rec.get('lighting_scheme_id') != scheme) or (ep, shot_id, p.get('role') or 'start') == exclude:
            continue
        if (p.get('view') or {}).get('manual_needed') or (p.get('view') or {}).get('fill_pending'):
            continue      # 占位格不算「在用」
        if not same_direction(p.get('camera') or {}, cam):
            continue
        v = out.setdefault(p['key'], {'same_dir': 0, 'manual': 0})
        v['same_dir'] += 1
        v['manual'] += int(p.get('reuse') in USER_PICK_REUSES)
    return out


def same_direction_peers(base: Path, ep: str, shot_id: str, role: str = 'start') -> list[dict]:
    """② 换图后「同向镜一起换」:本集同场景同光照方案里与这镜这角色同向、还不是用户手选的其它镜(按镜号排)。
    返回 [{shot_id, role, key, file, reuse, bearing_deg, pitch_deg, fill_pending, manual_needed}]。"""
    ep, shot_id = component(ep), component(shot_id)
    idx = load_episode_index(base, ep)
    rec = idx['shots'].get(shot_id) or {}
    me = next((p for p in rec.get('plates') or [] if isinstance(p, dict) and p.get('role') == role), None)
    if not me or not me.get('camera'):
        return []
    out = []
    for sh, r in sorted(idx['shots'].items()):
        if not isinstance(r, dict) or r.get('scene_id') != rec.get('scene_id') or r.get('lighting_scheme_id') != rec.get('lighting_scheme_id'):
            continue
        for p in r.get('plates') or []:
            if not isinstance(p, dict) or (sh == shot_id and p.get('role') == role) or p.get('reuse') in USER_PICK_REUSES:
                continue
            if not same_direction(p.get('camera') or {}, me['camera']):
                continue
            v = p.get('view') or {}
            out.append({'shot_id': sh, 'role': p.get('role') or 'start', 'key': p.get('key'), 'file': p.get('file'), 'reuse': p.get('reuse'),
                        'bearing_deg': (p.get('camera') or {}).get('bearing_deg'), 'pitch_deg': (p.get('camera') or {}).get('pitch_deg'),
                        'fill_pending': bool(v.get('fill_pending')), 'manual_needed': bool(v.get('manual_needed'))})
    return out


def ensure_grid9(base: Path, sid: str, scheme_key: str, scheme_id: str, *, scene: dict, layout: dict, axes, fmt: dict, style_doc: dict,
                 time_of_day: str, lighting: str, force: bool = False, dry_run: bool = False, seed=None, log=print,
                 cameras: list | None = None, layout_kind: str = 'center') -> list[dict]:
    """保证该场景该光照方案的九宫格已出并拆成 9 张背景图入库;已有且文件齐全(非 --force)直接返回库条目(不论当初哪种方式出的)。
    layout_kind='center'(默认,2026-10-04):中心点九宫格,cameras = 本集该场景该方案各镜机位事实(定站位/机高/第 9 格);
    layout_kind='views':原方案,按 layout.json#views 的 9 个语义机位。dry-run 只算机位/提示词,返回 pending 条目不落库。"""
    lib = load_library(base, sid)
    have = grid9_entries(lib, scheme_key)
    if len(have) == 9 and not force and all((base / e['file']).is_file() for e in have):
        return have
    ex, ez, texts = axes
    from modules.genmedia import generate_image, get_config, image_pref_env
    try:
        with image_pref_env('scenes'):
            cfg = get_config('image')
    except Exception:
        if not dry_run:
            raise
        cfg = None      # dry-run 允许没有生成模型配置:按默认上限算版式
    channel = {'provider': cfg.get('provider'), 'model': cfg.get('model')} if cfg else None
    max_pixels = grid_max_pixels(cfg)      # 整图按所选图像模型的最高分辨率出(2026-10-06)
    geom = grid_geometry(9, fmt, max_pixels)
    pw, ph = grid_tile_size(geom, fmt)
    stem = f'{scheme_key}_grid9'
    rel_dir = f'assets/concepts/scenes/{sid}/{PLATES_DIR}'
    sheet_rel, tmpl_rel = f'{rel_dir}/{stem}.png', f'{rel_dir}/{stem}.template.jpg'
    plan_file = base / 'assets/concepts/scenes' / sid / (layout.get('layout_top') or 'layout_top.png')
    if not plan_file.is_file():
        raise Grid9LayoutError(f'{sid}: 缺俯视图 {plan_file.relative_to(base)},九宫格模式要先出场景布局包')
    desc, scene_neg = scene_description(base, sid)
    negative = ', '.join(x for x in (plate_negative(style_doc.get('negative_prompt_en') or ''), scene_neg, NEGATIVE_GRID, NEGATIVE_MASTER) if x)
    plan_rel = str(plan_file.relative_to(base))
    use_seed = seed if seed is not None else __import__('random').randint(1, 2**31 - 1)
    now = dt.datetime.now().isoformat(timespec='seconds')
    center = None
    if layout_kind == 'center':
        if not cameras:
            raise Grid9LayoutError(f'{sid}: 中心点九宫格需要本集该场景的白模机位来定站位,当前没有机位')
        center = grid9c_views(scene, layout, fmt, axes, cameras)
        plan_rel = f'{rel_dir}/{stem}.plan.jpg'       # 标点俯视图(红点 + 八向箭头)
        prompt = build_grid9c_prompt(layout, scene, center, geom, style_doc.get('style_fragment_en') or '', lighting, desc, time_of_day)
        tiles = [{'tile': v['tile'], 'facts': v['facts'], 'view': {'card': v['card'], 'pitch_deg': v['pitch'], 'ahead_m': v['ahead_m']}} for v in center['views']]
        summary = (f"中心点:站位 {center['station']}({center['basis']});第 1–8 格每 45° 平视,第 9 格朝 {center['tilt']['card']}"
                   + (f" {'仰' if center['tilt']['pitch'] > 0 else '俯'} {abs(center['tilt']['pitch']):g}°" if center['tilt']['pitch'] else '')
                   + f"({center['tilt']['basis']})")
    else:
        views = grid9_views(layout, scene)
        facts_by_tile = {}
        for v in views:
            f = camera_facts({'position': v['position'], 'target': v['target'], 'fov': v['fov']}, fmt, ex, ez, texts)
            f['standing'] = standing_on(scene, layout, {'position': v['position'], 'target': v['target'], 'fov': v['fov']})
            facts_by_tile[v['tile']] = f
        prompt = build_grid9_prompt(layout, scene, views, geom, facts_by_tile, style_doc.get('style_fragment_en') or '', lighting, desc, time_of_day, texts)
        tiles = [{'tile': v['tile'], 'facts': facts_by_tile[v['tile']], 'view': {k: v[k] for k in ('camera_from', 'looking_at', 'size', 'angle', 'desc')}} for v in views]
        summary = 'layout.json#views:' + ', '.join(f"{v['tile']}:{v['camera_from']}→{v['looking_at']}/{v['size']}/{v['angle']}" for v in views)
    refs = [plan_rel, tmpl_rel]
    entries = []
    for t in tiles:
        i = t['tile'] - 1
        entries.append({'key': f'{stem}_t{t["tile"]}', 'grid9': True, 'master': False, 'file': f'{rel_dir}/{stem}_t{t["tile"]}.png',
                        'lighting_scheme_id': scheme_id, 'time_of_day': time_of_day, 'camera': t['facts'], 'size': f'{pw}x{ph}',
                        'seed': use_seed, 'refs': refs, 'prompt': prompt, 'negative': negative,
                        'pano_ref': {'kind': 'grid9', 'layout': layout_kind, 'sheet': sheet_rel, 'template': tmpl_rel, 'cols': geom['cols'], 'rows': geom['rows'],
                                     'tile': i, 'sheet_size': f"{geom['width']}x{geom['height']}", 'tile_native': f"{geom['tile_w']}x{geom['tile_h']}",
                                     'scheme': scheme_key, 'view': t['view'],
                                     **({'station': center['station'], 'plan': plan_rel} if center else {})},
                        'plate_mode': 'grid', 'written_at': now})
    log(f"== {sid} 九宫格 {stem}:{geom['cols']}x{geom['rows']} {geom['width']}x{geom['height']}"
        f"({(channel or {}).get('model') or '未取到图像模型'} 面积上限 {max_pixels:,} px),格 {geom['tile_w']}x{geom['tile_h']} → 拆后 {pw}x{ph};"
        f"方案 {scheme_key};参考图 = {'标点俯视图' if center else '俯视图'} + 版式模板;{summary}")
    if dry_run:
        log(prompt); log('refs: ' + json.dumps(refs, ensure_ascii=False))
        for e in entries:
            e['pending'] = True; e['dry_run'] = True
        return entries
    if center:
        mark_grid9c_plan(plan_file, scene, center['station'], center['edges'], base / plan_rel)
    compose_grid_sheet([], geom, base / tmpl_rel)
    generate_image(prompt, str(base / sheet_rel), negative=negative, refs=[str(base / r) for r in refs],
                   size=f"{geom['width']}x{geom['height']}", seed=use_seed)
    results = split_grid_sheet(base / sheet_rel, geom, [base / e['file'] for e in entries], (pw, ph))
    for e, r in zip(entries, results):
        e['pano_ref']['box'] = r['box']; e['channel'] = channel
        (base / e['file']).with_suffix('.json').write_text(json.dumps(e, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    (base / sheet_rel).with_suffix('.json').write_text(json.dumps(
        {'kind': 'grid9', 'layout': layout_kind, 'scene_id': sid, 'scheme': scheme_key, 'lighting_scheme_id': scheme_id, 'prompt': prompt, 'negative': negative,
         'refs': refs, 'seed': use_seed, 'channel': channel, 'geometry': geom, 'max_pixels': max_pixels,
         **({'station': center['station'], 'station_basis': center['basis'], 'tilt_tile': center['tilt'], 'plan_edges': center['edges']} if center else {}),
         'tiles': [{'tile': t['tile'], 'key': e['key'], **e['pano_ref']['view']} for t, e in zip(tiles, entries)],
         'written_at': now}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    with file_lock.locked(library_dir(base, sid)/'index.json.lock'):
        lib = load_library(base, sid)
        lib['plates'] = [e for e in lib['plates'] if not (e.get('grid9') and (e.get('pano_ref') or {}).get('scheme') == scheme_key)] + entries
        save_library(base, sid, lib)
    log(f'saved: {sheet_rel}(+9 格)')
    return entries


# ---------------------------------------------------------------- 九宫格格子重绘放大(2026-11-06)
# 宫格整图受所选图像模型单图像素上限约束(Seedream 5.0 Pro 4.62 MP → 3x3 每格原生约 882x494),拆格原本只做 Lanczos 插值到背景图规格,
# 视频模型拿到的是糊图。2026-11-06 用户拍板:被分镜实际选用的格子**默认自动**用场景图像模型(场景预览页「🎨 图像模型」,空则全局;
# 与出宫格同一个)以该格在宫格整图上的原生裁片为唯一参考图重绘放大,不设开关;模型不支持 / 出图失败 / 机检拒收 → 退回插值格、
# 在运行报告里标出(stats.grid9_upscale.fallback、CLI [grid9_upscale_fallback]),不让整次出图失败。
# 只放被选用的格:手动补图模式的占位格、不合适而改用补图的格不放;格子原生已够大(4K 上限模型出的宫格,格原生约 1681x944)不放。
# 结果原地覆盖格子文件(引用它的集索引 / 组 prompt 都不用动;插值版随时可从宫格整图按 pano_ref.box 重拆),库条目记 upscale{}。
GRID9_UPSCALE_MIN_FACTOR = 1.3     # 背景图规格(长边 1920)/ 格子原生宽 不到此倍数不放大;模型在该画幅下最大也放不到此倍数同样不放
GRID9_UPSCALE_COMPARE_W = 256      # 漂移机检:两图都缩到此宽、灰度、轻度模糊后比——只看构图与明暗分布,不看细节(细节本来就该补)
# 构图相关下限 / 平均灰度差上限 / 整体色偏上限(0..1)。2026-11-06 真测 6 格(Seedream 5.0 Pro,cartoon1 水彩 4 格 + fengshen3 CG 2 格):
# 合格 5 格 corr ≥ 0.9958、mad ≤ 0.0264、color ≤ 0.0267;cartoon1 SCN-0002 t1 构图不变但水彩被重画成照片(corr 0.944 / mad 0.124 / color 0.138)。
# 阈值取合格值约 2 倍余量;那次之后提示词加了「保持画风 / 介质」与项目画风句,同格重跑两次都保住水彩并合格
# (0.9959/0.0285/0.0288、0.9976/0.0251/0.0284),t8 用新提示词也合格(0.9942/0.0169/0.0023)
GRID9_UPSCALE_DRIFT = {'corr_min': 0.97, 'mad_max': 0.06, 'color_max': 0.06}
GRID9_UPSCALE_PROMPT = ('Reproduce [Image 1] exactly at a higher resolution: the same composition, framing, perspective, horizon line, '
                        'architecture, objects, materials, colours and lighting. Keep exactly the same art style, medium and rendering as '
                        '[Image 1]: the same palette, saturation, contrast, brushwork, linework and surface texture; a painted or illustrated '
                        'image stays painted or illustrated and must not become photographic, and a photographic or CG image stays so. '
                        'Add only fine detail and sharpness that is consistent with the original; do not add, remove, move, resize or '
                        'restyle anything. It is an empty background plate: keep it free of people and add no text, borders, frames or watermarks.')


def grid9_upscale_prompt(style: str = '') -> str:
    """格子放大提示词:固定句 + 项目画风句(bible/style.json#style_fragment_en,有则附上,帮模型认住画风不往写实跑)。
    画风句只许用来认介质(2026-11-06):项目画风常写着画面内容(fengshen3「云海横穿中景、体积光、空中飘粒」、alices「穆夏花藤纹饰、
    彩窗」),原样附上时真测模型照着往图里加云海 / 粒子 / 彩绘、甚至重新构图(corr 0.12),故明令不得添加其中提到而原图没有的东西;
    改后同批 fengshen3 两张 corr 0.9964 / 0.9983,cartoon1 水彩格 0.9969 仍保住水彩。"""
    style = ' '.join(str(style or '').split())
    return GRID9_UPSCALE_PROMPT + (' The project art style is quoted below only so you can recognise the medium and rendering of '
                                   '[Image 1]; do not add any object, ornament, light effect, weather, cloud, particle or depth layer '
                                   f'it mentions that is not already visible in [Image 1]: "{style}"' if style else '')


def grid9_tile_native(base: Path, entry: dict):
    """格子在宫格整图上的原生裁片(PIL RGB,按 pano_ref.box——拆格时已按模型实际返回尺寸换算过的像素框);缺整图 / box 返回 None。"""
    from PIL import Image
    pr = entry.get('pano_ref') or {}
    sheet, box = pr.get('sheet'), pr.get('box')
    if not sheet or not isinstance(box, (list, tuple)) or len(box) != 4 or not (base / sheet).is_file():
        return None
    try:
        with Image.open(base / sheet) as im:
            return im.convert('RGB').crop(tuple(int(v) for v in box))
    except Exception:  # noqa: BLE001  整图读不出(损坏 / 不是图片)按缺整图处理
        return None


def grid9_upscale_drift(native, out) -> dict:
    """放大结果相对原生裁片的漂移:corr = 构图相关(灰度 Pearson),mad = 平均灰度差,color = 整体色偏(RGB 均值差最大通道),都按 0..1。"""
    import numpy as np
    from PIL import Image, ImageFilter
    w = GRID9_UPSCALE_COMPARE_W
    h = max(8, round(w * native.height / native.width))

    def gray(im):
        return np.asarray(im.convert('L').resize((w, h), Image.LANCZOS).filter(ImageFilter.GaussianBlur(1.0)), dtype=np.float64)

    def mean_rgb(im):
        return np.asarray(im.convert('RGB').resize((32, 18), Image.LANCZOS), dtype=np.float64).reshape(-1, 3).mean(0)

    a, b = gray(native), gray(out)
    sa, sb = a.std(), b.std()
    corr = float(((a - a.mean()) * (b - b.mean())).mean() / (sa * sb)) if sa > 1e-6 and sb > 1e-6 else float(abs(sa - sb) < 1e-6)
    return {'corr': round(corr, 4), 'mad': round(float(np.abs(a - b).mean() / 255), 4),
            'color': round(float(np.abs(mean_rgb(native) - mean_rgb(out)).max() / 255), 4)}


def grid9_upscale_verdict(drift: dict) -> str:
    """漂移机检:'' = 通过;否则拒收原因(中文,进运行报告)。"""
    t = GRID9_UPSCALE_DRIFT
    bad = []
    if drift['corr'] < t['corr_min']:
        bad.append(f"构图相关 {drift['corr']} < {t['corr_min']}")
    if drift['mad'] > t['mad_max']:
        bad.append(f"平均灰度差 {drift['mad']} > {t['mad_max']}")
    if drift['color'] > t['color_max']:
        bad.append(f"色偏 {drift['color']} > {t['color_max']}")
    return ';'.join(bad)


def grid9_upscale_channel() -> dict:
    """场景图像模型(与出宫格同一个)的生效摘要 {provider, model, limits, ref_capacity};配置读不到时带 error。"""
    from modules import genmedia
    from modules.image_canvas import channel_facts
    try:
        with genmedia.image_pref_env('scenes'):
            return channel_facts('', '')
    except Exception as error:  # noqa: BLE001
        return {'provider': '', 'model': '', 'limits': {'mode': 'unknown'}, 'ref_capacity': 0, 'error': str(error)[:300]}


def grid9_upscale_needed(entry: dict) -> bool:
    """格子原生像素离背景图规格是否差到值得放大(按 pano_ref.box 的宽高;没有 box 的旧条目按需要算)。"""
    box = (entry.get('pano_ref') or {}).get('box')
    if not isinstance(box, (list, tuple)) or len(box) != 4 or box[2] <= box[0] or box[3] <= box[1]:
        return True
    nw, nh = box[2] - box[0], box[3] - box[1]
    return plate_size({'width': nw, 'height': nh})[0] / nw >= GRID9_UPSCALE_MIN_FACTOR


def _canvas_chain_plain(base: Path, created_by: dict) -> bool:
    """画板设为最终版的这一版,版本链上是否只有原图 + 非 AI 调整(裁剪 / 翻转 / 旋转 / 缩放 / 本机插值放大)。
    有过 AI 编辑 / 重绘放大 / 外部更新,或台账读不到 → False(像素已是模型出的或来历不明,不当插值格)。"""
    doc, vid = (created_by or {}).get('doc'), (created_by or {}).get('version')
    if not doc or not vid:
        return False
    try:
        hist = json.loads((base / 'assets/canvas' / str(doc) / 'history.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    by = {v.get('id'): v for v in hist.get('versions') or [] if isinstance(v, dict)}
    v, hops = by.get(vid), 0
    while v and hops < 500:
        op = v.get('op')
        if op == 'original':
            return True
        if op in ('edit', 'external') or (op == 'upscale' and v.get('provider') != 'local'):
            return False
        v, hops = by.get(v.get('parent')), hops + 1
    return False


def grid9_lowres_root(base: Path, sid: str, entry: dict | None, plates: list | None = None, _depth: int = 0) -> dict | None:
    """这张库图的像素是不是某个九宫格格子的插值版或其无 AI 派生(⧉ 复制出的副本、✂ 裁剪 / 翻转过的、画板里只做过「调整」后
    设为最终版的 _revN);是则返回那个格子的库条目,否则 None(母图、补图、手工截图、按意见重出、画板 AI 编辑过的都是全尺寸出的)。"""
    if not entry or _depth > 8:
        return None
    if entry.get('grid9'):
        return entry
    pr = entry.get('pano_ref') or {}
    plain = pr.get('kind') == 'copy' or (pr.get('kind') == 'revision' and (entry.get('created_by') or {}).get('source') == 'canvas'
                                          and _canvas_chain_plain(base, entry.get('created_by') or {}))
    if not plain or not pr.get('source_key'):
        return None
    if plates is None:
        plates = load_library(base, sid)['plates']
    src = next((e for e in plates if e.get('key') == pr['source_key']), None)
    return grid9_lowres_root(base, sid, src, plates, _depth + 1)


def _grid9_pristine(entry: dict, root: dict) -> bool:
    """格子本身且没被裁剪 / 翻转过:放大时以宫格整图上的原生裁片为参考;否则以这张图本身为参考(保住用户的裁剪 / 翻转)。"""
    return entry.get('key') == root.get('key') and not entry.get('original_file')


def _grid9_effective_native(base: Path, entry: dict, root: dict) -> tuple[int, int] | None:
    """这张图实际含有的像素量(按格子原生宽折算):格子本身 = 格框;派生图 = 格框宽 × 本图宽 / 拆格存盘宽(裁剪过的更少)。"""
    box = (root.get('pano_ref') or {}).get('box')
    if not isinstance(box, (list, tuple)) or len(box) != 4 or box[2] <= box[0] or box[3] <= box[1]:
        return None
    bw, bh = box[2] - box[0], box[3] - box[1]
    if _grid9_pristine(entry, root):
        return bw, bh
    try:
        from PIL import Image
        with Image.open(base / entry['file']) as im:
            w, h = im.size
    except Exception:  # noqa: BLE001
        return None
    nw = max(1, min(w, round(bw * w / plate_size({'width': bw, 'height': bh})[0])))
    return nw, max(1, round(nw * h / w))


def _grid9_target(entry: dict, nat: tuple[int, int]) -> tuple[int, int]:
    """放大目标:按这张图登记尺寸的画幅取分镜图规格(长边 1920);登记尺寸缺失按原生画幅。"""
    m = re.fullmatch(r'\s*(\d+)\s*x\s*(\d+)\s*', str(entry.get('size') or ''))
    return plate_size({'width': int(m.group(1)), 'height': int(m.group(2))} if m and int(m.group(2)) else {'width': nat[0], 'height': nat[1]})


def upscale_grid9_tile(base: Path, sid: str, entry: dict, *, channel: dict, seed=None, generate=None, log=print, style: str = '',
                      root: dict | None = None) -> dict:
    """把一个格子用场景图像模型重绘放大,通过漂移机检就原地覆盖格子文件。不抛异常,返回记录:
    status = done 已放大 / not_needed 原生已够大 / skipped 没出图(模型不支持、缺宫格整图)/ failed 出图报错 / rejected 出了图但机检不过;
    后三种格子保持插值版。attempted = 本次真发了出图请求(计入 --max-new 预算)。generate 可注入(测试不联网)。"""
    from PIL import Image
    from modules import genmedia
    key = entry['key']
    rec = {'provider': channel.get('provider') or '', 'model': channel.get('model') or '',
           'at': dt.datetime.now().isoformat(timespec='seconds'), 'attempted': False}

    def result(status, reason='', **kw):
        return {'status': status, 'reason': reason, **rec, **kw}

    root = root or entry
    if _grid9_pristine(entry, root):
        native = grid9_tile_native(base, entry)          # 格子本身:宫格整图上的原生裁片
        if native is None:
            return result('skipped', '缺宫格整图或格框(pano_ref.sheet / box),取不到原生裁片')
        nw, nh = native.size
    else:
        try:                                             # 派生图 / 裁剪翻转过的格子:以这张图本身为参考,保住用户的改动
            with Image.open(base / entry['file']) as im:
                native = im.convert('RGB')
        except Exception:  # noqa: BLE001
            return result('skipped', f"读不出 {entry.get('file')}")
        nat = _grid9_effective_native(base, entry, root)
        if nat is None:
            return result('skipped', f"来源格子 {root.get('key')} 缺格框(pano_ref.box),算不出原生分辨率")
        nw, nh = nat
    # 目标画幅按这张图登记的尺寸(拆格时已按版式画幅存,16:9;2026-10-09 前竖屏项目的旧格子是 9:16;裁剪过的按裁后画幅)
    tw, th = _grid9_target(entry, (nw, nh))
    if tw / nw < GRID9_UPSCALE_MIN_FACTOR:
        return result('not_needed', f'格子原生 {nw}x{nh} 已接近背景图规格 {tw}x{th}', native=[nw, nh])
    if channel.get('error'):
        return result('skipped', f"场景图像模型读不到:{channel['error']}", native=[nw, nh])
    if channel.get('ref_capacity') == 0:
        return result('skipped', f"场景图像渠道 {rec['provider'] or '(未知)'} 没有配置图生图,无法以格子为参考放大", native=[nw, nh])
    rw, rh = genmedia.fit_image_request(channel.get('limits') or {}, tw, th)
    if rw / nw < GRID9_UPSCALE_MIN_FACTOR:
        return result('skipped', f"{rec['provider']} {rec['model']} 在这个画幅下最大 {rw}x{rh},放不大格子原生 {nw}x{nh}", native=[nw, nh])
    d = library_dir(base, sid)
    src, raw, rejected = d / f'{key}.upscale_src.jpg', d / f'{key}.upscale.png', d / f'{key}.upscale_rejected.png'
    native.save(src, format='JPEG', quality=95)
    if seed is None:
        import random
        seed = random.randint(1, 2 ** 31 - 1)
    rec.update({'attempted': True, 'native': [nw, nh], 'requested': [rw, rh], 'seed': seed})
    log(f"== {sid} 九宫格格子放大 {key}:{rec['provider']} {rec['model'] or '(默认模型)'},原生 {nw}x{nh} → 请求 {rw}x{rh}")
    try:
        with genmedia.image_pref_env('scenes'):
            (generate or genmedia.generate_image)(grid9_upscale_prompt(style), str(raw), negative=entry.get('negative') or '',
                                                   refs=[str(src)], size=f'{rw}x{rh}', seed=seed)
        with Image.open(raw) as im:
            got = im.convert('RGB')
    except Exception as error:  # noqa: BLE001
        raw.unlink(missing_ok=True)
        return result('failed', f'出图失败 {str(error)[:300]}')
    finally:
        src.unlink(missing_ok=True)
    rec['model_size'] = list(got.size)

    def reject(why, **kw):
        raw.replace(rejected)     # 留一份被拒的结果供人工核对(场景预览只按库条目列背景图,不会显示它)
        return result('rejected', why, rejected_file=str(rejected.relative_to(base)), **kw)

    if abs(got.width / got.height - tw / th) > GRID_ASPECT_TOLERANCE * (tw / th):
        return reject(f'返回 {got.width}x{got.height},画幅与格子 {tw}x{th} 不符')
    if got.width < nw * GRID9_UPSCALE_MIN_FACTOR:
        return reject(f'返回 {got.width}x{got.height},没有按请求尺寸放大')
    if got.width * got.height > rw * rh * 1.02:
        got = got.resize((rw, rh), Image.LANCZOS)
    drift = grid9_upscale_drift(native, got)
    why = grid9_upscale_verdict(drift)
    if why:
        return reject(f'漂移机检不过:{why}', drift=drift)
    tmp = d / f'{key}.upscale_out.jpg'
    got.save(tmp, format='JPEG', quality=GRID_TILE_JPEG_QUALITY)
    os.replace(tmp, base / entry['file'])          # 先写临时文件再替换:进程中途被杀也不会留下半张格子
    raw.unlink(missing_ok=True)
    rejected.unlink(missing_ok=True)
    return result('done', size=list(got.size), factor=round(got.width / nw, 2), drift=drift)


def record_grid9_upscale(base: Path, sid: str, key: str, rec: dict, lib: dict | None = None) -> None:
    """放大记录写进库条目 upscale(重读磁盘库只改这一条,与 upsert_library_entry 同一把锁)与格子旁的 .json;done 时同步 size。
    传 lib 时同步改这份内存副本(本次运行后续还会整份写库)。"""
    keep = {k: v for k, v in rec.items() if k != 'attempted'}

    def patch(entries):
        for e in entries:
            if e.get('key') == key:
                e['upscale'] = keep
                if rec['status'] == 'done':
                    e['size'] = f"{rec['size'][0]}x{rec['size'][1]}"
                return e
        return None

    d = library_dir(base, sid)
    with file_lock.locked(d / 'index.json.lock'):
        fresh = load_library(base, sid)
        entry = patch(fresh['plates'])
        if entry is None:
            return
        save_library(base, sid, fresh)
    side = (base / entry['file']).with_suffix('.json')
    if side.is_file():
        try:
            meta = json.loads(side.read_text(encoding='utf-8'))
            patch([meta])
            side.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        except (OSError, ValueError):
            pass
    if lib is not None:
        patch(lib['plates'])


GRID9_UPSCALE_RUNNING_STALE_S = 30 * 60   # 「放大中」标记超过这么久(或记的进程已不在)按失效处理


def _upscale_marker(base: Path, sid: str, key: str) -> Path:
    return library_dir(base, sid) / f'{key}.upscale.running'


def _pid_alive(pid) -> bool:
    if os.name == 'nt':        # Windows 上 os.kill(pid, 0) 会结束进程,不探活,只按时间判
        return True
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except (PermissionError, ValueError, TypeError):
        return True
    except OSError:
        return False
    return True


def grid9_upscale_running(base: Path, sid: str, key: str) -> dict | None:
    """这一格是否正在放大(任一路径持锁时写的标记 <key>.upscale.running;进程已不在或超时的标记不算)。"""
    m = _upscale_marker(base, sid, key)
    try:
        age = time.time() - m.stat().st_mtime
        info = json.loads(m.read_text(encoding='utf-8') or '{}')
    except (OSError, ValueError):
        return None
    if age > GRID9_UPSCALE_RUNNING_STALE_S or (info.get('pid') and not _pid_alive(info['pid'])):
        return None
    return info if isinstance(info, dict) else {}


def grid9_upscale_precheck(base: Path, entry: dict, root: dict | None = None) -> tuple[str, str]:
    """不看模型、不花钱的预判:done 已放大 / not_needed 原生已够(或不是格子及其派生)/ skipped 缺宫格整图、格框或文件 / todo 要放。
    root = grid9_lowres_root 找到的来源格子(缺省:entry 本身是格子时取它自己)。"""
    prev = entry.get('upscale') or {}
    if prev.get('status') == 'done' and entry.get('file') and (base / entry['file']).is_file():
        return 'done', ''
    root = root or (entry if entry.get('grid9') else None)
    if root is None:
        return 'not_needed', ''
    if _grid9_pristine(entry, root):
        if not grid9_upscale_needed(entry):
            return 'not_needed', ''
        pr = entry.get('pano_ref') or {}
        if not (pr.get('sheet') and isinstance(pr.get('box'), (list, tuple)) and (base / pr['sheet']).is_file()):
            return 'skipped', '缺宫格整图或格框(pano_ref.sheet / box),取不到原生裁片'
        return 'todo', ''
    nat = _grid9_effective_native(base, entry, root)
    if nat is None:
        return 'skipped', f"来源格子 {root.get('key')} 缺格框或 {entry.get('file')} 读不出,算不出原生分辨率"
    if _grid9_target(entry, nat)[0] / nat[0] < GRID9_UPSCALE_MIN_FACTOR:
        return 'not_needed', ''
    return 'todo', ''


def _rejected_before(prev: dict, channel: dict) -> bool:
    return prev.get('status') == 'rejected' and (prev.get('provider'), prev.get('model')) == (channel.get('provider'), channel.get('model'))


def grid9_upscale_state(base: Path, sid: str, entry: dict | None, plates: list | None = None) -> dict | None:
    """预览页显示用:不是格子及其无 AI 派生 / 原生已够 → None;否则 {state: running | done | interpolated, reason?}。"""
    root = grid9_lowres_root(base, sid, entry, plates)
    if root is None:
        return None
    if grid9_upscale_running(base, sid, entry.get('key') or ''):
        return {'state': 'running'}
    state, why = grid9_upscale_precheck(base, entry, root)
    if state == 'done':
        return {'state': 'done'}
    if state == 'not_needed':
        return None
    prev = entry.get('upscale') or {}
    return {'state': 'interpolated', 'status': prev.get('status') or '',
            'reason': why or (prev.get('reason') if prev.get('status') in ('failed', 'rejected') else '') or ''}


def ensure_grid9_tile_upscaled(base: Path, sid: str, key: str, *, channel: dict | None = None, generate=None, log=print,
                               style: str | None = None, source: str = '', lib: dict | None = None) -> dict:
    """单格放大的唯一入口——出图收尾(render_shot_plates)、分镜预览换图后台(code/upscale_grid9_tile.py)、视频生成前
    (genmedia.generate_video → upscale_plate_refs_before_video)三路共用。按格加锁(<key>.upscale.lock),锁内重读库条目:
    别的进程刚放完的直接沿用(status reused),同一模型此前机检拒收的不再花钱(status rejected、previous)。持锁期间写
    「放大中」标记供预览页显示。不抛异常;done / failed / rejected 落库(传 lib 时同步内存副本)。"""
    with file_lock.locked(library_dir(base, sid) / f'{key}.upscale.lock'):
        plates = load_library(base, sid)['plates']
        cur = next((e for e in plates if e.get('key') == key), None)
        root = grid9_lowres_root(base, sid, cur, plates)
        if root is None:
            return {'status': 'skipped', 'reason': f'{sid} 库里的 {key} 不是九宫格格子(或其无 AI 派生图)', 'attempted': False}
        state, why = grid9_upscale_precheck(base, cur, root)
        if state == 'done':
            return {'status': 'reused', 'reason': '', 'attempted': False, 'size': (cur.get('upscale') or {}).get('size')}
        if state != 'todo':
            return {'status': state, 'reason': why, 'attempted': False}
        if channel is None:
            channel = grid9_upscale_channel()
        prev = cur.get('upscale') or {}
        if _rejected_before(prev, channel):
            return {'status': 'rejected', 'reason': f"此前机检拒收({prev.get('reason')}),同一模型不再自动重试",
                    'attempted': False, 'previous': True}
        if style is None:
            style = (read(base / 'bible/style.json', {}) or {}).get('style_fragment_en') or ''
        marker = _upscale_marker(base, sid, key)
        try:
            marker.write_text(json.dumps({'pid': os.getpid(), 'at': dt.datetime.now().isoformat(timespec='seconds'), 'source': source},
                                         ensure_ascii=False), encoding='utf-8')
        except OSError:
            pass
        try:
            rec = upscale_grid9_tile(base, sid, cur, channel=channel, log=log, generate=generate, style=style, root=root)
        except Exception as error:  # noqa: BLE001  兜底:放大无论出什么错都只退回插值格
            rec = {'status': 'failed', 'reason': f'放大异常 {str(error)[:300]}', 'attempted': True,
                   'provider': channel.get('provider') or '', 'model': channel.get('model') or '',
                   'at': dt.datetime.now().isoformat(timespec='seconds')}
        finally:
            marker.unlink(missing_ok=True)
        if rec['status'] in ('done', 'failed', 'rejected'):
            record_grid9_upscale(base, sid, key, {**rec, **({'source': source} if source else {})}, lib)
        return rec


def upscale_used_grid9_tiles(base: Path, decisions: list, libs: dict, *, dry_run: bool = False, budget: int | None = None,
                             log=print, generate=None, channel: dict | None = None) -> dict:
    """本次运行里被分镜用到的九宫格格子逐个重绘放大(见上方段首说明)。「用到」= 集索引条目指着库里一张格子的原文件,
    不论怎么选上的(自动选格、分镜预览「换图」手选的都算,2026-11-06);手动补图模式的占位格不算。
    budget = 本次还能发几次出图请求(--max-new 余量,None 不限),用完的记 deferred(调用方计入 pending_new → 退出码 3)。
    重试规则:failed(出图报错)下次运行重试;rejected(机检拒收,每次都计费)同一渠道 / 模型不再自动重试,换了场景图像模型才重试;
    skipped 不落库、每次重新判(不花钱)。返回运行报告 {done, reused, not_needed, fallback, deferred, planned}。"""
    report = {'done': [], 'reused': [], 'not_needed': [], 'fallback': [], 'deferred': [], 'planned': []}
    style = (read(base / 'bible/style.json', {}) or {}).get('style_fragment_en') or ''
    used = {}
    for d in decisions:
        e = d.get('entry') or {}
        if not e.get('key') or not d.get('file') or d['file'] != e.get('file'):
            continue
        if (d.get('view') or {}).get('manual_needed') or (d.get('view') or {}).get('fill_pending'):   # 占位格:等用户截图 / 等补图指令,不花钱放大
            continue
        root = grid9_lowres_root(base, d['scene_id'], e, (libs.get(d['scene_id']) or {}).get('plates'))
        if root is None:
            continue
        used.setdefault((d['scene_id'], e['key']), {'entry': e, 'root': root, 'shots': []})['shots'].append(f"{d['shot_id']}:{d['role']}")
    for (sid, key), u in sorted(used.items()):
        cur = next((x for x in (libs.get(sid) or {}).get('plates', []) if x.get('key') == key), None) or u['entry']
        item = {'scene_id': sid, 'key': key, 'shots': u['shots']}
        state, why = grid9_upscale_precheck(base, cur, u['root'])
        if state == 'done':
            report['reused'].append(key)
            continue
        if state == 'not_needed':
            report['not_needed'].append(key)
            continue
        if state == 'skipped':
            report['fallback'].append({**item, 'status': 'skipped', 'reason': why})
            continue
        if dry_run:
            report['planned'].append(item)
            continue
        if channel is None:
            channel = grid9_upscale_channel()
        if _rejected_before(cur.get('upscale') or {}, channel):
            report['fallback'].append({**item, 'status': 'rejected',
                                       'reason': f"此前机检拒收({(cur.get('upscale') or {}).get('reason')}),同一模型不再自动重试"})
            continue
        if budget is not None and budget <= 0:
            report['deferred'].append(item)
            continue
        rec = ensure_grid9_tile_upscaled(base, sid, key, channel=channel, generate=generate, log=log, style=style,
                                         source='render_shot_plates', lib=libs.get(sid))
        if rec.get('attempted') and budget is not None:
            budget -= 1
        if rec['status'] == 'done':
            report['done'].append({**item, 'size': rec['size'], 'factor': rec['factor'], 'drift': rec['drift']})
            log(f"saved: {cur['file']}({rec['native'][0]}x{rec['native'][1]} → {rec['size'][0]}x{rec['size'][1]},漂移 {rec['drift']})")
        elif rec['status'] == 'reused':             # 等锁期间别的进程(换图后台 / 视频生成前)已放好
            report['reused'].append(key)
        elif rec['status'] == 'not_needed':
            report['not_needed'].append(key)
        else:
            report['fallback'].append({**item, 'status': rec['status'], 'reason': rec['reason'],
                                       **({'rejected_file': rec['rejected_file']} if rec.get('rejected_file') else {})})
            log(f"   ↳ {key} 放大未成,沿用插值格:{rec['reason']}")
    return report


_PLATE_REF_RE = re.compile(r'^(?P<base>.+)/assets/concepts/scenes/(?P<sid>[^/]+)/' + re.escape(PLATES_DIR) + r'/(?P<name>[^/]+)$')


def upscale_plate_refs_before_video(refs, *, log=print, generate=None, channel: dict | None = None, max_workers: int = 3) -> list[dict]:
    """视频生成前(genmedia.generate_video 调,2026-11-06):refs 里凡是还没放大的九宫格格子,先就地放大再交给视频模型
    (换图后两三分钟内就点生成、或存量项目没重跑出图时也不漏)。多格并行(≤ max_workers,外层先固定场景图像模型的环境变量,
    线程间不互相还原)。放大不成只打印 [grid9_upscale_fallback]、照常用插值格出视频,绝不抛异常。返回逐格结果。"""
    tiles = {}
    for r in refs or []:
        try:
            m = _PLATE_REF_RE.match(Path(str(r)).expanduser().resolve().as_posix())
        except (OSError, ValueError):
            m = None
        if not m:
            continue
        base, sid = Path(m.group('base')), m.group('sid')
        rel = f"assets/concepts/scenes/{sid}/{PLATES_DIR}/{m.group('name')}"
        try:
            plates = load_library(base, sid)['plates']
            e = next((x for x in plates if x.get('file') == rel), None)
            root = grid9_lowres_root(base, sid, e, plates)
        except Exception:  # noqa: BLE001
            e = root = None
        if e and root:
            tiles.setdefault((str(base), sid, e['key']), (base, sid, e, root))
    results = []
    todo = []
    for base, sid, e, root in tiles.values():
        state, why = grid9_upscale_precheck(base, e, root)
        if state == 'todo':
            todo.append((base, sid, e))
        elif state == 'skipped':
            results.append({'scene_id': sid, 'key': e['key'], 'status': 'skipped', 'reason': why})
    if todo:
        from concurrent.futures import ThreadPoolExecutor
        from modules import genmedia
        with genmedia.image_pref_env('scenes'):
            ch = channel or grid9_upscale_channel()
            log(f"[shot_plates] 视频参考图里有 {len(todo)} 张九宫格格子还是插值版,先用场景图像模型 {ch.get('provider')} "
                f"{ch.get('model') or ''} 放大(每张约 1.5–3 分钟,并行 {min(max_workers, len(todo))})")
            with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(todo)))) as ex:
                futs = [(sid, e, ex.submit(ensure_grid9_tile_upscaled, base, sid, e['key'], channel=ch, generate=generate,
                                           log=log, source='video')) for base, sid, e in todo]
                for sid, e, f in futs:
                    try:
                        rec = f.result()
                    except Exception as error:  # noqa: BLE001
                        rec = {'status': 'failed', 'reason': str(error)[:300]}
                    results.append({'scene_id': sid, 'key': e['key'], 'status': rec.get('status'), 'reason': rec.get('reason') or ''})
    for x in results:
        if x['status'] in ('done', 'reused'):
            log(f"[shot_plates] 九宫格格子 {x['scene_id']}/{x['key']} 已放大,视频用放大后的背景图")
        elif x['status'] != 'not_needed':
            log(f"[grid9_upscale_fallback] 九宫格格子 {x['scene_id']}/{x['key']} 没能放大,本次视频沿用插值格:{x['reason']}")
    return results


# ---------------------------------------------------------------- master plate geometry(同机位纯旋转单应)
def camera_basis(cam: dict):
    """cam={'position','target'} → (f 前, r 右, u 上) 单位向量,约定同 projector / scene_panos._view_rays。"""
    f = norm(sub(cam['target'], cam['position']))
    r = norm(cross(f, [0, 1, 0])); u = cross(r, f)
    return f, r, u


def cam_of_facts(facts: dict) -> dict:
    return {'position': list(facts['position']), 'target': list(facts['target']), 'fov_v_deg': float(facts['fov_v_deg'])}


def _tans(cam: dict, aspect: float):
    tv = math.tan(math.radians(float(cam['fov_v_deg'])/2))
    return tv, tv*aspect


def entry_aspect(entry: dict, default: float = PLATE_ASPECT) -> float:
    """库条目图片的宽高比:按条目 size(WxH)取,缺省 default。2026-10-09 前按项目画幅出的旧图(如竖屏 1080x1920)按其实际画幅判。"""
    m = re.fullmatch(r'\s*(\d+)\s*x\s*(\d+)\s*', str(entry.get('size') or ''))
    return int(m.group(1)) / int(m.group(2)) if m and int(m.group(2)) else default


def plate_fov_v(fov_v: float, shot_aspect: float, plate_aspect: float = PLATE_ASPECT) -> float:
    """同轴装得下本镜画幅所需的背景图垂直视场:本镜不比背景图宽 → 同 fov_v;更宽(如 2.39:1)→ 放宽到水平视场装得下。"""
    if shot_aspect <= plate_aspect:
        return float(fov_v)
    return math.degrees(2 * math.atan(math.tan(math.radians(fov_v / 2)) * shot_aspect / plate_aspect))


def aspect_view(shot_aspect: float, plate_aspect: float = PLATE_ASPECT) -> dict:
    """背景图与本镜画幅不同、视场同轴装得下(plate_fov_v)时,本镜在背景图里占的高 / 宽比例({fraction, fraction_w,
    aspect_only: True});画幅相同返回 {}(组 prompt 文案保持原样)。九宫格格子 / 补图 / 手工截图按此近似记录。"""
    if abs(shot_aspect / plate_aspect - 1) <= .01:
        return {}
    if shot_aspect < plate_aspect:
        return {'fraction': 1.0, 'fraction_w': round(shot_aspect / plate_aspect, 3), 'aspect_only': True}
    return {'fraction': round(plate_aspect / shot_aspect, 3), 'fraction_w': 1.0, 'aspect_only': True}


def view_fits(master_cam: dict, shot_cam: dict, aspect: float, margin: float = 0.0, master_aspect: float | None = None) -> bool:
    """分镜视锥(四角)是否整个落在母图画幅内(纯旋转:直线保持直线,查四角即够)。margin 为 NDC 内缩。
    aspect = 本镜(项目)画幅;master_aspect = 母图画幅(缺省同 aspect;母图固定 16:9 后两者可以不同)。"""
    f1, r1, u1 = camera_basis(master_cam); f2, r2, u2 = camera_basis(shot_cam)
    tv1, th1 = _tans(master_cam, aspect if master_aspect is None else master_aspect); tv2, th2 = _tans(shot_cam, aspect)
    for sx in (-1, 1):
        for sy in (-1, 1):
            d = [f2[i] + sx*th2*r2[i] + sy*tv2*u2[i] for i in range(3)]
            z = dot(d, f1)
            if z <= 1e-9 or abs(dot(d, r1)/z/th1) > 1 - margin or abs(dot(d, u1)/z/tv1) > 1 - margin:
                return False
    return True


def view_info(master: dict, facts: dict, aspect: float | None = None) -> dict:
    """本镜在母图里的位置(只记录,不裁切;2026-09-14 三订):本镜视场占母图的比例与朝向/俯仰偏差,供预览与排查。
    aspect = 本镜(项目)画幅;与母图画幅(entry_aspect)不同时另记 fraction_w(占母图宽的比例,fraction 为占高的比例)。"""
    mc = master['camera']
    frac = math.tan(math.radians(facts['fov_v_deg']/2))/math.tan(math.radians(mc['fov_v_deg']/2))
    out = {'master_key': master['key'], 'master_fov': mc['fov_v_deg'], 'fov': facts['fov_v_deg'], 'fraction': round(frac, 3),
           'bearing_delta_deg': round(((facts['bearing_deg'] - mc['bearing_deg'] + 180) % 360) - 180, 1),   # 带符号:正 = 本镜视轴在母图右侧
           'pitch_delta_deg': round(facts['pitch_deg'] - mc.get('pitch_deg', 0), 1),
           'distance_m': round(math.dist(mc['position'], facts['position']), 2)}
    ma = entry_aspect(master)
    if aspect and abs(aspect / ma - 1) > .01:
        out['fraction_w'] = round(frac * aspect / ma, 3)
    return out


def same_station(station: dict, facts: dict) -> bool:
    """分镜机位 facts 能否用 station(母图机位:position/height_class)的母图:水平距 ≤ MASTER_POSITION_M 且 ≤ 主体距离 × MASTER_POSITION_RATIO,
    机高差 ≤ MASTER_HEIGHT_M,贴地机位只与贴地合。"""
    sp, fp = station['position'], facts['position']
    if (station.get('height_class', height_class(sp[1])) == 0) != (facts['height_class'] == 0):
        return False
    if abs(sp[1] - fp[1]) > MASTER_HEIGHT_M:
        return False
    dist = math.hypot(sp[0] - fp[0], sp[2] - fp[2])
    return dist <= MASTER_POSITION_M and dist <= MASTER_POSITION_RATIO * (facts.get('subject_distance_m') or 1e9)


def find_master(lib: dict, scheme: str, facts: dict, aspect: float, base: Path, require_file: bool = True):
    """找能派生本镜的母图:同方案、同一机位范围(same_station)、本镜视锥整个落在母图画幅内;多个取最近/最同轴的。"""
    best = None
    shot_cam = cam_of_facts(facts)
    for e in lib.get('plates', []):
        c = e.get('camera') or {}
        if not is_master(e) or e.get('lighting_scheme_id') != scheme or not same_station(c, facts):
            continue
        if require_file and not e.get('pending') and not (base/e['file']).is_file():
            continue
        if not view_fits(cam_of_facts(c), shot_cam, aspect, master_aspect=entry_aspect(e)):
            continue
        dist = math.dist(c['position'], facts['position'])
        score = dist + angle_diff(c['bearing_deg'], facts['bearing_deg'])/90
        if best is None or score < best[0]:
            best = (score, e)
    return best[1] if best else None


def plan_master(job: dict, peers: list, aspect: float, master_aspect: float = PLATE_ASPECT) -> dict:
    """母图机位 {'position','target','fov'}:视场 ≥ MASTER_FOV_V_DEG 且 ≥ 本镜视场 + 余量;朝向/俯仰取「同一机位范围内待出各镜」的
    平均方向,装不下的同伴逐个剔除(先剔离均值最远的);位置取留下各镜机位的质心(离质心超出 same_station 的再剔除),最少剩本镜自己。
    aspect = 本镜(项目)画幅,master_aspect = 母图画幅(固定 16:9);本镜比母图宽时「本镜视场」按 plate_fov_v 换算成母图垂直视场。"""
    def need(j):
        return plate_fov_v(j['facts']['fov_v_deg'], aspect, master_aspect) + MASTER_FOV_MARGIN_DEG
    fov = max(MASTER_FOV_V_DEG, need(job))
    reach = job['facts']['subject_distance_m'] or 1.0
    def direction(j):
        return norm(sub(j['facts']['target'], j['facts']['position']))
    def centroid(js):
        return [sum(j['facts']['position'][i] for j in js)/len(js) for i in range(3)]
    group = [job] + [p for p in peers if need(p) <= fov and same_station(job['facts'], p['facts'])]
    while True:
        # ① 方向:均值方向下装不下的逐个剔除
        while True:
            mean = [sum(direction(j)[i] for j in group) for i in range(3)]
            mean = norm(mean) if math.hypot(*mean) > 1e-6 else direction(job)
            pos = centroid(group)
            cam = {'position': pos, 'target': [pos[i] + mean[i]*reach for i in range(3)], 'fov_v_deg': fov}
            bad = [j for j in group if not view_fits(cam, cam_of_facts(j['facts']), aspect, master_aspect=master_aspect)]
            if not bad or len(group) == 1:
                if bad:   # 只剩本镜仍装不下(不会发生:视场 ≥ 本镜 + 余量且同轴),兜底同轴
                    cam['target'] = [pos[i] + direction(job)[i]*reach for i in range(3)]
                break
            group.remove(max((j for j in group if j is not job), key=lambda j: -dot(direction(j), mean)))
        # ② 位置:离质心超出机位范围的剔除(本镜自己不剔),有剔除则回到 ① 重算
        station = {'position': pos, 'height_class': height_class(pos[1])}
        kept = [j for j in group if j is job or same_station(station, j['facts'])]
        if len(kept) == len(group):
            break
        group = kept
    return {'position': cam['position'], 'target': cam['target'], 'fov': fov}


# ---------------------------------------------------------------- whitebox clean frames
def render_clean_frames(base: Path, episode: dict, requests: list, width: int, height: int):
    """一次浏览器会话渲多帧干净白模(隐藏人物/群演,保留几何与道具)。requests=[{'group_id','t','output'(Path)}]。"""
    from modules.whitebox_export import STATIC
    from playwright.sync_api import sync_playwright
    by_group = {}
    for r in requests:
        by_group.setdefault(r['group_id'], []).append(r)
    groups = []
    for gid in by_group:
        g = copy.deepcopy(next(x for x in episode['groups'] if x['group_id'] == gid))
        g['actors'] = []; g['extras'] = []
        for prop in g.get('props', []):
            prop.pop('projection_screen', None)
        groups.append(g)
    scenes = {g['scene_id']: episode['scenes'][g['scene_id']] for g in groups}
    payload = {'episode': {'scenes': scenes, 'groups': groups}, 'width': width, 'height': height}
    kwargs = {'headless': True, 'args': ['--enable-webgl', '--use-angle=swiftshader', '--enable-unsafe-swiftshader',
                                          '--allow-file-access-from-files']}
    if os.environ.get('VIDEOAGENTS_CHROMIUM'):
        kwargs['executable_path'] = os.environ['VIDEOAGENTS_CHROMIUM']
    with sync_playwright() as p:
        browser = p.chromium.launch(**kwargs)
        try:
            page = browser.new_page(viewport={'width': width, 'height': height})
            page.add_init_script('window.whiteboxExportData = ' + json.dumps(payload, ensure_ascii=False) + ';')
            page.goto((STATIC/'whitebox-export.html').as_uri())
            page.wait_for_function('window.whiteboxReady === true', timeout=60000)
            for gid, reqs in by_group.items():
                page.evaluate('(gid)=>window.whiteboxExport.load(gid)', gid)
                for r in reqs:
                    if r.get('camera'):   # 九宫格模式(2026-09-25):按指定机位(母图机位)渲,不用该时刻的分镜机位
                        frame = page.evaluate('(o)=>window.whiteboxExport.frameAt(o.t, o.camera)',
                                              {'t': r['t'], 'camera': {'position': list(r['camera']['position']),
                                                                       'target': list(r['camera']['target']), 'fov': float(r['camera']['fov'])}})
                    else:
                        frame = page.evaluate('(t)=>window.whiteboxExport.frame(t)', r['t'])
                    Path(r['output']).parent.mkdir(parents=True, exist_ok=True)
                    Path(r['output']).write_bytes(base64.b64decode(frame))
        finally:
            browser.close()


# ---------------------------------------------------------------- prompt
def lighting_fragment(base: Path, sid: str, scheme_id: str) -> str:
    doc = read(base/'bible/scenes'/sid/'lighting.json', {}) or {}
    for s in doc.get('schemes', []):
        if s.get('scheme_id') == scheme_id or s.get('id') == scheme_id:
            return s.get('prompt_fragment_en') or ''
    return ''


def scene_description(base: Path, sid: str) -> tuple[str, str]:
    """(场景描述, 场景负面) —— 取 architecture.json 的 form/arch_style/scale/materials/details/negative。"""
    arch = read(base/'bible/scenes'/sid/'architecture.json', {}) or {}
    def flat(v):
        if isinstance(v, str):
            return v.strip()
        if isinstance(v, list):
            return '; '.join(flat(x) for x in v if flat(x))
        if isinstance(v, dict):
            return '; '.join(flat(x) for x in v.values() if flat(x))
        return ''
    parts = [flat(arch.get(k)) for k in ('form', 'arch_style', 'era_region', 'scale', 'materials', 'details')]
    desc = ' '.join(p.rstrip('.。;') + '.' for p in parts if p)
    return desc[:1200], flat(arch.get('negative'))[:600]


def build_prompt(facts, phrases, shot, group, scene, layout, style, lighting, desc, role, sun=None, out_of_frame=None, sibling=False, ref_kind='pano'):
    """母图提示词(2026-09-14):facts 为母图机位事实(广角);镜头口径按视场写(不用人物景别词),要求全画幅深焦清晰、
    视场以重投影图为准不外扩——母图之后按各镜裁窄,画外多画的天花/家具会随裁切进画。"""
    size = lens_word(facts['fov_h_deg'])
    name = re.sub(r'[(（].*?[)）]', '', layout.get('scene_name_en') or scene.get('name') or scene['scene_id']).strip()
    head = f"Empty location background plate for one film shot, photographed with nobody present. Location: {name}."
    head += f" Time of day: {group.get('time_of_day', '')}."
    if lighting:
        head += f" Lighting: {lighting}."
    cam = (f"Camera ({'end of the camera move' if role == 'end' else 'start of the shot'}): {size}, "
           f"{facts['lens_mm_equiv']}mm-equivalent lens ({facts['fov_h_deg']} degrees horizontal field of view), "
           f"camera height {facts['height_m']} m ({facts['height_word']}), "
           f"{facts['tilt_word']}, standing {facts['standing']}, facing {facts['facing']}. ")
    if facts['facing_desc']:
        cam += f"Looking {facts['facing_cardinal']}: {facts['facing_desc']}. "
    cam += f"Frame left is {facts['frame_left']}, frame right is {facts['frame_right']}; behind the camera, out of frame, lies {facts['behind']}"
    cam += (f" ({facts['behind_desc']})" if facts['behind_desc'] else '') + '.'
    if sun:
        cam += f" The low sun is in the {sun['compass']}, {sun['relative']}; long shadows fall {sun['shadows']}."
    # 2026-09-10 全景制:[Image 1] = 场景全景按本镜机位的深度重投影(内容与位置权威,画质与空洞不作数);不再给白模帧/俯视图
    # 2026-09-22 世界模型模式:[Image 1] = 在场景 3D 世界模型(高斯泼溅)里按本机位渲染的截图(同样内容与位置权威,画质不作数)
    if ref_kind == 'world':
        ref_line = (f"[Image 1] is a render of this exact location from this exact camera inside the scene's 3D world model that was "
                    f"reconstructed from its 360 panorama, so it may look soft, smeared or noisy with blurry patches near the camera: treat it "
                    f"as the authoritative reference for what stands where and how it looks (walls, floors, ceilings, furniture, facades, roads, "
                    f"trees, poles, materials, colours, weather and light), keep its perspective and its horizon line (about "
                    f"{facts['horizon_pct_from_top']}% down from the top edge), keep every element at the position it has there, and repaint "
                    f"the whole frame sharp and photographic; never copy its blur, noise or smears.")
    else:
        ref_line = (f"[Image 1] is a photograph of this exact location re-projected to this exact camera from the scene's 360 panorama taken a few "
                    f"metres away, so it may show smearing, stretching or blank holes: treat it as the authoritative reference for what stands where "
                    f"and how it looks (walls, floors, ceilings, furniture, facades, roads, trees, poles, materials, colours, weather and light), keep "
                    f"its perspective and its horizon line (about {facts['horizon_pct_from_top']}% down from the top edge), keep every element at the "
                    f"position it has there, and repaint the whole frame sharp and photographic; never copy its smears, holes or soft focus.")
    lines = [head, cam, ref_line,
             "The field of view is exactly what [Image 1] covers: do not widen it, do not step back, and do not add a ceiling, floor, "
             "walls, doorways, windows or furniture that [Image 1] does not show. This is the wide master view for this camera position "
             "and several tighter shots will be cropped out of it, so finish every part of the frame at full sharpness: deep focus from "
             "the nearest object to the farthest, no shallow depth of field, no bokeh, no vignetting, no blur anywhere."]
    if role == 'end':
        lines.append("[Image 2] is the finished master background plate of the same shot at the start of the camera move: keep exactly the same "
                     "location, materials, set dressing, weather, light direction and color grade, seen from this new camera; "
                     "do not copy its framing.")
    if phrases:
        lines.append("In frame from left to right: " + '; '.join(phrases) + '.')
    if out_of_frame:
        lines.append("Not visible in this frame (behind or beside the camera, do not paint them in): " + '; '.join(out_of_frame) + '.')
    if facts.get('standing_hidden'):
        lines.append(f"The camera stands {facts['standing']}, but that surface lies below the bottom edge of the frame and is not visible — "
                     "the frame starts at the far kerb line; do not put any road or ground in the foreground.")
    if desc:
        lines.append("General location description for materials and era only (only the elements listed above are in frame): " + desc)
    lines.append("Empty location plate: no people, no characters, no human figures or silhouettes, no animals, no moving vehicles, "
                 "no text, no watermark, no grid lines, no split screen, one single full-frame photograph.")
    style = plate_style(strip_dof(style))
    if style:
        lines.append("Style: " + style)
    return '\n'.join(lines)


# ---------------------------------------------------------------- episode index
def episode_index_path(base: Path, ep: str) -> Path:
    return base/'directing'/component(ep)/'shot_plates.json'


def load_episode_index(base: Path, ep: str) -> dict:
    idx = read(episode_index_path(base, ep), None)
    if not isinstance(idx, dict) or idx.get('schema_version') != SCHEMA_EPISODE:
        idx = {'schema_version': SCHEMA_EPISODE, 'ep': component(ep), 'shots': {}}
    idx.setdefault('shots', {})
    return idx


def save_episode_index(base: Path, ep: str, idx: dict):
    p = episode_index_path(base, ep); p.parent.mkdir(parents=True, exist_ok=True)
    idx['written_at'] = dt.datetime.now().isoformat(timespec='seconds')
    tmp = p.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(idx, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    os.replace(tmp, p)


def plate_size(fmt: dict = PLATE_FMT) -> tuple[int, int]:
    """分镜背景图尺寸:长边 1920 按 fmt 画幅(偶数);缺省 PLATE_FMT = 1920x1080。传项目画幅只用于跟随分镜画幅的白模帧。"""
    w, h = fmt['width'], fmt['height']; scale = 1920/max(w, h)
    return int(round(w*scale/2))*2, int(round(h*scale/2))*2


def master_size(fmt: dict = PLATE_FMT) -> tuple[int, int]:
    """母图尺寸:长边 MASTER_LONG_SIDE 按 fmt 画幅(缺省 PLATE_FMT = 16:9),面积不超 MASTER_MAX_PIXELS(偶数边)。"""
    w, h = fmt['width'], fmt['height']
    scale = min(MASTER_LONG_SIDE/max(w, h), math.sqrt(MASTER_MAX_PIXELS/(w*h)))
    mw, mh = int(w*scale/2)*2, int(h*scale/2)*2
    while mw*mh > MASTER_MAX_PIXELS:
        mw -= 2; mh = int(mw*h/w/2)*2
    return mw, mh


def camera_stale(recorded: dict, current: dict) -> bool:
    """分镜索引里记录的机位与当前 episode.json 是否不一致(白模重调度后背景图过期)。"""
    if not recorded or not current:
        return True
    return (angle_diff(recorded.get('bearing_deg', 0), current['bearing_deg']) > 1
            or math.dist(recorded.get('position', [0, 0, 0]), current['position']) > .05
            or abs(recorded.get('fov_v_deg', 0) - current['fov_v_deg']) > .5)


# ---------------------------------------------------------------- pano reprojection for one plate
def reproject_for_plate(base: Path, sid: str, idx: dict, cam: dict, scheme: str, facts: dict, width: int, height: int, output: Path,
                        *, indoor: bool | None, seed=None, log=print) -> dict:
    """按锚点优先级重投影;空洞 > PLATE_HOLE_MAX 换下一锚点;全部不合格 → 在本机位加锚点、出该方案全景后再重投影(保证每张背景图都基于全景)。"""
    from modules import scene_panos
    camera = {'position': facts['position'], 'target': facts['target'], 'fov_v_deg': facts['fov_v_deg']}
    tried, tried_anchors = [], []
    for a in scene_panos.anchor_for_camera(base, sid, idx, cam, scheme):
        info = scene_panos.reproject_to_camera(base, sid, a, scheme, camera, width, height, output)
        tried.append((info['hole_fraction'], a['anchor_id'])); tried_anchors.append(a)
        if info['hole_fraction'] <= scene_panos.PLATE_HOLE_MAX:
            if len(tried) > 1:
                log(f"   锚点 {a['anchor_id']} 重投影空洞 {info['hole_fraction']:.0%}(前序锚点 {tried[:-1]})")
            return info
    from modules.whitebox import load_scene
    scene = load_scene(base, sid)
    # 兜底锚点同规划口径夹回白模地面边缘内 0.5 m(scene_panos.plan_anchors / can_serve):场外没有几何,在那里出的全景基本是空的。
    w, _, d = scene['dimensions_m']
    px = max(-w / 2 + .5, min(w / 2 - .5, cam['position'][0])); pz = max(-d / 2 + .5, min(d / 2 - .5, cam['position'][2]))
    near = [(h, a) for (h, _), a in zip(tried, tried_anchors) if math.hypot(a['position'][0] - px, a['position'][2] - pz) <= scene_panos.SERVE_MIN_M]
    if near:   # 夹回点旁边已有试过的锚点:再出一张全景也是同一个视点、同样的空洞,不花这笔钱,用空洞最小的那张
        hole, a = min(near, key=lambda x: x[0])
        log(f"   ⚠ 现有锚点重投影空洞都超 {scene_panos.PLATE_HOLE_MAX:.0%}:{tried};机位 {cam['shot_id']} 的兜底锚点位置({px:.1f}, {pz:.1f})"
            f"距 {a['anchor_id']} 不足 {scene_panos.SERVE_MIN_M} m,不另出全景,沿用 {a['anchor_id']}(空洞 {hole:.0%})")
        return dict(scene_panos.reproject_to_camera(base, sid, a, scheme, camera, width, height, output), hole_warn=True)
    log(f"   现有锚点重投影空洞都超 {scene_panos.PLATE_HOLE_MAX:.0%}:{tried};在机位 {cam['shot_id']} 处加锚点出全景")
    used = {a['anchor_id'] for a in idx['anchors']}
    n = len(idx['anchors']) + 1
    while f'A{n}' in used:
        n += 1
    # 高度 = 机位脚下站立面 + 眼高:墙顶/楼上的机位不再落到绝对 2 m 的实心体块里
    anchor = {'anchor_id': f'A{n}', 'position': scene_panos.anchor_pos_at(scene, px, pz, [cam], scene_panos.default_anchor_height([cam], scene)),
              'yaw_deg': scene_panos.pick_seam_yaw([cam]), 'source': 'auto-self', 'locked': False, 'serves': [scene_panos._cam_key(cam)], 'panos': {}}
    indoor = anchor['indoor'] = scene_panos.anchor_indoor(base, sid, scene, anchor, indoor)   # 场景级 None(内外混合)→ 按这个锚点的围合判
    idx['anchors'].append(anchor)
    scene_panos.save_index(base, sid, idx)
    scene_panos.render_whitebox_pano(base, sid, anchor, indoor=indoor, log=log)
    scene_panos.check_pano_support(base, sid, idx, log=log)
    scene_panos.generate_pano(base, sid, idx, anchor, scheme, indoor=indoor, seed=seed, time_of_day=cam.get('time_of_day'), log=log)
    return scene_panos.reproject_to_camera(base, sid, anchor, scheme, camera, width, height, output)


# ---------------------------------------------------------------- generation driver
def plan_episode(base: Path, ep: str, only=None) -> dict:
    """算出本集每镜需要的背景图与复用/裁切/新出决策(不出图)。only = 组号或镜号集合。"""
    ep = component(ep)
    episode = read(base/'directing'/ep/'whitebox'/'episode.json', {})
    if not episode:
        raise FileNotFoundError('缺少 directing/<ep>/whitebox/episode.json,请先 python code/render_whitebox.py --compile-only')
    source = read(base/'directing'/ep/'shot_list.json', {}) or {}
    shots = {s['shot_id']: s for s in source.get('shots', [])}
    raw_groups = {g['group_id']: g for g in source.get('generation_groups', [])}
    fmt = render_format(read(base/'settings.json', {}))
    only = set(only or [])
    layouts, axes, libs = {}, {}, {}
    jobs = []   # 逐镜逐角色(start/end)的需求,后按 fov 从宽到窄排序以便窄景别裁切复用
    for group in episode['groups']:
        gid = group['group_id']
        if only and gid not in only and not any(c['shot_id'] in only for c in group['cameras']):
            continue
        sid = group['scene_id']; scene = episode['scenes'][sid]
        if sid not in layouts:
            layouts[sid] = read(base/'assets/concepts/scenes'/sid/'layout.json', {}) or {}
            axes[sid] = orientation_axes(layouts[sid])
            libs[sid] = load_library(base, sid)
        ex, ez, texts = axes[sid]
        raw = raw_groups.get(gid, {})
        scheme = str(raw.get('lighting_scheme_id') or '')
        for cam in group['cameras']:
            shot_id = cam['shot_id']
            if only and gid not in only and shot_id not in only:
                continue
            roles = plate_roles(cam)
            for role in roles['roles']:
                key = cam['keyframes'][0] if role == 'start' else cam['keyframes'][-1]
                t = cam['start'] if role == 'start' else cam['start'] + cam['duration_s'] - 1e-3
                facts = camera_facts(key, fmt, ex, ez, texts)
                facts['standing'] = standing_on(scene, layouts[sid], key)
                jobs.append({'group_id': gid, 'shot_id': shot_id, 'scene_id': sid, 'role': role, 'keyframe': key, 't': t,
                             'facts': facts, 'scheme': scheme, 'tier': roles, 'shot': shots.get(shot_id, {}), 'raw_group': raw})
    return {'episode': episode, 'fmt': fmt, 'jobs': jobs, 'layouts': layouts, 'axes': axes, 'libs': libs, 'shots': shots}


def run_episode(base: Path, ep: str, only=None, *, dry_run=False, force=False, sun='', seed=None, log=print, max_new=None,
                repano=False, grid_fallback=True, grid_layout='center', fill_method='canvas', user_pref=True, generate=None) -> dict:
    """出图主流程(母图制,2026-09-14):查母图库 → 机位范围内且视锥装得下的镜直接引用母图整图 → 缺的机位出广角母图(场景全景齐备 →
    渲白模帧 → 全景按母图机位重投影 → 出图 → 入库)→ 写集索引。返回统计:new = 新出母图张数,library = 引用已有/本次母图的镜数。
    repano:集索引里仍指向 legacy(非母图制)库图的镜视为需重做(可复用本次新出的母图)。
    图像模型不支持全景时抛 scene_panos.PanoUnsupported,一张背景图也不出。
    九宫格模式(2026-11-07):user_pref = ③ 同向手选复用(仅对比测试时关);fill_method = 自动补图方式 canvas(画板式,默认)| classic;
    generate 可注入画板式补图的出图函数(测试不联网)。"""
    from modules import scene_panos
    if fill_method not in FILL_METHODS:
        raise ValueError(f'fill_method 只能是 {FILL_METHODS}')
    ep = component(ep)
    plan = plan_episode(base, ep, only)
    episode, fmt, libs, layouts, axes = plan['episode'], plan['fmt'], plan['libs'], plan['layouts'], plan['axes']
    aspect = fmt['width']/fmt['height']           # 本镜(项目)画幅:本镜机位事实、母图装不装得下本镜
    width, height = plate_size()                   # 背景图一律 16:9(PLATE_FMT,2026-10-09),不随项目画幅
    mwidth, mheight = master_size()
    try:   # 白模帧是本镜视角(预览核对用,不进 refs),仍按项目画幅、长边 1920
        wb_fmt = render_format(read(base/'settings.json', {}), *plate_size(fmt))
    except ValueError:
        wb_fmt = fmt
    style_doc = read(base/'bible/style.json', {}) or {}
    style = style_doc.get('style_fragment_en') or ''
    idx = load_episode_index(base, ep)
    stats = {'shots': 0, 'plates': 0, 'new': 0, 'library': 0, 'crop': 0, 'skipped_fresh': 0, 'errors': [], 'pending_new': 0,
             'legacy': 0, 'panos': {}, 'modes': {}}
    # 先决定每个 job 的来源;起点先于终点;同场景按 fov 从宽到窄(最宽的镜先定母图,母图朝向取同机位各镜平均方向)
    jobs = sorted(plan['jobs'], key=lambda j: (j['scene_id'], j['role'] == 'end', -j['facts']['fov_v_deg']))
    by_shot = {}
    for j in jobs:
        by_shot.setdefault(j['shot_id'], []).append(j)
    pending_frames = []
    decisions = []
    pending = {}   # sid -> 本次运行里决定新出、尚未落盘的母图条目(供后续镜位派生判断)
    decided = set()
    modes = {}     # sid -> 生效的背景图模式(pano | world | grid)
    for shot_id, shot_jobs in by_shot.items():
        shot_jobs.sort(key=lambda j: j['role'] == 'end')
        prev = idx['shots'].get(shot_id) or {}
        prev_plates = {p['role']: p for p in prev.get('plates', []) if isinstance(p, dict)}
        for j in shot_jobs:
            sid, scheme, facts = j['scene_id'], j['scheme'], j['facts']
            lib = libs[sid]
            decided.add(id(j))
            old = prev_plates.get(j['role'])
            cur = next((e for e in lib['plates'] if old and e['key'] == old.get('key')), None)
            derived = bool(old and '.view_' in Path(old.get('file') or '').name)   # 2026-09-14 三订前按镜裁出的派生图:改回引用母图整图,不出图
            if derived and not dry_run and (base/old['file']).is_file():
                (base/old['file']).unlink()
            mode_sid = modes.setdefault(sid, effective_plate_mode(base, sid))
            # 九宫格补图(2026-09-26):开启 grid_fallback 时,索引里仍用「不合适」格子的镜重新决策(不动已有宫格,只为它补图);
            # 九宫格手动补图(2026-10-04):同样每次重新决策,好接上用户新截的手工背景图
            regrade = bool((grid_fallback or mode_sid == 'grid_manual') and old and old.get('reuse') == 'grid9'
                           and grid9_unfit_reasons(((old.get('view') or {}).get('grid9') or {})))
            if (old and cur is not None and not force and not derived and not regrade and not camera_stale(old.get('camera'), facts)
                    and (base/old['file']).is_file() and not (repano and is_legacy(cur))):
                decisions.append({**j, 'mode': 'fresh', 'entry': cur,
                                  'file': old['file'], 'crop': old.get('crop'), 'reuse': old.get('reuse') or 'library'})
                stats['skipped_fresh'] += 1
                if is_legacy(cur):
                    stats['legacy'] += 1
                continue
            if mode_sid in GRID_PLATE_MODES:   # 九宫格(自动补图 / 手动补图):不出母图,后面按九格选格
                decisions.append({**j, 'mode': 'grid9', 'entry': None, 'file': None, 'crop': None, 'reuse': 'grid9'})
                continue
            view = {'plates': lib['plates'] + pending.get(sid, [])}   # 本次运行里已决定新出的母图也参与派生判断
            # --force:目标镜不查库、重出母图(同指纹 key 覆盖原库条目);其余镜照常派生
            master = None if force else find_master(view, scheme, facts, aspect, base, require_file=not dry_run)
            if master is not None:
                decisions.append({**j, 'mode': 'library', 'entry': master, 'file': None, 'crop': None, 'reuse': 'library'})
                continue
            # 新母图:朝向取同场景/同方案、同一机位范围(same_station)且尚未决策的各镜平均方向,位置取它们的质心
            peers = [p for p in jobs if id(p) not in decided and p['scene_id'] == sid and p['scheme'] == scheme
                     and same_station(facts, p['facts'])]
            mkey = plan_master(j, peers, aspect)
            ex, ez, texts = axes[sid]
            mfacts = camera_facts(mkey, PLATE_FMT, ex, ez, texts)
            mfacts['standing'] = standing_on(episode['scenes'][sid], layouts[sid], mkey)
            key = plate_key(scheme, mfacts)
            if any(e['key'] == key for e in view['plates']) and not (force and any(e['key'] == key for e in lib['plates'])):
                key = f"{key}_{j['shot_id']}{'e' if j['role'] == 'end' else ''}"
            # 白模干净帧(首个派生它的分镜在 t 时刻的白模视角,预览核对用):真跑落库(与母图同名);dry-run 落工作目录不污染场景库
            wb_rel = (f"assets/concepts/scenes/{sid}/{PLATES_DIR}/{key}.whitebox.jpg" if not dry_run
                      else f"directing/{ep}/whitebox/plate_frames/{key}.whitebox.jpg")
            pending_frames.append({'group_id': j['group_id'], 't': j['t'], 'output': base/wb_rel})
            pending.setdefault(sid, []).append({'key': key, 'file': f"assets/concepts/scenes/{sid}/{PLATES_DIR}/{key}.png",
                                                'camera': mfacts, 'lighting_scheme_id': scheme, 'pending': True, 'master': True})
            decisions.append({**j, 'mode': 'new', 'entry': None, 'key': key, 'master_key': mkey, 'master_facts': mfacts,
                              'whitebox_frame': wb_rel, 'file': None, 'crop': None, 'reuse': 'new'})
    if pending_frames:   # 白模干净帧本地渲染无成本,dry-run 也渲,便于核对构图
        render_clean_frames(base, episode, pending_frames, wb_fmt['width'], wb_fmt['height'])
    # 场景全景齐备(2026-09-10):有新出决策的场景先保证锚点全景(按本集全部机位规划,按新决策所用光照方案出图);
    # 图像模型不支持 2:1 全景 → PanoUnsupported 直接抛出,本次一张背景图也不出
    def cam_of(j):
        return {'ep': ep, 'group_id': j['group_id'], 'shot_id': j['shot_id'], 'role': j['role'], 'position': list(j['keyframe']['position']),
                'target': list(j['keyframe']['target']), 'fov': float(j['keyframe']['fov']),
                'scheme': scene_panos.scheme_slug(j['scheme'], j['raw_group'].get('time_of_day')), 'time_of_day': j['raw_group'].get('time_of_day')}
    # 背景图模式(2026-09-22):pano = 场景全景按母图机位重投影作 [Image 1](下方 ensure_scene_panos + reproject_for_plate);
    # world = 在场景世界模型里按母图机位截图作 [Image 1](用户已在场景预览页创建全景图 → 生成世界模型;没有 world 整条链停下,不自动生成)
    pano_idx = {}
    new_scenes = sorted({d['scene_id'] for d in decisions if d['mode'] == 'new'})
    for sid in new_scenes:
        stats['modes'][sid] = modes.get(sid) or effective_plate_mode(base, sid)
    for sid in sorted({d['scene_id'] for d in decisions if d['mode'] == 'grid9'}):
        stats['modes'][sid] = modes.get(sid) or 'grid'
    world_scenes = [sid for sid in new_scenes if stats['modes'][sid] == 'world']
    if world_scenes:
        from modules import worldlabs
        missing = [sid for sid in world_scenes if worldlabs.world_missing(base, sid)]
        if missing and not dry_run:
            raise WorldMissing(missing)
        for sid in world_scenes:
            wj = worldlabs.read_world(base, sid) or {}
            inp = wj.get('input') or {}
            log(f"== {sid} 背景图模式:世界模型" + (f"(world {wj.get('world_id')},全景来源 {inp.get('anchor_id')}/{inp.get('scheme')})" if wj else
                                             "(尚未生成世界模型,dry-run 只列决策)"))
            reqs = [d for d in decisions if d['scene_id'] == sid and d['mode'] == 'new']
            for d in reqs:
                d['world_rel'] = str(Path(d['whitebox_frame']).with_name(f"{d['key']}.world.jpg"))
            if dry_run or not reqs or not wj:
                continue
            try:
                views = worldlabs.render_world_views(base, sid, [{'camera': cam_of_facts(d['master_facts']), 'output': base/d['world_rel']} for d in reqs],
                                                     width=mwidth, height=mheight, log=log)
            except worldlabs.WorldLabsError as error:
                stats['errors'].append(f'{sid}: 世界模型截图失败 {error}')
                views = [{'error': str(error)} for _ in reqs]
            for d, v in zip(reqs, views):
                d['world_view'] = v
    for sid in [x for x in new_scenes if stats['modes'][x] not in ('world',) + GRID_PLATE_MODES]:
        schemes = {}
        for d in decisions:
            if d['scene_id'] == sid and d['mode'] == 'new':
                schemes.setdefault(scene_panos.scheme_slug(d['scheme'], d['raw_group'].get('time_of_day')), d['raw_group'].get('time_of_day'))
        cams = [cam_of(j) for j in plan['jobs'] if j['scene_id'] == sid]
        log(f"== {sid} 场景全景:{len(cams)} 个机位,光照方案 {sorted(schemes)}")
        stats['panos'][sid] = scene_panos.ensure_scene_panos(base, sid, cameras=cams, schemes=schemes, dry_run=dry_run, seed=seed, log=log)
        pano_idx[sid] = scene_panos.load_index(base, sid)
    # 九宫格模式(2026-09-25,用户方案):每场景每光照方案先保证九宫格已出并拆好(俯视图为参考,不渲白模、不出全景),
    # 再按每镜白模机位从九格里自动选最合适的一格;本镜的白模帧另渲到 plate_frames/ 供预览核对(不进 refs)。
    grid9_frames = []
    all_jobs = None
    picks_cache = {}   # (sid, 光照方案) -> 用户手选(决策开始时的快照:后面按镜落盘会改本集索引,不能每次重读)

    def picks_for(sid, scheme):
        if (sid, scheme) not in picks_cache:
            picks_cache[(sid, scheme)] = user_plate_picks(base, sid, scheme, current_ep=ep, current_idx=copy.deepcopy(idx)) if user_pref else []
        return picks_cache[(sid, scheme)]

    def entries_for(sid):
        return {e['key']: e for e in libs[sid]['plates'] if e.get('file') and not e.get('pending') and (dry_run or (base / e['file']).is_file())}

    cv_members = {}    # 画板式补图 key -> 共用它的决策(第一个是本组代表机位)
    for sid in sorted({d['scene_id'] for d in decisions if d['mode'] == 'grid9'}):
        layout = layouts[sid]; scene = episode['scenes'][sid]
        ds = [d for d in decisions if d['scene_id'] == sid and d['mode'] == 'grid9']
        by_scheme = {}
        for d in ds:
            by_scheme.setdefault(scene_panos.scheme_slug(d['scheme'], d['raw_group'].get('time_of_day')), []).append(d)
        manual_fill = modes.get(sid) == 'grid_manual'      # 九宫格手动补图:选不到合适格子的镜不自动出图,等用户手工截取
        auto_fill = grid_fallback and not manual_fill
        for scheme_key, sds in by_scheme.items():
            d0 = sds[0]
            # 中心点九宫格的站位/机高/第 9 格按本集该场景该方案的全部机位定(不只是本次要重新决策的镜),重跑结果稳定
            # ——只跑部分组/镜(only)时也按全集机位算,否则站位会随本次点名的镜变
            if only and all_jobs is None:
                all_jobs = plan_episode(base, ep)['jobs']
            cams = [j['facts'] for j in (all_jobs if only else plan['jobs']) if j['scene_id'] == sid
                    and scene_panos.scheme_slug(j['scheme'], j['raw_group'].get('time_of_day')) == scheme_key]
            try:
                tiles = ensure_grid9(base, sid, scheme_key, d0['scheme'], scene=scene, layout=layout, axes=axes[sid], fmt=PLATE_FMT, style_doc=style_doc,
                                     time_of_day=d0['raw_group'].get('time_of_day') or '', lighting=lighting_fragment(base, sid, d0['scheme']),
                                     force=force and not grid_fallback, dry_run=dry_run, seed=seed, log=log,   # --force 只重新决策(自动补图模式下重出补图);重出宫格须 --no-grid-fallback --force(两种模式相同)
                                     cameras=cams, layout_kind=grid_layout)
            except Grid9LayoutError:
                raise
            except Exception as error:  # noqa: BLE001
                for d in sds:
                    d['grid_error'] = f'九宫格 {scheme_key} 出图/拆分失败 {error}'
                continue
            if not dry_run:
                stats.setdefault('grids', []).append(tiles[0]['pano_ref']['sheet'])
                libs[sid] = load_library(base, sid)   # ensure_grid9 已把 9 格写进库;不重读的话后面补图 save_library 会用旧库把 9 格覆盖掉
            sheet_rel = tiles[0]['pano_ref']['sheet']
            fb_pending = []   # 本次运行决定新出的补图(pending),后续相近机位的镜复用
            cv_pending = []   # 本次运行决定新出的画板式补图(pending),后续同向的不合适镜共用
            for d in sds:
                entry, info = pick_grid9_tile(tiles, d['facts'])
                if entry is None:
                    d['grid_error'] = '九宫格无可选格'
                    continue
                d['entry'] = entry; d['file'] = entry['file']; d['view'] = {'grid9': info, 'tile_camera': {k: entry['camera'].get(k) for k in ('facing', 'height_m', 'lens_mm_equiv', 'pitch_deg')},
                                                                **aspect_view(aspect, entry_aspect(entry))}
                d['shot_frame'] = f"directing/{ep}/whitebox/plate_frames/{d['shot_id']}_{d['role']}.whitebox.jpg"
                grid9_frames.append({'group_id': d['group_id'], 't': d['t'], 'output': base / d['shot_frame']})
                log(f"== {d['shot_id']} {d['role']} ({d['group_id']}) 九宫格选第 {info['tile']} 格 {entry['key']}:朝向差 {info['bearing_delta_deg']}° "
                    f"距 {info['distance_m']} m 机高档差 {info['height_class_delta']} 俯仰差 {info['pitch_delta_deg']}° → score {info['score']}"
                    f"(本镜 {d['facts']['facing']} h={d['facts']['height_m']}m {d['facts']['lens_mm_equiv']}mm;格 {entry['camera']['facing']} "
                    f"h={entry['camera']['height_m']}m {entry['camera']['lens_mm_equiv']}mm)")
                # ③ 同向手选复用(2026-11-07):同场景同光照方案里用户手选过同向的图 → 直接用(不论格子合不合适,也不补图)
                pref, pinfo = user_pref_plate(picks_for(sid, d['scheme']), d['facts'], entries_for(sid), exclude=(ep, d['shot_id'], d['role']))
                if pref is not None:
                    d['mode'] = 'grid9_user_pref'; d['entry'] = pref; d['file'] = pref['file']; d['reuse'] = 'user_pref'
                    d['view'] = {k: v for k, v in d['view'].items() if k not in ('fraction', 'fraction_w', 'aspect_only')}
                    d['view'].update(aspect_view(aspect, entry_aspect(pref)))
                    d['view']['user_pref'] = pinfo
                    log(f"   ↳ 同向手选复用 {pref['key']}(与用户手选的 {pinfo['like']} 同向:朝向差 {pinfo['bearing_delta_deg']}° "
                        f"俯仰差 {pinfo['pitch_delta_deg']}°;同向手选这张 {pinfo['votes']} 处)")
                    continue
                # 九宫格补图(2026-09-26):最近格任一分量超 GRID9_FIT → 不用格子,改为按本镜机位单独出图(库里相近机位的补图直接复用)
                reasons = grid9_unfit_reasons(info) if (auto_fill or manual_fill) else []
                if not reasons:
                    continue
                if manual_fill:
                    # 九宫格手动补图(2026-10-04):库里有对本镜合适的手工截图(全景 / 世界模型视窗「💾 背景图」)就选用;
                    # 没有 → 先登记最近格作占位、记 view.manual_needed,由用户去截(CLI 退出码 5,--status 报 manual_needed),不自动出图
                    cap, cinfo = find_manual_capture(libs[sid]['plates'], scheme_key, d['facts'], base)
                    if cap is not None:
                        d['mode'] = 'grid9_manual_library'; d['entry'] = cap; d['file'] = cap['file']; d['reuse'] = 'grid9_manual'
                        d['view'] = {k: v for k, v in d['view'].items() if k not in ('fraction', 'fraction_w', 'aspect_only')}
                        d['view'].update(aspect_view(aspect, entry_aspect(cap)))
                        d['view']['manual'] = {'reasons': reasons, 'key': cap['key'], 'kind': (cap.get('pano_ref') or {}).get('kind'), 'fit': cinfo}
                        log(f"   ↳ 格子不合适({'; '.join(reasons)}),选用手工截取的背景图 {cap['key']}(朝向差 {cinfo['bearing_delta_deg']}° 距 {cinfo['distance_m']} m)")
                    else:
                        d['view']['manual_needed'] = {'reasons': reasons}
                        stats.setdefault('manual_needed', []).append(f"{d['shot_id']}:{d['role']}")
                        log(f"   ↳ 格子不合适({'; '.join(reasons)}),手动补图模式:暂用最近格占位,请用户在场景预览页 {sid} 的全景 360° 视窗 / "
                            f"世界模型视窗按本镜机位(位置 {d['facts']['position']},朝向 {d['facts']['bearing_deg']}°,俯仰 {d['facts']['pitch_deg']}°)用「💾 背景图」截取后重跑")
                    continue
                d['nearest_tile'] = entry; d['sheet_rel'] = sheet_rel; d['reuse'] = 'grid9_fallback'
                # 补图机位 = 本镜机位,画幅 16:9(本镜比 16:9 宽时垂直视场放宽到装得下,plate_fov_v)
                pkey = {**d['keyframe'], 'fov': plate_fov_v(float(d['keyframe']['fov']), aspect)}
                d['plate_key'] = pkey
                d['plate_facts'] = {**camera_facts(pkey, PLATE_FMT, *axes[sid]), 'standing': d['facts'].get('standing', '')}
                d['view'] = {k: v for k, v in d['view'].items() if k not in ('fraction', 'fraction_w', 'aspect_only')}
                if fill_method == 'canvas':
                    # ④ 画板式补图(2026-11-07):同向的不合适镜共用一张;库里已有同向的画板式补图直接用(--force 只让本次重出,本次内仍共用)
                    cv = (None if force else find_canvas_fill(libs[sid]['plates'], scheme_key, d['plate_facts'], base, require_file=not dry_run)) \
                        or find_canvas_fill(cv_pending, scheme_key, d['plate_facts'], base, require_file=False)
                    if cv is not None:
                        d['mode'] = 'grid9_fb_library'; d['entry'] = cv; d['file'] = cv['file']
                        d['view'].update(aspect_view(aspect, entry_aspect(cv)))
                        d['view']['fallback'] = {'reasons': reasons, 'key': cv['key'], 'method': 'canvas',
                                                 'source': 'group' if cv.get('pending') else 'library'}
                        if cv.get('pending'):
                            cv_members[cv['key']].append(d)
                        log(f"   ↳ 格子不合适({'; '.join(reasons)}),与同向的镜共用画板式补图 {cv['key']}")
                        continue
                    key = plate_key(scheme_key, d['plate_facts']) + GRID9_CANVAS_SUFFIX
                    if any(e['key'] == key for e in cv_pending) or (not force and any(e['key'] == key for e in libs[sid]['plates'])):
                        key = f"{key}_{d['shot_id']}{'e' if d['role'] == 'end' else ''}"
                    d['mode'] = 'grid9_canvas_new'; d['entry'] = None; d['file'] = None; d['key'] = key
                    d['view'].update(aspect_view(aspect))
                    d['view']['fallback'] = {'reasons': reasons, 'key': key, 'source': 'new', 'method': 'canvas'}
                    cv_pending.append({'key': key, 'file': f"assets/concepts/scenes/{sid}/{PLATES_DIR}/{key}.png", 'camera': d['plate_facts'],
                                       'grid9_fallback': True, 'pano_ref': {'kind': 'grid9_fallback', 'method': 'canvas', 'scheme': scheme_key},
                                       'pending': True})
                    cv_members[key] = [d]
                    log(f"   ↳ 格子不合适({'; '.join(reasons)}),画板式补图 {key}(本组代表机位;同向的不合适镜共用)")
                    continue
                fb = None if force else find_grid9_fallback(libs[sid]['plates'] + fb_pending, scheme_key, d['plate_facts'], base, require_file=not dry_run)
                if fb is not None:
                    d['mode'] = 'grid9_fb_library'; d['entry'] = fb; d['file'] = fb['file']
                    d['view'].update(aspect_view(aspect, entry_aspect(fb)))
                    d['view']['fallback'] = {'reasons': reasons, 'key': fb['key'], 'source': 'library'}
                    log(f"   ↳ 格子不合适({'; '.join(reasons)}),复用库里相近机位的补图 {fb['key']}")
                    continue
                key = plate_key(scheme_key, d['plate_facts']) + GRID9_FB_SUFFIX
                if any(e['key'] == key for e in fb_pending) or (not force and any(e['key'] == key for e in libs[sid]['plates'])):
                    key = f"{key}_{d['shot_id']}{'e' if d['role'] == 'end' else ''}"
                d['mode'] = 'grid9_new'; d['entry'] = None; d['file'] = None; d['key'] = key
                d['view'].update(aspect_view(aspect))
                d['view']['fallback'] = {'reasons': reasons, 'key': key, 'source': 'new'}
                fb_pending.append({'key': key, 'file': f"assets/concepts/scenes/{sid}/{PLATES_DIR}/{key}.png", 'camera': d['plate_facts'],
                                   'grid9_fallback': True, 'pano_ref': {'kind': 'grid9_fallback', 'scheme': scheme_key}, 'pending': True})
                log(f"   ↳ 格子不合适({'; '.join(reasons)}),按本镜机位单独出图 {key}(参考图 = 俯视图 + 九宫格整图)")
    if grid9_frames:
        render_clean_frames(base, episode, grid9_frames, wb_fmt['width'], wb_fmt['height'])

    def flush_shot(shot_id):
        """某镜全部决策落地后立即写集索引(进程中途被杀也不丢已出图;重跑按索引/库续跑)。"""
        ds = [d for d in decisions if d['shot_id'] == shot_id and d.get('file')]
        if dry_run or not ds:
            return
        j0 = by_shot[shot_id][0]
        idx['shots'][shot_id] = {
            'group_id': j0['group_id'], 'scene_id': j0['scene_id'], 'lighting_scheme_id': j0['scheme'],
            'movement': next((c.get('movement') for g in episode['groups'] for c in g['cameras'] if c['shot_id'] == shot_id), None),
            'tier': j0['tier'],
            'plates': [{'role': d['role'], 'key': d['entry']['key'], 'file': d['file'], 'reuse': d['reuse'],
                        'crop': d.get('crop'), 'view': d.get('view'), 'camera': d['facts'], 'whitebox_frame': d.get('shot_frame') or d['entry'].get('whitebox_frame')}
                       for d in ds],
            'written_at': dt.datetime.now().isoformat(timespec='seconds')}
        save_episode_index(base, ep, idx)

    # 逐决策落地(新出图 → 入库);起点先于终点(终点需要起点成图)
    generated = {}     # (shot_id, 'start') -> entry
    budget_hit = False
    by_key = {}        # 本次运行生成/复用到的库条目 key -> entry
    group_first = {}   # group_id -> 本组最先落定的背景图条目(同组后续新图以它为第二参考图,保证同组各镜是同一处地方)
    forced = {d['shot_id'] for d in decisions if d['mode'] == 'new'} if force else set()
    for g in episode['groups']:
        for shot_id in [c['shot_id'] for c in g['cameras']]:
            if shot_id in forced or g['group_id'] in group_first:
                continue
            for p in (idx['shots'].get(shot_id) or {}).get('plates', []):
                if p.get('role') == 'start' and (base/p['file']).is_file():
                    group_first[g['group_id']] = {'key': p['key'], 'file': p['file']}   # 单镜重出时以同组已有成图为第二参考图
                    break
    channel = None
    fill_waiting = {}   # 画板式补图 key -> 工单路径:还没有 Agent 写的改视角指令,本组镜暂用最近格占位
    used_cache = {}

    def used_for(sid, scheme):
        """本场景本方案在用的图(本次决策 + 本集本次没碰的镜 + 其它集)→ Counter,供 ④ 选默认源图。"""
        if (sid, scheme) not in used_cache:
            c = Counter()
            for x in decisions:
                if (x['scene_id'] == sid and x['scheme'] == scheme and x.get('entry') and not x['entry'].get('pending')
                        and x['mode'] in ('fresh', 'library', 'grid9', 'grid9_user_pref', 'grid9_manual_library')):
                    c[x['entry']['key']] += 1
            for e2, sh, rec, p in episode_plate_records(base):
                if rec.get('scene_id') == sid and rec.get('lighting_scheme_id') == scheme and not (e2 == ep and sh in by_shot):
                    c[p['key']] += 1
            used_cache[(sid, scheme)] = c
        return used_cache[(sid, scheme)]

    def fill_source(d, sid, fp=None):
        """④ 源图:Agent 在指令里改选的(须在本场景库里)→ 本场景用户手选最多的图 → 本场景用得最多的非补图库图 → 最近格。"""
        ents = entries_for(sid)
        want = str((fp or {}).get('source_key') or '').strip()
        if want:
            if want not in ents:
                raise LookupError(f"补图指令 {fp.get('prompt_file')} 选的源图 {want} 不在 {sid} 背景图库里")
            return ents[want], str(fp.get('source_reason') or 'Agent 看图改选')
        main, why = scene_main_plate(picks_for(sid, d['scheme']), used_for(sid, d['scheme']), ents)
        return (main, why) if main else (d['nearest_tile'], '最近格(本场景还没有手选或常用的图)')

    def fill_request(d, sid, scheme_key) -> dict:
        members = cv_members.get(d['key']) or [d]
        src, why = fill_source(d, sid)
        ents = entries_for(sid)
        user_keys = {p['key'] for p in picks_for(sid, d['scheme'])}
        used = used_for(sid, d['scheme'])
        alts, seen = [], set()
        for e in (grid9_entries(libs[sid], scheme_key) + [ents[k] for k in sorted(user_keys) if k in ents]
                  + [e for e in ents.values() if is_canvas_fill(e) and (e.get('pano_ref') or {}).get('scheme') == scheme_key]):
            if e['key'] in seen:
                continue
            seen.add(e['key'])
            alts.append({'key': e['key'], 'file': str(base / e['file']), 'kind': (e.get('pano_ref') or {}).get('kind') or '',
                         'user_picked': e['key'] in user_keys, 'used': used.get(e['key'], 0),
                         'nominal_facing': (e.get('camera') or {}).get('facing')})
        f = d['plate_facts']
        try:   # 白模里本组代表机位画面内 / 画面外的东西(与原补图提示词同一清单),帮 Agent 认白模帧里的灰盒子
            _items, in_frame, out_of_frame = inventory(episode['scenes'][sid], layouts[sid], d['plate_key'], PLATE_FMT)
        except Exception:  # noqa: BLE001
            in_frame, out_of_frame = [], []
        return {'schema': 'plate_fill_request/1', 'key': d['key'], 'ep': ep, 'scene_id': sid, 'scheme': scheme_key,
                'scene_name': episode['scenes'][sid].get('name') or layouts[sid].get('scene_name') or sid,
                'in_frame_left_to_right': in_frame, 'out_of_frame': out_of_frame,
                'lighting_scheme_id': d['scheme'], 'time_of_day': d['raw_group'].get('time_of_day') or '',
                'created_at': dt.datetime.now().isoformat(timespec='seconds'),
                'shots': [f"{m['shot_id']}:{m['role']}" for m in members],
                'reasons': ((d.get('view') or {}).get('fallback') or {}).get('reasons') or [],
                'camera': {k: f.get(k) for k in ('position', 'bearing_deg', 'pitch_deg', 'height_m', 'height_class', 'lens_mm_equiv', 'fov_h_deg',
                                                 'fov_v_deg', 'facing', 'standing', 'frame_left', 'frame_right', 'behind', 'height_word', 'tilt_word')},
                'camera_en': camera_sentence_en(f),
                'camera_notes': {k: f.get(k) for k in ('facing_desc', 'behind_desc', 'left_desc', 'right_desc') if f.get(k)},
                'members': [{'shot': f"{m['shot_id']}:{m['role']}", 'whitebox_frame': str(base / m['shot_frame']) if m.get('shot_frame') else '',
                             **{k: m['facts'].get(k) for k in ('bearing_deg', 'pitch_deg', 'height_m', 'lens_mm_equiv', 'standing')}} for m in members],
                'grid_sheet': str(base / d['sheet_rel']) if d.get('sheet_rel') else '',
                'source': {'key': src['key'], 'file': str(base / src['file']), 'why': why},
                'alternatives': alts,
                'prompt_head': GRID9_CANVAS_HEAD, 'prompt_tail': GRID9_CANVAS_TAIL,
                'prompt_file': str(plate_fill_dir(base, ep) / f"{d['key']}.prompt.json"),
                'prompt_format': {'instruction': '(必填)英文改视角指令:先说 [Image 1] 现在是什么视角、画着什么,再说新机位站在哪、朝哪看、'
                                                 '新画面里近处 / 中景 / 远处各是什么、画左画右是什么;只写看得见的东西,不写毫米 / 度数',
                                  'source_key': '(可选)改用 alternatives 里的另一张作源图时写它的 key',
                                  'source_reason': '(改源图时必填)为什么默认源图不合适'}}

    def fill_placeholder(d, key, req_rel):
        """画板式补图还没有指令:本镜暂用最近格占位、记 view.fill_pending(重跑时按不合适格子重新决策;--status 报 fill_pending)。"""
        t = d.get('nearest_tile')
        if not t:
            stats['errors'].append(f"{d['shot_id']}/{d['role']}: 画板式补图 {key} 待写指令,且没有可占位的格子")
            return
        v = {k: x for k, x in (d.get('view') or {}).items() if k not in ('fallback', 'fraction', 'fraction_w', 'aspect_only')}
        v.update(aspect_view(aspect, entry_aspect(t)))
        v['fill_pending'] = {'key': key, 'request': req_rel, 'reasons': ((d.get('view') or {}).get('fallback') or {}).get('reasons') or []}
        d.update({'entry': t, 'file': t['file'], 'reuse': 'grid9', 'view': v})
        stats.setdefault('fill_pending', []).append(f"{d['shot_id']}:{d['role']}")
        generated[(d['shot_id'], d['role'])] = t
        flush_shot(d['shot_id'])

    for d in decisions:
        sid, shot_id, role = d['scene_id'], d['shot_id'], d['role']
        lib = libs[sid]
        stats['plates'] += 1
        if d['mode'] == 'fresh':
            generated[(shot_id, role)] = d['entry']; by_key[d['entry']['key']] = d['entry']
            group_first.setdefault(d['group_id'], d['entry'])
            continue
        if d['mode'] == 'library':
            # 2026-09-14 三订(用户裁定):分镜直接引用母图整图,不再按本镜焦距裁窄——裁窄后画面信息太少,视频模型会自行发挥不存在的元素
            entry = d['entry']
            if entry.get('pending'):
                entry = by_key.get(entry['key'])
                if entry is None:
                    stats['errors'].append(f"{shot_id}/{role}: 依赖的母图 {d['entry']['key']} 本次未能生成")
                    stats['plates'] -= 1
                    continue
                d['entry'] = entry
            d['file'] = entry['file']; d['view'] = view_info(entry, d['facts'], aspect)
            stats['library'] += 1
            generated[(shot_id, role)] = entry; by_key[entry['key']] = entry
            group_first.setdefault(d['group_id'], entry)
            continue
        # new master
        if d['mode'] in ('grid9', 'grid9_manual_library', 'grid9_user_pref'):   # 九宫格:格子 / 手工截图 / 同向手选图已在上面选定,这里只登记
            if d.get('grid_error') or not d.get('entry'):
                stats['errors'].append(f"{shot_id}/{role}: {d.get('grid_error') or '九宫格未选格'}")
                stats['plates'] -= 1
                continue
            entry = d['entry']
            k = d['mode']
            stats[k] = stats.get(k, 0) + 1
            generated[(shot_id, role)] = entry; by_key[entry['key']] = entry
            group_first.setdefault(d['group_id'], entry)
            flush_shot(shot_id)
            continue
        if d['mode'] == 'grid9_fb_library':   # 九宫格补图:复用库里/本次相近机位的补图
            entry = d['entry']
            if entry.get('pending'):
                entry = by_key.get(entry['key'])
                if entry is None and d['entry']['key'] in fill_waiting:   # 共用的画板式补图还在等指令:一起占位
                    fill_placeholder(d, d['entry']['key'], fill_waiting[d['entry']['key']])
                    continue
                if entry is None:
                    if budget_hit:
                        stats['pending_new'] += 1
                    else:
                        stats['errors'].append(f"{shot_id}/{role}: 依赖的九宫格补图 {d['entry']['key']} 本次未能生成")
                    stats['plates'] -= 1
                    continue
                d['entry'] = entry; d['file'] = entry['file']
            stats['grid9_fallback_library'] = stats.get('grid9_fallback_library', 0) + 1
            generated[(shot_id, role)] = entry; by_key[entry['key']] = entry
            group_first.setdefault(d['group_id'], entry)
            flush_shot(shot_id)
            continue
        if d['mode'] == 'grid9_canvas_new':   # 画板式补图:先看 Agent 写好改视角指令没有(没写不花钱,写工单 + 占位)
            scheme_key = scene_panos.scheme_slug(d['scheme'], d['raw_group'].get('time_of_day'))
            d['fill_prompt'] = read_fill_prompt(base, ep, d['key'], sid=sid, scheme_key=scheme_key, facts=d['plate_facts'])
            if d['fill_prompt'] is None:
                rel = str(write_fill_request(base, ep, fill_request(d, sid, scheme_key)).relative_to(base))
                fill_waiting[d['key']] = rel
                stats.setdefault('fill_prompt_needed', []).append(rel)
                log(f"== {shot_id} {role} ({d['group_id']}) 画板式补图 {d['key']} 还没有改视角指令 → 工单 {rel}"
                    f"(本组 {len(cv_members.get(d['key']) or [d])} 镜暂用最近格占位)")
                fill_placeholder(d, d['key'], rel)
                continue
        if budget_hit or (max_new is not None and stats['new'] >= max_new):
            budget_hit = True
            stats['pending_new'] += 1
            continue
        if d['mode'] == 'grid9_canvas_new':   # ④ 画板式补图(2026-11-07):以一张库图为唯一参考,按 Agent 写的改视角指令出一张
            fp = d['fill_prompt']
            try:
                src, why = fill_source(d, sid, fp)
            except LookupError as error:
                stats['errors'].append(f'{shot_id}/{role}: {error}')
                continue
            scheme_key = scene_panos.scheme_slug(d['scheme'], d['raw_group'].get('time_of_day'))
            desc, scene_neg = scene_description(base, sid)
            negative = ', '.join(x for x in (plate_negative(style_doc.get('negative_prompt_en') or ''), scene_neg, NEGATIVE_EXTRA, NEGATIVE_MASTER) if x)
            prompt = build_canvas_fill_prompt(fp['instruction'])
            use_seed = seed
            if use_seed is None:
                import random
                use_seed = random.randint(1, 2**31-1)
            out_rel = f"assets/concepts/scenes/{sid}/{PLATES_DIR}/{d['key']}.png"
            members = cv_members.get(d['key']) or [d]
            entry = {'key': d['key'], 'master': False, 'grid9': False, 'grid9_fallback': True, 'file': out_rel, 'whitebox_frame': d.get('shot_frame'),
                     'lighting_scheme_id': d['scheme'], 'time_of_day': d['raw_group'].get('time_of_day'), 'camera': d['plate_facts'],
                     'seed': use_seed, 'refs': [src['file']], 'prompt': prompt, 'negative': negative,
                     'pano_ref': {'kind': 'grid9_fallback', 'method': 'canvas', 'scheme': scheme_key, 'source_key': src['key'],
                                  'source_kind': (src.get('pano_ref') or {}).get('kind') or '', 'source_reason': why,
                                  'instruction': fp['instruction'], 'prompt_file': fp.get('prompt_file'),
                                  'nearest_tile': (d.get('view') or {}).get('grid9'), 'reasons': ((d.get('view') or {}).get('fallback') or {}).get('reasons'),
                                  'shots': [f"{ep}/{m['shot_id']}:{m['role']}" for m in members]},
                     'plate_mode': 'grid', 'created_by': {'ep': ep, 'shot_id': shot_id, 'group_id': d['group_id'], 'role': role, 'source': 'grid9_canvas'},
                     'written_at': dt.datetime.now().isoformat(timespec='seconds')}
            log(f"== {shot_id} {role} ({d['group_id']}) 画板式补图 {d['key']} facing {d['plate_facts']['facing']} h={d['plate_facts']['height_m']}m;"
                f"源图 {src['key']}({why});共用 {len(members)} 镜")
            if dry_run:
                entry['dry_run'] = True
                log(prompt)
            else:
                try:
                    r = render_canvas_fill(base, sid, source=src, prompt=prompt, out_rel=out_rel, seed=use_seed, negative=negative,
                                           generate=generate, log=log)
                except Exception as error:  # noqa: BLE001
                    stats['errors'].append(f'{shot_id}/{role}: 画板式补图出图失败 {error}')
                    continue
                entry.update({'channel': r['channel'], 'size': f"{r['size'][0]}x{r['size'][1]}",
                              'canvas_check': {'drift_from_source': r['drift'], 'unchanged': r['unchanged']}})
                if r['unchanged']:
                    stats.setdefault('fill_unchanged', []).append(f"{sid}/{d['key']}")
                    log(f"   ⚠ 补图与源图构图相关 {r['drift']['corr']} ≥ {GRID9_CANVAS_UNCHANGED_CORR}:视角多半没改动")
                (base/out_rel).with_suffix('.json').write_text(json.dumps(entry, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
                upsert_library_entry(base, sid, entry, lib)
            d['entry'] = entry; d['file'] = out_rel
            by_key[entry['key']] = entry
            stats['new'] += 1
            stats['grid9_canvas_new'] = stats.get('grid9_canvas_new', 0) + 1
            log(f"saved: {out_rel}")
            generated[(shot_id, role)] = entry
            group_first.setdefault(d['group_id'], entry)
            flush_shot(shot_id)
            continue
        if d['mode'] == 'grid9_new':   # 九宫格补图(2026-09-26):俯视图 + 九宫格整图为参考,按本镜机位单独出一张
            layout = layouts[sid]; scene = episode['scenes'][sid]
            facts = d['plate_facts']
            items, phrases, out_of_frame = inventory(scene, layout, d['plate_key'], PLATE_FMT)
            stand = facts.get('standing', '')
            facts['standing_hidden'] = bool(stand.startswith('on ')) and not any(it['name'] == stand[3:] for it in items)
            lighting = lighting_fragment(base, sid, d['scheme'])
            desc, scene_neg = scene_description(base, sid)
            scheme_key = scene_panos.scheme_slug(d['scheme'], d['raw_group'].get('time_of_day'))
            tiles = grid9_entries(lib, scheme_key)
            prompt = build_grid9_fallback_prompt(facts, phrases, out_of_frame, scene, layout, style, lighting, desc, role,
                                                 d['raw_group'].get('time_of_day') or '', axes[sid][2], tiles, d.get('nearest_tile') or {})
            negative = ', '.join(x for x in (plate_negative(style_doc.get('negative_prompt_en') or ''), scene_neg, NEGATIVE_EXTRA, NEGATIVE_MASTER) if x)
            plan_rel = f"assets/concepts/scenes/{sid}/{layout.get('layout_top') or 'layout_top.png'}"
            refs = [plan_rel, d['sheet_rel']]
            start_entry = generated.get((shot_id, 'start')) if role == 'end' else None
            if role == 'end':
                if not start_entry:
                    stats['errors'].append(f'{shot_id}: 镜尾补图缺镜首背景图')
                    continue
                refs.append(start_entry['file'])
            missing = [r for r in refs if not (base/r).is_file() and not (dry_run and start_entry and r == start_entry['file'])]
            if missing:
                stats['errors'].append(f'{shot_id}/{role}: 参考图缺失 {missing}')
                continue
            use_seed = (start_entry or {}).get('seed') if role == 'end' else seed
            if use_seed is None:
                import random
                use_seed = random.randint(1, 2**31-1)
            out_rel = f"assets/concepts/scenes/{sid}/{PLATES_DIR}/{d['key']}.png"
            entry = {'key': d['key'], 'master': False, 'grid9': False, 'grid9_fallback': True, 'file': out_rel, 'whitebox_frame': d.get('shot_frame'),
                     'lighting_scheme_id': d['scheme'], 'time_of_day': d['raw_group'].get('time_of_day'), 'camera': facts, 'size': f'{width}x{height}',
                     'seed': use_seed, 'refs': refs, 'prompt': prompt, 'negative': negative, 'in_frame': items,
                     'pano_ref': {'kind': 'grid9_fallback', 'sheet': d['sheet_rel'], 'scheme': scheme_key, 'nearest_tile': d['view']['grid9'],
                                  'reasons': d['view']['fallback']['reasons']},
                     'plate_mode': 'grid', 'created_by': {'ep': ep, 'shot_id': shot_id, 'group_id': d['group_id'], 'role': role},
                     'written_at': dt.datetime.now().isoformat(timespec='seconds')}
            log(f"== {shot_id} {role} ({d['group_id']}) 九宫格补图 {d['key']} facing {facts['facing']} h={facts['height_m']}m "
                f"lens≈{facts['lens_mm_equiv']}mm pitch {facts['pitch_deg']}° ({width}x{height});参考图 = 俯视图 + 九宫格整图"
                + (' + 镜首成图' if role == 'end' else ''))
            if dry_run:
                entry['dry_run'] = True
                log(prompt); log('refs: ' + json.dumps(refs, ensure_ascii=False))
            else:
                from modules.genmedia import generate_image, get_config
                if channel is None:
                    from modules.genmedia import image_pref_env
                    with image_pref_env('scenes'):
                        cfg = get_config('image')
                    channel = {'provider': cfg.get('provider'), 'model': cfg.get('model')}
                entry['channel'] = channel
                try:
                    generate_image(prompt, str(base/out_rel), negative=negative, refs=[str(base/r) for r in refs],
                                   aspect=PLATE_FMT['aspect_ratio'], size=f'{width}x{height}', seed=use_seed)
                except Exception as error:  # noqa: BLE001
                    stats['errors'].append(f'{shot_id}/{role}: 九宫格补图出图失败 {error}')
                    continue
                (base/out_rel).with_suffix('.json').write_text(json.dumps(entry, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
                upsert_library_entry(base, sid, entry, lib)
            d['entry'] = entry; d['file'] = out_rel
            by_key[entry['key']] = entry
            stats['new'] += 1
            stats['grid9_fallback_new'] = stats.get('grid9_fallback_new', 0) + 1
            log(f"saved: {out_rel}")
            generated[(shot_id, role)] = entry
            group_first.setdefault(d['group_id'], entry)
            flush_shot(shot_id)
            continue
        layout = layouts[sid]; scene = episode['scenes'][sid]
        mfacts = d['master_facts']
        items, phrases, out_of_frame = inventory(scene, layout, d['master_key'], PLATE_FMT)
        stand = mfacts.get('standing', '')
        mfacts['standing_hidden'] = bool(stand.startswith('on ')) and not any(it['name'] == stand[3:] for it in items)
        lighting = lighting_fragment(base, sid, d['scheme'])
        desc, scene_neg = scene_description(base, sid)
        sun_rel = sun_relative(sun, mfacts['bearing_deg']) if sun else None
        plate_mode = stats['modes'].get(sid, 'pano')
        prompt = build_prompt(mfacts, phrases, d['shot'], d['raw_group'], scene, layout, style, lighting, desc, role, sun_rel, out_of_frame,
                              ref_kind=plate_mode)
        negative = ', '.join(x for x in (plate_negative(style_doc.get('negative_prompt_en') or ''), scene_neg, NEGATIVE_EXTRA, NEGATIVE_MASTER) if x)
        # [Image 1] = 场景全景按母图机位重投影(2026-09-10 全景制):规划里服务本机位的锚点优先,空洞过多换锚点,都不行就在本机位加锚点出全景
        # 世界模型模式(2026-09-22):[Image 1] = 上面已在 world 里按母图机位截好的 <key>.world.jpg
        scheme_key = scene_panos.scheme_slug(d['scheme'], d['raw_group'].get('time_of_day'))
        pano_rel = d['world_rel'] if plate_mode == 'world' else str(Path(d['whitebox_frame']).with_name(f"{d['key']}.pano.jpg"))
        pano_info = None
        if plate_mode == 'world':
            wv = d.get('world_view') or {}
            if dry_run:
                pano_info = {'kind': 'world', 'anchor_id': '(dry-run)', 'scheme': None, 'hole_fraction': None}
            elif wv.get('error') or not wv:
                stats['errors'].append(f"{shot_id}/{role}: 世界模型截图失败 {wv.get('error') or '未渲染'}")
                continue
            else:
                pano_info = {k: v for k, v in wv.items() if k != 'file'}
        elif dry_run:
            pano_info = {'kind': 'pano', 'anchor_id': '(dry-run)', 'scheme': scheme_key, 'hole_fraction': None}
        else:
            try:
                pano_info = reproject_for_plate(base, sid, pano_idx[sid], cam_of(d), scheme_key, mfacts, mwidth, mheight, base/pano_rel,
                                                indoor=stats['panos'][sid]['indoor'], seed=seed, log=log)
            except (scene_panos.PanoUnsupported, scene_panos.PanoProjectionError):   # 投影机检 FAIL:不逐镜吞掉,否则每镜都再花钱出一张坏全景
                raise
            except Exception as error:  # noqa: BLE001
                stats['errors'].append(f'{shot_id}/{role}: 全景重投影失败 {error}')
                continue
        pano_info['file'] = pano_rel
        pano_info.setdefault('kind', 'pano')
        refs = [pano_rel]
        start_entry = generated.get((shot_id, 'start')) if role == 'end' else None
        if role == 'end':
            if not start_entry:
                stats['errors'].append(f'{shot_id}: 镜尾母图缺镜首母图')
                continue
            refs.append(start_entry['file'])
        missing = [r for r in refs if not (base/r).is_file() and not (dry_run and (r == pano_rel or (start_entry and r == start_entry['file'])))]
        if missing:
            stats['errors'].append(f'{shot_id}/{role}: 参考图缺失 {missing}')
            continue
        use_seed = (start_entry or {}).get('seed') if role == 'end' else seed
        if use_seed is None:
            import random
            use_seed = random.randint(1, 2**31-1)
        out_rel = f"assets/concepts/scenes/{sid}/{PLATES_DIR}/{d['key']}.png"
        entry = {'key': d['key'], 'master': True, 'file': out_rel, 'whitebox_frame': d['whitebox_frame'], 'lighting_scheme_id': d['scheme'],
                 'time_of_day': d['raw_group'].get('time_of_day'), 'camera': mfacts, 'size': f'{mwidth}x{mheight}', 'seed': use_seed,
                 'refs': refs, 'prompt': prompt, 'negative': negative, 'in_frame': items, 'pano_ref': pano_info, 'plate_mode': plate_mode,
                 'created_by': {'ep': ep, 'shot_id': shot_id, 'group_id': d['group_id'], 'role': role},
                 'written_at': dt.datetime.now().isoformat(timespec='seconds')}
        log(f"== {shot_id} {role} ({d['group_id']}) new master {d['key']} facing {mfacts['facing']} h={mfacts['height_m']}m "
            f"lens≈{mfacts['lens_mm_equiv']}mm ({mwidth}x{mheight});本镜 {d['facts']['lens_mm_equiv']}mm 从母图派生"
            f"{';参考图 = 世界模型截图' if plate_mode == 'world' else ''}")
        if dry_run:
            entry['dry_run'] = True
            log(prompt); log('refs: ' + json.dumps(refs, ensure_ascii=False))
        else:
            from modules.genmedia import generate_image, get_config
            if channel is None:
                from modules.genmedia import image_pref_env
                with image_pref_env('scenes'):   # 场景预览页选的图像模型(空=全局)
                    cfg = get_config('image')
                channel = {'provider': cfg.get('provider'), 'model': cfg.get('model')}
            entry['channel'] = channel
            try:
                generate_image(prompt, str(base/out_rel), negative=negative, refs=[str(base/r) for r in refs],
                               aspect=PLATE_FMT['aspect_ratio'], size=f'{mwidth}x{mheight}', seed=use_seed)
            except Exception as error:  # noqa: BLE001
                stats['errors'].append(f'{shot_id}/{role}: 母图出图失败 {error}')
                continue
            (base/out_rel).with_suffix('.json').write_text(json.dumps(entry, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
            upsert_library_entry(base, sid, entry, lib)   # --force 同 key 覆盖
        d['entry'] = entry; d['file'] = out_rel; d['view'] = view_info(entry, d['facts'], aspect)
        by_key[entry['key']] = entry
        stats['new'] += 1
        log(f"saved: {out_rel}")
        generated[(shot_id, role)] = entry
        group_first.setdefault(d['group_id'], entry)
        flush_shot(shot_id)   # 本镜到此为止已落地的图先写索引(终点图若后续才出,再次 flush 覆盖)
    # 九宫格格子重绘放大(2026-11-06 用户拍板默认执行、不设开关):被选用的格子(含本次 fresh 沿用的)用场景图像模型放大,原地覆盖;
    # 放大不成退回插值格,记 stats.grid9_upscale.fallback,不进 errors、不影响退出码;--max-new 余量用完的记 deferred → pending_new(退出码 3)
    if any(d.get('reuse') in ('grid9', 'user_pref') for d in decisions):
        budget = 0 if budget_hit else (None if max_new is None else max(0, max_new - stats['new']))
        try:
            up = upscale_used_grid9_tiles(base, decisions, libs, dry_run=dry_run, budget=budget, log=log)
        except Exception as error:  # noqa: BLE001  放大整步出错也只进报告,不让整次出图失败
            up = {'done': [], 'reused': [], 'not_needed': [], 'deferred': [], 'planned': [],
                  'fallback': [{'scene_id': '*', 'key': '*', 'shots': [], 'status': 'failed', 'reason': f'放大步骤异常 {str(error)[:300]}'}]}
        stats['grid9_upscale'] = up
        stats['pending_new'] += len(up['deferred'])
        log(f"九宫格格子放大:新放大 {len(up['done'])} 格,已放大沿用 {len(up['reused'])},原生已够 {len(up['not_needed'])},"
            f"退回插值 {len(up['fallback'])},留待下次 {len(up['deferred'])}" + (f",dry-run 待放大 {len(up['planned'])}" if dry_run else ''))
    # 写集索引:按镜落盘(每镜全部决策处理完即写,避免整批跑完才写、中途被杀全丢)
    for shot_id in by_shot:
        flush_shot(shot_id)
    stats['shots'] = len({d['shot_id'] for d in decisions if d.get('file')}) if not dry_run else len(by_shot)
    stats['index'] = str(episode_index_path(base, ep).relative_to(base))
    return stats


# ---------------------------------------------------------------- prompt refs 接线(shot_plate_bound)
# 俯视图/九宫格声明句按「句」剔除(句内无英文句号):图号 token 可有可无——remap 删过 token 的存量正文会留「Spatial layout: is the …」空悬句
# (2026-09-14 liaozhai3 ep01 grp010–017:旧正则要求字面「tiling.」,「tiling, panel divisions … into the frame.」写法漏删)
_MAP_TOK = r'(?:(?:\[Image\s*\d+\]|@Image\s*\d+)\s*)?'
_SPATIAL_RE = re.compile(r'\s*Spatial layout:\s*' + _MAP_TOK + r'is the [^.]*?(?:layout map|multi-angle sheet)[^.]*\.')
_GRID_RE = re.compile(r'(?:\s*(?:\[Image\s*\d+\]|@Image\s*\d+)(?:\s*and\s*(?:\[Image\s*\d+\]|@Image\s*\d+))?\s*|(?<=[.:。])\s*)'
                      r'(?:is|are) the 3x3 multi-angle sheets?[^.]*\.')
_MAPUSE_RE = re.compile(r'\s*Map usage:[^.]*\.')
_MAPONLY_RE = re.compile(r',?\s*and use the map only to keep [^.,;]*? consistent(?=\.)')
_TILE_RE = re.compile(r',?\s*framed like tile\s*\d+\s*of\s*\[Image\s*\d+\]', re.I)
# 段落以自带结尾句终止(三种口径各一句),兜底到 Shot 1 段头或文末;H3 段内含「[Shot 1]」字样,不能拿段头当终止符
_BLOCK_RE = re.compile(r'\s*Shot plates:.*?(?:described in each [Ss]hot\.|按各 Shot 段描述。|(?=\n?\[?Shot\s*1\s*[:：｜|])|$)', re.S)
_IMG_RE = re.compile(r'\[Image\s*(\d+)\]|@Image\s*(\d+)(?!\d)|<Picture\s*(\d+)>')


def _group_or_episode_settings(base: Path, ep: str, gid: str) -> dict:
    """组级设定 assets/group_settings/<ep>/<grp>.json;组没指定模型时回落集级 <ep>/episode.json
    (分镜预览顶部下拉,2026-09-11)。"""
    gs = read(base/'assets/group_settings'/component(ep)/f'{component(gid)}.json', {}) or {}
    if gs.get('video_model'):
        return gs
    es = read(base/'assets/group_settings'/component(ep)/'episode.json', {}) or {}
    return es if es.get('video_model') else gs


def group_is_v25(base: Path, ep: str, gid: str) -> bool:
    """本组生效视频模型是否 Seedance 2.5:组级覆盖(assets/group_settings,无组级时集级 episode.json)→ 项目提示词技能快照 → genmedia 当前视频模型。
    2.5 的场景图绑定必须按其官方结构写(【场景】分组 + 逐镜激活),2.0 式 Shot plates 段对 2.5 无效(dzg6 grp010 实测,2026-09-09)。"""
    def v25(text):
        t = str(text or '').lower()
        return 'seedance-2-5' in t or 'seedance-2.5' in t or 'sd25' in t
    gs = _group_or_episode_settings(base, ep, gid)
    if v25(gs.get('video_model')) or v25((gs.get('effective') or {}).get('skill_id')) or v25((gs.get('effective') or {}).get('resolved_from')):
        return True
    if gs.get('video_model'):
        return False
    eff = ((read(base/'settings.json', {}) or {}).get('prompt_skill') or {}).get('effective') or {}
    if v25(eff.get('skill_id')) or v25(eff.get('resolved_from')):
        return True
    try:
        from modules.whitebox_refs import video_budget
        return v25(video_budget(base, ep, gid).get('model'))
    except Exception:  # noqa: BLE001
        return False


# 机器持有的逐镜句:「场景激活：…。」+ 其后的「本镜画内…：…。」「画外不入画…：…。」「本镜背景：…。」「构图层次：…。」(2026-09-14),整段剔除后重写
_ACT_RE = re.compile(r'\s*场景激活：[^。]*。(?:\s*(?:本镜画内|画外不入画|本镜背景|构图层次)[^：。]*：[^。]*。)*'
                     r'|\s*Scene activation:[^.]*\.(?:\s*(?:In frame left to right|Not in frame \(never paint them into this shot\)|Backdrop behind the subject|Composition layers):[^.]*\.)*')   # 英文机器句(非中文界面,2026-09-23)
_H3_ANCHOR_RE = re.compile(r'\s*Plate anchor:[^.]*\.(?:[^.]*not used in this shot\.)?'
                           r'(?:\s*(?:In frame left to right|Not in frame \(never paint them into this shot\)|Backdrop behind the subject):[^.]*\.)*')


def group_is_h3(base: Path, ep: str, gid: str) -> bool:
    """本组生效视频模型是否 MiniMax H3(引擎无关:模型 id / ComfyUI 工作流名同时含 minimax 与 h3)。
    H3 的图片绑定用官方 <Picture N> 关键帧/构图锚语法逐镜写,2.0 式 Shot plates 段不适用。"""
    def h3(text):
        t = str(text or '').lower()
        return ('minimax' in t and 'h3' in t) or t.endswith('/h3-pe') or t.endswith('/h3-prompt-writing')
    gs = _group_or_episode_settings(base, ep, gid)
    if h3(gs.get('video_model')) or h3((gs.get('effective') or {}).get('skill_id')) or h3((gs.get('effective') or {}).get('resolved_from')):
        return True
    if gs.get('video_model'):
        return False
    eff = ((read(base/'settings.json', {}) or {}).get('prompt_skill') or {}).get('effective') or {}
    if h3(eff.get('skill_id')) or h3(eff.get('resolved_from')):
        return True
    try:
        from modules.whitebox_refs import video_budget
        b = video_budget(base, ep, gid)
        return h3(b.get('model')) or h3(b.get('reason'))
    except Exception:  # noqa: BLE001
        return False


def is_scene_map(ref: str) -> bool:
    name = Path(ref).name
    return ref.startswith('assets/concepts/scenes/') and (name.startswith('layout_top') or name.startswith('grid_9views'))


def plan_group_refs(base: Path, ep: str, gid: str, idx: dict | None = None, episode: dict | None = None) -> dict:
    """本组各镜按镜序应挂的背景图:{'plates': [{shot_id, role, key, file, stale}], 'missing': [shot…], 'group': raw}。"""
    ep, gid = component(ep), component(gid)
    idx = idx if idx is not None else load_episode_index(base, ep)
    episode = episode if episode is not None else (read(base/'directing'/ep/'whitebox'/'episode.json', {}) or {})
    source = read(base/'directing'/ep/'shot_list.json', {}) or {}
    raw = next((g for g in source.get('generation_groups', []) if g.get('group_id') == gid), None)
    if not raw:
        return {'plates': [], 'missing': [], 'group': None}
    wb_group = next((g for g in episode.get('groups', []) if g.get('group_id') == gid), None)
    current = {}
    if wb_group:
        sid = wb_group['scene_id']
        layout = read(base/'assets/concepts/scenes'/sid/'layout.json', {}) or {}
        ex, ez, texts = orientation_axes(layout)
        fmt = render_format(read(base/'settings.json', {}))
        for cam in wb_group['cameras']:
            current[(cam['shot_id'], 'start')] = camera_facts(cam['keyframes'][0], fmt, ex, ez, texts)
            current[(cam['shot_id'], 'end')] = camera_facts(cam['keyframes'][-1], fmt, ex, ez, texts)
    extras = {}
    openings_zh = openings_en = ''
    if wb_group:
        scene = (episode.get('scenes') or {}).get(sid) or {}
        if scene.get('objects'):
            for cam in wb_group['cameras']:
                for role, key in (('start', cam['keyframes'][0]), ('end', cam['keyframes'][-1])):
                    extras[(cam['shot_id'], role)] = shot_view_extras(scene, layout, key, fmt)
        try:
            from modules.scene_panos import openings_for
            o = openings_for(base, sid, raw.get('lighting_scheme_id'), raw.get('time_of_day'))
            openings_zh, openings_en = o['rule_zh'], o['rule']
        except Exception:  # noqa: BLE001
            pass
    # 构图层次点名了白模判为「本组不出现」的人物(#96):该层不写进机器句——否则宿主自己把隐藏人物写进正文,
    # whitebox_hidden_mention 必 FAIL 且工位无权改机器句;composition 与白模不一致由 WARN 指回上游。
    hidden_cast = None
    if wb_group:
        try:
            from modules.whitebox_refs import cast_filter, hidden_cast_mentions
            hidden_cast = cast_filter(base, ep, gid)
        except Exception:  # noqa: BLE001
            hidden_cast = None
    plates, missing, layer_drops = [], [], []
    for k, shot_id in enumerate(raw.get('shots') or [], 1):
        rec = idx['shots'].get(shot_id)
        if not rec or not rec.get('plates'):
            missing.append(shot_id)
            continue
        layers = (read(base/'directing'/ep/'shots'/component(shot_id)/'composition.json', {}) or {}).get('layers') or {}
        if hidden_cast and hidden_cast.get('hidden'):
            for k2 in ('fg', 'mg', 'bg'):
                hits = hidden_cast_mentions(str(layers.get(k2) or ''), wb_group, hidden_cast)
                if hits:
                    layers = {a: b for a, b in layers.items() if a != k2}
                    layer_drops.append((shot_id, k2, hits[0][1]))
        for p in rec['plates']:
            if not (base/p['file']).is_file():
                missing.append(shot_id)
                continue
            ex = extras.get((shot_id, p['role'])) or {}
            plates.append({'shot_id': shot_id, 'shot_no': k, 'role': p['role'], 'key': p['key'], 'file': p['file'],
                           'stale': camera_stale(p.get('camera'), current.get((shot_id, p['role']))) if current else False,
                           'view': p.get('view') or {}, 'in_frame': ex.get('in_frame') or [], 'out_of_frame': ex.get('out_of_frame') or [],
                           'backdrop': ex.get('backdrop') or '', 'centre': ex.get('centre') or [],
                           'adopt': p.get('adopt'), 'exclude_note': p.get('exclude_note'),
                           'layers': {k2: layers.get(k2) for k2 in ('fg', 'mg', 'bg') if layers.get(k2)} if p['role'] == 'start' else {}})
    return {'plates': plates, 'missing': missing, 'group': raw, 'openings_zh': openings_zh, 'openings_en': openings_en,
            'layer_drops': layer_drops}


# ---------------------------------------------------------------- 逐镜画内/画外清单(2026-09-14)
# liaozhai3 S04-09 反例:视频提示词里没有一句约束背景,模型把画外的窗户搬到案后的北粉墙上。plate 阶段实测「画外不可见」清单能拦住
# 身后的东西被画进来,视频阶段同理:按本镜真实机位视锥对白模几何算画内(自左向右)/画外(不得画进)/背景(视轴正对的远处墙面),
# 连同 composition.json 的 fg/mg/bg 逐字注进本镜段;机器持有,--write 幂等重写。
_WALL_RE = re.compile(r'^room-([nsew])-(?:.+-(?:before|after|sill|lintel)|end)$')
_SIDE_KEY = {'n': 'top_of_map', 's': 'bottom_of_map', 'w': 'left_of_map', 'e': 'right_of_map'}
_SIDE_ZH = {'north': '北墙', 'south': '南墙', 'west': '西墙', 'east': '东墙'}


def wall_label(side: str, layout: dict) -> tuple[str, str]:
    """白模墙段 room-<n|s|e|w>-* → (墙名, 布局四边说明全文)。墙名取四边说明的首个分隔符之前(如「北后檐粉墙」),没有说明按方位叫「北墙」。"""
    o = layout.get('orientation') or {}
    text = str(o.get(_SIDE_KEY[side]) or '').strip()
    default = {'top_of_map': 'north', 'bottom_of_map': 'south', 'left_of_map': 'west', 'right_of_map': 'east'}[_SIDE_KEY[side]]
    word = next((w for w in CARD if text.lower().startswith(w)), default)
    body = strip_compass(text) if text.lower().startswith(word) else text   # 英文「north — …」写法先去罗盘词
    name = re.split(r'[(（:：—,，;；]', body, maxsplit=1)[0].strip() if body else ''
    return (name or _SIDE_ZH[word]), text


def shot_view_extras(scene: dict, layout: dict, key: dict, fmt: dict) -> dict:
    """本镜视锥内的画内清单(自左向右,墙段归并成墙名)/画外点状地标/背景(视轴正对的最远墙或大件)/画幅中央的几件。"""
    items, _phrases, out_of_frame = inventory(scene, layout, key, fmt)
    walls = {}
    named = []
    for it in items:
        sides = {m.group(1) for m in (_WALL_RE.match(o) for o in it.get('objects') or []) if m}
        if sides and len(sides) == len(it.get('objects') or []):
            for s in sides:
                w = walls.setdefault(s, {'x': [], 'z': it['z'], 'xmin': 1, 'xmax': -1})
                w['x'].append(it['x']); w['z'] = min(w['z'], it['z']); w['xmin'] = min(w['xmin'], it['xmin']); w['xmax'] = max(w['xmax'], it['xmax'])
            continue
        if not it.get('landmark'):
            continue   # 没登记成布局地标的白模辅助几何(wall_ne / cushion…)只有几何块 id,不是可描述的画面对象,不进视频提示词机器句(#99)
        named.append({'name': it['name'], 'x': it['x'], 'z': it['z'], 'area': max(0.0, it['xmax'] - it['xmin']) / 2 * max(0.0, it['ymax'] - it['ymin']) / 2,
                      'wall': False, 'text': ''})
    for s, w in walls.items():
        name, text = wall_label(s, layout)
        named.append({'name': name, 'x': sum(w['x']) / len(w['x']), 'z': w['z'], 'area': max(0.0, w['xmax'] - w['xmin']) / 2, 'wall': True, 'text': text})
    # 同名归并(布局点地标「北后檐粉墙」与白模墙段 room-n-end 同名):保留墙段/占幅更大的那条,位置取先出现的
    best = {}
    for it in named:
        cur = best.get(it['name'])
        if cur is None or (it['wall'], it['area']) > (cur['wall'], cur['area']):
            best[it['name']] = {**it, 'x': cur['x'] if cur else it['x']}
    ordered = sorted(best.values(), key=lambda it: it['x'])
    seen = set(best)
    centre = [it['name'] for it in sorted((it for it in ordered if abs(it['x']) <= .35), key=lambda it: -it['area'])]
    back = [it for it in ordered if abs(it['x']) <= .45 and (it['wall'] or it['area'] >= .05)]
    backdrop = ''
    if back:
        b = max(back, key=lambda it: (it['wall'], it['z']))   # 视轴正对的墙优先,其次最远的大件
        backdrop = b['text'] if b['text'].startswith(b['name']) else (b['name'] + (f"（{b['text']}）" if b['text'] else ''))
    # 画外清单只列点状实体地标:没有白模实体的 feature 类(室中空地这类面状/概念地标)不列;实体整个在画幅上方的(屋梁)也不列——
    # 它们本就在画幅上缘的暗区外,构图文字常写「上缘是暗梁区」,写成「不得画进」反而自相矛盾
    landmarks = {lm['id']: lm for lm in layout.get('landmarks', []) if isinstance(lm, dict) and lm.get('id')}
    by_name = {}
    for lid, lm in landmarks.items():
        by_name.setdefault(lm.get('name_en') or lm.get('name') or lid, lid)
    project = projector(key, fmt)
    def listed(name):
        lid = by_name.get(name)
        lm = landmarks.get(lid) or {}
        objs = [o for o in scene.get('objects', []) if resolve_landmark(base_name(o['id']), landmarks) == lid]
        if not objs:
            return lm.get('kind') != 'feature'
        hits = [p for o in objs for p in (project(pt) for pt in box_samples(o)) if p]
        overhead = bool(hits) and all(p[1] > 1.0 for p in hits)
        return not overhead
    return {'in_frame': [it['name'] for it in ordered],
            'out_of_frame': [n for n in out_of_frame if n not in seen and listed(n)],
            'backdrop': backdrop, 'centre': centre}


def _zh(text) -> str:
    """注入句内不得出现句号(机器句按「前缀：…。」整句剔除/重写),换成分号;去换行。"""
    return re.sub(r'\s+', ' ', str(text or '')).replace('。', '；').strip(' ；;')


def _en(text) -> str:
    """英文机器句同理:句内不得出现英文句号(按「Prefix: ….」整句剔除/重写),换成分号。"""
    return _zh(text).replace('.', ';').strip(' ;')


def ui_lang_is_zh() -> bool:
    """宿主注入的 Seedance 2.5 机器句随界面语言:中文界面出中文,其余一律英文(2026-09-23,用户裁决)。
    读法与 services/runtime/core.ui_lang_code 一致(state.json ui_lang → genconfig ui_language → 缺省中文),
    不 import core(本模块由 CLI 直接调用);测试可用环境变量 VIDEOAGENTS_UI_LANG 覆盖。"""
    import os
    forced = os.environ.get('VIDEOAGENTS_UI_LANG')
    if forced:
        return forced.strip().lower().startswith('zh')
    data_dir = Path(os.environ.get('VIDEOAGENTS_DATA_DIR', Path(__file__).resolve().parents[1] / 'data')).expanduser()
    runtime = Path(os.environ.get('VIDEOAGENTS_RUNTIME_DIR', data_dir / '.videoagents')).expanduser()
    lang = ''
    try:
        lang = str((json.loads((runtime / 'state.json').read_text(encoding='utf-8')) or {}).get('ui_lang') or '')
    except Exception:  # noqa: BLE001
        pass
    if not lang:
        try:
            cfg = Path(os.environ.get('VIDEOAGENTS_CONFIG_PATH', runtime / 'genconfig.json')).expanduser()
            lang = str((json.loads(cfg.read_text(encoding='utf-8')) or {}).get('ui_language') or '')
        except Exception:  # noqa: BLE001
            pass
    return (lang or 'zh').lower().startswith('zh')


def shot_extras_zh(p: dict) -> str:
    """Seedance 2.5:某镜段头「场景激活：」之后的机器句(画内/画外/背景/构图层次)。"""
    parts = []
    if p.get('in_frame'):
        parts.append('本镜画内自左向右：' + '、'.join(_zh(n) for n in p['in_frame']) + '。')
    if p.get('out_of_frame'):
        parts.append('画外不入画（不得画进本镜）：' + '、'.join(_zh(n) for n in p['out_of_frame']) + '。')
    if p.get('backdrop'):
        parts.append('本镜背景：' + _zh(p['backdrop']) + '。')
    layers = p.get('layers') or {}
    if layers:
        parts.append('构图层次：' + '；'.join(f"{lab}{_zh(layers[k])}" for k, lab in (('fg', '前景'), ('mg', '中景'), ('bg', '背景')) if layers.get(k)) + '。')
    return ''.join(parts)


def shot_extras_en(p: dict, with_layers: bool = False) -> str:
    """2.0 口径的英文画内/画外/背景句;with_layers=True 为 2.5 英文机器句(与 shot_extras_zh 逐句对应,含构图层次)。"""
    parts = []
    if p.get('in_frame'):
        parts.append('In frame left to right: ' + ', '.join(_en(n) for n in p['in_frame']) + '.')
    if p.get('out_of_frame'):
        parts.append('Not in frame (never paint them into this shot): ' + ', '.join(_en(n) for n in p['out_of_frame']) + '.')
    if p.get('backdrop'):
        parts.append('Backdrop behind the subject: ' + _en(p['backdrop']) + '.')
    layers = p.get('layers') or {}
    if with_layers and layers:
        parts.append('Composition layers: ' + '; '.join(f"{lab} {_en(layers[k])}" for k, lab in (('fg', 'foreground'), ('mg', 'midground'), ('bg', 'background')) if layers.get(k)) + '.')
    return ' '.join(parts)


def _view_fracs(v: dict):
    """本镜占背景图的(高, 宽)比例;旧记录只有 fraction(宽高同比),都没有 → (None, None)。"""
    fh, fw = v.get('fraction'), v.get('fraction_w')
    if not fh and not fw:
        return None, None
    fh = fh or 1.0
    return fh, fw or fh


def view_phrase_zh(p: dict) -> str:
    """本镜在母图里的位置(view.fraction / fraction_w / 带符号朝向偏差 / 中央几件)。
    背景图 16:9 而本镜画幅不同时(2026-10-09)宽、高分开写;九宫格格子 / 补图 / 手工截图(aspect_only)只写画幅差。"""
    v = p.get('view') or {}
    fh, fw = _view_fracs(v)
    if not fh:
        return '这是该机位的背景图'
    if min(fh, fw) >= .85:
        return '这是该机位的背景图，镜头取景与它基本一致'
    pos = []
    bd, pd = float(v.get('bearing_delta_deg') or 0), float(v.get('pitch_delta_deg') or 0)
    if abs(bd) >= 3:
        pos.append('偏右' if bd > 0 else '偏左')
    if abs(pd) >= 3:
        pos.append('偏上' if pd > 0 else '偏下')
    centre = '、'.join(_zh(n) for n in (p.get('centre') or [])[:2])
    what = '背景图' if v.get('aspect_only') else '母图'
    if abs(fw - fh) < .05:
        size = f"约占{what}宽高的{max(1, round(fh * 10))}成"
    else:
        size = '、'.join(('宽度占满' if fw >= .97 else f'宽约占{what}的{max(1, round(fw * 10))}成',
                          '高度占满' if fh >= .97 else f'高约占{what}的{max(1, round(fh * 10))}成'))
    head = '这是该机位的背景图，镜头画面是其中的一块' if v.get('aspect_only') else '这是该机位的广角母图，镜头画面是其中更紧的一块'
    return (f"{head}（{size}，中心{''.join(pos) or '居中'}" + (f"，以{centre}为中心" if centre else '') + '）')


def view_phrase_en(p: dict) -> str:
    v = p.get('view') or {}
    fh, fw = _view_fracs(v)
    if not fh or min(fh, fw) >= .85:
        return 'the shot frames almost exactly this view'
    pos = []
    bd, pd = float(v.get('bearing_delta_deg') or 0), float(v.get('pitch_delta_deg') or 0)
    if abs(bd) >= 3:
        pos.append('right' if bd > 0 else 'left')
    if abs(pd) >= 3:
        pos.append('up' if pd > 0 else 'down')
    centre = ', '.join(_zh(n) for n in (p.get('centre') or [])[:2])
    if abs(fw - fh) < .05:
        size = f"about {int(round(fh * 100))}% of its width and height"
    else:
        size = ' and '.join(('its full width' if fw >= .97 else f"about {int(round(fw * 100))}% of its width",
                             'its full height' if fh >= .97 else f"about {int(round(fh * 100))}% of its height"))
    return (f"the shot frames a tighter view inside this plate ({size}, "
            f"centred {'/'.join(pos) if pos else 'in the middle'}" + (f", on {centre}" if centre else '') + ')')


SCENE_LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'


def scene_labels(plates: list) -> dict:
    """按 refs 顺序给每张背景图一个场景字母:{file: 'A'}(同一文件复用同一字母)。"""
    labels = {}
    for p in plates:
        if p['file'] not in labels:
            labels[p['file']] = SCENE_LETTERS[len(labels) % 26]
    return labels



# ---------------------------------------------------------------- 逐图采用口径(2026-10-05,#113)
# 集索引单图条目可选字段:adopt = 采用项子集(缺省四项全采),exclude_note = 追加的不采用说明(用户手工换图/截图后收窄口径,
# 如「不采用右侧海面」);各口径的采用句按字段生成,缺省回落固定文案,--write 幂等;写入走 code/plate_adopt.py 或预览页。
ADOPT_ITEMS = (('layout', '空间布局', 'spatial layout'), ('architecture', '建筑', 'architecture'),
               ('materials', '材质', 'materials'), ('lighting', '光线', 'lighting'))
_ADOPT_ALIASES = {'light': 'lighting', 'material': 'materials', 'space': 'layout', 'spatial_layout': 'layout',
                  '空间布局': 'layout', '布局': 'layout', '建筑': 'architecture', '材质': 'materials', '光线': 'lighting', '光照': 'lighting'}


def normalize_adopt(items) -> list | None:
    """采用项归一成 ADOPT_ITEMS 的键(保持规范顺序);None/空/全采 → None(= 缺省)。认不出的项抛 ValueError。"""
    if items is None:
        return None
    if isinstance(items, str):
        items = [x for x in re.split(r'[,，、;；\s]+', items) if x]
    keys = []
    for it in items:
        k = _ADOPT_ALIASES.get(str(it).strip().lower(), str(it).strip().lower())
        if k not in {a for a, _, _ in ADOPT_ITEMS}:
            raise ValueError(f'未知采用项 {it!r}(可选:{", ".join(a for a, _, _ in ADOPT_ITEMS)})')
        if k not in keys:
            keys.append(k)
    keys = [a for a, _, _ in ADOPT_ITEMS if a in keys]
    return None if not keys or len(keys) == len(ADOPT_ITEMS) else keys


def adopt_custom(p: dict) -> bool:
    return bool(p.get('adopt')) or bool(str(p.get('exclude_note') or '').strip())


def adopt_clause_zh(p: dict) -> str:
    """「只采用空间布局、建筑、材质和光线，不采用图中任何人物，…」:按 adopt / exclude_note 生成,缺省固定文案。"""
    keys = normalize_adopt(p.get('adopt')) or [a for a, _, _ in ADOPT_ITEMS]
    take = [zh for a, zh, _ in ADOPT_ITEMS if a in keys]
    drop = [zh for a, zh, _ in ADOPT_ITEMS if a not in keys]
    text = '只采用' + ('、'.join(take[:-1]) + '和' + take[-1] if len(take) > 1 else take[0])
    if drop:
        text += '，不采用图中的' + '、'.join(drop)
    text += '，不采用图中任何人物，不得凭空添加图中没有的陈设，尤其不得添加图中没有的窗户、门洞与家具。'
    note = str(p.get('exclude_note') or '').strip()
    if note:
        text += '另：' + note.rstrip('。.;；') + '。'
    return text


def adopt_clause_en(p: dict) -> str:
    """英文版采用句(build_block_v25_en);以 '. ' 收尾。"""
    keys = normalize_adopt(p.get('adopt')) or [a for a, _, _ in ADOPT_ITEMS]
    take = [en for a, _, en in ADOPT_ITEMS if a in keys]
    drop = [en for a, _, en in ADOPT_ITEMS if a not in keys]
    text = 'use only its ' + (', '.join(take[:-1]) + ' and ' + take[-1] if len(take) > 1 else take[0])
    if drop:
        text += '; do not take its ' + ' or '.join(drop) + ' from the plate'
    text += '; do not use any person in the image; never invent set dressing that is not in the plate, especially windows, doorways and furniture. '
    note = str(p.get('exclude_note') or '').strip()
    if note:
        text += 'Also: ' + note.rstrip('。.;；') + '. '
    return text


def adopt_tail_en(p: dict) -> str:
    """H3 / 2.0 口径在固定说明后追加的收窄句(缺省空串,保持存量文案不变)。"""
    if not adopt_custom(p):
        return ''
    keys = normalize_adopt(p.get('adopt')) or [a for a, _, _ in ADOPT_ITEMS]
    drop = [en for a, _, en in ADOPT_ITEMS if a not in keys]
    parts = []
    if drop:
        parts.append('do not take its ' + ' or '.join(drop) + ' from the plate')
    note = str(p.get('exclude_note') or '').strip()
    if note:
        parts.append(note.rstrip('。.;；'))
    return ''.join(', ' + x for x in parts)


def build_block_v25(plates: list, openings_zh: str = '') -> str:
    """Seedance 2.5 口径:按官方规范把背景图定义成独立场景槽位(【场景】分组),逐镜激活由 Shot 段的「场景激活：」句承担。
    每个槽位写明本镜在母图里的位置(view_phrase_zh);夜间方案附洞口暗面句(openings_zh)。"""
    labels = scene_labels(plates)
    lines = []
    seen = set()
    for p in plates:
        if p['file'] in seen:
            continue
        seen.add(p['file'])
        users = [f"Shot {q['shot_no']}" + ('落幅' if q['role'] == 'end' else '') for q in plates if q['file'] == p['file']]
        lines.append(f"场景{labels[p['file']]}（{'、'.join(users)} 的机位，空场景 background plate）参考 [Image {p['index']}]，"
                     f"{view_phrase_zh(p)}：{adopt_clause_zh(p)}")
    return (BLOCK_KEY + ' 【场景】' + ''.join(lines)
            + '各场景只在点名的镜头里激活；同一地点的不同机位是不同场景槽位，不得合并、不得把一个镜头的场景带进另一个镜头。'
            + (_zh(openings_zh) + '。' if openings_zh else '')
            + '背景图只作场景参照：画面不得停在空场，人物与动作按各 Shot 段描述。')


def build_block_v25_en(plates: list, openings_en: str = '') -> str:
    """build_block_v25 的英文版(非中文界面):同样的【场景】槽位结构,句子用英文;结尾句须以 described in each Shot. 收束(_BLOCK_RE 终止符)。"""
    labels = scene_labels(plates)
    lines = []
    seen = set()
    for p in plates:
        if p['file'] in seen:
            continue
        seen.add(p['file'])
        users = [f"Shot {q['shot_no']}" + (' end' if q['role'] == 'end' else '') for q in plates if q['file'] == p['file']]
        lines.append(f"Scene {labels[p['file']]} (camera position of {', '.join(users)}; empty background plate) reference [Image {p['index']}], "
                     f"{view_phrase_en(p)}: {adopt_clause_en(p)}")
    return (BLOCK_KEY + ' 【Scene】' + ''.join(lines)
            + 'Each scene is activated only in the shots that name it; different camera positions of the same location are separate scene slots — '
              'never merge them or carry one shot\'s scene into another. '
            + (_en(openings_en) + '. ' if openings_en else '')
            + 'Background plates are set references only: never hold the shot on an empty set; characters and motion described in each Shot.')


def activation_line_en(plates: list, shot_no: int) -> str:
    """activation_line 的英文版:「Scene activation: use Scene A ([Image 1], start) and Scene B ([Image 2], end); do not use Scene C ([Image 3]).」+ 英文机器句。"""
    labels = scene_labels(plates)
    mine = [p for p in plates if p['shot_no'] == shot_no]
    others = sorted({labels[p['file']] for p in plates if p['shot_no'] != shot_no} - {labels[p['file']] for p in mine})
    use = ' and '.join(f"Scene {labels[p['file']]} ([Image {p['index']}]" + (', end' if p['role'] == 'end' else (', start' if len(mine) > 1 else '')) + ')' for p in mine)
    text = f"Scene activation: use {use}"
    if others:
        text += '; do not use ' + ', '.join(f"Scene {o} ([Image {next(p['index'] for p in plates if labels[p['file']] == o)}])" for o in others)
    start = next((p for p in mine if p['role'] == 'start'), mine[0] if mine else None)
    extras = shot_extras_en(start, with_layers=True) if start else ''
    return ' ' + text + '.' + (' ' + extras if extras else '') + ' '


def activation_line(plates: list, shot_no: int) -> str:
    """某镜的「场景激活：」句:使用本镜的场景(两张图的镜写起幅/落幅),不采用同组其它场景;其后接本镜画内/画外/背景/构图层次机器句。"""
    labels = scene_labels(plates)
    mine = [p for p in plates if p['shot_no'] == shot_no]
    others = sorted({labels[p['file']] for p in plates if p['shot_no'] != shot_no} - {labels[p['file']] for p in mine})
    use = '与'.join(f"场景{labels[p['file']]}（[Image {p['index']}]" + ('，落幅' if p['role'] == 'end' else ('，起幅' if len(mine) > 1 else '')) + '）' for p in mine)
    text = f"场景激活：使用{use}"
    if others:
        text += '；不采用' + '、'.join(f"场景{o}（[Image {next(p['index'] for p in plates if labels[p['file']] == o)}]）" for o in others)
    start = next((p for p in mine if p['role'] == 'start'), mine[0] if mine else None)
    return text + '。' + (shot_extras_zh(start) if start else '')


def build_block_h3(plates: list, openings_en: str = '') -> str:
    """MiniMax H3 Ref2VA 口径:背景图 = 各镜的构图锚 <Picture N>(官方 2.2:图片作某镜首帧/关键帧/构图锚时用独立 <Picture N> 条目,
    并写明映射到哪个镜头);[Image N] 并列保留供项目机检。"""
    parts = []
    for p in plates:
        n = p['index']
        role = 'end-of-move composition anchor' if p['role'] == 'end' else 'composition anchor'
        parts.append(f"<Picture {n}> ([Image {n}]) is the empty background plate and {role} of [Shot {p['shot_no']}], photographed from "
                     f"that shot's camera position with nobody in it — {view_phrase_en(p)}; reference for architecture, "
                     f"set dressing, lighting and camera space only, never invent set elements (windows, doorways, furniture) that are not in the plate{adopt_tail_en(p)}")
    return (BLOCK_KEY + ' ' + '; '.join(parts) + '. Each shot follows only its own plate for its set. ' + (openings_en + ' ' if openings_en else '')
            + 'The plates are set references, never frames to hold on — keep the framing, subjects and actions described in each shot.')


def anchor_line_h3(plates: list, shot_no: int) -> str:
    """某镜的「Plate anchor:」句。同一张背景图被本组多个镜共用时(refs 去重后 index 相同),
    「not used in this shot」只列本镜没用到的图,不能把本镜自己的图也写进去(否则同一段先说对应 <Picture N> 又说 <Picture N> 不用,模型会忽略这张构图图)。"""
    mine = [p for p in plates if p['shot_no'] == shot_no]
    used = {p['index'] for p in mine}
    others = [p for p in plates if p['shot_no'] != shot_no and p['index'] not in used]
    use = ' and '.join(f"<Picture {p['index']}> ([Image {p['index']}])" + (' at the end of the move' if p['role'] == 'end' else '') for p in mine)
    text = f"Plate anchor: this shot's set corresponds to {use} — {view_phrase_en(mine[0]) if mine else 'the shot frames a tighter view inside it'}."
    if others:
        seen = []
        for p in others:
            tag = f"<Picture {p['index']}> ([Image {p['index']}])"
            if tag not in seen:
                seen.append(tag)
        text += ' ' + ', '.join(seen) + ' not used in this shot.'
    start = next((p for p in mine if p['role'] == 'start'), mine[0] if mine else None)
    ex = shot_extras_en(start) if start else ''
    return text + (' ' + ex if ex else '')


def build_block(plates: list, openings_en: str = '') -> str:
    parts = []
    for p in plates:
        n = p['index']
        if p['role'] == 'start':
            two = any(q['shot_id'] == p['shot_id'] and q['role'] == 'end' for q in plates)
            parts.append(f"[Image {n}] is the empty background plate of Shot {p['shot_no']}"
                         + (" (start plate, where the camera move begins)" if two else '')
                         + f", photographed from that shot's camera position with nobody in it — {view_phrase_en(p)}: "
                           "keep its place, walls, furniture, materials, camera height and lighting, frame it as the Shot describes, never invent "
                           "set elements (windows, doorways, furniture) that are not in the plate, then add the characters" + adopt_tail_en(p)
                         + ((' — ' + shot_extras_en(p).rstrip('.')) if shot_extras_en(p) else ''))
        else:
            parts.append(f"[Image {n}] is the end plate of Shot {p['shot_no']} (where the camera move ends); the shot travels from a "
                         "tighter view inside the start plate to a tighter view inside this plate")
    return (BLOCK_KEY + ' ' + '; '.join(parts) + '. Each Shot uses only its own plate for its background and camera angle — do not carry one '
            "Shot's plate into another Shot. " + (openings_en + ' ' if openings_en else '')
            + 'Background plates are set references only: never freeze the shot on them, keep the framing, '
            'characters and motion described in each Shot.')


def _remap_images(text: str, old: list, new: list) -> tuple[str, list]:
    """按路径映射重排 [Image N]/@Image N/<Picture N>;引用已移除素材的 token 直接删除并记入 warnings。"""
    warns = []
    def replace(m):
        n = int(m.group(1) or m.group(2) or m.group(3))
        if n < 1 or n > len(old) or old[n-1] not in new:
            warns.append(f'正文引用已移除的素材 {m.group(0)}(已删除该引用,请核对上下文)')
            return ''
        i = new.index(old[n-1]) + 1
        if m.group(3):
            return f'<Picture {i}>'
        return f'[Image {i}]' if m.group(1) else f'@Image {i}'
    return _IMG_RE.sub(replace, text), warns


def apply_prompt(prompt: dict, plan: dict, v25: bool = False, h3: bool = False, zh: bool | None = None) -> tuple[dict, list]:
    """幂等回写:剔除俯视图/九宫格 refs 与其声明句,角色/生物 sheet 之后插入本组背景图,重排编号,写 Shot plates 段。
    v25=True(Seedance 2.5):Shot plates 段改写为【场景】分组,并在每个 Shot 段头插入「场景激活：」句(逐镜点名激活/不采用)。"""
    out = copy.deepcopy(prompt)
    old = [r for r in (out.get('refs') or []) if isinstance(r, str)]
    vp = out.get('video_prompt') or ''
    vp = _SPATIAL_RE.sub('', vp); vp = _GRID_RE.sub('', vp); vp = _MAPUSE_RE.sub('', vp); vp = _MAPONLY_RE.sub('', vp)
    vp = _TILE_RE.sub('', vp); vp = _BLOCK_RE.sub(' ', vp)
    vp = _ACT_RE.sub('', vp); vp = _H3_ANCHOR_RE.sub('', vp)
    keep = [r for r in old if not is_scene_map(r) and f'/{PLATES_DIR}/' not in r]
    plates = [p['file'] for p in plan['plates']]
    plates = list(dict.fromkeys(plates))
    cut = 0
    for i, r in enumerate(keep):
        if r.startswith('assets/concepts/characters/') or r.startswith('assets/concepts/creatures/'):
            cut = i + 1
    new = keep[:cut] + plates + keep[cut:]
    vp, warns = _remap_images(vp, old, new)
    if plates:
        indexed = []
        for p in plan['plates']:
            indexed.append({**p, 'index': new.index(p['file']) + 1})
        if zh is None:
            zh = ui_lang_is_zh()   # 2.5 机器句随界面语言(2026-09-23):中文界面中文,其余英文;机检两套都认
        block = ((build_block_v25(indexed, plan.get('openings_zh', '')) if zh else build_block_v25_en(indexed, plan.get('openings_en', ''))) if v25
                 else build_block_h3(indexed, plan.get('openings_en', '')) if h3
                 else build_block(indexed, plan.get('openings_en', '')))
        m = re.search(r'\[?Shot\s*1\s*[:：｜|\]]', vp)
        vp = (vp[:m.start()].rstrip() + ' ' + block + ' ' + vp[m.start():]) if m else (vp.rstrip() + ' ' + block)
        after = vp.find(block) + len(block)   # 段头只在 Shot plates 段之后找(H3 段文本里含「[Shot k]」字样)
        if h3:
            for shot_no in sorted({p['shot_no'] for p in indexed}):
                head = re.compile(r'\[?Shot\s*%d\s*(?:[:：\]]|[｜|][^。.\n]*[。.])' % shot_no).search(vp, after)
                if head:
                    vp = vp[:head.end()] + ' ' + anchor_line_h3(indexed, shot_no) + vp[head.end():]
        if v25:
            # 每个 Shot 段头(Shot k: / Shot k｜标题。)之后插入机器持有的「场景激活：」句,Agent 自己的「使用：/不采用：」清单不动
            for shot_no in sorted({p['shot_no'] for p in indexed}):
                head = re.compile(r'Shot\s*%d\s*(?:[:：]|[｜|][^。.\n]*[。.])' % shot_no).search(vp, after)
                if head:
                    # 段头紧跟的时间段标签(sync_shot_timing 写入的 `0-2秒：`)须留在段头后,激活句插在标签之后(issue #89/#90:两 sync 结果与调用顺序无关)
                    from modules.shot_timing import TAG_RE
                    at, sep = head.end(), ''
                    tag = TAG_RE.match(vp, at + len(vp[at:]) - len(vp[at:].lstrip(' \t')))
                    if tag:
                        at, sep = tag.end(), ('' if tag.group(0).endswith('：') else ' ')
                    vp = vp[:at] + sep + (activation_line(indexed, shot_no) if zh else activation_line_en(indexed, shot_no)) + vp[at:]
    vp = paragraphize(re.sub(r'[ \t]{2,}', ' ', vp))
    out['refs'] = new
    out['video_prompt'] = vp
    out['shot_plates'] = {'plates': [{k: p[k] for k in ('shot_id', 'role', 'key', 'file')} for p in plan['plates']],
                          'missing': plan['missing'], 'source': 'sync_shot_plates.v1'}
    note = f"分镜背景图自动接线(code/sync_shot_plates.py):refs 挂 {len(plates)} 张背景图" + (f";缺图的镜:{plan['missing']}" if plan['missing'] else '') + ';俯视图/九宫格不再进 refs'
    notes = [n for n in (out.get('notes') or []) if not str(n).startswith('分镜背景图自动接线(')]
    notes.append(note); out['notes'] = notes
    return out, warns


def check_prompt(prompt: dict, plan: dict, gid: str, strict: bool = False, v25: bool = False, h3: bool = False) -> tuple[list, list]:
    errs, warns = [], []
    refs = [r for r in (prompt.get('refs') or []) if isinstance(r, str)]
    vp = prompt.get('video_prompt') or ''
    for r in refs:
        if is_scene_map(r):
            errs.append(f"{gid}: refs 含场景俯视图/九宫格 {r}(2026-09-09 起俯视图仅供分镜预览、九宫格已退役,不进视频参考图;跑 code/sync_shot_plates.py --write 清理)")
    if 'Spatial layout:' in vp or 'Map usage:' in vp or _GRID_RE.search(vp) or _MAPONLY_RE.search(vp):
        warns.append(f"{gid}: 正文残留 Spatial layout / Map usage 俯视图声明句,建议 --write 清理")
    for shot_id in plan['missing']:
        (errs if strict else warns).append(f"{gid}/{shot_id}: 尚无分镜背景图(白模签字并导出后由 p6-shot-plates 生成:code/render_shot_plates.py)")
    if not plan['plates']:
        if BLOCK_KEY in vp:
            warns.append(f"{gid}: 正文含 {BLOCK_KEY} 段但本组无背景图,建议 --write 清理")
        return errs, warns
    block = _BLOCK_RE.search(vp).group(0) if BLOCK_KEY in vp else ''
    body_text = _BLOCK_RE.sub(' ', vp)   # 段头只在 Shot plates 段之外找
    for p in plan['plates']:
        if p['file'] not in refs:
            errs.append(f"{gid}/{p['shot_id']}: refs 未挂 {p['role']} 背景图 {p['file']}(跑 code/sync_shot_plates.py --write)")
            continue
        n = refs.index(p['file']) + 1
        if v25:
            if not (re.search(r'场景[A-Z]（[^）]*background plate）参考 \[Image\s*%d\]' % n, block)
                    or re.search(r'Scene [A-Z] \([^)]*background plate\) reference \[Image\s*%d\]' % n, block)):
                errs.append(f"{gid}/{p['shot_id']}: Seedance 2.5 口径 {BLOCK_KEY} 段缺【场景】槽位「场景X（… background plate）参考 [Image {n}]」(跑 code/sync_shot_plates.py --write)")
            shot_no = p['shot_no']
            seg = re.search(r'Shot\s*%d\s*(?:[:：]|[｜|][^。.\n]*[。.])(.*?)(?=Shot\s*\d+\s*[:：｜|]|Global constraints:|$)' % shot_no, body_text, re.S)
            body = seg.group(1) if seg else ''
            if not (re.search(r'场景激活：使用[^。]*\[Image\s*%d\]' % n, body) or re.search(r'Scene activation: use[^.]*\[Image\s*%d\]' % n, body)):
                errs.append(f"{gid}/{p['shot_id']}: Shot {shot_no} 段缺「场景激活：使用场景X（[Image {n}]）…」句(2.5 逐镜激活;跑 --write)")
            elif p['role'] == 'start' and p.get('in_frame') and '本镜画内' not in body and 'In frame left to right' not in body:
                errs.append(f"{gid}/{p['shot_id']}: Shot {shot_no} 段缺「本镜画内自左向右：…。画外不入画…」机器句(按本镜视锥算的画内/画外清单;跑 --write)")
            elif p['role'] == 'start' and p.get('layers') and '构图层次：' not in body and 'Composition layers:' not in body:
                warns.append(f"{gid}/{p['shot_id']}: Shot {shot_no} 段缺「构图层次：」句(composition.json layers 未注入;跑 --write)")
        elif h3:
            if not re.search(r'<Picture\s*%d>\s*\(\[Image\s*%d\]\)[^.;]*composition anchor of \[Shot\s*%d\]' % (n, n, p['shot_no']), block):
                errs.append(f"{gid}/{p['shot_id']}: H3 口径 {BLOCK_KEY} 段缺「<Picture {n}> ([Image {n}]) … composition anchor of [Shot {p['shot_no']}]」(跑 code/sync_shot_plates.py --write)")
            seg = re.search(r'\[?Shot\s*%d\s*(?:[:：\]]|[｜|][^。.\n]*[。.])(.*?)(?=\[?Shot\s*\d+\s*[:：｜|\]]|Global constraints:|overall_soundscape:|$)' % p['shot_no'], body_text, re.S)
            body = seg.group(1) if seg else ''
            if not re.search(r'Plate anchor:[^.]*<Picture\s*%d>' % n, body):
                errs.append(f"{gid}/{p['shot_id']}: Shot {p['shot_no']} 段缺「Plate anchor: … <Picture {n}>」句(H3 逐镜构图锚;跑 --write)")
        elif not re.search(r'\[Image\s*%d\][^.;]*(background plate|end plate)' % n, block):
            errs.append(f"{gid}/{p['shot_id']}: {BLOCK_KEY} 段缺 [Image {n}] 的 {p['role']} 背景图说明句")
        if adopt_custom(p) and block and not any(x and x in block for x in (adopt_clause_zh(p), adopt_clause_en(p).strip(), adopt_tail_en(p))):
            warns.append(f"{gid}/{p['shot_id']}: {p['role']} 背景图的采用口径(adopt / exclude_note)尚未写进 {BLOCK_KEY} 段(跑 code/sync_shot_plates.py --write)")
        if p.get('stale'):
            warns.append(f"{gid}/{p['shot_id']}: {p['role']} 背景图机位与当前白模不一致(白模重调度后过期),重跑 code/render_shot_plates.py")
    if BLOCK_KEY not in vp:
        errs.append(f"{gid}: video_prompt 缺 \"{BLOCK_KEY}\" 段")
    return errs, warns


def sync_group(base: Path, ep: str, gid: str, write: bool = False, strict: bool = False, idx=None, episode=None) -> dict:
    ep, gid = component(ep), component(gid)
    plan = plan_group_refs(base, ep, gid, idx, episode)
    pp = base/'assets/prompts'/ep/f'{gid}.json'
    prompt = read(pp, None)
    result = {'group_id': gid, 'plates': [p['file'] for p in plan['plates']], 'missing': plan['missing'],
              'has_prompt': isinstance(prompt, dict), 'updated': False, 'errors': [], 'warnings': []}
    if plan['group'] is None:
        result['errors'].append(f'{gid}: shot_list 无此组')
        return result
    if not isinstance(prompt, dict):
        return result
    v25 = group_is_v25(base, ep, gid)
    h3 = (not v25) and group_is_h3(base, ep, gid)
    result['seedance_25'] = v25; result['minimax_h3'] = h3
    for shot_id, layer, term in plan.get('layer_drops') or []:
        result['warnings'].append(f"{gid}/{shot_id}: composition.json layers.{layer} 点名了本组白模不出现的人物「{term}」,该层未写进「构图层次」机器句"
                                  "(上游 composition 与白模不一致,回派 shot-planning / whitebox-staging 对齐)")
    if write:
        updated, warns = apply_prompt(prompt, plan, v25, h3)
        result['warnings'].extend(f'{gid}: {w}' for w in warns)
        if updated != prompt:
            backup = base/'directing'/ep/'whitebox'/'prompt_backups'/pp.name
            backup.parent.mkdir(parents=True, exist_ok=True)
            if not backup.exists():
                backup.write_bytes(pp.read_bytes())
            tmp = pp.with_suffix('.json.tmp')
            tmp.write_text(json.dumps(updated, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
            os.replace(tmp, pp)
            result['updated'] = True
        prompt = updated
    e, w = check_prompt(prompt, plan, gid, strict, v25, h3)
    result['errors'].extend(e); result['warnings'].extend(w)
    return result


def sync_episode(base: Path, ep: str, groups=None, write: bool = False, strict: bool = False) -> dict:
    ep = component(ep)
    source = read(base/'directing'/ep/'shot_list.json', {}) or {}
    ids = [g['group_id'] for g in source.get('generation_groups', []) if g.get('group_id')]
    unknown = sorted(set(groups or []) - set(ids))
    if groups:
        ids = [g for g in ids if g in set(groups)]
    idx = load_episode_index(base, ep)
    episode = read(base/'directing'/ep/'whitebox'/'episode.json', {}) or {}
    rows = [sync_group(base, ep, gid, write, strict, idx, episode) for gid in ids]
    errors = [f'{g}: unknown group' for g in unknown] + [e for r in rows for e in r['errors']]
    warnings = [w for r in rows for w in r['warnings']]
    return {'groups': rows, 'updated_prompts': [r['group_id'] for r in rows if r['updated']],
            'errors': errors, 'warnings': warnings}


# ---------------------------------------------------------------- coverage status(验收机检 shot_plates_complete)
def status_episode(base: Path, ep: str, only=None) -> dict:
    """每镜背景图覆盖状态:ok / partial(缺镜尾) / missing / stale(机位与当前白模不一致) / file_missing /
    manual_needed(九宫格手动补图模式下没有合适格子、也没有合适的手工截图,等用户补)/
    fill_pending(画板式补图还没有改视角指令,最近格占位,2026-11-07)。
    验收以此为准,不采信 Agent 自述;退出码由调用方按 problems 判。"""
    plan = plan_episode(base, ep, only)
    idx = load_episode_index(base, ep)
    need = {}
    for j in plan['jobs']:
        need.setdefault(j['shot_id'], {})[j['role']] = j['facts']
    scene_of = {j['shot_id']: j['scene_id'] for j in plan['jobs']}
    lib_by_key = {}
    plates_of = {}
    for sid in set(scene_of.values()):
        plates_of[sid] = load_library(base, sid)['plates']
        for e in plates_of[sid]:
            lib_by_key[e['key']] = e
    shots = {}
    legacy_shots = []
    interpolated = []
    modes = {}
    for shot_id, roles in need.items():
        rec = idx['shots'].get(shot_id) or {}
        have = {p['role']: p for p in rec.get('plates', []) if isinstance(p, dict)}
        state = 'ok'
        legacy = False
        for role, facts in roles.items():
            p = have.get(role)
            if not p:
                state = 'missing' if role == 'start' else ('partial' if state == 'ok' else state)
            elif not (base/p['file']).is_file():
                state = 'file_missing'
            elif camera_stale(p.get('camera'), facts) and state == 'ok':
                state = 'stale'
            elif (p.get('reuse') == 'grid9' and (p.get('view') or {}).get('manual_needed') and state == 'ok'
                  and modes.setdefault(scene_of[shot_id], effective_plate_mode(base, scene_of[shot_id])) == 'grid_manual'):
                state = 'manual_needed'    # 九宫格手动补图:最近格只是占位,等用户手工截取(或在分镜预览「换图」手选)
            elif p.get('reuse') == 'grid9' and (p.get('view') or {}).get('fill_pending') and state == 'ok':
                state = 'fill_pending'     # 画板式补图(2026-11-07):最近格只是占位,等 Agent 写改视角指令后重跑出图(或用户「换图」手选)
            if p and p.get('key') in lib_by_key and is_legacy(lib_by_key[p['key']]):
                legacy = True
            ps = plates_of.get(scene_of[shot_id]) or []
            le = next((e for e in ps if p and e.get('key') == p.get('key')), None)
            root = grid9_lowres_root(base, scene_of[shot_id], le, ps) if le and p.get('file') == le.get('file') else None
            if (root and not (p.get('view') or {}).get('manual_needed') and not (p.get('view') or {}).get('fill_pending')
                    and grid9_upscale_precheck(base, le, root)[0] in ('todo', 'skipped')):
                interpolated.append(f'{shot_id}:{role}')   # 用到的格子及其无 AI 派生图(自动选 / 换图手选)还没放大成功(2026-11-06):只作 WARN
        if legacy:
            legacy_shots.append(shot_id)
        shots[shot_id] = {'state': state, 'need': sorted(roles), 'have': sorted(have), 'legacy': legacy,
                          'files': [p['file'] for p in have.values()]}
    problems = {k: v['state'] for k, v in shots.items() if v['state'] != 'ok'}
    # legacy(2026-09-10 前非全景制出的图)只作 WARN 不算问题:整体重出有费用,由用户决定(--repano)
    # grid9_interpolated(2026-11-06):用的九宫格格子还是插值版(放大没成或还没跑到),同样只作 WARN
    return {'ep': component(ep), 'shots_total': len(shots), 'shots_ok': len(shots) - len(problems),
            'plates_needed': sum(len(v['need']) for v in shots.values()), 'problems': problems, 'shots': shots,
            'legacy_shots': legacy_shots, 'grid9_interpolated': interpolated}


# ---------------------------------------------------------------- 换图(2026-09-23 分镜预览「🔁 换图」;2026-10-05 #98 CLI code/swap_shot_plate.py 同一入口)
class PlateSwapError(ValueError):
    """换图请求不成立;status 供服务端映射 HTTP 状态(400 参数 / 404 找不到)。"""
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def swap_shot_plate(base: Path, ep: str, shot_id: str, role: str, key: str) -> dict:
    """集索引 directing/<ep>/shot_plates.json 本镜 role(start|end)条目改指向本场景库里的 key(reuse=manual,记换前 key),
    再 sync --write 本组把新图接进组 prompt refs / Shot plates 段。本镜机位指纹(camera)不动:非 --force 重出按「记录仍新鲜」
    保留手选,--force 才按机位重新决策。返回 {ep, shot_id, scene_id, group_id, role, key, file, previous, sync}。"""
    ep, shot_id = component(ep), component(shot_id)
    role = str(role or 'start').strip().lower()
    key = re.sub(r'[^\w\-.]', '', str(key or ''))
    if role not in ('start', 'end'):
        raise PlateSwapError(400, 'role must be start or end')
    if not key:
        raise PlateSwapError(400, 'key is required')
    idx = load_episode_index(base, ep)
    rec = idx['shots'].get(shot_id)
    if not isinstance(rec, dict) or not rec.get('plates'):
        raise PlateSwapError(404, f'{ep}/{shot_id} 还没有分镜背景图(白模签字并导出后由 p6-shot-plates 生成)')
    sid = component(str(rec.get('scene_id') or ''))
    if not sid:
        raise PlateSwapError(409, f'{ep}/{shot_id} 的背景图记录缺 scene_id,无法定位场景库')
    slot = next((p for p in rec['plates'] if isinstance(p, dict) and p.get('role') == role), None)
    if slot is None:
        raise PlateSwapError(404, f'{ep}/{shot_id} 没有 {role} 背景图条目,无从替换')
    entry = next((e for e in load_library(base, sid)['plates'] if e.get('key') == key), None)
    if not entry or not entry.get('file'):
        raise PlateSwapError(404, f'{sid} 的背景图库里没有 {key}')
    if not (base/str(entry['file'])).is_file():
        raise PlateSwapError(404, f"背景图文件不存在:{entry['file']}")
    if slot.get('key') == key and slot.get('file') == entry['file']:
        raise PlateSwapError(400, '选的就是当前这张图,无需替换')
    view = None
    try:
        fmt = render_format(read(base/'settings.json', {}))
        aspect = fmt['width'] / fmt['height']
    except Exception:  # noqa: BLE001
        aspect = None
    try:
        if slot.get('camera') and entry.get('camera'):
            view = view_info(entry, slot['camera'], aspect)
    except Exception:  # noqa: BLE001
        view = None
    now = dt.datetime.now().isoformat(timespec='seconds')
    prev = {'key': slot.get('key'), 'file': slot.get('file'), 'reuse': slot.get('reuse')}
    slot.update({'key': key, 'file': entry['file'], 'reuse': 'manual', 'crop': None, 'view': view,
                 'whitebox_frame': entry.get('whitebox_frame'), 'swapped_from': prev, 'swapped_at': now})
    rec['written_at'] = now
    save_episode_index(base, ep, idx)
    sync = None
    gid = rec.get('group_id')
    if gid:
        try:
            sync = sync_group(base, ep, gid, write=True)
        except Exception as e:  # noqa: BLE001
            sync = {'group_id': gid, 'errors': [f'sync 失败:{e}'], 'warnings': [], 'updated': False}
    # 换上的是还没放大的九宫格格子(2026-11-06):调用方据此立即起放大(分镜预览 = 服务端后台子进程;CLI = 前台同步)
    root = grid9_lowres_root(base, sid, entry)
    upscale_needed = bool(root and grid9_upscale_precheck(base, entry, root)[0] == 'todo')
    return {'ep': ep, 'shot_id': shot_id, 'scene_id': sid, 'group_id': gid, 'role': role, 'key': key, 'file': entry['file'],
            'previous': prev, 'sync': sync, 'upscale_needed': upscale_needed}


# ---------------------------------------------------------------- 写逐图采用口径(2026-10-05,#113;code/plate_adopt.py / 预览页)
def set_plate_adopt(base: Path, ep: str, shot_id: str, role: str, *, adopt=None, exclude_note=None, clear: bool = False) -> dict:
    """改本镜 role 条目的 adopt / exclude_note(None = 不动该字段;clear=True 两项都删),存集索引并 sync --write 本组。
    返回 {ep, shot_id, group_id, role, adopt, exclude_note, sync}。找不到镜/角色抛 ValueError。"""
    ep, shot_id = component(ep), component(shot_id)
    role = str(role or 'start').strip().lower()
    if role not in ('start', 'end'):
        raise ValueError('role 只能是 start 或 end')
    idx = load_episode_index(base, ep)
    rec = idx['shots'].get(shot_id)
    if not isinstance(rec, dict) or not rec.get('plates'):
        raise ValueError(f'{ep}/{shot_id} 还没有分镜背景图记录(directing/{ep}/shot_plates.json)')
    slot = next((p for p in rec['plates'] if isinstance(p, dict) and p.get('role') == role), None)
    if slot is None:
        raise ValueError(f'{ep}/{shot_id} 没有 {role} 背景图条目')
    if clear:
        slot.pop('adopt', None); slot.pop('exclude_note', None)
    else:
        if adopt is not None:
            keys = normalize_adopt(adopt)
            if keys:
                slot['adopt'] = keys
            else:
                slot.pop('adopt', None)
        if exclude_note is not None:
            note = str(exclude_note).strip()
            if note:
                slot['exclude_note'] = note
            else:
                slot.pop('exclude_note', None)
    rec['written_at'] = dt.datetime.now().isoformat(timespec='seconds')
    save_episode_index(base, ep, idx)
    gid = rec.get('group_id')
    sync = None
    if gid:
        try:
            sync = sync_group(base, ep, gid, write=True)
        except Exception as e:  # noqa: BLE001
            sync = {'group_id': gid, 'errors': [f'sync 失败:{e}'], 'warnings': [], 'updated': False}
    return {'ep': ep, 'shot_id': shot_id, 'group_id': gid, 'role': role, 'adopt': slot.get('adopt'),
            'exclude_note': slot.get('exclude_note'), 'sync': sync}


# ---------------------------------------------------------------- 按修改意见重出一张(2026-09-26,分镜预览「✏️ 修改」→ 修改师)
# 用户对某镜某张背景图提修改意见时,不管这张图来自九宫格拆格 / 九宫格补图 / 全景截图 / 世界模型截图 / 母图 / 手工截取,
# 一律**不动原图**:以当前这张图为 [Image 1](机位/构图/陈设/光线的权威参考,只改用户点名的地方),按用户意见出一张新图入库
# (key = <原 key 去掉已有 _revN 后缀>_rev<N>,条目 revised=True / pano_ref.kind='revision' 记来源与意见),再把**仅本镜该角色**的
# 集索引条目改指向新图(reuse='revised',记 revised_from),并 sync 本组 prompt refs;引用同一张原图的其它镜不受影响。
# 非 --force 的 render_shot_plates 按「记录仍新鲜」保留(同换图);is_legacy 对 revised 条目为否(--status 不报 WARN)。
# 2026-10-09 加两项:① 场景预览页「分镜背景图」板块每张库图的「✏️ 修改」(直发本岗)走 revise_library_plate——以这张库图为 [Image 1]
# 新出 _revN 入库,原图不动,再把**引用这张原图的分镜**(可用 only 限定、library_only 只入库)改指向新图;② 用户附的参考图(浮窗「+」
# 附本机图片路径)以 [Image 2…] 传入(refs,最多 REVISION_MAX_REFS 张,复制进 plates/revision_refs/ 留档)。
# 修改后的图一律按九宫格补图的尺寸出(plate_size() = 1920x1080,16:9;用户 2026-10-09 拍板),不随原图尺寸(母图 2880 级)。
REVISION_KEY_RE = re.compile(r'_rev\d+$')
REVISION_MAX_REFS = 4
REVISION_REFS_DIR = 'revision_refs'
REVISION_REF_FORMATS = {'PNG': '.png', 'JPEG': '.jpg', 'WEBP': '.webp'}   # 原样复制;其它格式(BMP/TIFF/GIF…)转存 PNG


def revision_key(lib: dict, source_key: str) -> str:
    """<原 key 去掉已有 _revN>_rev<N>,N 取库里同根已有修订号最大值 + 1(链式修改 X_rev1 → X_rev2,不嵌套)。"""
    root = REVISION_KEY_RE.sub('', source_key)
    n = 0
    for e in lib.get('plates', []):
        m = re.fullmatch(re.escape(root) + r'_rev(\d+)', str(e.get('key') or ''))
        if m:
            n = max(n, int(m.group(1)))
    return f'{root}_rev{n + 1}'


def build_revision_prompt(facts: dict, scene_name: str, time_of_day: str, lighting: str, change: str, role: str, style: str,
                          note: str = '', n_refs: int = 0) -> str:
    """修订提示词:[Image 1] = 当前背景图(同机位,权威),只改「Requested change」点名的内容,其余原样保留;机位句同母图口径。
    role = start / end(分镜预览按镜修改)或空(场景预览按库图修改,不针对某一镜);n_refs = 用户附的参考图张数([Image 2…])。"""
    head = f"Empty location background plate for one film shot, photographed with nobody present. Location: {scene_name}."
    if time_of_day:
        head += f" Time of day: {time_of_day}."
    if lighting:
        head += f" Lighting: {lighting}."
    which = "of this exact shot, " if role in ('start', 'end') else ""
    lines = [head,
             f"[Image 1] is the current background plate {which}taken from this exact camera. It is the authoritative reference "
             "for the camera position, framing, perspective, horizon line, spatial layout, architecture, set dressing, materials, weather, "
             "light direction and colour grade: keep all of them exactly as they are and change only what is requested below. Do not move "
             "the camera, do not widen or tighten the view, do not add or remove anything that the request does not mention."]
    if n_refs:
        imgs = "[Image 2] is a reference image" if n_refs == 1 else f"[Image 2] to [Image {n_refs + 1}] are reference images"
        it, its = ("it", "its") if n_refs == 1 else ("them", "their")
        lines.append(f"{imgs} supplied by the director for the requested change. Take from {it} only what the requested change asks for "
                     "(for example an object's design, a material, a colour or a texture) and build that into the scene of [Image 1] at the "
                     f"right scale, perspective and lighting; do not copy {its} camera, framing or layout, and do not paste {it} in as a flat picture.")
    lines.append(f"Requested change: {change.strip().rstrip('.')}.")
    if note and note.strip() and note.strip() != change.strip():
        lines.append(f"Original request from the director, verbatim: {note.strip()}")
    if facts:
        when = {'end': ' (end of the camera move)', 'start': ' (start of the shot)'}.get(role, '')
        cam = (f"Camera{when}: {lens_word(facts.get('fov_h_deg', 60))}, "
               f"{facts.get('lens_mm_equiv', '')}mm-equivalent lens ({facts.get('fov_h_deg', '')} degrees horizontal field of view), "
               f"camera height {facts.get('height_m', '')} m ({facts.get('height_word', '')}), {facts.get('tilt_word', '')}, "
               f"facing {facts.get('facing', '')}; frame left is {facts.get('frame_left', '')}, frame right is {facts.get('frame_right', '')}.")
        lines.append(cam)
    lines.append("Finish the whole frame sharp and photographic at the same quality as [Image 1]: deep focus, no blur, no vignetting.")
    lines.append("Empty location plate: no people, no characters, no human figures or silhouettes, no animals, no moving vehicles, "
                 "no text, no watermark, no grid lines, no split screen, one single full-frame photograph.")
    style = plate_style(strip_dof(style))
    if style:
        lines.append("Style: " + style)
    return '\n'.join(lines)


def resolve_revision_refs(base: Path, refs) -> list[Path]:
    """用户附的参考图:绝对路径或项目内相对路径,须是能打开的图片,去重后最多 REVISION_MAX_REFS 张;不合格抛 ValueError(CLI 原文上报)。"""
    from PIL import Image
    out: list[Path] = []
    for raw in refs or []:
        s = str(raw or '').strip()
        if not s:
            continue
        p = Path(s).expanduser()
        p = (p if p.is_absolute() else base/p).resolve()
        if not p.is_file():
            raise ValueError(f'参考图不存在:{s}')
        try:
            with Image.open(p) as im:
                im.verify()
        except Exception as error:  # noqa: BLE001
            raise ValueError(f'参考图不是可读取的图片:{s}({error})') from None
        if p not in out:
            out.append(p)
    if len(out) > REVISION_MAX_REFS:
        raise ValueError(f'参考图最多 {REVISION_MAX_REFS} 张(收到 {len(out)} 张)')
    return out


def store_revision_refs(base: Path, sid: str, key: str, paths: list[Path]) -> list[str]:
    """参考图复制进 assets/concepts/scenes/<sid>/plates/revision_refs/<key>_ref<N>.<ext>(项目内留档,原文件可能随后被删/改);
    已在项目内的同样复制一份(条目 refs 只引用留档副本)。返回项目相对路径。"""
    import shutil
    from PIL import Image
    d = library_dir(base, sid)/REVISION_REFS_DIR
    d.mkdir(parents=True, exist_ok=True)
    out = []
    for i, p in enumerate(paths, 1):
        with Image.open(p) as im:
            fmt = im.format or ''
            ext = REVISION_REF_FORMATS.get(fmt)
            dst = d/f'{key}_ref{i}{ext or ".png"}'
            if ext:
                shutil.copyfile(p, dst)
            else:
                im.convert('RGBA' if im.mode in ('RGBA', 'LA', 'P') else 'RGB').save(dst, format='PNG')
        out.append(dst.relative_to(base).as_posix())
    return out


def _revision_source_kind(src_entry: dict) -> str:
    return (src_entry.get('pano_ref') or {}).get('kind') or ('manual' if src_entry.get('manual') else ('master' if src_entry.get('master') else 'legacy'))


def _render_revision(base: Path, sid: str, *, src_rel: str, src_key: str, src_entry: dict, lib: dict, facts: dict, role: str,
                     time_of_day: str, scheme_id: str, change: str, note: str, refs, whitebox_frame, created_by: dict,
                     dry_run: bool, seed: int | None, log) -> dict:
    """两种修改入口共用:拼提示词 → 以原图 + 用户参考图出一张 <src_key 去 _revN>_rev<N>(1920x1080)入库。
    返回 {key, file, entry, prompt, negative, refs, size, seed};dry_run 只算不出图、不复制参考图。"""
    ref_paths = resolve_revision_refs(base, refs)
    layout = read(base/'assets/concepts/scenes'/sid/'layout.json', {}) or {}
    scene = read(base/'assets/concepts/scenes'/sid/'whitebox.scene.json', {}) or {}
    try:
        from modules.scene_panos import scene_name_of
        bible_name = scene_name_of(base, sid)
    except Exception:  # noqa: BLE001
        bible_name = ''
    scene_name = re.sub(r'[(（].*?[)）]', '', layout.get('scene_name_en') or layout.get('scene_name') or scene.get('name') or bible_name or sid).strip() or sid
    lighting = lighting_fragment(base, sid, scheme_id) if scheme_id else ''
    style_doc = read(base/'bible/style.json', {}) or {}
    _, scene_neg = scene_description(base, sid)
    prompt = build_revision_prompt(facts, scene_name, time_of_day, lighting, change, role, style_doc.get('style_fragment_en') or '', note,
                                   n_refs=len(ref_paths))
    negative = ', '.join(x for x in (plate_negative(style_doc.get('negative_prompt_en') or ''), scene_neg, NEGATIVE_EXTRA) if x)
    width, height = plate_size()   # 同九宫格补图:1920x1080(16:9),不随原图尺寸
    key = revision_key(lib, src_key)
    out_rel = f"assets/concepts/scenes/{sid}/{PLATES_DIR}/{key}.png"
    if seed is None:
        import random
        seed = random.randint(1, 2**31-1)
    src_kind = _revision_source_kind(src_entry)
    log(f"== {created_by.get('label') or sid} 按修改意见重出 {key} ← {src_key} [{src_kind}] ({width}x{height});"
        f"参考图 = 当前背景图" + (f" + 用户参考图 {len(ref_paths)} 张" if ref_paths else ''))
    log(f"修改要求: {change.strip()}")
    res = {'key': key, 'file': out_rel, 'prompt': prompt, 'negative': negative, 'size': f'{width}x{height}', 'seed': seed,
           'refs': [src_rel] + [str(p) for p in ref_paths]}
    if dry_run:
        log(prompt); log('refs: ' + json.dumps(res['refs'], ensure_ascii=False))
        return res
    user_refs = store_revision_refs(base, sid, key, ref_paths)
    res['refs'] = [src_rel] + user_refs
    entry = {'key': key, 'master': False, 'revised': True, 'file': out_rel, 'whitebox_frame': whitebox_frame,
             'lighting_scheme_id': scheme_id or None, 'time_of_day': time_of_day or None, 'camera': facts, 'size': res['size'], 'seed': seed,
             'refs': res['refs'], 'prompt': prompt, 'negative': negative,
             'pano_ref': {'kind': 'revision', 'source_key': src_key, 'source_file': src_rel, 'source_kind': src_kind,
                          'change': change.strip(), 'note': (note or '').strip(), 'user_refs': user_refs,
                          'user_refs_from': [str(p) for p in ref_paths]},
             'plate_mode': 'revision', 'created_by': {k: v for k, v in created_by.items() if k != 'label'},
             'written_at': dt.datetime.now().isoformat(timespec='seconds')}
    from modules import genmedia
    try:
        with genmedia.image_pref_env('scenes'):   # 场景预览页选的图像模型(空=全局),与母图/补图同一口径
            cfg = genmedia.get_config('image')
        entry['channel'] = {'provider': cfg.get('provider'), 'model': cfg.get('model')}
    except Exception:  # noqa: BLE001
        entry['channel'] = None
    genmedia.generate_image(prompt, str(base/out_rel), negative=negative, refs=[str(base/r) for r in res['refs']],
                            aspect=PLATE_FMT['aspect_ratio'], size=res['size'], seed=seed)
    (base/out_rel).with_suffix('.json').write_text(json.dumps(entry, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    upsert_library_entry(base, sid, entry, lib)
    log(f"saved: {out_rel}")
    res['entry'] = entry
    return res


def _revision_sync(base: Path, ep: str, gid) -> dict | None:
    if not gid:
        return None
    try:
        return sync_group(base, ep, gid, write=True)
    except Exception as e:  # noqa: BLE001
        return {'group_id': gid, 'errors': [f'sync 失败:{e}'], 'warnings': [], 'updated': False}


def revise_shot_plate(base: Path, ep: str, shot_id: str, role: str, change: str, *, note: str = '', refs=None, dry_run: bool = False,
                      seed: int | None = None, log=print) -> dict:
    """按用户修改意见重出本镜某张背景图并替换集索引条目(原图与库条目不动)。返回 {ok, key, file, previous, sync, prompt, …};
    找不到镜/角色/原图、参考图不合格时抛 ValueError(CLI 原文上报)。"""
    ep, shot_id = component(ep), component(shot_id)
    role = (role or 'start').strip().lower()
    if role not in ('start', 'end'):
        raise ValueError('role 只能是 start 或 end')
    if not (change or '').strip():
        raise ValueError('缺少修改要求(--change)')
    idx = load_episode_index(base, ep)
    rec = idx['shots'].get(shot_id)
    if not isinstance(rec, dict) or not rec.get('plates'):
        raise ValueError(f'{ep}/{shot_id} 还没有分镜背景图记录(directing/{ep}/shot_plates.json),无从修改')
    slot = next((p for p in rec['plates'] if isinstance(p, dict) and p.get('role') == role), None)
    if slot is None:
        have = [p.get('role') for p in rec['plates'] if isinstance(p, dict)]
        raise ValueError(f'{ep}/{shot_id} 没有 {role} 背景图条目(现有 {have})')
    sid = component(str(rec.get('scene_id') or ''))
    if not sid:
        raise ValueError(f'{ep}/{shot_id} 的背景图记录缺 scene_id')
    src_rel = str(slot.get('file') or '')
    if not src_rel or not (base/src_rel).is_file():
        raise ValueError(f'{ep}/{shot_id} {role} 的当前背景图文件不存在:{src_rel or "(空)"}')
    lib = load_library(base, sid)
    src_entry = next((e for e in lib['plates'] if e.get('key') == slot.get('key')), None) or {}
    facts = slot.get('camera') or src_entry.get('camera') or {}
    fmt = render_format(read(base/'settings.json', {}))
    aspect = fmt['width'] / fmt['height']
    layout = read(base/'assets/concepts/scenes'/sid/'layout.json', {}) or {}
    if facts.get('position') and facts.get('target') and facts.get('fov_v_deg'):
        # 重出的图是 16:9:机位句(水平视场 / 焦距)按 16:9 背景图重算,本镜比 16:9 宽时视场放宽到装得下(同 run_episode 补图)
        pkey = {'position': facts['position'], 'target': facts['target'], 'fov': plate_fov_v(float(facts['fov_v_deg']), aspect)}
        facts = {**facts, **camera_facts(pkey, PLATE_FMT, *orientation_axes(layout))}
    shot_list = read(base/'directing'/ep/'shot_list.json', {}) or {}
    group = next((g for g in shot_list.get('generation_groups', []) if g.get('group_id') == rec.get('group_id')), {}) or {}
    time_of_day = group.get('time_of_day') or src_entry.get('time_of_day') or ''
    scheme_id = rec.get('lighting_scheme_id') or src_entry.get('lighting_scheme_id') or ''
    r = _render_revision(base, sid, src_rel=src_rel, src_key=str(slot.get('key') or Path(src_rel).stem), src_entry=src_entry, lib=lib,
                         facts=facts, role=role, time_of_day=time_of_day, scheme_id=scheme_id, change=change, note=note, refs=refs,
                         whitebox_frame=slot.get('whitebox_frame') or src_entry.get('whitebox_frame'),
                         created_by={'ep': ep, 'shot_id': shot_id, 'group_id': rec.get('group_id'), 'role': role, 'tool': 'revise_shot_plate',
                                     'label': f"{shot_id} {role} ({rec.get('group_id')})"},
                         dry_run=dry_run, seed=seed, log=log)
    prev = {'key': slot.get('key'), 'file': slot.get('file'), 'reuse': slot.get('reuse')}
    result = {'ok': True, 'ep': ep, 'shot_id': shot_id, 'scene_id': sid, 'group_id': rec.get('group_id'), 'role': role, 'key': r['key'], 'file': r['file'],
              'previous': prev, 'prompt': r['prompt'], 'negative': r['negative'], 'refs': r['refs'], 'size': r['size'], 'seed': r['seed'], 'dry_run': dry_run}
    if dry_run:
        return result
    entry = r['entry']
    # 只改本镜该角色的条目:原图、库里原条目、引用同一原图的其它镜都不动
    slot.update({'key': r['key'], 'file': r['file'], 'reuse': 'revised', 'crop': None, 'view': aspect_view(aspect) or None, 'whitebox_frame': entry['whitebox_frame'],
                 'revised_from': prev, 'revised_at': entry['written_at'], 'revision': {'change': change.strip(), 'note': (note or '').strip()}})
    rec['written_at'] = entry['written_at']
    save_episode_index(base, ep, idx)
    result['sync'] = _revision_sync(base, ep, rec.get('group_id'))
    result['index'] = str(episode_index_path(base, ep).relative_to(base))
    return result


SHOT_SPEC_RE = re.compile(r'(ep[\w-]+)/(sh[\w-]+?)(?:\((start|end)\)|:(start|end))?')


def plate_users(base: Path, sid: str, key: str) -> list[dict]:
    """各集集索引里引用场景 sid 库图 key 的条目:[{ep, shot_id, role, group_id}],按集/镜/角色排序。"""
    out = []
    for f in sorted((base/'directing').glob('ep*/shot_plates.json')):
        idx = read(f, None)
        if not isinstance(idx, dict):
            continue
        for shot_id, rec in sorted((idx.get('shots') or {}).items()):
            if not isinstance(rec, dict) or str(rec.get('scene_id') or '') != sid:
                continue
            for p in rec.get('plates') or []:
                if isinstance(p, dict) and p.get('key') == key:
                    out.append({'ep': f.parent.name, 'shot_id': shot_id, 'role': p.get('role') or 'start', 'group_id': rec.get('group_id')})
    return out


def _parse_shot_specs(only) -> list[tuple[str, str, str | None]]:
    specs = []
    for raw in only or []:
        for tok in re.split(r'[,\s]+', str(raw or '')):
            if not tok:
                continue
            m = SHOT_SPEC_RE.fullmatch(tok)
            if not m:
                raise ValueError(f'--only 写法不对:{tok}(应为 ep01/sh010、ep01/sh010(end) 或 ep01/sh010:end)')
            specs.append((m.group(1), m.group(2), m.group(3) or m.group(4)))
    return specs


def revise_library_plate(base: Path, sid: str, key: str, change: str, *, note: str = '', refs=None, only=None, library_only: bool = False,
                         dry_run: bool = False, seed: int | None = None, log=print) -> dict:
    """场景预览页按库图修改(2026-10-09):以场景 sid 库图 key 为 [Image 1](+ 用户参考图)按意见新出 <key>_rev<N> 入库,原图与原条目不动;
    再把引用这张原图的分镜条目改指向新图(reuse='revised';only=[ep01/sh010, ep01/sh012(end)…] 只换点名的,library_only 一个都不换),
    并 sync 受影响的组。机位指纹与条目 view/crop 不动(新图与原图同机位同构图)。找不到库图/参考图不合格/only 点了不引用它的镜抛 ValueError。"""
    sid = component(sid)
    if not (change or '').strip():
        raise ValueError('缺少修改要求(--change)')
    lib = load_library(base, sid)
    src_entry = next((e for e in lib['plates'] if e.get('key') == key), None)
    if not src_entry:
        raise ValueError(f'{sid} 的背景图库里没有 {key}')
    src_rel = str(src_entry.get('file') or '')
    if not src_rel or not (base/src_rel).is_file():
        raise ValueError(f'{sid}/{key} 的背景图文件不存在:{src_rel or "(空)"}')
    users = plate_users(base, sid, key)
    if library_only:
        targets = []
    elif only:
        specs = _parse_shot_specs(only)
        hit = lambda u, e, s, r: u['ep'] == e and u['shot_id'] == s and (r is None or u['role'] == r)   # noqa: E731
        targets = [u for u in users if any(hit(u, *sp) for sp in specs)]
        missed = [f'{e}/{s}' + (f'({r})' if r else '') for e, s, r in specs if not any(hit(u, e, s, r) for u in users)]
        if missed:
            raise ValueError(f"{', '.join(missed)} 没有引用 {sid}/{key}(引用它的分镜:"
                             f"{', '.join(u['ep'] + '/' + u['shot_id'] + ('(end)' if u['role'] == 'end' else '') for u in users) or '无'})")
    else:
        targets = users
    facts = src_entry.get('camera') or {}
    layout = read(base/'assets/concepts/scenes'/sid/'layout.json', {}) or {}
    if facts.get('position') and facts.get('target') and facts.get('fov_v_deg'):
        # 库图自己的机位;旧竖图(按项目画幅出的)按 16:9 重出时视场同轴装得下(同按镜修改)
        pkey = {'position': facts['position'], 'target': facts['target'], 'fov': plate_fov_v(float(facts['fov_v_deg']), entry_aspect(src_entry))}
        facts = {**facts, **camera_facts(pkey, PLATE_FMT, *orientation_axes(layout))}
    r = _render_revision(base, sid, src_rel=src_rel, src_key=key, src_entry=src_entry, lib=lib, facts=facts, role='',
                         time_of_day=src_entry.get('time_of_day') or '', scheme_id=src_entry.get('lighting_scheme_id') or '',
                         change=change, note=note, refs=refs, whitebox_frame=src_entry.get('whitebox_frame'),
                         created_by={'source': 'scene_preview', 'scene_id': sid, 'tool': 'revise_shot_plate', 'label': f'{sid}/{key}'},
                         dry_run=dry_run, seed=seed, log=log)
    tgt_names = [t['ep'] + '/' + t['shot_id'] + ('(end)' if t['role'] == 'end' else '') for t in targets]
    log(f"替换分镜:{', '.join(tgt_names) if tgt_names else '无(只入库,可在分镜预览「换图」手选)'}")
    result = {'ok': True, 'scene_id': sid, 'source_key': key, 'key': r['key'], 'file': r['file'], 'prompt': r['prompt'], 'negative': r['negative'],
              'refs': r['refs'], 'size': r['size'], 'seed': r['seed'], 'dry_run': dry_run, 'replaced': tgt_names,
              'users': [u['ep'] + '/' + u['shot_id'] + ('(end)' if u['role'] == 'end' else '') for u in users]}
    if dry_run:
        return result
    entry = r['entry']
    syncs = []
    for ep in sorted({t['ep'] for t in targets}):
        idx = load_episode_index(base, ep)   # 出图期间别的进程可能写过集索引:出图后重读再改
        gids = []
        for t in (t for t in targets if t['ep'] == ep):
            rec = idx['shots'].get(t['shot_id'])
            slot = next((p for p in (rec or {}).get('plates') or [] if isinstance(p, dict) and p.get('role') == t['role'] and p.get('key') == key), None)
            if slot is None:
                continue
            prev = {'key': slot.get('key'), 'file': slot.get('file'), 'reuse': slot.get('reuse')}
            slot.update({'key': r['key'], 'file': r['file'], 'reuse': 'revised', 'revised_from': prev, 'revised_at': entry['written_at'],
                         'revision': {'change': change.strip(), 'note': (note or '').strip(), 'scope': 'library'}})
            rec['written_at'] = entry['written_at']
            if rec.get('group_id') and rec['group_id'] not in gids:
                gids.append(rec['group_id'])
        save_episode_index(base, ep, idx)
        syncs += [s for s in (_revision_sync(base, ep, g) for g in gids) if s]
    result['syncs'] = syncs
    return result


# ---------------------------------------------------------------- 画板「设为最终版」(2026-10-10,modules/image_canvas.py)
# 画板里编辑 / 放大出的版本先只在画板历史里;用户点「设为最终版」才进库:沿用上面「按修改意见重出」的口径——登记为
# <原 key 去 _revN>_rev<N>(条目 revised=True、pano_ref.kind='revision'、created_by.source='canvas'),原图与原条目不动,
# 再把引用原图(以及本画板此前登记过的各版)的分镜条目改指过去并 sync。机位事实 / whitebox_frame / 光照方案照抄原条目
# (画板不改机位与构图);尺寸按图片实际宽高记(放大后的版本比 1920x1080 大)。
def adopt_canvas_plate(base: Path, sid: str, src_key: str, image_path: Path | None, *, existing_key: str = '', also_from=(),
                       repoint: bool = True, change: str = '', note: str = '', channel: dict | None = None,
                       canvas: dict | None = None, log=print) -> dict:
    """image_path 给了就把这张图登记成新的 _revN;existing_key 给了则不新建(该版本以前登记过,或 existing_key == src_key
    表示改回原图)。repoint 时把引用 src_key / also_from 各 key 的分镜条目改指向目标 key。
    返回 {key, file, created, replaced: ['ep01/sh010', 'ep01/sh012(end)'…], syncs}。找不到库图抛 ValueError。"""
    sid = component(sid)
    lib = load_library(base, sid)
    src_entry = next((e for e in lib['plates'] if e.get('key') == src_key), None)
    if not src_entry:
        raise ValueError(f'{sid} 的背景图库里没有 {src_key}')
    now = dt.datetime.now().isoformat(timespec='seconds')
    created = False
    if existing_key:
        entry = next((e for e in lib['plates'] if e.get('key') == existing_key), None)
        if not entry or not entry.get('file') or not (base/entry['file']).is_file():
            raise ValueError(f'{sid} 的背景图库里没有 {existing_key}(或文件已不在)')
    else:
        if image_path is None or not Path(image_path).is_file():
            raise ValueError('缺少要登记的图片')
        from PIL import Image
        with Image.open(image_path) as im:
            size = f'{im.size[0]}x{im.size[1]}'
        key = revision_key(lib, src_key)
        out_rel = f"assets/concepts/scenes/{sid}/{PLATES_DIR}/{key}.png"
        (base/out_rel).write_bytes(Path(image_path).read_bytes())
        src_rel = str(src_entry.get('file') or '')
        entry = {'key': key, 'master': False, 'revised': True, 'file': out_rel, 'whitebox_frame': src_entry.get('whitebox_frame'),
                 'lighting_scheme_id': src_entry.get('lighting_scheme_id'), 'time_of_day': src_entry.get('time_of_day'),
                 'camera': src_entry.get('camera') or {}, 'size': size, 'refs': [src_rel] if src_rel else [],
                 'pano_ref': {'kind': 'revision', 'source_key': src_key, 'source_file': src_rel, 'source_kind': _revision_source_kind(src_entry),
                              'change': (change or '').strip(), 'note': (note or '').strip(), 'user_refs': []},
                 'plate_mode': 'revision', 'channel': channel or None,
                 'created_by': {'source': 'canvas', 'scene_id': sid, 'tool': 'image_canvas', **(canvas or {})}, 'written_at': now}
        (base/out_rel).with_suffix('.json').write_text(json.dumps(entry, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        upsert_library_entry(base, sid, entry, lib)
        created = True
        log(f"saved: {out_rel}")
    target = entry['key']
    result = {'ok': True, 'scene_id': sid, 'source_key': src_key, 'key': target, 'file': entry['file'], 'created': created,
              'replaced': [], 'syncs': []}
    if not repoint:
        return result
    from_keys = [k for k in dict.fromkeys([src_key, *also_from]) if k and k != target]
    users = [dict(u, key=k) for k in from_keys for u in plate_users(base, sid, k)]
    for ep in sorted({u['ep'] for u in users}):
        idx = load_episode_index(base, ep)
        gids = []
        for u in (u for u in users if u['ep'] == ep):
            rec = idx['shots'].get(u['shot_id'])
            slot = next((p for p in (rec or {}).get('plates') or []
                         if isinstance(p, dict) and p.get('role') == u['role'] and p.get('key') == u['key']), None)
            if slot is None:
                continue
            prev = {'key': slot.get('key'), 'file': slot.get('file'), 'reuse': slot.get('reuse')}
            back = slot.get('revised_from') if isinstance(slot.get('revised_from'), dict) else {}
            if target == src_key and back.get('key') == target:
                # 改回原图:恢复换图前的 reuse,去掉修订标记
                slot.update({'key': target, 'file': entry['file'], 'reuse': back.get('reuse') or 'manual'})
                for k in ('revised_from', 'revised_at', 'revision'):
                    slot.pop(k, None)
            else:
                slot.update({'key': target, 'file': entry['file'], 'reuse': 'revised' if target != src_key else 'manual',
                             'revised_from': prev, 'revised_at': now,
                             'revision': {'change': (change or '').strip(), 'note': (note or '').strip(), 'scope': 'canvas'}})
            rec['written_at'] = now
            result['replaced'].append(u['ep'] + '/' + u['shot_id'] + ('(end)' if u['role'] == 'end' else ''))
            if rec.get('group_id') and rec['group_id'] not in gids:
                gids.append(rec['group_id'])
        save_episode_index(base, ep, idx)
        result['syncs'] += [s for s in (_revision_sync(base, ep, g) for g in gids) if s]
    log(f"替换分镜:{', '.join(result['replaced']) if result['replaced'] else '无'}")
    return result


# ---------------------------------------------------------------- 场景预览页「⧉ 复制」「⇋ 翻转」(2026-09-28,分镜背景图板块)
# 复制:库里新增一张副本 <原 key 去掉已有 _copyN>_copy<N>(图片文件整份拷贝 + <key>.json 台账),条目 copy=True / pano_ref.kind='copy'
# 记来源;副本**不带** master / grid9 / grid9_fallback 标记——不参与 find_master 派生、九宫格选格、补图复用这些自动决策(同机位
# 两张图会互相抢),只供分镜预览「🔁 换图」手选,之后可单独裁剪/翻转而不动原图。is_legacy 对副本为否(--status 不报 WARN)。
# 翻转:水平镜像后**原地覆盖同一文件**(首次改动把原图留作 <key>.orig.<ext>,与裁剪共用一份备份),条目 mirrored 记当前是否处于
# 镜像态(翻两次回正)。集索引与组 prompt refs 只记 key/路径,不必改动;机位事实(camera)不动——翻转用于纠正出图左右颠倒。
# (垂直翻转 2026-09-28 做过,用户实测无实际用处,次日撤回。)
COPY_KEY_RE = re.compile(r'_copy\d+$')


def copy_key(lib: dict, source_key: str) -> str:
    """<原 key 去掉已有 _copyN>_copy<N>,N 取库里同根已有副本号最大值 + 1(副本的副本不嵌套 _copy1_copy1)。"""
    root = COPY_KEY_RE.sub('', source_key)
    n = 0
    for e in lib.get('plates', []):
        m = re.fullmatch(re.escape(root) + r'_copy(\d+)', str(e.get('key') or ''))
        if m:
            n = max(n, int(m.group(1)))
    return f'{root}_copy{n + 1}'


def _library_plate(base: Path, sid: str, key: str):
    """(库, 条目, 图片绝对路径);条目/文件不存在抛 LookupError,路径越出项目目录抛 ValueError。"""
    lib = load_library(base, sid)
    entry = next((e for e in lib['plates'] if e.get('key') == key), None)
    if not entry or not entry.get('file'):
        raise LookupError(f'{sid} 的背景图库里没有 {key}')
    f = (base/str(entry['file'])).resolve()
    try:
        f.relative_to(base.resolve())
    except ValueError:
        raise ValueError('invalid plate path') from None
    if not f.is_file():
        raise LookupError(f"背景图文件不存在:{entry['file']}")
    return lib, entry, f


def copy_plate(base: Path, sid: str, key: str) -> dict:
    """库图 key 复制出一张副本入库(排在原图及其已有副本之后),返回新条目。"""
    import shutil
    sid = component(sid)
    lib, src, f = _library_plate(base, sid, key)
    new_key = copy_key(lib, key)
    out = f.with_name(f'{new_key}{f.suffix}')
    while out.exists() or any(e.get('key') == new_key for e in lib['plates']):   # 库外残留同名文件:顺延编号,不覆盖
        new_key = COPY_KEY_RE.sub('', new_key) + f"_copy{int(new_key.rsplit('_copy', 1)[1]) + 1}"
        out = f.with_name(f'{new_key}{f.suffix}')
    shutil.copy2(f, out)
    rel = str(out.relative_to(base.resolve()))
    src_pr = src.get('pano_ref') or {}
    src_kind = src_pr.get('kind') or ('manual' if src.get('manual') else ('master' if src.get('master') else 'legacy'))
    entry = copy.deepcopy(src)
    for k in ('master', 'grid9', 'grid9_fallback', 'pending', 'original_file'):
        entry.pop(k, None)
    entry.update({'key': new_key, 'file': rel, 'master': False, 'copy': True,
                  'pano_ref': {'kind': 'copy', 'source_key': key, 'source_file': src['file'], 'source_kind': src_kind,
                               'anchor_id': src_pr.get('anchor_id'), 'scheme': src_pr.get('scheme')},
                  'created_by': {'source': 'preview_ui', 'tool': 'plate-copy'},
                  'written_at': dt.datetime.now().isoformat(timespec='seconds')})
    out.with_suffix('.json').write_text(json.dumps(entry, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    at = next(i for i, e in enumerate(lib['plates']) if e.get('key') == key)
    root = re.escape(COPY_KEY_RE.sub('', key))
    while at + 1 < len(lib['plates']) and re.fullmatch(root + r'_copy\d+', str(lib['plates'][at + 1].get('key') or '')):
        at += 1                                                                  # 排在同根已有副本之后:原图、_copy1、_copy2 …
    lib['plates'].insert(at + 1, entry)
    save_library(base, sid, lib)
    return entry


def flip_plate(base: Path, sid: str, key: str) -> dict:
    """库图 key 水平翻转并原地覆盖(首次改动留 .orig 备份),返回更新后的条目。"""
    import shutil
    from PIL import Image
    sid = component(sid)
    lib, entry, f = _library_plate(base, sid, key)
    with Image.open(f) as im:
        im.load()
        src_fmt = im.format or 'PNG'
        orig = f.with_name(f'{f.stem}.orig{f.suffix}')
        if not orig.exists():   # 只留最初那张原图;多次裁剪/翻转不覆盖备份
            shutil.copy2(f, orig)
        out = im.transpose(Image.FLIP_LEFT_RIGHT)
        tmp = f.with_name(f.name + '.tmp')
        if src_fmt == 'JPEG':
            out.save(tmp, format='JPEG', quality=95)
        else:
            out.save(tmp, format=src_fmt)
    os.replace(tmp, f)
    entry['mirrored'] = not entry.get('mirrored')
    entry['flipped_at'] = dt.datetime.now().isoformat(timespec='seconds')
    entry['original_file'] = str(orig.relative_to(base.resolve()))
    save_library(base, sid, lib)
    side = f.with_suffix('.json')
    sd = read(side, None) if side.is_file() else None
    if isinstance(sd, dict):
        sd.update({k: entry[k] for k in ('mirrored', 'flipped_at', 'original_file')})
        side.write_text(json.dumps(sd, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    return entry
