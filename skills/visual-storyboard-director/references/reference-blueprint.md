# 全流程标准对齐样板（Reference Blueprint：阶段 0 → 阶段 1）

> 本样板演示如何从零建出**实体底座 → 视角切片 → `HERO-LOOKDEV` 定调帧 → 第 1 幕 Visual Arc → 含 `start + end` 双关键帧槽与 `J/L-Cut` 预埋的规范分幕文档**，确保 `studio.py sync` 与 `studio.py lint` 一次通过。

---

## 第一部分：阶段 0 底座建档（`00_base_assets.md`）

```markdown
<!-- ENTITY_START: ACT-LIN -->
group: actors
name: 林晚
anchors: [ENT-LIN-FACE]
tone_notes: 略低沉克制女声，语速偏缓，句尾轻收
<!-- ENTITY_END -->

<!-- ENTITY_START: SPC-TAXI -->
group: spaces
name: 夜雨出租车后座
master_asset: ENT-TAXI-MASTER
angle_plates: [ENT-TAXI-SIDE-WIN]
<!-- ENTITY_END -->

<!-- ENTITY_START: PRP-PHONE -->
group: props
name: 裂屏旧手机
anchor_asset: ENT-PHONE-REF
states: {S0: 亮屏泛冷蓝微光, S1: 黑屏反扣座椅}
<!-- ENTITY_END -->

<!-- PROMPT_START: ENT-LIN-FACE -->
layer: entity
entity_group: actors
entity_id: ACT-LIN
act: 00
title: 林晚角色设定卡
model: seedream-5.5
aspect_ratio: 3:4
resolution: 2K
refs: []
prompt: |
当代中国现实主义电影单人角色设定卡。纯净无纹理的中深冷灰背景，一束约30度定向暖侧光从右侧斜照人物，左半侧过渡进冷灰阴影。30岁中国女性坐在画面中央偏前，微湿碎发贴额，穿深炭灰羊毛大衣内搭暗灰针织衫，双唇轻闭平直，神情冷静防备，保留真实皮肤毛孔、眼纹与哑光胶片颗粒。画内无文字与分隔线。
<!-- PROMPT_END -->

<!-- PROMPT_START: ENT-TAXI-MASTER -->
layer: entity
entity_group: spaces
entity_id: SPC-TAXI
act: 00
title: 出租车后座空间母板
model: seedream-5.5
aspect_ratio: 9:16
resolution: 2K
refs: []
prompt: |
写实当代电影室内空间空景建立镜头，9:16 竖屏 35mm 平视广角。深夜暴雨中的老旧出租车内部空景，前景虚化露出前排副驾深色头枕边缘，中景是深灰旧皮质后排座椅，右侧后排车窗玻璃挂满雨滴并折射出窗外冷青与微弱暖橙路灯光斑。车厢顶篷与角落沉入深暗冷灰阴影，保留 35mm 胶片颗粒。空景无人，无文字水印。
<!-- PROMPT_END -->

<!-- PROMPT_START: ENT-TAXI-SIDE-WIN -->
layer: entity
entity_group: spaces
entity_id: SPC-TAXI
act: 00
title: 出租车侧窗局部视角切片
model: seedream-5.5
aspect_ratio: 9:16
resolution: 2K
refs: [ENT-TAXI-MASTER]
prompt: |
基于图1的出租车空间材质、旧深灰皮质座椅与雨夜车窗光比，切换机位至后座侧窗 85mm 局部视角空景：右侧是挂满雨滴的暗冷车窗与街灯散景，左侧为虚化的座椅靠背与暗部顶篷阴影。严格保持图1的旧车厢材质与光影色温不变，不扩大车厢空间，空景无人，无文字水印。
<!-- PROMPT_END -->

<!-- PROMPT_START: HERO-LOOKDEV -->
layer: hero
act: 00
title: 全片质感定调试拍帧
model: seedream-5.5
aspect_ratio: 9:16
resolution: 2K
refs: [ENT-LIN-FACE, ENT-TAXI-MASTER]
prompt: |
图1提供林晚的面部骨相与深炭灰羊毛大衣，图2提供雨夜出租车后座空间布局与暗冷光比。9:16 竖屏 50mm 眼平中近景，林晚坐居画面左三分之一，躯干侧向右侧、低垂视线落在膝上，嘴唇轻闭蓄势，右侧留出抖音安全区暗部空间。车窗外雨滴折射暖黄路灯斜切照亮发梢与侧颊，车厢内部沉入真实深影，保留皮肤毛孔与 35mm 胶片颗粒，无文字水印。
<!-- PROMPT_END -->
```

