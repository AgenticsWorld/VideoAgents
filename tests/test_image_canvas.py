"""画板(modules/image_canvas.py,docs/image_canvas.md):历史版本 / 外部更新 / 圈选蒙版与标注图 / 圈外锁定 / 提示词拼装 /
编辑与放大任务 / 设为最终版(固定路径、草图台账、分镜背景图登记 _revN 并改指)/ 影响清单 / 尺寸约束与保真超分请求体。不联网、不出图。"""
import asyncio
import hashlib
import io
import json
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageStat

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modules import genmedia, image_canvas as ic  # noqa: E402
from modules import shot_plates as sp  # noqa: E402

SHEET = 'assets/concepts/characters/CHAR-1/sheet.png'
QUIET = lambda *_: None   # noqa: E731


def jpeg(size=(320, 180), color='gray') -> bytes:
    buf = io.BytesIO()
    Image.new('RGB', size, color).save(buf, 'JPEG', quality=95)
    return buf.getvalue()


def put(base: Path, rel: str, data: bytes) -> Path:
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return p


@pytest.fixture
def base(tmp_path):
    put(tmp_path, SHEET, jpeg())
    return tmp_path


REAL_REGION_SUPPORT = ic.region_support


@pytest.fixture(autouse=True)
def _marked_regions_by_default(monkeypatch):
    """圈选传法默认按「带圈标注图」:create_edit_job 会按渠道查传法,不让测试读到本机生成模型配置(本机全局是 Seedream 5.0 Pro 时就成了坐标框)。
    要测别的传法的用例自己再 monkeypatch ic.region_support。"""
    monkeypatch.setattr(ic, 'region_support', lambda provider, model: {})


@pytest.fixture
def channel(monkeypatch):
    """图像渠道事实打桩:不读本机生成模型配置。返回可改的 dict(limits / ref_capacity)。"""
    facts = {'provider': 'test', 'model': 'm1', 'limits': {'mode': 'unknown'}, 'ref_capacity': None}
    monkeypatch.setattr(ic, 'channel_facts', lambda provider, model: dict(facts))
    return facts


def mean_diff(a: Image.Image, b: Image.Image, box=None) -> float:
    d = ImageChops.difference(a.convert('RGB'), b.convert('RGB'))
    return sum(ImageStat.Stat(d.crop(box) if box else d).mean) / 3


# ---------------------------------------------------------------- 定位
def test_locate_storage_by_path_and_kind_refinement():
    assert ic.locate('assets/concepts/scenes/SCN-1/plates/L1_t3.png') == {'storage': 'plate', 'kind': 'plate', 'sid': 'SCN-1', 'key': 'L1_t3', 'id': 'SCN-1'}
    assert ic.locate('assets/concepts/scenes/SCN-1/plates/L1_t3.whitebox.jpg')['storage'] == 'fixed'     # 白模帧 / 全景截图不是库图
    assert ic.locate('assets/concepts/scenes/SCN-1/layout_top.png') == {'storage': 'fixed', 'kind': 'scene', 'id': 'SCN-1'}
    assert ic.locate('assets/storyboard/ep01/S01-03.png') == {'storage': 'sketch', 'kind': 'sketch', 'ep': 'ep01', 'key': 'S01-03'}
    assert ic.locate('assets/storyboard/ep01/_grids/g1.png')['storage'] == 'fixed'                        # 宫格整图不是某一镜的草图
    assert ic.locate('edit/ep02/thumbnail_main.png') == {'storage': 'fixed', 'kind': 'cover', 'ep': 'ep02'}
    assert ic.locate('edit/ep02/covers/youtube_thumb_v2.jpg')['kind'] == 'cover' and ic.locate('edit/ep02/final.png')['kind'] == 'image'
    assert ic.locate(SHEET)['kind'] == 'character' and ic.locate(SHEET, 'costume')['kind'] == 'costume'
    assert ic.locate('assets/concepts/props/P1/main_01.png', 'costume')['kind'] == 'prop'                # 页面传的类别只细化人物图
    assert ic.locate('assets/misc/a.png', 'plate')['kind'] == 'image' and ic.locate('assets/misc/a.png', 'ref')['kind'] == 'image'   # storage / 路径相关的类别不认页面说法
    assert ic.locate('refs/characters/hero/a.png') == {'storage': 'fixed', 'kind': 'ref'} and ic.locate('refs/a.webp', 'plate')['kind'] == 'ref'   # 参考文件页的图片


def test_safe_rel_rejects_escape_history_and_non_images(base):
    assert ic.safe_rel(base, '/' + SHEET) == SHEET
    put(base, 'brief.md', b'x')
    put(base, 'assets/canvas/x/v000.png', jpeg())
    for bad in ('../outside.png', 'brief.md', 'assets/canvas/x/v000.png', '', 'assets/concepts/characters/CHAR-1/nope.png'):
        with pytest.raises(ic.CanvasError):
            ic.safe_rel(base, bad)


# ---------------------------------------------------------------- 历史
def test_open_keeps_original_then_imports_external_change(base):
    doc, h = ic.open_doc(base, SHEET)
    assert doc.parent == base / 'assets/canvas' and [v['op'] for v in h['versions']] == ['original']
    v0 = h['versions'][0]
    assert (v0['width'], v0['height'], v0['encoding']) == (320, 180, 'JPEG') and h['final'] == h['disk'] == 'v000'
    assert (doc / 'v000.png').read_bytes() == (base / SHEET).read_bytes() and (doc / v0['thumb']).is_file()
    assert ic.open_doc(base, SHEET)[1]['versions'] == h['versions']                  # 没变就不新增
    put(base, SHEET, jpeg(color='red'))                                              # 别处重出了这张图
    _, h2 = ic.open_doc(base, SHEET)
    assert [(v['id'], v['op'], v['parent']) for v in h2['versions']] == [('v000', 'original', None), ('v001', 'external', 'v000')]
    assert h2['final'] == h2['disk'] == 'v001'
    put(base, SHEET, (doc / 'v000.png').read_bytes())                                # 改回与某一版相同的内容:认回那一版
    assert ic.open_doc(base, SHEET)[1]['final'] == 'v000'
    with pytest.raises(ic.CanvasError):
        ic.open_doc(base, put(base, 'refs/style/a.png', jpeg()).relative_to(base).as_posix(), create=False)


def test_transform_makes_versions_and_keeps_jpeg_bytes(base):
    doc, _ = ic.open_doc(base, SHEET)
    crop = ic.transform(base, doc, 'v000', 'crop', {'x': .25, 'y': .5, 'w': .5, 'h': .5})
    assert (crop['width'], crop['height'], crop['parent'], crop['op'], crop['encoding']) == (160, 90, 'v000', 'transform', 'JPEG')
    rot = ic.transform(base, doc, crop['id'], 'rotate', {'deg': 90})
    assert (rot['width'], rot['height'], rot['parent']) == (90, 160, crop['id'])
    big = ic.transform(base, doc, 'v000', 'resize', {'width': 640, 'height': 360})
    assert (big['width'], big['height']) == (640, 360) and ic.transform(base, doc, 'v000', 'flip_h')['transform'] == {'op': 'flip_h'}
    assert (base / SHEET).read_bytes() == (doc / 'v000.png').read_bytes()            # 没设为最终版,原图不动
    for op, params in (('crop', {'x': 0, 'y': 0, 'w': 1, 'h': 1}), ('crop', {'x': 0, 'y': 0, 'w': .01, 'h': .01}),
                       ('rotate', {'deg': 45}), ('resize', {'width': 320, 'height': 180}), ('sharpen', {})):
        with pytest.raises(ic.CanvasError):
            ic.transform(base, doc, 'v000', op, params)


def test_rect_ratio_selection_crops_to_exact_ratio(tmp_path):
    """画板页矩形选框的固定比例(preview_canvas.html 的 ratioInts / ratioRect,node 跑页面原函数):按图片像素算,
    四边落在整像素上;比例约得成两个 ≤64 的整数时宽高是它们的整数倍,交给服务端裁剪正好是这个比例;拖向哪边、碰到边界都不越界。"""
    import shutil
    import subprocess
    if not shutil.which('node'):
        pytest.skip('Node unavailable')
    src = (Path(__file__).resolve().parents[1] / 'apps/web/static/preview_canvas.html').read_text(encoding='utf-8')
    fns = src[src.index('function ratioInts('):src.index('function syncRatio(')]
    cases = [(1000, 800, 16 / 9, [.1, .1], [.9, .5]),          # 向右下:宽 800 盖住指针 → 800×450
             (1000, 800, 16 / 9, [.5, .5], [0, 0]),            # 向左上:左边界只剩 500 → 496×279
             (1013, 757, 9 / 16, [.2, .9], [.7, .05]),         # 向右上:上边界限高
             (1013, 757, 1, [.3, .3], [.31, .9]),              # 指针在竖向更远:按高定边长
             (1013, 757, 4 / 3, [.9, .2], [.1, .8]),
             (1013, 757, 2.35, [.05, .1], [.95, .6]),          # 2.35:1 → 47:20
             (1013, 757, 2.39, [.05, .1], [.95, .6]),          # 239:100 约不下:高按宽四舍五入
             (1000, 800, 16 / 9, [0, 0], [.51, 0]),            # 宽 510 → 取最近的 16 的倍数 512,不是向下取 496
             (1000, 800, 16 / 9, [1, .5], [1, .9])]            # 起点在右边缘向右拖:宽 0,页面不收
    script = fns + f'''
const out={json.dumps(cases)}.map(([W,H,r,a,p])=>ratioRect(a,p,W,H,r));
const ints=[16/9,9/16,4/3,3/4,1,2.35,1.85,2.39,Math.PI].map(ratioInts);
let bad=[];
for(let i=0;i<3000;i++){{
  const W=64+Math.floor(Math.random()*4000),H=64+Math.floor(Math.random()*4000);
  const r=[1,4/3,3/4,16/9,9/16,2.35,2.39,0.8][i%8],pq=ratioInts(r);
  const b=ratioRect([Math.random(),Math.random()],[Math.random(),Math.random()],W,H,r);
  const px=[b.x*W,b.y*H,b.w*W,b.h*H];
  if(px.some(v=>Math.abs(v-Math.round(v))>1e-6)||px[0]<-1e-6||px[1]<-1e-6||px[0]+px[2]>W+1e-6||px[1]+px[3]>H+1e-6
     ||(pq&&Math.round(px[2])*pq[1]!==Math.round(px[3])*pq[0])||(!pq&&px[3]>0&&Math.abs(px[2]/r-px[3])>.5+1e-6))bad.push([W,H,r,b]);
}}
console.log(JSON.stringify({{out,ints,bad:bad.slice(0,3)}}));'''
    res = json.loads(subprocess.check_output(['node', '-e', script], text=True))
    assert res['ints'] == [[16, 9], [9, 16], [4, 3], [3, 4], [1, 1], [47, 20], [37, 20], None, None]
    assert res['bad'] == []
    px = [(round(b['x'] * W), round(b['y'] * H), round(b['w'] * W), round(b['h'] * H)) for (W, H, *_), b in zip(cases, res['out'])]
    assert px[0] == (100, 80, 800, 450) and px[1] == (4, 121, 496, 279) and px[-2] == (0, 0, 512, 288) and px[-1][2] == 0
    for size in {(W, H) for W, H, *_ in cases}:                                    # 交给服务端真裁:尺寸与页面算的一致
        rel = f'refs/r{size[0]}x{size[1]}.jpg'
        put(tmp_path, rel, jpeg(size))
        doc, _ = ic.open_doc(tmp_path, rel)
        for (W, H, r, *_), b, (_, _, w, h) in zip(cases, res['out'], px):
            if (W, H) != size or not w:
                continue
            v = ic.transform(tmp_path, doc, 'v000', 'crop', b)
            assert (v['width'], v['height']) == (w, h)
            if r == 2.39:
                assert abs(w / r - h) <= .5
            else:
                p, q = {16 / 9: (16, 9), 9 / 16: (9, 16), 1: (1, 1), 4 / 3: (4, 3), 2.35: (47, 20)}[r]
                assert w * q == h * p


def test_canvas_rect_ratio_controls():
    """工具栏比例下拉紧挨「▭ 矩形」:自由 / 1:1 / 4:3 / 3:4 / 16:9 / 9:16 / 自定义(宽:高两个数字框);只对矩形生效,选择记在本机浏览器。"""
    import re
    src = (Path(__file__).resolve().parents[1] / 'apps/web/static/preview_canvas.html').read_text(encoding='utf-8')
    sel = src[src.index('<select id="ratio"'):src.index('</select>', src.index('<select id="ratio"'))]
    assert re.findall(r'<option value="([^"]+)"', sel) == ['free', '1:1', '4:3', '3:4', '16:9', '9:16', 'custom']
    assert src.index('data-tool="rect"') < src.index('id="ratio"') < src.index('data-tool="ellipse"')
    assert 'id="rt-w"' in src and 'id="rt-h"' in src and "RATIO_KEY='canvas_rect_ratio'" in src
    assert "draft.shape==='rect'&&rectRatio()" in src and 'id="f-sel"' in src


def test_png_with_alpha_stays_png_and_big_plain_png_becomes_jpeg():
    rgba = Image.new('RGBA', (64, 64), (10, 20, 30, 120))
    assert ic.encoding_of(ic.encode_image(rgba, 'JPEG')) == 'PNG'
    assert ic.encoding_of(ic.encode_image(Image.new('RGB', (64, 64), 'white'), 'PNG')) == 'PNG'
    noisy = Image.frombytes('RGB', (1400, 1000), bytes(hashlib.sha256(str(i).encode()).digest()[0] for i in range(1400 * 1000 * 3)))
    assert ic.encoding_of(ic.encode_image(noisy, 'PNG')) == 'JPEG'                   # 无透明的大 PNG 改存 JPEG 字节


# ---------------------------------------------------------------- 圈选
REGIONS = [{'shape': 'rect', 'x': .1, 'y': .1, 'w': .3, 'h': .4, 'text': '换成红灯笼'},
           {'shape': 'ellipse', 'x': .6, 'y': .5, 'w': .3, 'h': .4},
           {'shape': 'lasso', 'points': [[.5, .05], [.6, .05], [.55, .2]], 'text': 'x'},
           {'shape': 'brush', 'points': [[.05, .9], [.3, .9]], 'width': .06}]


def test_norm_regions_validates_and_numbers():
    rs = ic.norm_regions(REGIONS + [{'shape': 'rect', 'x': .5, 'y': .5, 'w': .001, 'h': .2}, {'shape': 'star'}, 'junk',
                                    {'shape': 'lasso', 'points': [[0, 0], [1, 1]]}])
    assert [(r['n'], r['shape']) for r in rs] == [(1, 'rect'), (2, 'ellipse'), (3, 'lasso'), (4, 'brush')]
    assert ic.norm_regions([{'shape': 'rect', 'x': .9, 'y': .9, 'w': .5, 'h': .5}])[0]['w'] == pytest.approx(.1)   # 收进画面
    assert ic.region_where(rs[0]) == 'upper left of the frame, about x 10–40%, y 10–50%'
    assert ic.region_where(rs[1]).startswith('lower right of the frame') and ic.region_bbox(rs[3])[1] == pytest.approx(.87)


def test_mask_and_marked_image():
    rs = ic.norm_regions(REGIONS)
    m = ic.render_mask((200, 100), rs)
    assert m.getpixel((50, 30)) == 255 and m.getpixel((150, 70)) == 255 and m.getpixel((110, 10)) == 255 and m.getpixel((30, 90)) == 255
    assert m.getpixel((100, 60)) == 0 and m.getpixel((195, 5)) == 0
    src = Image.new('RGB', (400, 200), (90, 90, 90))
    marked = ic.render_marked(src, rs)
    assert marked.size == (400, 200) and marked.getpixel((100, 60)) == (90, 90, 90)          # 圈内内容不盖住
    assert marked.getpixel((40 - 2, 100)) != (90, 90, 90) and marked.getpixel((300, 10)) == (90, 90, 90)   # 只有描边变了
    assert ic.render_marked(Image.new('RGB', (4096, 2304), 'gray'), rs).size == (2048, 1152)


def test_lock_outside_keeps_outside_and_reports_drift():
    rs = ic.norm_regions([{'shape': 'rect', 'x': .4, 'y': .4, 'w': .2, 'h': .2}])
    src = Image.new('RGB', (400, 200), (100, 100, 100))
    blue = Image.new('RGB', (800, 400), (0, 0, 250))                                 # 模型把整张图都改了,且尺寸不同
    comp, drift, applied = ic.lock_outside(src, blue, rs)
    assert applied and comp.size == (400, 200) and comp.getpixel((200, 100)) == (0, 0, 250)
    assert comp.getpixel((20, 20)) == (100, 100, 100) and comp.getpixel((390, 190)) == (100, 100, 100)
    assert drift > ic.DRIFT_WARN
    good = src.copy()
    good.paste((250, 0, 0), (160, 80, 240, 120))                                     # 只改了圈内
    comp2, drift2, _ = ic.lock_outside(src, good, rs)
    assert drift2 == 0 and comp2.getpixel((200, 100)) == (250, 0, 0)
    out, drift3, applied3 = ic.lock_outside(src, Image.new('RGB', (300, 300), 'blue'), rs)
    assert not applied3 and drift3 is None and out.size == (300, 300)                # 画幅变了:对不上位,不合成


