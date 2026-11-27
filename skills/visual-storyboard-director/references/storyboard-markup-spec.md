# 分幕手册与资产文档机器可解析规范（`studio.py sync` 契约）

`studio.py sync <slug> --file <markdown>` 自动解析以下 3 类 HTML 注释块，**增量同步**进 `manifest.json`（无损保留已有 `versions`、`approved_version`、`aux_inputs` 与 `submit_id`）。

---

## 1. 实体登记块（阶段 0 `00_base_assets.md`）
支持 `actors`、`spaces`、`props` 三类实体，登记后可供镜头 `refs` 与 `state_tags` 校验：

```markdown
<!-- ENTITY_START: ACT-LIN -->
group: actors
name: 林晚
anchors: [ENT-LIN-FACE, ENT-LIN-FULL]
tone_notes: 偏低沉克制女声，语速略缓，句尾轻收
<!-- ENTITY_END -->

<!-- ENTITY_START: SPC-TAXI -->
group: spaces
name: 夜雨出租车后座
master_asset: ENT-TAXI-MASTER
angle_plates: [ENT-TAXI-SIDE-WIN, ENT-TAXI-MIRROR]
<!-- ENTITY_END -->

<!-- ENTITY_START: PRP-PHONE -->
group: props
name: 裂屏旧手机
anchor_asset: ENT-PHONE-REF
states: {S0: 亮屏显示未接来电, S1: 黑屏反扣在后排座椅上}
<!-- ENTITY_END -->
```

---

## 2. 全幕视觉弧线块（阶段 1 `02_actXX_storyboard.md` 顶部）
每幕 3–4 行，自动显示在暗房看板「故事板联排」顶部：

```markdown
<!-- VISUAL_ARC_START: 01 -->
- 起势 (S01-S02)：35mm 中景压暗建境 / 固定机位 / 窗外冷青湿光
- 升温 (S03-S04)：收紧至 50-85mm 近景与反应镜 / 缓推+微弱手持 / 手机冷光反打
- 爆点与余韵 (S05-S06)：前景移焦揭示 → 缓拉留白 / L-Cut 呼吸收尾
<!-- VISUAL_ARC_END -->
```

---

## 3. 提示词与镜头单元块（阶段 0 底座 / Hero / 阶段 1 镜头）
- `layer` 可选：`entity`（底座资产）、`hero`（全片定调帧 `HERO-LOOKDEV`）、`shot`（分镜关键帧）；
- 多关键帧镜头（如移焦/大后撤/大摇镜/递物接触）：共享同一个 `shot_id` 与 `shot_order`，通过 `keyframe_slot: start` 与 `keyframe_slot: end` 区分；
- `prompt: |` 与 `prompt_cn: |` 多行正文支持自由书写英文结构句（如 `Subject: ...`、`Lighting: ...`），解析器仅在遇到已知协议字段键时切换字段，绝不会截断正文；
- 若使用英文模型（如 `nano-banana-2.1`）或英文提示词，**必须**填写 `prompt_cn: |` 提供忠实中文对照。

```markdown
<!-- PROMPT_START: ACT01-S01-START -->
layer: shot
act: 01
shot_id: ACT01-S01
shot_order: 1
keyframe_slot: start
title: 后座雨夜惊觉（首帧）
model: seedream-5.5
aspect_ratio: 9:16
resolution: 2K
refs: [ENT-LIN-FACE, ENT-TAXI-SIDE-WIN]
est_duration_sec: 4.0
shot_function: dialogue
planned_camera_move: dolly-in
audio_bridge: j-cut
cut_note: 眼神切入后视镜反应
dialogue_excerpt: 师傅，前面路口别停。
state_tags: {PRP-PHONE: S0}
motion_intent: 极缓推入近景，车窗雨滴滑过霓虹光斑，林晚眼神从裂屏手机抬向后视镜
prompt: |
图1提供林晚的面部骨相与深灰羊毛大衣，图2提供雨夜出租车后座的暗冷空间与车窗霓虹光比。9:16 竖屏 50mm 眼平中近景，林晚坐在画面左三分之一、右侧留出视线空间，躯干微侧向右，三分之二侧脸低垂看手中微亮冷白屏幕，嘴唇轻闭蓄势。屏幕冷蓝微光轻映下颌与指尖，车窗外掠过的暖黄路灯斜切发梢与肩线，车厢暗部沉入真实冷灰阴影，保留真实皮肤肌理、微湿碎发与细微胶片颗粒。画面无多余文字与水印。
prompt_cn: |
（纯中文提示词可省略本块；英文提示词必填完整忠实中文对照）
<!-- PROMPT_END -->
```