---

## 第二部分：阶段 1 分幕设计（`02_act01_storyboard.md` 片段示范）

```markdown
<!-- VISUAL_ARC_START: 01 -->
- 起势 (S01)：50mm 虚-实-虚中近景 + 极缓推，冷青车厢与手机冷光建境
- 升温 (S02)：85mm 前景裂屏手机 → 窗外模糊人影动态移焦（开 start+end 双槽）
- 爆点与余韵 (S03)：85mm 抬头盯后视镜反应特写，L-Cut 呼吸静默收尾
<!-- VISUAL_ARC_END -->

<!-- PROMPT_START: ACT01-S01-START -->
layer: shot
act: 01
shot_id: ACT01-S01
shot_order: 1
keyframe_slot: start
title: 后座低头看手机
model: seedream-5.5
aspect_ratio: 9:16
resolution: 2K
refs: [ENT-LIN-FACE, ENT-TAXI-MASTER]
est_duration_sec: 3.5
shot_function: dialogue
planned_camera_move: dolly-in
audio_bridge: j-cut
cut_note: 视线向下引出手机移焦镜
dialogue_excerpt: 师傅，前面路口别停。
state_tags: {PRP-PHONE: S0}
motion_intent: 极缓推入近景，车窗雨滴滑过街灯光斑，林晚微垂下颌压低声线开口
prompt: |
图1提供林晚面部骨相与深炭灰大衣，图2提供出租车后座暗冷光比与湿润车窗。9:16 竖屏 50mm 中近景，虚-实-虚三明治构图：极右前景带入虚化前排头枕边角，林晚落位画面左三分之一（避开右侧互动栏），低头盯膝前微亮手机，嘴唇轻闭蓄势。下方屏幕泛冷蓝光轻映下颌，窗外暖灯斜照肩线，暗部保留真实阴影与胶片颗粒，无文字水印。
<!-- PROMPT_END -->

<!-- PROMPT_START: ACT01-S02-START -->
layer: shot
act: 01
shot_id: ACT01-S02
shot_order: 2
keyframe_slot: start
title: 裂屏手机移焦（前景焦平面）
model: seedream-5.5
aspect_ratio: 9:16
resolution: 2K
refs: [ENT-TAXI-SIDE-WIN]
est_duration_sec: 2.5
shot_function: insert
planned_camera_move: rack-focus
audio_bridge: none
cut_note: 前景手机焦点移至窗外模糊人影后切林晚抬头
state_tags: {PRP-PHONE: S0}
motion_intent: 焦点从前景锐利裂屏平滑移至后景雨夜车窗外伞下人影
prompt: |
图1提供雨夜车厢侧窗色调与雨水散景。9:16 竖屏 85mm 浅景深局部特写（落位于画面中上部，避开底部28%字幕区）：前虚后更虚的阶梯焦点，前景女性左手稳握裂屏黑底手机处于锐利焦平面，微弱冷蓝屏光映亮指尖；后景雨滴玻璃外路灯旁隐约一个打黑伞的人影完全虚化成模糊暗影与光斑，保留 35mm 颗粒，无文字水印。
<!-- PROMPT_END -->

<!-- PROMPT_START: ACT01-S02-END -->
layer: shot
act: 01
shot_id: ACT01-S02
shot_order: 2
keyframe_slot: end
title: 裂屏手机移焦（后景焦平面）
model: seedream-5.5
aspect_ratio: 9:16
resolution: 2K
refs: [ACT01-S02-START]
est_duration_sec: 1.0
shot_function: insert
planned_camera_move: rack-focus
audio_bridge: l-cut
cut_note: 揭示窗外人影后切林晚反应
state_tags: {PRP-PHONE: S0}
prompt: |
对图1进行单轮焦点切换：严格保持图1的机位、构图、手握手机位置、车窗雨滴与光影完全不变，仅将焦平面从前景手机移至后景车窗玻璃外的雨夜街灯旁——使前景握手机的手与手机变为极度虚化的暗冷前景遮挡，而窗外打黑伞站立的模糊男性背影轮廓变为清晰可辨。无文字与水印。
<!-- PROMPT_END -->
```