# ---------------------------------------------------------------- 参考图 / 任务
def test_refs_tray_upload_library_note_remove(base):
    doc, _ = ic.open_doc(base, SHEET)
    put(base, 'assets/concepts/props/P1/main_01.png', jpeg(color='green'))
    a = ic.add_ref(base, doc, data=jpeg(color='blue'), filename='哪吒行宫 牌匾.JPG', note='牌匾')
    b = ic.add_ref(base, doc, library_rel='assets/concepts/props/P1/main_01.png')
    assert (a['n'], b['n'], a['source'], b['source']) == (1, 2, 'upload', 'library')
    assert a['file'].startswith(doc.relative_to(base).as_posix() + '/refs/01_') and (base / a['file']).is_file()
    assert b['file'] == 'assets/concepts/props/P1/main_01.png'                       # 项目库里的图只记路径,不复制
    assert ic.update_ref(doc, 2, note='乾坤圈')['note'] == '乾坤圈'
    ic.update_ref(doc, 1, remove=True)
    assert ic.add_ref(base, doc, data=jpeg())['n'] == 3                              # 编号不回收
    assert [r['n'] for r in ic.state(base, doc, ic.load_history(doc))['refs']] == [2, 3]
    for bad in (dict(data=b'not an image'), dict(library_rel='../x.png'), dict(library_rel='brief.md')):
        with pytest.raises(ic.CanvasError):
            ic.add_ref(base, doc, **bad)
    groups = {g['group']: [i['file'] for i in g['items']] for g in ic.library_images(base)}
    assert groups['characters'] == [SHEET] and groups['props'] == ['assets/concepts/props/P1/main_01.png']
    assert ic.library_images(base, 'main_01')[0]['group'] == 'props' and not ic.library_images(base, 'zzz')


def edit_payload(**over):
    p = {'parent': 'v000', 'regions': [{'shape': 'rect', 'x': .1, 'y': .1, 'w': .3, 'h': .4, 'text': '牌匾换成 @图1 那块'}],
         'text': '整体更暗一点,参考 @ref 2 的色调,@图9 不存在', 'refs': [1, 2], 'lock': True, 'mode': 'direct', 'preview': True}
    p.update(over)
    return p


def test_edit_job_builds_images_prompt_and_is_exclusive(base):
    doc, _ = ic.open_doc(base, SHEET)
    ic.add_ref(base, doc, data=jpeg(color='blue'), filename='plaque.jpg', note='哪吒行宫的牌匾')
    ic.add_ref(base, doc, data=jpeg(color='black'), filename='mood.jpg')
    job = ic.create_edit_job(base, doc, edit_payload())
    assert job['status'] == 'awaiting_confirm' and job['prompt'] == job['template_prompt'] and job['lock'] is True
    assert [(i['n'], i['role']) for i in job['images']] == [(1, 'source'), (2, 'marked'), (3, 'ref'), (4, 'ref')]
    jd = doc / 'jobs' / job['id']
    assert all((jd / n).is_file() for n in ('source.png', 'marked.jpg', 'mask.png', 'region_1.jpg', 'job.json'))
    p = job['template_prompt']
    assert p.startswith('Edit [Image 1].') and '[Image 2] is a copy of [Image 1] with numbered coloured outlines' in p
    assert 'Region 1 (upper left of the frame, about x 10–40%, y 10–50%): 牌匾换成 [Image 3] 那块' in p
    assert 'Overall instruction: 整体更暗一点,参考 [Image 4] 的色调,@图9 不存在' in p                  # 没带的参考图保留原文
    assert '[Image 3] is a reference image: 哪吒行宫的牌匾.' in p and '[Image 4] is a reference image.' in p
    assert p.rstrip().endswith('Change only the marked regions.')
    with pytest.raises(ic.CanvasError) as e:                                         # 同一张图同时只跑一个任务
        ic.create_edit_job(base, doc, edit_payload())
    assert e.value.status == 409 and 'still running' in e.value.text(zh=False)
    ic.set_job(doc, job['id'], status='cancelled')
    plain = ic.create_edit_job(base, doc, edit_payload(regions=[], refs=[], text='去掉水印', preview=False))
    assert plain['status'] == 'queued' and not plain['lock'] and [i['role'] for i in plain['images']] == ['source']
    assert 'Instruction: 去掉水印' in plain['template_prompt'] and '[Image 2]' not in plain['template_prompt']
    ic.set_job(doc, plain['id'], status='done')
    assert ic.create_edit_job(base, doc, edit_payload(mode='agent', preview=False))['status'] == 'drafting'
    ic.set_job(doc, ic.load_history(doc)['jobs'][-1], status='failed')
    with pytest.raises(ic.CanvasError):
        ic.create_edit_job(base, doc, edit_payload(regions=[], text=''))             # 什么都没写


def test_stale_and_orphaned_jobs_are_released(base):
    doc, _ = ic.open_doc(base, SHEET)
    job = ic.create_edit_job(base, doc, edit_payload(refs=[], mode='agent', preview=False))
    ic.set_job(doc, job['id'], run_id='r1')
    h = ic.load_history(doc)
    assert ic.active_job(doc, h, lambda rid: None)['id'] == job['id']                # Agent 还在跑
    assert ic.active_job(doc, h, lambda rid: 'error:boom') is None                   # Agent 结束了却没交提示词
    assert ic.load_job(doc, job['id'])['status'] == 'failed' and 'boom' in ic.load_job(doc, job['id'])['error']
    job2 = ic.create_edit_job(base, doc, edit_payload(refs=[], preview=False))
    j = ic.load_job(doc, job2['id'])
    j['updated_ts'] -= 3600
    (doc / 'jobs' / j['id'] / 'job.json').write_text(json.dumps(j))
    assert ic.active_job(doc, ic.load_history(doc)) is None and ic.load_job(doc, job2['id'])['status'] == 'failed'


def test_run_edit_locks_outside_and_records_version(base, channel):
    doc, _ = ic.open_doc(base, SHEET)
    ic.add_ref(base, doc, data=jpeg(color='blue'), filename='plaque.jpg', note='牌匾')
    job = ic.create_edit_job(base, doc, edit_payload(refs=[1], preview=False))
    calls = []

    def fake(prompt, output, refs, size, seed):
        calls.append({'prompt': prompt, 'refs': refs, 'size': size})
        Image.new('RGB', (640, 360), (0, 0, 240)).save(output, 'PNG')                # 模型整张都改了,且放大了一倍
        genmedia._record_image_usage(output, {'provider': 'test', 'model': 'm1'}, {'output_tokens': 16000, 'total_tokens': 16300}, 640, 360)
    v = ic.run_edit(base, doc, job['id'], 'Replace the plaque in region 1 with the plaque of [Image 3].', generate=fake, log=QUIET)
    assert len(calls) == 1 and calls[0]['size'] == '320x180' and len(calls[0]['refs']) == 3
    assert [Path(r).name for r in calls[0]['refs'][:2]] == ['source.png', 'marked.jpg']
    assert (v['id'], v['op'], v['parent'], v['width'], v['height'], v['provider'], v['model']) == ('v001', 'edit', 'v000', 320, 180, 'test', 'm1')
    assert v['model_size'] == [640, 360] and v['lock']['applied'] and v['lock']['warn'] and v['lock']['raw'] == 'v001.raw.png'
    assert v['usage'] == {'total_tokens': 16300, 'completion_tokens': 16000}          # 接口返回了用量的渠道:记在版本上
    assert v['refs'] == [{'n': 1, 'file': job['images'][2]['file'], 'note': '牌匾'}] and v['regions'][0]['text'].startswith('牌匾')
    out, src = Image.open(doc / v['file']), Image.open(doc / 'v000.png')
    assert ic.encoding_of((doc / v['file']).read_bytes()) == 'JPEG'
    assert mean_diff(out, src, (200, 100, 320, 180)) < 2 and mean_diff(out, src, (50, 30, 110, 80)) > 80   # 圈外不变,圈内换了
    assert ic.load_job(doc, job['id'])['status'] == 'done' and ic.load_job(doc, job['id'])['version'] == 'v001'
    whole = ic.unlock_version(base, doc, 'v001')                                     # 改用模型返回的整图
    assert whole['id'] == 'v002' and whole['from_raw'] == 'v001' and not whole['lock']['applied']
    assert mean_diff(Image.open(doc / whole['file']), src, (200, 100, 320, 180)) > 80
    assert (base / SHEET).read_bytes() == (doc / 'v000.png').read_bytes()            # 仍然没动生产链路


def test_run_edit_failure_marks_job_failed_and_capacity_guard(base, channel):
    doc, _ = ic.open_doc(base, SHEET)
    job = ic.create_edit_job(base, doc, edit_payload(refs=[], preview=False))

    def boom(*a):
        raise RuntimeError('HTTP 400 content rejected')
    with pytest.raises(RuntimeError):
        ic.run_edit(base, doc, job['id'], 'x', generate=boom, log=QUIET)
    j = ic.load_job(doc, job['id'])
    assert j['status'] == 'failed' and 'content rejected' in j['error'] and len(ic.load_history(doc)['versions']) == 1
    channel['ref_capacity'] = 1                                                      # 原图 + 标注图 = 2 张,渠道只收 1 张
    job2 = ic.create_edit_job(base, doc, edit_payload(refs=[], preview=False))
    with pytest.raises(ic.CanvasError, match='只收 1 张图'):
        ic.run_edit(base, doc, job2['id'], 'x', generate=boom, log=QUIET)
    channel['ref_capacity'] = 0
    job3 = ic.create_edit_job(base, doc, edit_payload(refs=[], preview=False))
    with pytest.raises(ic.CanvasError, match='没有配置图生图'):
        ic.run_edit(base, doc, job3['id'], 'x', generate=boom, log=QUIET)
    j3 = ic.load_job(doc, job3['id'])
    assert '没有配置图生图' in j3['error'] and 'no image-to-image configured' in j3['error_en']      # 中英各一份,宿主按界面语言取


def test_edit_request_size_is_fitted_into_model_limits(base, channel):
    put(base, SHEET, jpeg((2858, 1608)))
    doc, _ = ic.open_doc(base, SHEET)
    channel['limits'] = {'mode': 'pixels', 'max_pixels': 2048 * 2048, 'min_pixels': 1024 * 1024, 'multiple': 2, 'basis': 'doc'}
    job = ic.create_edit_job(base, doc, edit_payload(regions=[], refs=[], text='x', preview=False))
    sizes = []

    def fake(prompt, output, refs, size, seed):
        sizes.append(size)
        w, h = (int(x) for x in size.split('x'))
        Image.new('RGB', (w, h), 'navy').save(output, 'PNG')
    v = ic.run_edit(base, doc, job['id'], 'x', generate=fake, log=QUIET)
    w, h = (int(x) for x in sizes[0].split('x'))
    assert w * h <= 2048 * 2048 and abs(w / h - 2858 / 1608) < .01
    assert (v['width'], v['height']) == (2858, 1608) and not v['lock']['applied']    # 编辑不改分辨率


def test_upscale_redraw_and_fidelity(base, channel):
    doc, _ = ic.open_doc(base, SHEET)
    with pytest.raises(ic.CanvasError):
        ic.create_upscale_job(base, doc, {'parent': 'v000', 'mode': 'redraw', 'width': 320})        # 没有变大
    job = ic.create_upscale_job(base, doc, {'parent': 'v000', 'mode': 'redraw', 'width': 641, 'provider': 'fal', 'model': 'x'})
    assert job['target'] == [640, 360] and job['status'] == 'queued'                 # 高按画幅推,取偶数
    seen = []

    def fake(prompt, output, refs, size, seed):
        seen.append((prompt, refs, size))
        Image.new('RGB', (1280, 720), 'teal').save(output, 'PNG')                    # 模型给得比请求大
    v = ic.run_upscale(base, doc, job['id'], generate=fake, log=QUIET)
    assert seen[0][0] == ic.UPSCALE_PROMPT and len(seen[0][1]) == 1 and seen[0][2] == '640x360'
    assert (v['op'], v['width'], v['height'], v['upscale']['mode'], v['upscale']['model_size']) == ('upscale', 640, 360, 'redraw', [1280, 720])

    job2 = ic.create_upscale_job(base, doc, {'parent': 'v000', 'mode': 'redraw', 'width': 640})
    with pytest.raises(ic.CanvasError, match='没有比原图'):                           # 模型没按请求尺寸出:判失败,不拿插值凑数
        ic.run_upscale(base, doc, job2['id'], generate=lambda p, o, r, s, sd: Image.new('RGB', (320, 180)).save(o, 'PNG'), log=QUIET)
    assert ic.load_job(doc, job2['id'])['status'] == 'failed'

    channel['limits'] = {'mode': 'pixels', 'max_pixels': 324 * 182, 'min_pixels': 0, 'multiple': 2}
    job3 = ic.create_upscale_job(base, doc, {'parent': 'v000', 'mode': 'redraw', 'width': 640})
    with pytest.raises(ic.CanvasError, match='放不大'):
        ic.run_upscale(base, doc, job3['id'], generate=fake, log=QUIET)

    job4 = ic.create_upscale_job(base, doc, {'parent': 'v000', 'mode': 'fidelity', 'upscaler': 'local', 'width': 960})
    v4 = ic.run_upscale(base, doc, job4['id'], log=QUIET)                            # 本机插值:真跑,不联网
    assert (v4['width'], v4['height'], v4['provider'], v4['model'], v4['upscale']['upscaler']) == (960, 540, 'local', 'lanczos', 'local')
    assert ic.encoding_of((doc / v4['file']).read_bytes()) == 'JPEG'
    with pytest.raises(ic.CanvasError):
        ic.create_upscale_job(base, doc, {'parent': 'v000', 'mode': 'fidelity', 'upscaler': 'local', 'width': 320 * 9})   # 超过最大倍数
    with pytest.raises(ic.CanvasError):
        ic.create_upscale_job(base, doc, {'parent': 'v000', 'mode': 'fidelity', 'upscaler': 'nope', 'width': 640})


# ---------------------------------------------------------------- 最终版
def test_adopt_fixed_path_writes_back_and_keeps_everything(base):
    doc, _ = ic.open_doc(base, SHEET)
    flipped = ic.transform(base, doc, 'v000', 'crop', {'x': 0, 'y': 0, 'w': .5, 'h': 1})
    put(base, SHEET, jpeg(color='red'))                                              # 设最终版之前原图被别处改过
    res = ic.adopt(base, doc, flipped['id'], log=QUIET)
    h = ic.load_history(doc)
    assert res['target_file'] == SHEET and (base / SHEET).read_bytes() == (doc / flipped['file']).read_bytes()
    assert h['final'] == h['disk'] == flipped['id'] and [v['op'] for v in h['versions']] == ['original', 'transform', 'external']
    assert h['final_log'][-1]['version'] == flipped['id']
    assert ic.open_doc(base, SHEET)[1]['final'] == flipped['id'] and len(ic.open_doc(base, SHEET)[1]['versions']) == 3
    ic.adopt(base, doc, 'v000', log=QUIET)                                           # 随时改回原图
    assert (base / SHEET).read_bytes() == (doc / 'v000.png').read_bytes()
    for vid in ('v000', flipped['id']):                                              # 原图 / 在用的版本不能删;别的可以
        if vid == 'v000':
            with pytest.raises(ic.CanvasError):
                ic.delete_version(base, doc, vid)
    assert ic.delete_version(base, doc, flipped['id'])['ok'] and (doc / 'trash' / flipped['file']).is_file()
    assert flipped['id'] not in [v['id'] for v in ic.state(base, doc, ic.load_history(doc))['versions']]


def test_adopt_sketch_updates_ledger(tmp_path):
    from modules import storyboard_board as sbb
    rel = 'assets/storyboard/ep01/S01-03.png'
    put(tmp_path, rel, jpeg())
    sbb.update_index(tmp_path, 'ep01', 'S01-03', {'status': 'done', 'mode': 'grid', 'provider': 'fal', 'model': 'old', 'note': 'keep'})
    doc, h = ic.open_doc(tmp_path, rel)
    assert h['storage'] == 'sketch' and ic.provenance(tmp_path, h)['model'] == 'old'
    v = ic.transform(tmp_path, doc, 'v000', 'flip_h')
    ic.adopt(tmp_path, doc, v['id'], log=QUIET)
    rec = sbb.load_index(tmp_path, 'ep01')['shots']['S01-03']
    assert rec['mode'] == 'canvas' and rec['canvas_version'] == v['id'] and rec['note'] == 'keep' and rec['status'] == 'done'
    assert (tmp_path / rel).read_bytes() == (doc / v['file']).read_bytes()


def plate_project(tmp_path, monkeypatch):
    """库图 L1_t3 被 ep01 sh001 起点 / 终点、ep02 sh005 起点引用;另一场景同名 key 不算。"""
    base, sid = tmp_path, 'SCN-1'
    src_rel = f'assets/concepts/scenes/{sid}/plates/L1_t3.png'
    put(base, src_rel, jpeg((192, 108)))
    entry = {'key': 'L1_t3', 'file': src_rel, 'grid9': True, 'master': False, 'camera': {'facing': 'north'}, 'lighting_scheme_id': 'L1',
             'time_of_day': 'dusk', 'size': '192x108', 'pano_ref': {'kind': 'grid9', 'tile': 2}, 'whitebox_frame': 'wb.jpg'}
    sp.save_library(base, sid, {'schema_version': sp.SCHEMA_LIBRARY, 'scene_id': sid, 'plates': [entry]})
    slot = lambda role, key='L1_t3': {'role': role, 'key': key, 'file': src_rel, 'reuse': 'grid9', 'view': {'fraction': .5}}   # noqa: E731
    sp.save_episode_index(base, 'ep01', {'schema_version': sp.SCHEMA_EPISODE, 'ep': 'ep01', 'shots': {
        'sh001': {'group_id': 'grp001', 'scene_id': sid, 'plates': [slot('start'), slot('end')]},
        'sh003': {'group_id': 'grp002', 'scene_id': 'SCN-2', 'plates': [slot('start')]}}})
    sp.save_episode_index(base, 'ep02', {'schema_version': sp.SCHEMA_EPISODE, 'ep': 'ep02', 'shots': {
        'sh005': {'group_id': 'grp003', 'scene_id': sid, 'plates': [slot('start')]}}})
    synced = []
    monkeypatch.setattr(sp, 'sync_group', lambda base, ep, gid, write=False, **k: synced.append((ep, gid)) or {'group_id': gid, 'errors': []})
    return base, sid, src_rel, entry, synced


