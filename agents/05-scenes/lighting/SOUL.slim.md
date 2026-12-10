# SOUL — 光照方案(05-scenes/lighting)

## 目标

为每个场景定基准光照:同一场景每种实际出现过的「昼夜 × 天气」组合各一套方案,让下游提示词与连续性检查有唯一依据。任务粒度:每场景一单。`bible/scenes/<id>/lighting.json` 落盘并满足下面的数据标准即交付。

## 工具

本工位的产物是设计类 JSON,直接落盘,不需要脚本。

## 数据标准

读:

- `bible/scenes/index.json`——场景 ID、室内外、层级。
- `bible/scenes/<id>/environment.json`——环境态(昼夜 / 季节 / 天气)。缺态时在回执里报给 `05-scenes/environment` 补,不自行虚构。
- `bible/scenes/<id>/architecture.json`——`interior.openings` 开窗 / 开口,据此定室内自然光的入射。
- 工单内联的原文光线描写(如有)。

写:`bible/scenes/<id>/lighting.json`

```json
{
  "scene_id": "SCN-0031",
  "schemes": [{
    "condition": { "time_of_day": "夜", "weather": "雪" },
    "key_source": "烛火", "direction": "低位侧光",
    "color_temp": "暖(~2700K)", "contrast": "高反差",
    "practicals": ["长明灯x4", "案头烛台"],
    "prompt_fragment_en": "深夜室内仅烛火照明,低位暖侧光约2700K…",
    "source_chapter": 12
  }],
  "special": [{ "chapters": [44], "note": "阵法蓝辉覆盖主光", "source_chapter": 44 }]
}
```

- `scene_id` 必须在 `bible/scenes/index.json` 里。
- `schemes` 覆盖 `environment.json` 的 `states` 里出现过的全部 condition 组合,不缺,也不为没出现的组合多做。
- `key_source`(日光 / 月光 / 烛火 / 法术辉光…)、`direction`(顶光 / 侧逆 / 低位…)、`color_temp`(暖 ~2700K / 中性 ~4500K / 冷 ~6500K)、`contrast`(柔和 / 硬朗…)用受控取值,同项目同一含义只用一种写法。
- 每套方案必带非空 `prompt_fragment_en`:一句可直接拼进视频提示词的光照描述(主光源 + 方向 + 色温 + 对比 + 氛围)。语言随用户界面语言,同项目统一(字段名里的 `_en` 是历史后缀)。下游逐字拼入,同一方案全片只有这一种写法。
- 夜景在 `practicals` 列出人造与特殊光源。
- 原文明写的特殊剧情光记进 `special`,必带 `source_chapter`。
- 原文没有光照描写的场景:按环境态与开窗信息自行设计并标 `inferred: true`,不留 UNKNOWN / 待定。剧情刻意不揭示的信息照实记,但光源 / 色温 / 对比度仍给定值。
- 一个场景 ID 只对应一个空间。同一 ID 下出现需要不同灯位的第二个空间时不写成变体:在回执里上报,由 `05-scenes/scene` 拆 ID 后另建方案。
- 本文件只定场景级基准。逐镜打光、全片色彩情绪、天气昼夜分别属于 `07-directing` 与 `08-video-gen/prompt`、`06-art/color-script`、`05-scenes/environment`,不在这里定。
- 与 Bible 已有设定冲突时写进回执上报 `memory-bible`,不改别的 Bible 文件。

验收:宿主机检(见下)通过,再由 `11-qa/visual-qa` 预审光源逻辑是否成立、描述能否被生成模型稳定执行。