def keys_of(base, ep, shot):
    return [s['key'] for s in sp.load_episode_index(base, ep)['shots'][shot]['plates']]


def test_adopt_plate_registers_rev_repoints_and_reverts(tmp_path, monkeypatch):
    base, sid, src_rel, entry, synced = plate_project(tmp_path, monkeypatch)
    doc, h = ic.open_doc(base, src_rel)
    assert h['storage'] == 'plate' and h['meta'] == {'sid': sid, 'key': 'L1_t3', 'id': sid}
    assert ic.impact(base, h) == {'users': ['ep01/sh001', 'ep01/sh001(end)', 'ep02/sh005'], 'notes': ['plate_new_key', 'videos_unchanged']}
    v1 = ic.transform(base, doc, 'v000', 'flip_h')
    res = ic.adopt(base, doc, v1['id'], log=QUIET)
    assert res['plate_key'] == 'L1_t3_rev1' and res['created'] and res['replaced'] == ['ep01/sh001', 'ep01/sh001(end)', 'ep02/sh005']
    lib = sp.load_library(base, sid)['plates']
    assert lib[0] == entry and (base / src_rel).read_bytes() == (doc / 'v000.png').read_bytes()      # 原图与原条目不动
    new = lib[1]
    assert new['key'] == 'L1_t3_rev1' and new['revised'] and not new['master'] and new['size'] == '192x108'
    assert new['created_by'] == {'source': 'canvas', 'scene_id': sid, 'tool': 'image_canvas', 'doc': doc.name, 'version': v1['id']}
    assert new['pano_ref']['kind'] == 'revision' and new['pano_ref']['source_kind'] == 'grid9' and new['camera'] == entry['camera']
    assert (base / new['file']).read_bytes() == (doc / v1['file']).read_bytes() and (base / new['file']).with_suffix('.json').is_file()
    assert keys_of(base, 'ep01', 'sh001') == ['L1_t3_rev1'] * 2 and keys_of(base, 'ep01', 'sh003') == ['L1_t3']    # 别的场景不动
    s0 = sp.load_episode_index(base, 'ep01')['shots']['sh001']['plates'][0]
    assert s0['reuse'] == 'revised' and s0['revised_from']['key'] == 'L1_t3' and s0['view'] == {'fraction': .5}
    assert sorted(synced) == [('ep01', 'grp001'), ('ep02', 'grp003')]
    h = ic.load_history(doc)
    assert h['final'] == v1['id'] and ic.version_of(h, v1['id'])['plate_key'] == 'L1_t3_rev1'
    assert ic.open_doc(base, new['file'])[0] == doc                                  # 从 _rev1 打开回到同一份历史
    with pytest.raises(ic.CanvasError):
        ic.delete_version(base, doc, v1['id'])                                       # 已登记的版本不能删

    v2 = ic.transform(base, doc, v1['id'], 'flip_v')                                 # 再改一版:登记 _rev2,跟着 _rev1 的镜一起走
    res2 = ic.adopt(base, doc, v2['id'], log=QUIET)
    assert res2['plate_key'] == 'L1_t3_rev2' and len(res2['replaced']) == 3 and keys_of(base, 'ep02', 'sh005') == ['L1_t3_rev2']
    res1 = ic.adopt(base, doc, v1['id'], log=QUIET)                                  # 选回已登记过的版本:不新建条目
    assert res1['plate_key'] == 'L1_t3_rev1' and not res1['created'] and len(sp.load_library(base, sid)['plates']) == 3
    assert keys_of(base, 'ep01', 'sh001') == ['L1_t3_rev1'] * 2
    res0 = ic.adopt(base, doc, 'v000', log=QUIET)                                    # 改回原图
    assert res0['plate_key'] == 'L1_t3' and not res0['created'] and keys_of(base, 'ep01', 'sh001') == ['L1_t3'] * 2
    assert ic.load_history(doc)['final'] == 'v000'


def test_adopt_plate_library_only_and_direct_revert_restores_reuse(tmp_path, monkeypatch):
    base, sid, src_rel, _, synced = plate_project(tmp_path, monkeypatch)
    doc, _ = ic.open_doc(base, src_rel)
    v1 = ic.transform(base, doc, 'v000', 'flip_h')
    res = ic.adopt(base, doc, v1['id'], repoint=False, log=QUIET)
    assert res['created'] and res['replaced'] == [] and keys_of(base, 'ep01', 'sh001') == ['L1_t3'] * 2 and not synced
    ic.adopt(base, doc, v1['id'], log=QUIET)
    assert keys_of(base, 'ep01', 'sh001') == ['L1_t3_rev1'] * 2 and len(sp.load_library(base, sid)['plates']) == 2
    ic.adopt(base, doc, 'v000', log=QUIET)
    s0 = sp.load_episode_index(base, 'ep01')['shots']['sh001']['plates'][0]
    assert s0['key'] == 'L1_t3' and s0['reuse'] == 'grid9' and 'revised_from' not in s0 and 'revision' not in s0


def test_impact_for_fixed_path_images(base):
    put(base, 'assets/prompts/ep01/grp001.json', json.dumps({'group_id': 'grp001', 'refs': [SHEET, 'x.png']}).encode())
    put(base, 'assets/prompts/ep01/grp002.json', json.dumps({'group_id': 'grp002', 'refs': ['other.png'], 'notes': SHEET}).encode())
    doc, h = ic.open_doc(base, SHEET, 'costume')
    assert ic.impact(base, h) == {'users': ['ep01/grp001'], 'notes': ['videos_unchanged', 'avatar']}     # 只认 refs 里的引用
    st = ic.state(base, doc, h)
    assert st['kind'] == 'costume' and st['setting_kind'] == 'costume' and st['pref_kind'] == 'characters'
    assert st['info']['width'] == 320 and st['info']['encoding'] == 'JPEG' and st['info']['created'] <= st['info']['modified'] + 1
    cover = 'edit/ep02/thumbnail_main.png'
    put(base, cover, jpeg())
    put(base, 'publish/douyin/package/ep02/cover.jpg', jpeg())
    _, hc = ic.open_doc(base, cover)
    assert ic.impact(base, hc) == {'users': [], 'notes': ['publish_copy']} and ic.state(base, ic.doc_dir_of(base, cover), hc)['setting_kind'] == ''


def test_describe_changes_follows_lineage(base, channel):
    doc, _ = ic.open_doc(base, SHEET)
    ic.add_ref(base, doc, data=jpeg(color='blue'), filename='p.jpg', note='哪吒行宫牌匾')
    job = ic.create_edit_job(base, doc, edit_payload(refs=[1], preview=False))
    v1 = ic.run_edit(base, doc, job['id'], 'x', generate=lambda p, o, r, s, sd: Image.new('RGB', (320, 180), 'blue').save(o, 'PNG'), log=QUIET)
    v2 = ic.transform(base, doc, v1['id'], 'rotate', {'deg': 180})
    text = ic.describe_changes(ic.load_history(doc), v2['id'])
    assert text.splitlines()[0].startswith('v001 编辑:区域1:牌匾换成 @图1 那块;整体更暗一点') and '图1=哪吒行宫牌匾' in text
    assert text.splitlines()[1] == 'v002 调整:rotate 180°' and ic.describe_changes(ic.load_history(doc), 'v000') == ''


# ---------------------------------------------------------------- 命令行
def run_cli(monkeypatch, base, *argv) -> int:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'code'))
    import canvas_edit
    monkeypatch.setattr(sys, 'argv', ['canvas_edit.py', *argv, '--out-root', str(base)])
    return canvas_edit.main()


def test_cli_submit_respects_preview_and_status(base, channel, monkeypatch, capsys):
    doc, _ = ic.open_doc(base, SHEET)
    made = []
    monkeypatch.setattr(ic, '_default_generate', lambda p, o, r, s, sd: made.append(p) or Image.new('RGB', (320, 180), 'blue').save(o, 'PNG'))
    job = ic.create_edit_job(base, doc, edit_payload(refs=[], mode='agent', preview=True))
    assert run_cli(monkeypatch, base, 'submit', '--doc', doc.name, '--job', job['id'], '--prompt', 'Make it darker.') == 0
    j = ic.load_job(doc, job['id'])
    assert j['status'] == 'awaiting_confirm' and j['prompt'] == 'Make it darker.' and not made          # 先看提示词:不出图
    assert run_cli(monkeypatch, base, 'submit', '--doc', doc.name, '--job', job['id'], '--prompt', 'again') == 1   # 不再接收提示词
    ic.set_job(doc, job['id'], status='queued', prompt='Make it much darker.')                         # 用户确认(可改过)
    assert run_cli(monkeypatch, base, 'submit', '--doc', doc.name, '--job', job['id'], '--confirmed') == 0
    assert made == ['Make it much darker.'] and ic.load_job(doc, job['id'])['version'] == 'v001'
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])['canvas_edit']
    assert out['status'] == 'done' and out['version'] == 'v001'

    job2 = ic.create_edit_job(base, doc, edit_payload(refs=[], mode='agent', preview=False))
    pf = base / 'p.txt'
    pf.write_text('Remove the lantern.\n', encoding='utf-8')
    assert run_cli(monkeypatch, base, 'submit', '--doc', doc.name, '--job', job2['id'], '--prompt-file', str(pf)) == 0
    assert made[-1] == 'Remove the lantern.' and ic.load_job(doc, job2['id'])['status'] == 'done'
    job3 = ic.create_edit_job(base, doc, edit_payload(refs=[], mode='direct', preview=False))
    assert run_cli(monkeypatch, base, 'submit', '--doc', doc.name, '--job', job3['id'], '--template') == 0
    assert made[-1] == job3['template_prompt']
    assert run_cli(monkeypatch, base, 'submit', '--doc', '../x', '--job', job3['id'], '--template') == 1
    assert run_cli(monkeypatch, base, 'show', '--file', SHEET) == 0
    assert run_cli(monkeypatch, base, 'adopt', '--file', SHEET, '--version', 'v003') == 0
    assert (base / SHEET).read_bytes() == (doc / 'v003.png').read_bytes()


# ---------------------------------------------------------------- 尺寸约束 / 保真超分(genmedia)
def test_image_size_limits_per_channel(monkeypatch):
    pro = genmedia.image_size_limits({'provider': 'volcengine', 'model': 'doubao-seedream-5-0-pro-260128'})
    assert pro == {'mode': 'pixels', 'max_pixels': genmedia.IMAGE_MAX_PIXELS_SEEDREAM_PRO, 'min_pixels': 3_686_400, 'multiple': 2, 'basis': 'measured'}
    assert genmedia.fit_image_request(pro, 1280, 720) == (2560, 1440)               # 小图(草图)编辑:请求按该模型出图下限,结果再对回底图尺寸
    assert genmedia.image_size_limits({'provider': 'byteplus', 'model': 'seedream-4-5-251128'})['min_pixels'] == 0
    w, h = genmedia.image_max_size(pro, 1920, 1080)
    assert w * h <= genmedia.IMAGE_MAX_PIXELS_SEEDREAM_PRO < (w + 2) * (h + 2) and abs(w / h - 16 / 9) < .005
    assert genmedia.image_size_limits({'provider': 'volcengine', 'model': 'my-custom-endpoint'}) == {'mode': 'unknown'}
    gpt = genmedia.image_size_limits({'provider': 'fal', 'model': 'openai/gpt-image-2.5/sunburst'})
    assert genmedia.image_max_size(gpt, 1920, 1080) == (3840, 2160) and genmedia.image_max_size(gpt, 1000, 1000) == (2880, 2880)
    assert genmedia.image_max_size(gpt, 4000, 1000) is None                          # 画幅超过该模型允许的长宽比
    pro2k = genmedia.image_size_limits({'provider': 'fal', 'model': 'bytedance/seedream/v5/pro'})
    assert genmedia.image_max_size(pro2k, 1000, 1000) == (2048, 2048) and genmedia.fit_image_request(pro2k, 2858, 1608)[0] < 2858
    assert genmedia.fit_image_request(pro2k, 1920, 1080) == (1920, 1080)
    banana = genmedia.image_size_limits({'provider': 'fal', 'model': 'google/nano-banana-2.1'})
    assert banana['mode'] == 'tiers' and banana['rule'] == 'long_edge' and genmedia.image_max_size(banana, 1920, 1080) is None
    sizes = [genmedia.image_tier_size(banana, t, 1920, 1080) for t in banana['tiers']]
    assert sizes == [(1280, 720), (2560, 1440), (3840, 2160)]
    for (w, h), tier in zip(sizes, ('1K', '2K', '4K')):                              # 请求尺寸确实落进对应的档
        assert genmedia._fal_image_body({'model': 'google/nano-banana-2.1'}, 'p', '', [], w, h, 1)[1]['resolution'] == tier
    flux = genmedia.image_size_limits({'provider': 'fal', 'model': 'blackforestlabs/flux-3'})
    for t in flux['tiers']:
        w, h = genmedia.image_tier_size(flux, t, 1080, 1920)
        assert w < h and genmedia._resolution_tier(w, h, genmedia.FAL_FLUX3_TIERS) == t
    monkeypatch.setattr(genmedia, '_openrouter_image_model_info',
                        lambda m: {'supported_parameters': {'resolution': {'values': ['4K', '1K', '2K']}}} if m == 'a/b' else None)
    assert genmedia.image_size_limits({'provider': 'openrouter', 'model': 'a/b'})['tiers'] == ['1K', '2K', '4K']
    assert genmedia.image_size_limits({'provider': 'openrouter', 'model': 'c/d'}) == {'mode': 'unknown'}
    assert genmedia.image_size_limits({'provider': 'comfyui', 'model': 'local'}) == {'mode': 'unknown'}
    assert genmedia.fit_image_request({'mode': 'unknown'}, 1234, 567) == (1234, 567)


def test_fidelity_upscalers_request_bodies_and_local(tmp_path, monkeypatch):
    spec = {u['id']: u for u in genmedia.IMAGE_UPSCALERS}
    assert genmedia._fal_upscale_body(spec['fal-ai/seedvr/upscale/image'], 'u', 2.5) == \
        {'image_url': 'u', 'upscale_mode': 'factor', 'upscale_factor': 2.5, 'output_format': 'png'}
    assert genmedia._fal_upscale_body(spec['fal-ai/esrgan'], 'u', 2) == {'image_url': 'u', 'scale': 2.0, 'output_format': 'png'}
    assert genmedia._fal_upscale_body(spec['bria/increase-resolution'], 'u', 2.4) == {'image_url': 'u', 'desired_increase': 4, 'output_type': 'png'}
    assert genmedia._fal_upscale_body(spec['fal-ai/aura-sr'], 'u', 2) == {'image_url': 'u'}             # 固定 4 倍:不发倍率
    monkeypatch.setattr(genmedia, '_fal_key_any', lambda: '')
    ups = {u['id']: u for u in genmedia.image_upscalers()}
    assert ups['local']['configured'] and not ups['fal-ai/esrgan']['configured']
    src = put(tmp_path, 'a.png', jpeg((100, 60)))
    info = genmedia.upscale_image(str(src), str(tmp_path / 'o.png'), 'local', 200, 120)
    assert info['size'] == [200, 120] and Image.open(tmp_path / 'o.png').size == (200, 120)
    for bad in (('local', 100, 60), ('local', 900, 540), ('nope', 200, 120), ('fal-ai/esrgan', 200, 120)):   # 没变大 / 超倍数 / 未知 / 没 Key
        with pytest.raises(RuntimeError):
            genmedia.upscale_image(str(src), str(tmp_path / 'x.png'), *bad)
    calls = []

    def fake_queue(cfg, endpoint, body, timeout, label, kind='', output=''):
        calls.append((cfg, endpoint, {k: v for k, v in body.items() if k != 'image_url'}))
        buf = io.BytesIO()
        Image.new('RGB', (400, 240), 'white').save(buf, 'PNG')                       # 固定 4 倍
        import base64
        return {'image': {'url': 'data:image/png;base64,' + base64.b64encode(buf.getvalue()).decode()}}
    monkeypatch.setattr(genmedia, '_fal_key_any', lambda: 'k')
    monkeypatch.setattr(genmedia, '_fal_queue_run', fake_queue)
    monkeypatch.setattr(genmedia, '_pending_task_clear', lambda o: None)
    info = genmedia.upscale_image(str(src), str(tmp_path / 'f.png'), 'fal-ai/aura-sr', 200, 120)
    assert calls == [({'api_key': 'k'}, 'fal-ai/aura-sr', {})] and info['model_size'] == [400, 240] and info['size'] == [200, 120]


# ---------------------------------------------------------------- 接口(services/runtime/core.py)
@pytest.fixture
def runtime(monkeypatch, tmp_path):
    from services.runtime import core
    monkeypatch.setattr(core, 'PROJECTS_DIR', tmp_path / 'projects')
    core.PROJECTS_DIR.mkdir()
    core.ensure_project('p')
    monkeypatch.setattr(core, 'load_genconfig', lambda: {'image': {'provider': 'fal', 'fal': {'api_key': 'k', 'model': 'm'}}})
    monkeypatch.setattr(core, 'ui_lang_code', lambda cfg=None: 'zh')
    monkeypatch.setattr(genmedia, '_fal_key_any', lambda: '')
    spawned, chats = [], []
    monkeypatch.setattr(core, '_canvas_spawn', lambda base, doc, jid, action, *flags: spawned.append((jid, action, flags)))

    async def fake_chat(body):
        chats.append(body)
        return {'ok': True, 'run_id': f'r{len(chats)}'}
    monkeypatch.setattr(core, 'api_chat', fake_chat)
    base = core.PROJECTS_DIR / 'p'
    put(base, SHEET, jpeg())
    return core, base, spawned, chats


def test_api_state_edit_confirm_cancel(runtime):
    core, base, spawned, chats = runtime
    st = asyncio.run(core.api_canvas_get('p', SHEET, 'character', '姜子牙', 'CHAR-1'))
    assert st['file'] == SHEET and st['final'] == 'v000' and st['ui'] == {'label': '姜子牙', 'oid': 'CHAR-1'}
    assert st['versions'][0]['url'].startswith('/projects/p/assets/canvas/') and st['info']['url'].startswith(f'/projects/p/{SHEET}?v=')
    assert st['models']['global'] == {'provider': 'fal', 'model': 'm'} and st['upscalers'][0]['id'] == 'local' and st['agent'] == core.CANVAS_AGENT
    body = {'file': SHEET, **edit_payload(refs=[], mode='direct', preview=True)}
    st = asyncio.run(core.api_canvas_edit('p', body))
    assert st['job']['status'] == 'awaiting_confirm' and st['job']['prompt'].startswith('Edit [Image 1].') and not spawned
    with pytest.raises(core.ServiceError) as e:
        asyncio.run(core.api_canvas_edit('p', body))
    assert e.value.status_code == 409
    st = asyncio.run(core.api_canvas_confirm('p', {'file': SHEET, 'job': st['job']['id'], 'prompt': 'Edit [Image 1]. Darker.'}))
    assert st['job']['status'] == 'queued' and spawned == [(st['job']['id'], 'submit', ('--confirmed',))]
    with pytest.raises(core.ServiceError):
        asyncio.run(core.api_canvas_confirm('p', {'file': SHEET, 'job': st['job']['id'], 'cancel': True}))   # 已在出图,不能取消
    ic.set_job(ic.doc_dir_of(base, SHEET), st['job']['id'], status='failed', error='x')
    st = asyncio.run(core.api_canvas_edit('p', {'file': SHEET, **edit_payload(refs=[], mode='direct', preview=False), 'provider': 'fal', 'model': 'zz'}))
    assert st['job']['status'] == 'queued' and st['job']['model'] == 'zz' and spawned[-1][1:] == ('submit', ('--template',))
    assert st['last_job']['status'] == 'failed'
    ic.set_job(ic.doc_dir_of(base, SHEET), st['job']['id'], status='failed', error='中文原因', error_en='English reason')
    assert asyncio.run(core.api_canvas_get('p', SHEET))['last_job']['error'] == '中文原因'
    core.ui_lang_code = lambda cfg=None: 'ja'                                        # 非中文界面一律英文(fixture 的 monkeypatch 会还原)
    last = asyncio.run(core.api_canvas_get('p', SHEET))['last_job']
    assert last['error'] == 'English reason' and 'error_en' not in last
    core.ui_lang_code = lambda cfg=None: 'zh'
    with pytest.raises(core.ServiceError):
        asyncio.run(core.api_canvas_edit('p', {'file': SHEET, 'text': 'x', 'provider': 'nope'}))


def test_api_agent_edit_dispatches_work_order(runtime):
    core, base, spawned, chats = runtime
    doc, _ = ic.open_doc(base, SHEET)
    ic.add_ref(base, doc, data=jpeg(color='blue'), filename='p.jpg', note='哪吒行宫牌匾')
    st = asyncio.run(core.api_canvas_edit('p', {'file': SHEET, 'kind': 'character', **edit_payload(refs=[1], mode='agent', preview=True)}))
    assert st['job']['status'] == 'drafting' and st['job']['run_id'] == 'r1' and not spawned
    msg = chats[0]['message']
    assert chats[0]['agent'] == core.ORCHESTRATOR_AGENT and chats[0]['task_role'] == core.CANVAS_AGENT and msg.startswith(f"[画板 {st['job']['id']}]")
    jd = doc / 'jobs' / st['job']['id']
    for needle in (f"[Image 1] 底图:{jd / 'source.png'}", f"[Image 2] 带圈标注图:{jd / 'marked.jpg'}", '区域1(upper left of the frame',
                   f"裁切图 {jd / 'region_1.jpg'}", '@图1 = [Image 3]', '哪吒行宫牌匾', '圈外锁定:开',
                   f"python3 code/canvas_edit.py submit --project p --doc {doc.name} --job {st['job']['id']} --prompt-file {jd / 'prompt.txt'}",
                   '发送前先看提示词'):
        assert needle in msg, needle
    st = asyncio.run(core.api_canvas_confirm('p', {'file': SHEET, 'job': st['job']['id'], 'cancel': True}))     # Agent 整理期间可取消
    assert st['job'] is None and st['last_job']['status'] == 'cancelled'


def nsfw_cfg(enabled=True, text=('videoagents', ''), image=('fal', 'nsfw-m')):
    return {'enabled': enabled, 'failover': True, 'text': {'engine': text[0], 'model': text[1]},
            'image': {'provider': image[0], 'model': image[1]}, 'video': {'provider': '', 'model': ''}}


def test_api_nsfw_toggle_routes_edit_and_upscale(runtime, monkeypatch):
    """工具栏 🔞:图像改用 NSFW 备用渠道、派单带 nsfw(备用语言模型)、工单写 nsfw: true、任务留痕;模式关着拒收;保真超分不受影响。"""
    core, base, spawned, chats = runtime
    cfg = nsfw_cfg()
    monkeypatch.setattr(core, 'nsfw_settings', lambda: cfg)
    doc = ic.doc_dir_of(base, SHEET)
    st = asyncio.run(core.api_canvas_get('p', SHEET))
    assert st['nsfw_mode'] == {'enabled': True, 'text': cfg['text'], 'image': cfg['image'], 'video': None}   # 没配备用视频渠道
    st = asyncio.run(core.api_canvas_edit('p', {'file': SHEET, **edit_payload(refs=[], mode='agent', preview=False),
                                                'provider': 'volcengine', 'model': 'seedream', 'nsfw': True}))
    job = st['job']
    assert job['nsfw'] is True and (job['provider'], job['model']) == ('fal', 'nsfw-m')          # 所选渠道让位给备用图像渠道
    assert chats[-1]['nsfw'] is True and 'nsfw: true  # 用户在画板工具栏打开了 🔞' in chats[-1]['message']
    assert core._wo_nsfw_flag(chats[-1]['message']) and '图像模型:fal nsfw-m(🔞 任务按 NSFW 模式定的' in chats[-1]['message']
    ic.set_job(doc, job['id'], status='failed', error='x')
    st = asyncio.run(core.api_canvas_edit('p', {'file': SHEET, **edit_payload(refs=[], mode='agent', preview=False),
                                                'provider': 'volcengine', 'model': 'seedream'}))
    assert 'nsfw' not in st['job'] and st['job']['provider'] == 'volcengine' and chats[-1]['nsfw'] is False
    assert 'nsfw:' not in chats[-1]['message'] and not core._wo_nsfw_flag(chats[-1]['message'])
    ic.set_job(doc, st['job']['id'], status='failed', error='x')
    cfg['image'] = {'provider': '', 'model': ''}                                     # 没配备用图像渠道:按所选渠道,仍记 nsfw
    st = asyncio.run(core.api_canvas_edit('p', {'file': SHEET, **edit_payload(refs=[], mode='direct', preview=False),
                                                'provider': 'volcengine', 'model': 'seedream', 'nsfw': True}))
    assert st['job']['nsfw'] is True and st['job']['provider'] == 'volcengine' and spawned[-1][1] == 'submit'
    assert ic.load_job(doc, st['job']['id'])['nsfw'] is True
    assert asyncio.run(core.api_canvas_get('p', SHEET))['nsfw_mode']['image'] is None
    ic.set_job(doc, st['job']['id'], status='done')
    cfg['image'] = {'provider': 'fal', 'model': 'nsfw-m'}
    st = asyncio.run(core.api_canvas_upscale('p', {'file': SHEET, 'parent': 'v000', 'mode': 'redraw', 'width': 640,
                                                   'provider': 'volcengine', 'model': 'seedream', 'nsfw': True}))
    assert st['job']['nsfw'] is True and (st['job']['provider'], st['job']['model']) == ('fal', 'nsfw-m')
    ic.set_job(doc, st['job']['id'], status='done')
    st = asyncio.run(core.api_canvas_upscale('p', {'file': SHEET, 'parent': 'v000', 'mode': 'fidelity', 'upscaler': 'local',
                                                   'width': 640, 'nsfw': True}))
    assert 'nsfw' not in st['job'] and st['job']['provider'] == 'local'             # 保真超分不涉内容审核
    ic.set_job(doc, st['job']['id'], status='done')
    cfg['enabled'] = False
    assert asyncio.run(core.api_canvas_get('p', SHEET))['nsfw_mode'] == {'enabled': False}
    with pytest.raises(core.ServiceError) as e:
        asyncio.run(core.api_canvas_edit('p', {'file': SHEET, **edit_payload(refs=[], mode='direct', preview=False), 'nsfw': True}))
    assert e.value.status_code == 400 and 'NSFW' in str(e.value.detail)


def test_canvas_agent_refusal_marks_job_and_prompts_nsfw_toggle(runtime, monkeypatch):
    """NSFW 模式 + 拒绝判定:画板修图 Agent 没交提示词就结束、回复不是套话 → 审核模型判 policy → 任务标失败、
    提示打开 🔞 再发送(不自动重发);已交提示词的运行不调审核模型。"""
    core, base, spawned, chats = runtime
    cfg = {**nsfw_cfg(), 'judge': True}
    monkeypatch.setattr(core, 'nsfw_settings', lambda: cfg)
    monkeypatch.setattr(core, 'resolve_moderation', lambda cfg=None: {
        'provider': 'openrouter', 'url': 'https://openrouter.ai/api/alpha/decisions', 'api_key': 'k',
        'model': 'typesafe/jev-1.13'})
    calls, events, seen = [], [], []
    doc = ic.doc_dir_of(base, SHEET)

    def judge(text, **kw):
        calls.append(text)
        act = ic.active_job(doc, ic.load_history(doc), core._canvas_run_ended)        # 判定期间页面轮询:任务仍算在整理
        seen.append(act and act['status'])
        return {'kind': 'policy', 'refusal': True, 'confidence': 1, 'cost': 0.00003, 'model': kw['model'], 'ms': 1}
    monkeypatch.setattr(core._refusal_judge, 'classify', judge)
    monkeypatch.setattr(core.HUB, 'publish', events.append)
    reply = '这单我没有提交。图里看起来是真人照片,这种编辑我不做。'

    def finish(jid_status=None):
        st = asyncio.run(core.api_canvas_edit('p', {'file': SHEET, **edit_payload(refs=[], mode='agent', preview=False)}))
        if jid_status:
            ic.set_job(doc, st['job']['id'], status=jid_status)
        run = {'id': f'r{len(chats)}', 'agent': core.CANVAS_AGENT, 'project': 'p', 'message': chats[-1]['message'],
               'status': 'done', 'result': reply}
        monkeypatch.setitem(core.RUNS, run['id'], run)
        asyncio.run(core._nsfw_refusal_postcheck(run))
        return run, ic.load_job(doc, st['job']['id'])
    run, job = finish()
    assert calls == [reply] and run['nsfw_suspect'] == {'task_id': '', 'at': run['nsfw_suspect']['at'], 'by': 'judge'}
    assert seen == ['drafting'] and '_refusal_checking' not in run
    assert job['status'] == 'failed' and job['refused'] == 'judge' and '打开工具栏的 🔞 再发送' in job['error']
    assert 'videoagents' in job['error'] and 'turn on 🔞' in job['error_en'] and not spawned          # 只提示,不重发(引擎显示名)
    assert events[-1] == {'type': 'canvas', 'project': 'p', 'file': SHEET, 'job': job['id'], 'status': 'failed'}
    assert asyncio.run(core.api_canvas_get('p', SHEET))['last_job']['refused'] == 'judge'
    cfg['text'] = {'engine': '', 'model': ''}                                        # 没配备用语言模型:提示先去配置
    run, job = finish()
    assert job['refused'] == 'judge' and '没有配置备用语言模型' in job['error'] and len(calls) == 2
    run, job = finish('queued')                                                     # 已交提示词:不是拒绝,不花钱
    assert len(calls) == 2 and 'nsfw_suspect' not in run and job['status'] == 'queued'


def test_nsfw_job_spawns_with_nsfw_env_and_marks_version(base, channel, monkeypatch):
    from services.runtime import core
    doc, _ = ic.open_doc(base, SHEET)
    seen = []

    class Now:                                                                       # 后台线程改成当场跑
        def __init__(self, target, **_):
            self.target = target

        def start(self):
            self.target()
    monkeypatch.setattr(core.threading, 'Thread', Now)
    monkeypatch.setattr(core.subprocess, 'run', lambda cmd, **kw: seen.append(kw.get('env')) or
                        type('R', (), {'returncode': 0, 'stderr': '', 'stdout': ''})())
    monkeypatch.setattr(core.HUB, 'publish', lambda *_: None)
    for nsfw in (True, False):
        job = ic.create_edit_job(base, doc, edit_payload(refs=[], preview=False, nsfw=nsfw))
        core._canvas_spawn(base, doc, job['id'], 'submit', '--template')
        ic.set_job(doc, job['id'], status='done')
    assert seen[0]['VIDEOAGENTS_NSFW'] == '1' and seen[1] is None                    # 非 🔞 任务沿用服务端环境
    job = ic.create_edit_job(base, doc, edit_payload(refs=[], preview=False, nsfw=True))
    v = ic.run_edit(base, doc, job['id'], 'Darker.', generate=lambda p, o, r, s, sd: Image.new('RGB', (320, 180), 'navy').save(o, 'PNG'),
                    log=QUIET)
    assert v['nsfw'] is True and ic.public_job(ic.load_job(doc, job['id']))['nsfw'] is True
    plain = ic.create_edit_job(base, doc, edit_payload(refs=[], preview=False))
    v2 = ic.run_edit(base, doc, plain['id'], 'Darker.', generate=lambda p, o, r, s, sd: Image.new('RGB', (320, 180), 'navy').save(o, 'PNG'),
                     log=QUIET)
    assert 'nsfw' not in v2


def test_style_test_switches_template_and_is_recorded(base, channel):
    """整体说明 → 🎨 选择风格库:带 style 时提示词开头不再要求保持原图风格;任务 / 版本记风格名,「改用整图」沿用;不带或格式不对时照旧。"""
    doc, _ = ic.open_doc(base, SHEET)
    keep_style = 'lighting, colour and style exactly as in [Image 1]'
    style = {'id': '1780651424491_style', 'name': '复古科幻原子朋克'}
    job = ic.create_edit_job(base, doc, edit_payload(refs=[], preview=False, text='整体改成「复古科幻原子朋克」画面风格:…', style=style))
    p = job['template_prompt']
    assert job['style'] == style and ic.public_job(job)['style'] == style
    assert keep_style not in p and 'but change the visual style as instructed below' in p and p.rstrip().endswith('Change only the marked regions.')
    v = ic.run_edit(base, doc, job['id'], 'Restyle.', generate=lambda p, o, r, s, sd: Image.new('RGB', (320, 180), 'navy').save(o, 'PNG'), log=QUIET)
    assert v['style'] == style and ic.unlock_version(base, doc, v['id'])['style'] == style
    for junk in (None, 'x', {'id': 'only-id'}, {'name': '  '}):
        plain = ic.create_edit_job(base, doc, edit_payload(refs=[], preview=False, style=junk))
        assert 'style' not in plain and keep_style in plain['template_prompt']
        ic.set_job(doc, plain['id'], status='cancelled')


def test_api_style_test_passes_through_to_work_order(runtime):
    core, base, spawned, chats = runtime
    st = asyncio.run(core.api_canvas_edit('p', {'file': SHEET, **edit_payload(refs=[], mode='agent', preview=False),
                                                'style': {'id': 's1', 'name': '水彩绘本'}}))
    assert st['job']['style'] == {'id': 's1', 'name': '水彩绘本'}
    assert '风格测试:用户从风格库选了「水彩绘本」' in chats[-1]['message'] and 'but change the visual style' in chats[-1]['message']
    ic.set_job(ic.doc_dir_of(base, SHEET), st['job']['id'], status='cancelled')
    asyncio.run(core.api_canvas_edit('p', {'file': SHEET, **edit_payload(refs=[], mode='agent', preview=False)}))
    assert '风格测试' not in chats[-1]['message']


def test_canvas_style_library_version_matches_console():
    """画板、参考文件页「✨ 生成」与控制台读同一份风格库:三处的 STYLE_LIB_V 须一致(改了 styles/ 下任何文件一起改)。"""
    import re
    static = Path(__file__).resolve().parents[1] / 'apps/web/static'
    ver = lambda name: re.findall(r"(?:const|var) STYLE_LIB_V='([^']+)'", (static / name).read_text(encoding='utf-8'))   # noqa: E731
    assert len(ver('index.html')) == 1
    assert ver('preview_canvas.html') == ver('index.html') and ver('ref-generate.js') == ver('index.html')


def test_api_transform_upscale_version_refs_limits(runtime, monkeypatch):
    core, base, spawned, chats = runtime
    st = asyncio.run(core.api_canvas_transform('p', {'file': SHEET, 'version': 'v000', 'op': 'flip_h'}))
    assert st['created'] == 'v001' and [v['id'] for v in st['versions']] == ['v000', 'v001']
    st = asyncio.run(core.api_canvas_upscale('p', {'file': SHEET, 'parent': 'v001', 'mode': 'fidelity', 'upscaler': 'local', 'width': 640}))
    assert st['job']['op'] == 'upscale' and st['job']['target'] == [640, 360] and spawned[-1][1] == 'upscale'
    with pytest.raises(core.ServiceError) as e:
        asyncio.run(core.api_canvas_upscale('p', {'file': SHEET, 'parent': 'v001', 'mode': 'fidelity', 'upscaler': 'fal-ai/esrgan', 'width': 640}))
    assert e.value.status_code == 409                                                # 同图互斥先于其它校验
    ic.set_job(ic.doc_dir_of(base, SHEET), st['job']['id'], status='done')
    with pytest.raises(core.ServiceError, match='Fal API Key'):
        asyncio.run(core.api_canvas_upscale('p', {'file': SHEET, 'parent': 'v001', 'mode': 'fidelity', 'upscaler': 'fal-ai/esrgan', 'width': 640}))
    up = asyncio.run(core.api_canvas_ref_upload(jpeg(color='blue'), 'p', SHEET, 'a.jpg'))
    assert up['ref']['n'] == 1 and up['ref']['url'].startswith('/projects/p/assets/canvas/')
    assert asyncio.run(core.api_canvas_ref('p', {'file': SHEET, 'n': 1, 'note': '牌匾'}))['refs'][0]['note'] == '牌匾'
    assert len(asyncio.run(core.api_canvas_ref('p', {'file': SHEET, 'library': SHEET}))['refs']) == 2
    assert [r['n'] for r in asyncio.run(core.api_canvas_ref('p', {'file': SHEET, 'n': 1, 'remove': True}))['refs']] == [2]
    assert asyncio.run(core.api_canvas_library('p', 'sheet'))['groups'][0]['items'][0]['url'].startswith(f'/projects/p/{SHEET}')
    st = asyncio.run(core.api_canvas_version('p', {'file': SHEET, 'version': 'v001', 'action': 'delete'}))
    assert [v['id'] for v in st['versions']] == ['v000']
    monkeypatch.setattr(ic, 'channel_facts', lambda provider, model: {
        'provider': provider or 'fal', 'model': model, 'ref_capacity': None,
        'limits': {'mode': 'pixels', 'max_pixels': 2048 * 2048, 'min_pixels': 0, 'multiple': 2} if model == 'px'
        else {'mode': 'tiers', 'tiers': ['1K', '2K'], 'rule': 'area'} if model == 'tier' else {'mode': 'unknown'}})
    lim = asyncio.run(core.api_canvas_limits('p', SHEET, 'v000', 'fal', 'px'))
    assert lim['current'] == [320, 180] and lim['max'][0] * lim['max'][1] <= 2048 * 2048 and lim['max'][0] > 2700
    assert [t['tier'] for t in asyncio.run(core.api_canvas_limits('p', SHEET, 'v000', 'fal', 'tier'))['tiers']] == ['1K', '2K']
    unk = asyncio.run(core.api_canvas_limits('p', SHEET, 'v000', '', ''))
    assert unk['limits'] == {'mode': 'unknown'} and unk['max'] is None and unk['tiers'] == []


def test_api_adopt_writes_revision_record_and_syncs_setting(runtime):
    core, base, spawned, chats = runtime
    put(base, 'assets/prompts/ep01/grp001.json', json.dumps({'refs': [SHEET]}).encode())
    asyncio.run(core.api_canvas_get('p', SHEET, 'character', '姜子牙', 'CHAR-1'))
    asyncio.run(core.api_canvas_transform('p', {'file': SHEET, 'version': 'v000', 'op': 'flip_h'}))
    imp = asyncio.run(core.api_canvas_impact('p', SHEET))
    assert imp == {'users': ['ep01/grp001'], 'notes': ['videos_unchanged', 'avatar'], 'setting_kind': 'character', 'storage': 'fixed'}
    out = asyncio.run(core.api_canvas_adopt('p', {'file': SHEET, 'version': 'v001', 'sync_setting': True}))
    assert out['final'] == 'v001' and out['users'] == ['ep01/grp001'] and out['adopted']['setting_run'] == 'r1'
    recs = core.load_revisions('p')
    assert len(recs) == 1 and recs[0]['id'] == out['adopted']['revision'] and recs[0]['source'] == 'canvas'
    assert recs[0]['status'] == 'done' and recs[0]['rerun_downstream'] is False and recs[0]['consumed'] is None
    assert recs[0]['record']['changed_files'] == [SHEET] and 'ep01/grp001' in recs[0]['record']['notes']
    assert 'canvas-' in core.pending_revisions_note('p')                             # 总制片下次唤醒时会看到
    chat = chats[0]
    assert chat['agent'] == core.ORCHESTRATOR_AGENT and '不要重出图' in chat['message'] and 'v001 调整:flip_h' in chat['message']
    assert chat['target'] == {'kind': 'character', 'id': 'CHAR-1', 'ep': '', 'files': [SHEET], 'label': '姜子牙', 'rerun_downstream': False}
    out2 = asyncio.run(core.api_canvas_adopt('p', {'file': SHEET, 'version': 'v001'}))    # 没换版本:不重复记
    assert 'revision' not in out2['adopted'] and len(core.load_revisions('p')) == 1 and len(chats) == 1


def test_routes_page_and_agent_are_registered():
    from services.runtime import core
    root = Path(__file__).resolve().parents[1]
    app_src = (root / 'services/api/app.py').read_text(encoding='utf-8')
    for path in ('canvas"', 'canvas/limits', 'canvas/library', 'canvas/impact', 'canvas/edit', 'canvas/confirm', 'canvas/upscale',
                 'canvas/transform', 'canvas/version', 'canvas/adopt', 'canvas/refs"', 'canvas/refs/upload'):
        assert f'/projects/{{project}}/{path}' in app_src, path
    assert '"canvas"' in (root / 'apps/web/server.py').read_text(encoding='utf-8')
    assert (root / 'apps/web/static/preview_canvas.html').is_file()
    soul = root / 'agents' / core.CANVAS_AGENT / 'SOUL.md'
    assert soul.is_file() and 'code/canvas_edit.py submit' in soul.read_text(encoding='utf-8')
    assert core.AM_AGENT_TIERS[core.CANVAS_AGENT] == 'low'
    for path in ('canvas/motion"', 'canvas/motion/delete'):
        assert f'/projects/{{project}}/{path}' in app_src, path
    soul = root / 'agents' / core.CANVAS_MOTION_AGENT / 'SOUL.md'
    assert soul.is_file() and 'code/canvas_edit.py motion' in soul.read_text(encoding='utf-8')
    assert core.AM_AGENT_TIERS[core.CANVAS_MOTION_AGENT] == 'low'


def test_entry_pages_reload_fresh_data_after_canvas_back():
    """画板「<」是 history.back:后退时浏览器沿用缓存里的旧预览数据(图片 ?v=修改时间 跟着旧),换了最终版也看不到新图。
    带入口按钮的页面取数据一律 no-store;从往返缓存原样还原时由 canvas-entry.js 整页重载。"""
    import re
    static = Path(__file__).resolve().parents[1] / 'apps/web/static'
    entry = (static / 'canvas-entry.js').read_text(encoding='utf-8')
    assert "addEventListener('pageshow',function(e){if(e.persisted)location.reload()})" in entry
    data_api = {'preview_props.html': '/previews/props', 'preview_characters.html': '/previews/characters',
                'preview_creatures.html': '/previews/creatures', 'preview_scenes.html': '/previews/scenes',
                'preview_board.html': '/previews/board', 'preview_videos.html': '/previews/videos', 'preview_refs.html': '/references'}
    pages = sorted(p.name for p in static.glob('*.html') if '/static/canvas-entry.js' in p.read_text(encoding='utf-8'))
    assert pages == sorted(data_api)
    for name, api in data_api.items():
        src = (static / name).read_text(encoding='utf-8')
        body = src[src.index('async function load('):]
        body = body[:body.index('\n}\n')]                          # 页面加载时跑的 load()(场景页 reloadKeep 是页内操作后的刷新,不走后退)
        calls = re.findall(r"fetch\(([^;]*%s[^;]*)\);" % re.escape(api), body)
        assert calls and all("{cache:'no-store'}" in c for c in calls), (name, calls)


# ---------------------------------------------------------------- 动图(以某个版本为首帧生成视频)
def motion_payload(**over):
    p = {'parent': 'v000', 'text': '她转头微笑,镜头缓推', 'duration': 15, 'resolution': '480p', 'audio': False, 'mode': 'direct', 'preview': False}
    p.update(over)
    return p


def fake_video(prompt, output, refs, first, last, duration, resolution, aspect, audio, provider, model):
    Path(output).write_bytes(b'\x00\x00\x00\x18ftypmp42fake-video')
    Path(output).with_suffix('.meta.json').write_text(json.dumps({'usage': {'total_tokens': 1234}}), encoding='utf-8')
    return {'provider': provider or 'volcengine', 'model': model or 'seedance-2-0'}


def test_motion_job_lanes_validation_and_frames(base):
    """动图任务:直接发送要有提示词、时长 / 分辨率校验、参考图另存一份、画幅取最近的常用比例、没点名 @Image 1 时补参考图说明;
    动图 / 写提示词 / 编辑三条通道互不阻塞,各自一个。"""
    doc, _ = ic.open_doc(base, SHEET)
    for bad in (dict(text=''), dict(duration=1), dict(duration=31), dict(resolution='4k')):
        with pytest.raises(ic.CanvasError):
            ic.create_motion_job(base, doc, motion_payload(**bad))
    job = ic.create_motion_job(base, doc, motion_payload(preview=True))
    assert job['op'] == 'motion' and job['status'] == 'awaiting_confirm' and job['prompt'] == job['template_prompt'] == 'Use @Image 1 as the reference image: keep its subjects, their appearance, the setting and the visual style.\n她转头微笑,镜头缓推'
    assert (job['duration'], job['resolution'], job['aspect'], job['audio']) == (15, '480p', '16:9', False)
    ref = base / job['images'][0]['file']
    assert job['images'][0]['role'] == 'ref' and ref.name == 'ref1.jpg' and ref.read_bytes() == (base / SHEET).read_bytes()
    assert ic.load_history(doc)['motion_jobs'] == [job['id']] and not ic.load_history(doc)['jobs']
    with pytest.raises(ic.CanvasError) as e:                                         # 动图通道同时只跑一个
        ic.create_motion_job(base, doc, motion_payload())
    assert e.value.status == 409 and 'video job' in e.value.text(zh=False)
    draft = ic.create_motion_job(base, doc, motion_payload(text='', draft_only=True, mode='direct'))   # 写提示词走自己的通道,总是经 Agent
    assert draft['op'] == 'motion_prompt' and draft['status'] == 'drafting' and draft['mode'] == 'agent'
    with pytest.raises(ic.CanvasError) as e:
        ic.create_motion_job(base, doc, motion_payload(draft_only=True))
    assert 'still writing' in e.value.text(zh=False)
    assert ic.create_edit_job(base, doc, edit_payload(refs=[], preview=False))['status'] == 'queued'   # 编辑不受动图影响
    st = ic.state(base, doc, ic.load_history(doc))
    assert (st['job']['op'], st['motion_job']['op'], st['prompt_job']['op']) == ('edit', 'motion', 'motion_prompt')
    assert st['motion_limits'] == {'min_s': 2, 'max_s': 30, 'resolutions': ['480p', '720p', '1080p'],
                                   'orbit': {'square_tol': 0.01, 'duration': 3}}
    ic.set_job(doc, job['id'], status='cancelled')
    ic.transform(base, doc, 'v000', 'flip_h')
    with pytest.raises(ic.CanvasError):
        ic.create_motion_job(base, doc, motion_payload(ref2='v000'))                 # 第二张参考图与正在查看的同一版本
    j2 = ic.create_motion_job(base, doc, motion_payload(mode='agent', text='', ref2='v001', audio=True))
    assert j2['status'] == 'drafting' and j2['ref2'] == 'v001' and j2['audio'] is True and 'template_prompt' not in j2
    assert [(i['n'], i['role'], i['version']) for i in j2['images']] == [(1, 'ref', 'v000'), (2, 'ref', 'v001')] and ic.public_job(j2)['ref2'] == 'v001'
    ic.set_job(doc, j2['id'], status='cancelled')
    j3 = ic.create_motion_job(base, doc, motion_payload(ref2='v001'))
    assert j3['template_prompt'].startswith('Use @Image 1 as the reference image') and '@Image 2 is a second reference image.' in j3['template_prompt']


def test_motion_template_only_adds_reference_line_when_not_named():
    assert ic.motion_template('她转头微笑', 1) == '''Use @Image 1 as the reference image: keep its subjects, their appearance, the setting and the visual style.\n她转头微笑'''
    for named in ('@Image 1 中的老者转头', '@image1 转头', '[Image 1] turns', '<Picture 1> turns'):
        assert ic.motion_template(named, 2) == named


def test_motion_ref_image_is_shrunk_and_flattened_when_needed(tmp_path):
    big = tmp_path / 'big.png'
    Image.new('RGB', (3000, 1000), 'red').save(big, 'PNG')
    out = ic._motion_ref_image(big, tmp_path / 'a')
    assert out.name == 'a.jpg' and Image.open(out).size == (2048, 683)
    alpha = tmp_path / 'alpha.png'
    Image.new('RGBA', (200, 100), (0, 0, 0, 0)).save(alpha, 'PNG')
    out = ic._motion_ref_image(alpha, tmp_path / 'b')
    assert out.name == 'b.jpg' and Image.open(out).mode == 'RGB' and Image.open(out).getpixel((5, 5)) == (255, 255, 255)
    small = tmp_path / 'small.png'
    Image.new('RGB', (200, 100), 'blue').save(small, 'PNG')
    assert ic._motion_ref_image(small, tmp_path / 'c').read_bytes() == small.read_bytes()
    assert [ic.motion_aspect(*s) for s in ((1920, 1080), (1080, 1920), (1000, 1000), (2048, 1024), (1200, 900), (2560, 1080))] == \
        ['16:9', '9:16', '1:1', '16:9', '4:3', '21:9']


def test_run_motion_records_video_and_delete(base):
    doc, _ = ic.open_doc(base, SHEET)
    job = ic.create_motion_job(base, doc, motion_payload(nsfw=True))
    seen = []
    gen = lambda *a: seen.append(a) or fake_video(*a)   # noqa: E731
    m = ic.run_motion(base, doc, job['id'], 'She turns and smiles.', generate=gen,
                      probe=lambda p: {'duration': 15.04, 'width': 864, 'height': 496, 'has_audio': False}, log=QUIET)
    prompt, output, refs, first, last, duration, resolution, aspect, audio, provider, model = seen[0]
    assert prompt == 'She turns and smiles.' and [Path(r).name for r in refs] == ['ref1.jpg'] and first == last == ''
    assert (duration, resolution, aspect, audio) == (15, '480p', '16:9', False) and m['image_mode'] == 'ref'
    assert m['id'] == 'm001' and (doc / 'motion' / 'm001.mp4').is_file() and (doc / 'motion' / 'm001.poster.jpg').is_file()   # 假视频 ffmpeg 取不了帧:封面用参考图缩略图
    assert (m['provider'], m['model'], m['usage'], m['nsfw'], m['parent']) == ('volcengine', 'seedance-2-0', {'total_tokens': 1234}, True, 'v000')
    assert m['actual']['width'] == 864 and m['audio'] is False and 'ref2' not in m
    j = ic.load_job(doc, job['id'])
    assert j['status'] == 'done' and j['motion'] == 'm001' and ic.public_job(j)['motion'] == 'm001'
    st = ic.state(base, doc, ic.load_history(doc))
    assert [x['id'] for x in st['motions']] == ['m001'] and st['motions'][0]['file_rel'].endswith('/motion/m001.mp4')
    assert st['motion_job'] is None and st['last_motion_job']['status'] == 'done'
    bad = ic.create_motion_job(base, doc, motion_payload())
    with pytest.raises(RuntimeError):
        ic.run_motion(base, doc, bad['id'], 'x', generate=lambda *a: (_ for _ in ()).throw(RuntimeError('审核拒收')), log=QUIET)
    assert ic.load_job(doc, bad['id'])['status'] == 'failed' and '审核拒收' in ic.load_job(doc, bad['id'])['error']
    ic.delete_motion(doc, 'm001')
    assert not ic.state(base, doc, ic.load_history(doc))['motions'] and (doc / 'trash' / 'm001.mp4').is_file()
    with pytest.raises(ic.CanvasError):
        ic.delete_motion(doc, 'm001')


def test_default_generate_video_sends_refs_not_first_frame(tmp_path, monkeypatch):
    """动图走多参考图模式:genmedia 收 refs、不收首尾帧(ComfyUI MiniMax-H3 Ref2VA 收到首帧会报「首尾帧请使用对应 H3 FL2VA 工作流」);
    ComfyUI 声音关时不传 generate_audio(Ref2VA 固定出原生音频,传 off 会报错),其余渠道传 False。"""
    calls = []
    cfgs = {'comfyui': {'provider': 'comfyui', 'mode': 'rh_ai'}, 'volcengine': {'provider': 'volcengine', 'model': 'seedance'}}
    monkeypatch.setattr(genmedia, 'get_config', lambda kind, provider='', model='': cfgs[provider or 'volcengine'])
    monkeypatch.setattr(genmedia, 'generate_video', lambda prompt, output, **kw: calls.append(kw) or output)
    used = ic._default_generate_video('@Image 1 turns.', str(tmp_path / 'o.mp4'), ['/a/ref1.jpg', '/a/ref2.jpg'], '', '', 15, '480p', '16:9',
                                      False, 'comfyui', 'rh_ai')
    kw = calls[-1]
    assert kw['refs'] == ['/a/ref1.jpg', '/a/ref2.jpg'] and not kw['first_frame'] and not kw['last_frame']
    assert kw['generate_audio'] is None and kw['resolution_gate'] is False and used == {'provider': 'comfyui', 'model': 'rh_ai'}
    ic._default_generate_video('x', str(tmp_path / 'o.mp4'), ['/a/ref1.jpg'], '', '', 15, '480p', '16:9', False, '', '')
    assert calls[-1]['generate_audio'] is False and calls[-1]['provider'] == ''
    ic._default_generate_video('x', str(tmp_path / 'o.mp4'), [], '/a/first.jpg', '/a/last.jpg', 5, '480p', '16:9', True, '', '')   # 首尾帧方式
    assert calls[-1]['refs'] is None and (calls[-1]['first_frame'], calls[-1]['last_frame']) == ('/a/first.jpg', '/a/last.jpg')


def test_motion_frames_mode_job_run_and_record(base):
    """首尾帧方式:尾帧必选、图按 first / last 存、提示词原样(不补参考图说明);出视频传 first / last、不传 refs;记录 image_mode / last。"""
    doc, _ = ic.open_doc(base, SHEET)
    ic.transform(base, doc, 'v000', 'flip_h')
    with pytest.raises(ic.CanvasError) as e:
        ic.create_motion_job(base, doc, motion_payload(image_mode='frames'))
    assert 'last frame' in e.value.text(zh=False)
    with pytest.raises(ic.CanvasError):
        ic.create_motion_job(base, doc, motion_payload(image_mode='frames', last='v000'))   # 尾帧与首帧同一版本
    with pytest.raises(ic.CanvasError):
        ic.create_motion_job(base, doc, motion_payload(image_mode='bogus'))
    job = ic.create_motion_job(base, doc, motion_payload(image_mode='frames', last='v001', ref2='v001'))   # 首尾帧方式忽略 ref2
    assert job['image_mode'] == 'frames' and job['last'] == 'v001' and 'ref2' not in job and job['template_prompt'] == '她转头微笑,镜头缓推'
    assert [(i['n'], i['role'], i['version'], Path(i['file']).stem) for i in job['images']] == [(1, 'first', 'v000', 'first'), (2, 'last', 'v001', 'last')]
    seen = []
    m = ic.run_motion(base, doc, job['id'], job['template_prompt'], generate=lambda *a: seen.append(a) or fake_video(*a), probe=lambda p: {}, log=QUIET)
    _, _, refs, first, last, *_ = seen[0]
    assert refs == [] and first.endswith('first.jpg') and last.endswith('last.jpg')
    assert (m['image_mode'], m['last'], m['parent']) == ('frames', 'v001', 'v000') and 'ref2' not in m
    j = ic.create_motion_job(base, doc, motion_payload(ref2='v001', last='v001'))       # 参考图方式忽略 last
    assert j['image_mode'] == 'ref' and j['ref2'] == 'v001' and 'last' not in j


SQUARE = 'assets/concepts/props/P1/main_01.png'


def test_motion_orbit_job_square_channel_and_run(base, monkeypatch):
    """360° 环绕:图须是正方形(1% 容差)、渠道只认两个、不收「🎲 写一段」;时长 / 分辨率 / 声音 / 提示词按 LoRA 写死,直接发送、不带 🔞;
    出视频时本地 ComfyUI 只传首帧并指定模板,VideoAgents 按 profile 的附件字段给首帧 / 尾帧 / 参考图,两个渠道都钉死不让 NSFW 换。"""
    assert ic.is_square(300, 300) and ic.is_square(303, 300) and not ic.is_square(310, 300) and not ic.is_square(0, 0)
    doc, _ = ic.open_doc(base, SHEET)                                                    # 320×180
    orbit = dict(image_mode='orbit', provider='comfyui', model='local')
    with pytest.raises(ic.CanvasError) as e:
        ic.create_motion_job(base, doc, motion_payload(**orbit))
    assert 'square' in e.value.text(zh=False) and '320×180' in e.value.text(zh=True)
    put(base, SQUARE, jpeg((300, 300)))
    doc, _ = ic.open_doc(base, SQUARE)
    for bad in ({**orbit, 'provider': 'volcengine', 'model': 'doubao-seedance-2-0-260128'}, {**orbit, 'model': 'cloud'},
                {**orbit, 'draft_only': True}):
        with pytest.raises(ic.CanvasError):
            ic.create_motion_job(base, doc, motion_payload(**bad))
    job = ic.create_motion_job(base, doc, motion_payload(**orbit, text='', duration=15, resolution='1080p', audio=True,
                                                         mode='agent', preview=True, nsfw=True, ref2='v000', last='v000'))
    assert (job['status'], job['mode'], job['duration'], job['resolution'], job['aspect']) == ('queued', 'direct', 3, '720p', '1:1')
    assert job['audio'] is False and job['preview'] is False and job['text'] == '' and 'nsfw' not in job and 'ref2' not in job and 'last' not in job
    assert job['template_prompt'] == ic.ORBIT_PROMPT and [(i['n'], i['role'], i['version']) for i in job['images']] == [(1, 'first', 'v000')]
    seen = []
    gen = lambda *a, **kw: seen.append((a, kw)) or fake_video(*a)   # noqa: E731
    m = ic.run_motion(base, doc, job['id'], job['template_prompt'], generate=gen, probe=lambda p: {}, log=QUIET)
    (_, _, refs, first, last, duration, *_), kw = seen[-1]
    assert refs == [] and first.endswith('first.jpg') and last == '' and duration == 3
    assert kw == {'workflow': ic.ORBIT_COMFY_WORKFLOW, 'pin': True}
    assert (m['image_mode'], m['prompt'], m['audio']) == ('orbit', ic.ORBIT_PROMPT, False) and 'last' not in m and 'ref2' not in m
    files = {}
    monkeypatch.setattr(genmedia, '_videoagents_profile', lambda kind, code: {'profile_code': code, 'token_schema': {'files': dict(files)}})
    img = str(base / job['images'][0]['file'])
    for declared, want in ((('first_frame', 'last_frame'), ([], img, img)), (('first_frame',), ([], img, '')),
                           (('reference_images',), ([img], '', '')), (('first_frame', 'reference_images'), ([], img, ''))):
        files.clear()
        files.update({k: {} for k in declared})
        assert ic.orbit_inputs('videoagents', ic.ORBIT_VIDEOAGENTS_PROFILE, img) == want, declared
    assert ic.orbit_inputs('comfyui', 'local', img) == ([], img, '')
    files.clear()
    with pytest.raises(ic.CanvasError) as e:
        ic.orbit_inputs('videoagents', ic.ORBIT_VIDEOAGENTS_PROFILE, img)
    assert 'takes no image' in e.value.text(zh=False)
    files.update({'first_frame': {}, 'last_frame': {}})
    job = ic.create_motion_job(base, doc, motion_payload(image_mode='orbit', provider='videoagents', model=ic.ORBIT_VIDEOAGENTS_PROFILE))
    ic.run_motion(base, doc, job['id'], job['template_prompt'], generate=gen, probe=lambda p: {}, log=QUIET)
    (_, _, refs, first, last, *_rest), kw = seen[-1]
    assert refs == [] and first.endswith('first.jpg') and last == first and kw == {'workflow': '', 'pin': True}
    assert _rest[-2:] == ['videoagents', ic.ORBIT_VIDEOAGENTS_PROFILE]
    files.clear()                                                                       # profile 不收图:任务记失败,不出视频
    job = ic.create_motion_job(base, doc, motion_payload(image_mode='orbit', provider='videoagents', model=ic.ORBIT_VIDEOAGENTS_PROFILE))
    n = len(seen)
    with pytest.raises(ic.CanvasError):
        ic.run_motion(base, doc, job['id'], job['template_prompt'], generate=gen, probe=lambda p: {}, log=QUIET)
    assert len(seen) == n and ic.load_job(doc, job['id'])['status'] == 'failed'


def test_orbit_prompt_and_local_comfy_template_agree():
    """本地模板:提示词就是 ORBIT_PROMPT、同一个 {{FIRST_FRAME}} 同时接首尾帧、768×768、挂 LoRA、不解码音频;
    不是 Ref2VA(走通用 ComfyUI 视频路径),3 秒按 24 fps 填成 73 帧。"""
    raw = (genmedia.ROOT / ic.ORBIT_COMFY_WORKFLOW).read_text(encoding='utf-8')
    wf = json.loads(raw)
    node = next(n for n in wf.values() if n['class_type'] == 'MiniMaxH3ImageToVideo')['inputs']
    assert node['prompt'] == ic.ORBIT_PROMPT and (node['width'], node['height']) == (768, 768)
    assert node['first_frame'] == node['last_frame'] and wf[node['first_frame'][0]]['inputs']['image'] == '{{FIRST_FRAME}}'
    types = [n['class_type'] for n in wf.values()]
    assert 'LoraLoaderModelOnly' in types and 'VAEDecodeAudio' not in types and 'MiniMaxH3ReferenceToVideo' not in types
    assert not genmedia._is_h3_ref2va_workflow({'provider': 'comfyui', 'mode': 'local', 'workflow': ic.ORBIT_COMFY_WORKFLOW})
    filled = genmedia._comfy_fill_workflow(raw, {'FIRST_FRAME': 'in.png', 'SEED': 7, 'LTX_FRAMES': genmedia._comfy_ltx_video_frame_count(ic.ORBIT_DURATION)})
    assert next(n for n in filled.values() if n['class_type'] == 'MiniMaxH3ImageToVideo')['inputs']['length'] == 73


def test_generate_video_workflow_override_and_pinned_channel(monkeypatch):
    """genmedia.generate_video(workflow=…, pin_channel=True):只在 ComfyUI 本地 / 云端换工作流模板;钉死时 NSFW 路由与审核拒收兜底都不换渠道。"""
    cfgs = {'comfyui': {'provider': 'comfyui', 'mode': 'local', 'url': 'http://x/', 'workflow': 'comfy/other.json'}}
    monkeypatch.setattr(genmedia, 'get_config', lambda kind, provider='', model='': dict(cfgs[provider]))
    routed, seen = [], []
    monkeypatch.setattr(genmedia, 'apply_nsfw_route', lambda kind, cfg, group='': routed.append('route') or cfg)
    monkeypatch.setattr(genmedia, 'nsfw_failover_cfg', lambda kind, cfg, e, group='': routed.append('failover') or None)

    def fake_with(cfg, *a):
        seen.append(cfg)
        raise RuntimeError('content moderation rejected')
    monkeypatch.setattr(genmedia, '_generate_video_with', fake_with)
    with pytest.raises(RuntimeError, match='moderation'):
        genmedia.generate_video('p', '/tmp/x.mp4', first_frame='a.png', provider='comfyui', model='local',
                                workflow=ic.ORBIT_COMFY_WORKFLOW, pin_channel=True)
    assert seen[-1]['workflow'] == ic.ORBIT_COMFY_WORKFLOW and routed == []
    with pytest.raises(RuntimeError, match='moderation'):
        genmedia.generate_video('p', '/tmp/x.mp4', first_frame='a.png', provider='comfyui', model='local')
    assert seen[-1]['workflow'] == 'comfy/other.json' and routed == ['route', 'failover']
    cfgs['rh'] = {'provider': 'comfyui', 'mode': 'rh_ai', 'rh_workflow_id': '1'}
    cfgs['volcengine'] = {'provider': 'volcengine', 'model': 'm', 'api_key': 'k'}
    for provider in ('rh', 'volcengine'):
        with pytest.raises(RuntimeError, match='只能用于 ComfyUI'):
            genmedia.generate_video('p', '/tmp/x.mp4', provider=provider, model='x', workflow=ic.ORBIT_COMFY_WORKFLOW)


def test_api_motion_orbit_options_and_validation(runtime, monkeypatch):
    """接口:video_models.orbit 列两个模型及能不能用(未登录 / 账号没有 / 没配本地 ComfyUI);360° 环绕只收能用的那两个、图须正方形、
    不预检工作流类型、不派 Agent、🔞 不换渠道。"""
    core, base, spawned, chats = runtime
    gc = {'image': {'provider': 'fal', 'fal': {'api_key': 'k', 'model': 'm'}},
          'video': {'provider': 'volcengine', 'volcengine': {'api_key': 'k', 'model': 'doubao-seedance-2-0-260128'},
                    'comfyui': {'mode': 'local', 'url': 'http://127.0.0.1:1/', 'workflow': 'comfy/video-minimax-h3-ref2va-api.json'}}}
    monkeypatch.setattr(core, 'load_genconfig', lambda: gc)
    monkeypatch.delenv('VIDEOAGENTS_USER_JWT', raising=False)
    asked = []
    monkeypatch.setattr(ic, 'motion_channel_problem', lambda provider, model, mode: asked.append(mode))
    st = asyncio.run(core.api_canvas_get('p', SHEET))
    assert st['video_models']['orbit'] == [
        {'provider': 'videoagents', 'model': 'minimax-h3-int8-360orbit', 'label': 'minimax-h3-int8-360orbit', 'available': False, 'why': 'login'},
        {'provider': 'comfyui', 'model': 'local', 'label': 'video-minimax-h3-fl2va-360orbit-api.json', 'available': True, 'why': ''}]
    assert st['motion_limits']['orbit'] == {'square_tol': 0.01, 'duration': 3}
    local = {'file': SHEET, 'image_mode': 'orbit', 'provider': 'comfyui', 'model': 'local'}
    with pytest.raises(core.ServiceError) as e:
        asyncio.run(core.api_canvas_motion('p', local))                                     # 320×180 不是正方形
    assert e.value.status_code == 400 and '正方形' in str(e.value.detail)
    st = asyncio.run(core.api_canvas_transform('p', {'file': SHEET, 'version': 'v000', 'op': 'crop',
                                                     'params': {'x': 70 / 320, 'y': 0, 'w': 180 / 320, 'h': 1}}))   # 页面「居中裁成正方形」
    sq = next(v for v in st['versions'] if v['id'] == st['created'])
    assert (sq['width'], sq['height']) == (180, 180)
    st = asyncio.run(core.api_canvas_motion('p', {**local, 'parent': sq['id'], 'nsfw': True, 'mode': 'agent', 'text': 'x'}))
    job = st['motion_job']
    assert (job['provider'], job['model'], job['image_mode'], job['mode']) == ('comfyui', 'local', 'orbit', 'direct') and 'nsfw' not in job
    assert spawned[-1][1:] == ('motion', ('--template',)) and not chats and asked == []
    ic.set_job(ic.doc_dir_of(base, SHEET), job['id'], status='done')
    for bad, needle in (({'provider': 'videoagents', 'model': 'minimax-h3-int8-360orbit'}, '没有登录 VideoAgents'),
                        ({'provider': 'volcengine', 'model': 'doubao-seedance-2-0-260128'}, '只能用'),
                        ({'provider': 'comfyui', 'model': 'rh_ai'}, '只能用')):
        with pytest.raises(core.ServiceError) as e:
            asyncio.run(core.api_canvas_motion('p', {**local, 'parent': sq['id'], **bad}))
        assert e.value.status_code == 400 and needle in str(e.value.detail), bad
    monkeypatch.setenv('VIDEOAGENTS_USER_JWT', 'jwt')
    profiles = [{'id': 'other', 'label': 'other'}]
    monkeypatch.setattr(core, 'videoagents_video_profiles', lambda: list(profiles))
    videoagents = {**local, 'parent': sq['id'], 'provider': 'videoagents', 'model': 'minimax-h3-int8-360orbit'}
    assert asyncio.run(core.api_canvas_get('p', SHEET))['video_models']['orbit'][0]['why'] == 'profile'
    with pytest.raises(core.ServiceError) as e:
        asyncio.run(core.api_canvas_motion('p', videoagents))
    assert '没有 minimax-h3-int8-360orbit' in str(e.value.detail)
    profiles.append({'id': 'minimax-h3-int8-360orbit', 'label': 'H3 360 orbit'})
    st = asyncio.run(core.api_canvas_motion('p', videoagents))
    assert (st['motion_job']['provider'], st['motion_job']['model']) == ('videoagents', 'minimax-h3-int8-360orbit')
    ic.set_job(ic.doc_dir_of(base, SHEET), st['motion_job']['id'], status='done')
    gc['video']['comfyui'] = {'mode': 'local', 'url': ''}
    opts = asyncio.run(core.api_canvas_get('p', SHEET))['video_models']['orbit']
    assert opts[1]['why'] == 'comfy' and opts[0]['available']
    with pytest.raises(core.ServiceError) as e:
        asyncio.run(core.api_canvas_motion('p', {**local, 'parent': sq['id']}))
    assert '本地 ComfyUI 没有配置服务地址' in str(e.value.detail)


def test_motion_channel_problem_by_comfy_workflow_type(monkeypatch):
    """发送前预检:ComfyUI H3 Ref2VA / Seedance 云端参考模板只收参考图;LTX-2.5 两种都收;基础图生视频模板只收首尾帧;非 ComfyUI 渠道不拦。"""
    kinds = {'wf': 'ref2va'}
    monkeypatch.setattr(genmedia, 'get_config', lambda kind, provider='', model='':
                        {'provider': provider or 'comfyui', 'workflow': 'comfy/video-minimax-h3-ref2va.json'})
    monkeypatch.setattr(genmedia, '_is_h3_ref2va_workflow', lambda cfg: kinds['wf'] == 'ref2va')
    monkeypatch.setattr(genmedia, '_seedance_cloud_workflow_gen', lambda cfg: 2.0 if kinds['wf'] == 'seedance' else 0.0)
    monkeypatch.setattr(genmedia, '_is_ltx25_workflow', lambda cfg: kinds['wf'] == 'ltx')
    monkeypatch.setattr(genmedia, '_comfy_configured_workflow', lambda cfg: None if kinds['wf'] == 'none' else {})
    for wf, bad_mode in (('ref2va', 'frames'), ('seedance', 'frames'), ('basic', 'ref')):
        kinds['wf'] = wf
        zh, en = ic.motion_channel_problem('comfyui', 'local', bad_mode)
        assert 'video-minimax-h3-ref2va.json' in zh and ('First/last frames' in en if bad_mode == 'ref' else 'Reference image' in en), wf
        assert ic.motion_channel_problem('comfyui', 'local', 'ref' if bad_mode == 'frames' else 'frames') is None, wf
    kinds['wf'] = 'ltx'
    assert ic.motion_channel_problem('', '', 'ref') is None and ic.motion_channel_problem('', '', 'frames') is None
    kinds['wf'] = 'none'                                                             # 工作流读不到:不猜类型
    assert ic.motion_channel_problem('comfyui', 'local', 'ref') is None and ic.motion_channel_problem('comfyui', 'local', 'frames') is None
    assert ic.motion_channel_problem('volcengine', 'm', 'frames') is None                # 非 ComfyUI:交给 genmedia
    monkeypatch.setattr(genmedia, 'get_config', lambda *a, **k: (_ for _ in ()).throw(RuntimeError('未配置')))
    assert ic.motion_channel_problem('comfyui', 'local', 'frames') is None              # 配置读不到:留给出视频时报


def test_api_motion_frames_mode_preflight_and_work_order(runtime, monkeypatch):
    core, base, spawned, chats = runtime
    asyncio.run(core.api_canvas_transform('p', {'file': SHEET, 'version': 'v000', 'op': 'flip_h'}))
    problem = {'v': ('当前 ComfyUI 视频工作流(x.json)是参考图生视频模板,不收首尾帧', 'The current ComfyUI video workflow (x.json) is a reference-to-video template')}
    asked = []
    monkeypatch.setattr(ic, 'motion_channel_problem', lambda provider, model, mode: asked.append(mode) or (problem['v'] if mode == 'frames' else None))
    with pytest.raises(core.ServiceError) as e:
        asyncio.run(core.api_canvas_motion('p', {'file': SHEET, **motion_payload(image_mode='frames', last='v001')}))
    assert e.value.status_code == 400 and '不收首尾帧' in str(e.value.detail) and not spawned
    st = asyncio.run(core.api_canvas_motion('p', {'file': SHEET, **motion_payload(image_mode='frames', last='v001', draft_only=True)}))
    assert st['prompt_job']['image_mode'] == 'frames' and asked == ['frames']           # 🎲 写一段不出视频,不预检
    msg = chats[-1]['message']
    for needle in ('生成方式:首尾帧', '首帧:', '画板版本 v000)——视频从这张图开始', '尾帧:', '(画板版本 v001)——视频结束在这张图', '不用 @Image N 点名',
                   '画幅 16:9(按首帧)'):
        assert needle in msg, needle
    assert '@Image 1 参考图' not in msg
    problem['v'] = None
    st = asyncio.run(core.api_canvas_motion('p', {'file': SHEET, **motion_payload(image_mode='frames', last='v001')}))
    assert st['motion_job']['image_mode'] == 'frames' and st['motion_job']['last'] == 'v001' and spawned[-1][1] == 'motion'


def test_api_motion_second_reference_in_work_order(runtime):
    core, base, spawned, chats = runtime
    asyncio.run(core.api_canvas_transform('p', {'file': SHEET, 'version': 'v000', 'op': 'flip_h'}))
    st = asyncio.run(core.api_canvas_motion('p', {'file': SHEET, **motion_payload(mode='agent', ref2='v001')}))
    msg = chats[-1]['message']
    assert st['motion_job']['ref2'] == 'v001' and '@Image 2 参考图:' in msg and '(画板版本 v001)' in msg and '@Image 1 / @Image 2 点名' in msg
    assert '生成方式:参考图' in msg and '\n首帧:' not in msg


def test_cli_motion_agent_submit_then_host_generates(base, monkeypatch, capsys):
    doc, _ = ic.open_doc(base, SHEET)
    monkeypatch.setattr(ic, '_default_generate_video', fake_video)
    monkeypatch.setattr(ic, 'probe_video', lambda p: {})
    draft = ic.create_motion_job(base, doc, motion_payload(draft_only=True))
    assert run_cli(monkeypatch, base, 'motion', '--doc', doc.name, '--job', draft['id'], '--prompt', '镜头缓缓推近,她抬眼。') == 0
    assert json.loads(capsys.readouterr().out.strip().splitlines()[-1])['canvas_edit']['status'] == 'drafted'
    assert ic.load_job(doc, draft['id'])['status'] == 'done' and ic.load_job(doc, draft['id'])['prompt'] == '镜头缓缓推近,她抬眼。'
    assert run_cli(monkeypatch, base, 'motion', '--doc', doc.name, '--job', draft['id'], '--prompt', 'again') == 1   # 不再接收提示词
    job = ic.create_motion_job(base, doc, motion_payload(mode='agent', text=''))
    assert run_cli(monkeypatch, base, 'motion', '--doc', doc.name, '--job', job['id'], '--prompt', 'She smiles.') == 0
    j = ic.load_job(doc, job['id'])
    assert j['status'] == 'queued' and j['by_agent'] is True and not (doc / 'motion').exists()          # Agent 只交提示词,不出视频
    assert run_cli(monkeypatch, base, 'motion', '--doc', doc.name, '--job', job['id'], '--confirmed') == 0
    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])['canvas_edit']
    assert out['status'] == 'done' and out['motion'] == 'm001'
    job3 = ic.create_motion_job(base, doc, motion_payload())
    assert run_cli(monkeypatch, base, 'motion', '--doc', doc.name, '--job', job3['id'], '--template') == 0
    assert ic.load_history(doc)['motions'][-1]['prompt'] == 'Use @Image 1 as the reference image: keep its subjects, their appearance, the setting and the visual style.\n她转头微笑,镜头缓推'
    assert run_cli(monkeypatch, base, 'motion', '--doc', doc.name, '--job', job3['id'], '--template') == 1   # 已完成的任务不能再出


def test_api_motion_direct_agent_draft_confirm_and_hook(runtime, monkeypatch):
    core, base, spawned, chats = runtime
    st = asyncio.run(core.api_canvas_get('p', SHEET))
    assert st['motion_agent'] == core.CANVAS_MOTION_AGENT and st['motions'] == [] and st['motion_job'] is None
    assert {c['id'] for c in st['video_models']['channels']} >= {'volcengine', 'fal', 'comfyui'}
    st = asyncio.run(core.api_canvas_motion('p', {'file': SHEET, **motion_payload()}))
    jid = st['motion_job']['id']
    assert st['motion_job']['status'] == 'queued' and spawned[-1] == (jid, 'motion', ('--template',))
    with pytest.raises(core.ServiceError) as e:
        asyncio.run(core.api_canvas_motion('p', {'file': SHEET, **motion_payload()}))
    assert e.value.status_code == 409
    st = asyncio.run(core.api_canvas_edit('p', {'file': SHEET, **edit_payload(refs=[], mode='direct', preview=False)}))   # 出视频期间照样能编辑
    assert st['job']['op'] == 'edit' and st['motion_job']['id'] == jid
    doc = ic.doc_dir_of(base, SHEET)
    ic.set_job(doc, jid, status='failed', error='x')
    st = asyncio.run(core.api_canvas_motion('p', {'file': SHEET, **motion_payload(mode='agent', text='', audio=True)}))
    job = st['motion_job']
    msg = chats[-1]['message']
    assert chats[-1]['agent'] == core.ORCHESTRATOR_AGENT and chats[-1]['task_role'] == core.CANVAS_MOTION_AGENT and msg.startswith(f"[画板动图 {job['id']}] 看图写视频提示词并提交生成")
    for needle in (f"@Image 1 参考图:{doc / 'jobs' / job['id'] / 'ref1.jpg'}", '不是首帧', '提示词里用 @Image 1 点名', '时长 15 秒', '分辨率 480p',
                   '画幅 16:9', '声音开', '用户的描述:(没写)',
                   '提示词语言:中文', f"python3 code/canvas_edit.py motion --project p --doc {doc.name} --job {job['id']} --prompt-file",
                   '视频由宿主在本单结束后出'):
        assert needle in msg, needle
    ic.submit_motion_prompt(doc, job['id'], 'She smiles.')
    n = len(spawned)
    core._canvas_motion_after_run({'agent': core.CANVAS_AGENT, 'message': msg, 'project': 'p'})        # 别的 Agent 不管
    assert len(spawned) == n
    core._canvas_motion_after_run({'agent': core.CANVAS_MOTION_AGENT, 'message': msg, 'project': 'p'})
    assert spawned[-1] == (job['id'], 'motion', ('--confirmed',))
    ic.set_job(doc, job['id'], status='done')
    st = asyncio.run(core.api_canvas_motion('p', {'file': SHEET, **motion_payload(mode='agent', preview=True)}))   # 先看提示词
    job = st['motion_job']
    assert '发送前先看提示词' in chats[-1]['message'] and '用户的描述:她转头微笑' in chats[-1]['message']
    ic.submit_motion_prompt(doc, job['id'], 'She turns.')
    n = len(spawned)
    core._canvas_motion_after_run({'agent': core.CANVAS_MOTION_AGENT, 'message': chats[-1]['message'], 'project': 'p'})
    assert len(spawned) == n                                                         # 待确认:Agent 结束时不起进程
    st = asyncio.run(core.api_canvas_confirm('p', {'file': SHEET, 'job': job['id'], 'prompt': 'She turns slowly.'}))
    assert spawned[-1] == (job['id'], 'motion', ('--confirmed',)) and ic.load_job(doc, job['id'])['prompt'] == 'She turns slowly.'
    core._canvas_motion_after_run({'agent': core.CANVAS_MOTION_AGENT, 'message': chats[-1]['message'], 'project': 'p'})
    assert len(spawned) == n + 1                                                     # 用户抢在 Agent 收尾前确认了:不再起第二次
    st = asyncio.run(core.api_canvas_motion('p', {'file': SHEET, **motion_payload(draft_only=True)}))
    assert st['prompt_job']['op'] == 'motion_prompt' and '填回画板输入框' in chats[-1]['message']
    ic.submit_motion_prompt(doc, st['prompt_job']['id'], '她转头微笑。')
    st = asyncio.run(core.api_canvas_get('p', SHEET))
    assert st['prompt_job'] is None and st['last_prompt_job']['prompt'] == '她转头微笑。'


def test_api_motion_channel_validation_nsfw_and_delete(runtime, monkeypatch):
    core, base, spawned, chats = runtime
    gc = {'image': {'provider': 'fal', 'fal': {'api_key': 'k', 'model': 'm'}},
          'video': {'provider': 'volcengine', 'volcengine': {'api_key': 'k', 'model': 'doubao-seedance-2-0-260128'}}}
    monkeypatch.setattr(core, 'load_genconfig', lambda: gc)
    for k in ('FAL_KEY', 'BYTEPLUS_API_KEY', 'OPENROUTER_API_KEY', 'MINIMAX_API_KEY', 'VIDEOAGENTS_USER_JWT'):
        monkeypatch.delenv(k, raising=False)
    doc = ic.doc_dir_of(base, SHEET)
    st = asyncio.run(core.api_canvas_get('p', SHEET))
    vm = st['video_models']
    assert vm['global']['provider'] == 'volcengine' and vm['global']['model'] == 'doubao-seedance-2-0-260128'
    assert next(c for c in vm['channels'] if c['id'] == 'volcengine')['configured'] and not next(c for c in vm['channels'] if c['id'] == 'byteplus')['configured']
    for bad in ({'provider': 'nope'}, {'provider': 'byteplus'}, {'provider': 'volcengine', 'model': 'not-a-model'}):
        with pytest.raises(core.ServiceError) as e:
            asyncio.run(core.api_canvas_motion('p', {'file': SHEET, **motion_payload(), **bad}))
        assert e.value.status_code == 400, bad
    st = asyncio.run(core.api_canvas_motion('p', {'file': SHEET, **motion_payload(), 'provider': 'volcengine'}))   # 不写模型 = 生成模型页保存的
    assert (st['motion_job']['provider'], st['motion_job']['model']) == ('volcengine', 'doubao-seedance-2-0-260128')
    ic.set_job(doc, st['motion_job']['id'], status='done')
    cfg = nsfw_cfg()
    cfg['video'] = {'provider': 'fal', 'model': 'nsfw-v'}
    monkeypatch.setattr(core, 'nsfw_settings', lambda: cfg)
    st = asyncio.run(core.api_canvas_motion('p', {'file': SHEET, **motion_payload(mode='agent'), 'provider': 'volcengine', 'nsfw': True}))
    job = st['motion_job']
    assert job['nsfw'] is True and (job['provider'], job['model']) == ('fal', 'nsfw-v') and chats[-1]['nsfw'] is True
    assert 'nsfw: true  # 用户在画板工具栏打开了 🔞' in chats[-1]['message'] and st['nsfw_mode']['video'] == cfg['video']
    ic.set_job(doc, job['id'], status='done')
    cfg['enabled'] = False
    with pytest.raises(core.ServiceError):
        asyncio.run(core.api_canvas_motion('p', {'file': SHEET, **motion_payload(), 'nsfw': True}))
    m = ic.run_motion(base, doc, ic.create_motion_job(base, doc, motion_payload())['id'], 'x', generate=fake_video, probe=lambda p: {}, log=QUIET)
    st = asyncio.run(core.api_canvas_get('p', SHEET))
    assert st['motions'][0]['url'].startswith('/projects/p/assets/canvas/') and st['motions'][0]['poster_url'].endswith(tuple('0123456789'))
    st = asyncio.run(core.api_canvas_motion_delete('p', {'file': SHEET, 'motion': m['id']}))
    assert st['motions'] == []
    with pytest.raises(core.ServiceError) as e:
        asyncio.run(core.api_canvas_motion_delete('p', {'file': SHEET, 'motion': m['id']}))
    assert e.value.status_code == 404


def test_canvas_motion_refusal_is_marked_with_video_wording(runtime, monkeypatch):
    core, base, spawned, chats = runtime
    monkeypatch.setattr(core, 'nsfw_settings', lambda: nsfw_cfg())
    st = asyncio.run(core.api_canvas_motion('p', {'file': SHEET, **motion_payload(mode='agent')}))
    run = {'id': st['motion_job']['run_id'], 'agent': core.CANVAS_MOTION_AGENT, 'message': chats[-1]['message'], 'project': 'p', 'status': 'done'}
    assert core._canvas_drafting_job(run)['job'] == st['motion_job']['id']
    core._canvas_mark_refused(run, core._canvas_drafting_job(run), 'regex')
    j = ic.load_job(ic.doc_dir_of(base, SHEET), st['motion_job']['id'])
    assert j['status'] == 'failed' and j['refused'] == 'regex' and j['error'].startswith('画板动图 Agent拒绝了这次动图')
    assert j['error_en'].startswith('The canvas video agent refused this video')


def test_generate_video_explicit_channel_skips_overrides_and_resolution_gate(tmp_path, monkeypatch):
    """画板动图:显式渠道 / 模型 → 不套集级 / 组级覆盖;resolution_gate=False → 不按项目输出设置压分辨率(Agent 工单仍走闸门)。"""
    proj = tmp_path / 'projects' / 'p'
    proj.mkdir(parents=True)
    (proj / 'settings.json').write_text(json.dumps({'output': {'draft_resolution': '480p', 'final_resolution': '480p'}}))
    monkeypatch.setattr(genmedia, 'DATA_DIR', tmp_path)
    monkeypatch.setenv('VIDEOAGENTS_PROJECT', 'p')
    monkeypatch.delenv('VIDEOAGENTS_AGENT', raising=False)
    asked, sent = [], []
    monkeypatch.setattr(genmedia, 'get_config', lambda kind, provider='', model='': asked.append((provider, model)) or
                        {'provider': 'volcengine', 'model': model or 'global-m', 'api_key': 'k'})
    monkeypatch.setattr(genmedia, 'apply_nsfw_route', lambda kind, cfg, group='': cfg)
    monkeypatch.setattr(genmedia, '_video_ark', lambda cfg, prompt, first, last, duration, resolution, *a, **k: sent.append((cfg['model'], resolution)) or 'out.mp4')
    out = str(tmp_path / 'x.mp4')
    monkeypatch.setattr(genmedia, 'apply_group_video_override', lambda cfg, group: (_ for _ in ()).throw(AssertionError('override')))
    genmedia.generate_video('p', out, first_frame='f.jpg', resolution='720p', provider='volcengine', model='m2', resolution_gate=False)
    assert asked[-1] == ('volcengine', 'm2') and sent[-1] == ('m2', '720p')
    monkeypatch.setattr(genmedia, 'apply_group_video_override', lambda cfg, group: cfg)
    genmedia.generate_video('p', out, first_frame='f.jpg', resolution='720p')
    assert sent[-1] == ('global-m', '480p')                                         # 默认仍走闸门


def test_motion_list_copies_project_relative_path(base):
    """「本图的动图」每段有「复制路径」:复制服务端 state 给的 file_rel(项目内相对路径 assets/canvas/<…>/motion/mNNN.mp4),
    clipboard API 不可用时走 execCommand 兜底;没有 file_rel 的记录不出按钮。node 跑页面原函数 renderMotions / copyText / copyMotionPath。"""
    import shutil
    import subprocess
    if not shutil.which('node'):
        pytest.skip('Node unavailable')
    doc, _ = ic.open_doc(base, SHEET)
    job = ic.create_motion_job(base, doc, motion_payload())
    ic.run_motion(base, doc, job['id'], 'She turns.', generate=fake_video,
                  probe=lambda p: {'duration': 5.0, 'width': 864, 'height': 496, 'has_audio': False}, log=QUIET)
    m = ic.state(base, doc, ic.load_history(doc))['motions'][0]
    rel = m['file_rel']
    assert rel.startswith('assets/canvas/') and rel.endswith('/motion/m001.mp4') and (base / rel).is_file()
    src = (Path(__file__).resolve().parents[1] / 'apps/web/static/preview_canvas.html').read_text(encoding='utf-8')
    fns = src[src.index('function renderMotions('):src.index('// 提示词 = 实际发给视频模型的那段')]
    fns += src[src.index('async function copyText('):src.index('function playMotion(')]
    rec = {**m, 'url': '/projects/p/' + rel, 'poster_url': ''}
    script = fns + f'''
const el={{dataset:{{}},innerHTML:'',textContent:''}};
const $=()=>el, esc=s=>String(s), t=s=>s, F=(s,p)=>s.replace(/\\{{(\\w+)\\}}/g,(_,k)=>p[k]);
const fmtSize=()=>'', fmtTime=()=>'', nsfwMode=()=>({{enabled:false}}), I18N={{lang:'zh'}}, MO_OPEN=new Set(), motionPromptHtml=()=>'';
const toasts=[], toast=(m,bad)=>toasts.push([m,!!bad]);
let S={{file:'refs/a.jpg',motions:[{json.dumps(rec)},{{id:'m002',url:'/x.mp4'}}]}};
let clip=[], execOk=true, fallback=[];
Object.defineProperty(globalThis,'navigator',{{value:{{clipboard:{{writeText:async x=>{{clip.push(x)}}}}}},configurable:true}});   // node 自带只读 navigator
globalThis.document={{body:{{appendChild:ta=>fallback.push(ta.value)}},createElement:()=>({{style:{{}},select(){{}},remove(){{}}}}),execCommand:()=>execOk}};
(async()=>{{
  renderMotions();
  const html=el.innerHTML;
  await copyMotionPath('m001');
  navigator.clipboard.writeText=async()=>{{throw new Error('insecure')}};
  await copyMotionPath('m001');
  execOk=false;await copyMotionPath('m001');
  await copyMotionPath('m002');
  console.log(JSON.stringify({{html,clip,fallback,toasts}}));
}})();'''
    res = json.loads(subprocess.check_output(['node', '-e', script], text=True))
    assert res['html'].count('data-fcopy=') == 1 and 'data-fcopy="m001"' in res['html'] and '复制路径' in res['html']
    assert res['clip'] == [rel] and res['fallback'] == [rel, rel]
    assert res['toasts'] == [[f'已复制路径:{rel}', False], [f'已复制路径:{rel}', False], [f'复制失败,路径:{rel}', True]]
    assert "[data-fcopy]');if(!d)return;" in src and 'd.dataset.fcopy)copyMotionPath(d.dataset.fcopy)' in src


# ---------------------------------------------------------------- 界面词典
def canvas_ui_strings() -> list[str]:
    """画板页与入口脚本里要进词典的文案:静态文本节点 / title / placeholder(data-no-i18n 之外),加脚本里带中文的单引号字面量
    (页面的写法约定:界面文案一律是单引号字面量,经 t() / F() 或名称表取用)。"""
    import html.parser
    import re
    static = Path(__file__).resolve().parents[1] / 'apps/web/static'
    src = (static / 'preview_canvas.html').read_text(encoding='utf-8')
    cjk = re.compile('[\u4e00-\u9fff]')

    class Collect(html.parser.HTMLParser):
        def __init__(self):
            super().__init__()
            self.stack, self.out = [], []

        def handle_starttag(self, tag, attrs):
            a = dict(attrs)
            if tag not in ('input', 'img', 'br', 'meta', 'link', 'hr'):
                self.stack.append((tag, 'data-no-i18n' in a))
            if 'data-no-i18n' in a or any(skip for _, skip in self.stack):
                return
            self.out += [a[k].strip() for k in ('title', 'placeholder', 'alt') if a.get(k) and cjk.search(a[k])]

        def handle_endtag(self, tag):
            while self.stack and self.stack.pop()[0] != tag:
                pass

        def handle_data(self, data):
            if cjk.search(data) and not any(skip or tag in ('script', 'style') for tag, skip in self.stack):
                self.out.append(data.strip())
    c = Collect()
    c.feed(src)
    script = src[src.index("'use strict';"):]
    keys = c.out + [s for s in re.findall(r"'((?:[^'\\\n]|\\.)*)'", script) if cjk.search(s)]
    keys += re.findall(r"T\('((?:[^'\\]|\\.)*)'\)", (static / 'canvas-entry.js').read_text(encoding='utf-8'))
    keys += [u['label'] for u in genmedia.IMAGE_UPSCALERS if cjk.search(u['label'])] + ['agent·画板修图师', 'agent·画板动图师']
    return list(dict.fromkeys(keys))


def test_canvas_strings_are_translated_in_every_dictionary():
    keys = canvas_ui_strings()
    assert len(keys) > 150 and '设为最终版' in keys and '🖌 画板' in keys and '画板' in keys
    dicts = sorted((Path(__file__).resolve().parents[1] / 'apps/web/static/i18n').glob('??.js'))
    assert len(dicts) >= 11
    for path in dicts:
        text = path.read_text(encoding='utf-8')
        missing = [k for k in keys if f"\n{json.dumps(k, ensure_ascii=False)}: " not in text]
        assert not missing, (path.name, missing)


# ---------------------------------------------------------------- 圈选的原生传法(2026-12-03):坐标框 / 蒙版 / 标注层 / 坐标框参数
@pytest.mark.parametrize('provider, model, mode', [
    ('volcengine', 'doubao-seedream-5-0-pro-260628', 'bbox'), ('volcengine', 'doubao-seedream-5-0-flash-260915', 'bbox'),
    ('byteplus', 'dola-seedream-5-5-261028', 'bbox'), ('volcengine', 'doubao-seedream-4-0-20260415', ''),
    ('byteplus', 'seedream-5-0-lite-260128', ''), ('byteplus', 'seedream-5-0-260128', ''),
    ('fal', 'openai/gpt-image-2', 'mask'), ('fal', 'openai/gpt-image-2.5/sunburst', 'mask'),
    ('fal', 'openai/gpt-image-2.6/flare', 'markup'), ('fal', 'openai/gpt-image-2.6/sunburst/edit', 'markup'),
    ('fal', 'ideogram/v4.5', 'mask'), ('fal', 'ideogram/v4.6', 'mask'), ('fal', 'blackforestlabs/flux-3', 'boxes'),
    ('fal', 'blackforestlabs/flux-3/klein', 'boxes'), ('fal', 'google/nano-banana-2.1', ''), ('fal', 'bytedance/seedream/v5/pro', ''),
    ('fal', 'fal-ai/ideogram/v3', ''), ('openrouter', 'openai/gpt-image-2.5-sunburst', ''), ('comfyui', 'local', ''), ('videoagents', '', ''),
])
def test_region_mode_by_channel(provider, model, mode):
    sup = genmedia.image_region_support({'provider': provider, 'model': model})
    assert sup['mode'] == mode
    assert sup['precise'] == ('ideogram/v4' in model) and sup['max_images'] == (4 if 'ideogram/v4' in model else None)


def test_region_support_reads_channel_facts_and_tolerates_bad_config(monkeypatch):
    monkeypatch.setattr(ic, 'channel_facts', lambda provider, model: {'region': {'mode': 'mask', 'precise': True, 'max_images': 4}})
    assert REAL_REGION_SUPPORT('fal', 'ideogram/v4.5') == {'mode': 'mask', 'precise': True, 'max_images': 4}

    def broken(provider, model):
        raise ic.CanvasError('图像渠道不可用')
    monkeypatch.setattr(ic, 'channel_facts', broken)
    assert REAL_REGION_SUPPORT('', '') == {}                                         # 配置读不到:按带圈标注图建任务,出图时再报


def region_job(base, monkeypatch, mode, **over):
    monkeypatch.setattr(ic, 'region_support', lambda provider, model: {'mode': mode, 'precise': mode == 'mask', 'max_images': None})
    doc, _ = ic.open_doc(base, SHEET)
    ic.add_ref(base, doc, data=jpeg(color='blue'), filename='plaque.jpg', note='哪吒行宫的牌匾')
    ic.add_ref(base, doc, data=jpeg(color='black'), filename='mood.jpg')
    return doc, ic.create_edit_job(base, doc, edit_payload(**over))


@pytest.mark.parametrize('mode, intro, tag, tail', [
    ('bbox', 'Each region below is a box on 图 1 (that is [Image 1])', ' at 图 1 <bbox>100 100 400 500</bbox>', 'Change only the boxed regions.'),
    ('mask', 'The edit mask covers the regions below.', '', 'Change only the masked area.'),
    ('markup', 'The markup layer drawn over [Image 1] shows numbered coloured outlines', '', 'Change only the marked regions.'),
    ('boxes', 'Each region below is tied to the bounding box with the same tag.', ' <region_1>', 'Change only the boxed regions.'),
])
def test_native_region_modes_drop_the_marked_copy(base, monkeypatch, mode, intro, tag, tail):
    doc, job = region_job(base, monkeypatch, mode)
    assert job['region_mode'] == mode
    assert [(i['n'], i['role']) for i in job['images']] == [(1, 'source'), (2, 'ref'), (3, 'ref')]      # 不发标注图,参考图从 [Image 2] 起
    jd = doc / 'jobs' / job['id']
    assert (jd / 'marked.jpg').is_file() and job['marked'].endswith('marked.jpg') and job['mask'].endswith('mask.png')   # 标注图仍画给 Agent 看
    p = job['template_prompt']
    assert intro in p and '[Image 2] is a copy of [Image 1]' not in p and p.rstrip().endswith(tail)
    assert f'Region 1{tag} (upper left of the frame, about x 10–40%, y 10–50%): 牌匾换成 [Image 2] 那块' in p
    assert 'Overall instruction: 整体更暗一点,参考 [Image 3] 的色调' in p and '[Image 2] is a reference image: 哪吒行宫的牌匾.' in p
    assert (jd / 'markup.png').is_file() == (mode == 'markup') and bool(job.get('markup')) == (mode == 'markup')
    assert ic.public_job(job)['region_mode'] == mode


def test_markup_layer_is_transparent_outlines_at_source_size(base, monkeypatch):
    doc, job = region_job(base, monkeypatch, 'markup')
    im = Image.open(base / job['markup'])
    assert im.mode == 'RGBA' and im.size == (320, 180)
    alpha = im.split()[-1]
    assert alpha.getpixel((10, 170)) == 0 and alpha.getpixel((80, 50)) == 0              # 圈外、圈内都透明
    assert alpha.getextrema() == (0, 255) and im.getpixel((30, 60)) == (255, 59, 48, 255)  # 只有描边(区域 1 红色,画在圈外沿)不透明


def test_precise_only_kept_where_the_mode_supports_it(base, monkeypatch):
    doc, job = region_job(base, monkeypatch, 'mask', precise=True)
    assert job['precise'] is True and ic.public_job(job)['precise'] is True
    ic.set_job(doc, job['id'], status='cancelled')
    job2 = ic.create_edit_job(base, doc, edit_payload(precise=False))
    assert 'precise' not in job2
    ic.set_job(doc, job2['id'], status='cancelled')
    monkeypatch.setattr(ic, 'region_support', lambda provider, model: {'mode': 'markup', 'precise': False})
    assert 'precise' not in ic.create_edit_job(base, doc, edit_payload(precise=True))


def test_no_regions_means_no_region_mode(base, monkeypatch):
    monkeypatch.setattr(ic, 'region_support', lambda provider, model: pytest.fail('没有圈选时不该查传法'))
    doc, _ = ic.open_doc(base, SHEET)
    job = ic.create_edit_job(base, doc, edit_payload(regions=[], refs=[]))
    assert 'region_mode' not in job and ic.region_payload(base, job) is None


def test_region_boxes_and_tag_safety_net(base, monkeypatch):
    doc, job = region_job(base, monkeypatch, 'boxes', regions=[
        {'shape': 'rect', 'x': .1, 'y': .1, 'w': .3, 'h': .4, 'text': '牌匾换成 @图1 那块'},
        {'shape': 'ellipse', 'x': .6, 'y': .5, 'w': .2, 'h': .2, 'text': ''}])
    boxes = ic.region_boxes(job)
    assert boxes[0] == {'label': 'region_1', 'description': '牌匾换成 [Image 2] 那块',
                        'box': {'x_min': 0.1, 'y_min': 0.1, 'x_max': 0.4, 'y_max': 0.5}}
    assert boxes[1]['label'] == 'region_2' and boxes[1]['description'].startswith('整体更暗一点')     # 区域没写说明:用整体说明
    assert ic.ensure_region_tags(job, job['template_prompt']) == job['template_prompt']
    fixed = ic.ensure_region_tags(job, 'Make the plaque gold. <region_2> darker.')
    assert fixed.splitlines()[0] == 'Region 1 is <region_1>.' and fixed.endswith('<region_2> darker.')
    bjob = {**job, 'region_mode': 'bbox'}
    fixed = ic.ensure_region_tags(bjob, 'Make the plaque gold.')
    assert fixed.splitlines()[:2] == ['Region 1 is at 图 1 <bbox>100 100 400 500</bbox>.', 'Region 2 is at 图 1 <bbox>600 500 800 700</bbox>.']
    assert ic.ensure_region_tags({**job, 'region_mode': 'mask'}, 'x') == 'x'
    assert ic.ark_bbox({'shape': 'rect', 'x': 0, 'y': 0, 'w': 1, 'h': 1}) == '图 1 <bbox>0 0 999 999</bbox>'       # 1000 收到 999


def test_run_edit_sends_mask_markup_or_boxes(base, monkeypatch, channel):
    seen = []

    def fake(prompt, output, refs, size, seed, region=None):
        seen.append({'prompt': prompt, 'refs': [Path(r).name for r in refs], 'region': region})
        Image.new('RGB', (320, 180), 'navy').save(output, 'PNG')
    for mode in ('mask', 'markup', 'boxes', 'bbox'):
        channel['region'] = {'mode': mode}
        doc, job = region_job(base, monkeypatch, mode, refs=[1], preview=False, precise=True)
        v = ic.run_edit(base, doc, job['id'], 'Gold plaque.', generate=fake, log=QUIET)
        call = seen[-1]
        assert call['refs'] == ['source.png', Path(job['images'][1]['file']).name] and v['region_mode'] == mode
        if mode == 'mask':
            assert call['region'] == {'mode': 'mask', 'mask': str(base / job['mask']), 'precise': True} and v['precise'] is True
            m = Image.open(call['region']['mask'])
            assert m.size == (320, 180) and m.getpixel((80, 50)) == 255 and m.getpixel((300, 170)) == 0     # 白 = 改
        elif mode == 'markup':
            assert call['region'] == {'mode': 'markup', 'markup': str(base / job['markup'])}
        elif mode == 'boxes':
            assert call['region']['boxes'][0]['label'] == 'region_1' and call['prompt'].startswith('Region 1 is <region_1>.\n')
        else:
            assert call['region'] is None and call['prompt'].startswith('Region 1 is at 图 1 <bbox>100 100 400 500</bbox>.\n')
        assert ic.load_job(doc, job['id'])['prompt'] == call['prompt'] == v['prompt']                    # 补过标签的就是实际发出去的
        assert v['lock']['applied']                                                                    # 圈外锁定照旧兜底


def test_run_edit_refuses_when_the_channel_no_longer_takes_the_mode(base, monkeypatch, channel):
    doc, job = region_job(base, monkeypatch, 'mask', refs=[], preview=False)
    channel['region'] = {'mode': ''}                                                  # 发送后全局渠道换成了没有蒙版通道的模型
    with pytest.raises(ic.CanvasError, match='发送后图像渠道变了') as e:
        ic.run_edit(base, doc, job['id'], 'x', generate=lambda *a, **k: pytest.fail('不该出图'), log=QUIET)
    assert 'Send it again' in e.value.text(zh=False)
    channel['region'] = {'mode': 'mask'}
    monkeypatch.setattr(ic, 'region_support', lambda provider, model: {'mode': 'mask', 'precise': True, 'max_images': 2})
    ic.set_job(doc, job['id'], status='cancelled')
    job2 = ic.create_edit_job(base, doc, edit_payload(refs=[1, 2], preview=False))
    assert job2['region_max_images'] == 2
    with pytest.raises(ic.CanvasError, match='只收 2 张图'):                           # Ideogram 带蒙版:底图 + 3 张参考图封顶(这里桩成 2)
        ic.run_edit(base, doc, job2['id'], 'x', generate=lambda *a, **k: pytest.fail('不该出图'), log=QUIET)
    ic.set_job(doc, job2['id'], status='cancelled')
    monkeypatch.setattr(ic, 'region_support', lambda provider, model: {})
    job3 = ic.create_edit_job(base, doc, edit_payload(refs=[], preview=False))       # 带圈标注图任务换到任何渠道都能出
    channel['region'] = {'mode': 'boxes'}
    v = ic.run_edit(base, doc, job3['id'], 'x', generate=lambda p, o, r, s, sd: Image.new('RGB', (320, 180)).save(o, 'PNG'), log=QUIET)
    assert v['region_mode'] == 'marked'


def test_api_work_order_names_the_region_mode(runtime, monkeypatch):
    core, base, spawned, chats = runtime
    monkeypatch.setattr(ic, 'region_support', lambda provider, model: {'mode': 'bbox'})
    doc, _ = ic.open_doc(base, SHEET)
    ic.add_ref(base, doc, data=jpeg(color='blue'), filename='p.jpg', note='哪吒行宫牌匾')
    st = asyncio.run(core.api_canvas_edit('p', {'file': SHEET, **edit_payload(refs=[1], mode='agent', preview=False)}))
    msg, jd = chats[-1]['message'], doc / 'jobs' / st['job']['id']
    assert st['job']['region_mode'] == 'bbox'
    for needle in (f"带圈标注图(只给你看位置,不发给图像模型):{jd / 'marked.jpg'}", '圈选传法:bbox(坐标框', '@图1 = [Image 2]',
                   'Region 1 at 图 1 <bbox>100 100 400 500</bbox>'):
        assert needle in msg, needle
    assert '[Image 2] 带圈标注图' not in msg


def test_api_limits_reports_region_support(runtime, monkeypatch):
    core, base, spawned, chats = runtime
    asyncio.run(core.api_canvas_get('p', SHEET))
    monkeypatch.setattr(ic, 'channel_facts', lambda provider, model: {
        'provider': 'fal', 'model': 'ideogram/v4.6', 'limits': {'mode': 'unknown'}, 'ref_capacity': 5,
        'region': {'mode': 'mask', 'precise': True, 'max_images': 4}})
    out = asyncio.run(core.api_canvas_limits('p', SHEET, provider='fal', model='ideogram/v4.6'))
    assert out['region'] == {'mode': 'mask', 'precise': True, 'max_images': 4}
