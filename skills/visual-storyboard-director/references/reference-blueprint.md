# 全流程标准对齐样板（Reference Blueprint：L1 极速通道 · 阶段 0 → 阶段 1）

> 本样板为**唯一端到端对齐事实源**（已纳入自动化测试 `tests/test_docs_and_registry_integrity.py` 实跑核验）：演示「Stage 0A 洁净单人根角色 + A 级空间主母板（`lint --mode plan` 0 P0）→ 过审后填唯一精简版三分区几何卡（`00_geometry_fact_card.md`）→ Stage 0B 合成真 `HERO-LOOKDEV`（`lint --mode ready` 0 P0）→ 第 1 幕含 `start + end` 双关键帧槽（尾帧原位编辑豁免画风重画词）与 `speaker_id` 拆镜」。
>
> **新口径说明（G2-03 / G2-04 / G3-04）**：
> - **默认独立单人定妆照 + 原生 1K 挑片**：A 级角色默认采用纯灰底独立干净单人半身/正脸定妆照（一套底座通吃 Nano Banana 2.1 与 Seedance 2.0/2.5；16:9 左右双视图降为仅特定需求��选）；所有阶段 0/1 选片默认用原生 `1K`，定稿过审后按预算轨仅对选中图单独升 `2K`。
> - **反均码脸与跨龄 `i2i` 两步法**：写实角色卡纯哑光中灰底配柔和定向单侧光，漫剧角色卡配均匀结构光；同角色跨龄或阶段换装须先过根底图，再以 `refs: [ENT-XXX-ROOT]` 跑 `i2i` 衍生。
> - **参考图占位统一**：样板正文使用纯净单通道写法，走 CLI 自动执行时由执行器按目标模型自动转译，严禁在正文中混写通道语法或写入百分比、否定词、`casting sheet` 等毒词。

---

## 第一部分：阶段 0 底座建档（`00_base_assets.md` · L1 极速通道）

### Stage 0A｜A 级实体登记、独立单人根角色、道具卡与精简空间母板（先同步 `lint --mode plan` → 出图过审）
```markdown
<!-- ENTITY_START: ACT-LIN -->
group: actors
name: 林晚
asset_tier: A
anchors: [ENT-LIN-FACE]
tone_notes: 略低沉克制女声，语速偏缓，句尾轻收
ref_audio_path: assets/audio/ACT-LIN_ref.wav
<!-- ENTITY_END -->

<!-- ENTITY_START: SPC-TAXI -->
group: spaces
name: 夜雨出租车后座
asset_tier: A
master_asset: ENT-TAXI-MASTER
<!-- ENTITY_END -->

<!-- ENTITY_START: PRP-PHONE -->
group: props
name: 裂屏旧手机
asset_tier: A
anchor_asset: ENT-PHONE-REF
states: {S0: 亮屏显示未接来电, S1: 黑屏反扣座椅}
<!-- ENTITY_END -->

<!-- PROMPT_START: ENT-LIN-FACE -->
layer: entity
entity_group: actors
entity_id: ACT-LIN
act: 00
title: 林晚洁净单人定妆根角色卡（常态干发，跨集/跨龄衍生母锚）
model: seedream-5.5
aspect_ratio: 9:16
resolution: 1K
refs: []
prompt: |
  真人实拍写实电影照片质感，35mm 彩色负片细颗粒，自然偏暖亚洲真实肤色与毛孔肌理，纯哑光中灰背景，柔和定向单侧光轻勾面部骨骼立体感。9:16 竖幅单人正面半身定妆照：30岁普通中国女性正对镜头居中站立，微带方感下颌角的清瘦轮廓，略高颧骨，微圆杏仁眼下有极轻日常黑眼圈，细淡自然眉形，薄唇自然轻闭平直，左眉尾上方有一颗极淡小痣，自然干爽齐肩黑发带少量额前碎发，神情沉静中性，穿洗旧深炭灰羊毛大衣内搭暗灰针织衫。画面纯净平整，仅包含人物主体与纯灰底色。
<!-- PROMPT_END -->

<!-- PROMPT_START: ENT-PHONE-REF -->
layer: entity
entity_group: props
entity_id: PRP-PHONE
act: 00
title: 裂屏旧手机道具卡（纯灰底 · 1K）
model: seedream-5.5
aspect_ratio: 16:9
resolution: 1K
refs: []
prompt: |
  真人实拍写实照片质感，35mm 彩色负片细颗粒，低饱和真实材质。16:9 横幅单个核心道具纯灰底参考图，纯净无纹理的中深冷灰背景与柔和定向侧光。一部深���边框的5.8寸旧智能手机斜置在画面中央，玻璃面板右上角有细密蛛网裂纹，金属中框边缘可见日常磨损划痕，屏幕呈低亮度冷蓝微光亮屏状态。画面纯净平整，仅包含手机本体与纯灰底色。
<!-- PROMPT_END -->

<!-- PROMPT_START: ENT-TAXI-MASTER -->
layer: entity
entity_group: spaces
entity_id: SPC-TAXI
act: 00
title: 出租车后座空间母板（中国左舵 · 全清晰 1K）
model: seedream-5.5
aspect_ratio: 16:9
resolution: 1K
refs: []
prompt: |
  真人实拍写实电影照片质感，35mm 彩色负片细颗粒，低饱和冷青暗部与暖橙雨夜路灯反光。16:9 横幅中国左舵老旧出租车后座空景，机位位于后排左前侧平视望向后排座椅与右侧车门车窗，全画面从前景座椅到车窗外雨滴皆清晰锐利可读。前景最右侧下缘带入右前副驾深灰头枕边角，中景是略旧起褶的深灰仿皮后排座椅与右侧门板扶手，右侧车窗玻璃挂满细密雨滴并透出暗冷街道与零星暖橙路灯光点，车厢左后角沉入深暗冷灰阴影。车内后排空置，呈现真实日常磨损肌理。
<!-- PROMPT_END -->
```

> **跨龄或阶段换装衍生（Stage 0A 第 2 轮）**：待 `ENT-LIN-FACE` 获 `approved` 后，再追加衍生单元并绑定 `refs: [ENT-LIN-FACE]`，严禁与根底图同期 `refs: []` 并发盲抽。

### 唯一精简版几何事实卡｜仅 A 级主舞台过审后填写（`00_geometry_fact_card.md`）
```markdown
## 空间 SPC-TAXI（夜雨出租车后座）｜母板 ENT-TAXI-MASTER_v1（已 approved）
- **2D 俯视平面图**：已确认（左舵驾驶位在前左，右侧主窗+三角小窗在右，后排坐席贯穿左右）
- **1. 静态建筑与大件**：右侧车门与后排靠背呈直角相接，深灰硬塑门板配窄拉手；右侧单扇主车窗加后侧三角小窗；主光为右侧窗外冷青天光与零星暖橙路灯，左后角沉入自然深影
- **2. 四角边缘防缩放地标**：右下角副驾深灰头枕边角、右侧门板扶手、窗沿黑色胶条、座缝安全带扣（原位编辑 Keep-List 必点名）
- **3. 动态时间锚点**：车窗雨势与窗外路灯光斑位置（仅锁窗口结构，跨时段逐镜按场次写明目标光色）
```

### Stage 0B｜用已过审 A 级底座合成真 `HERO-LOOKDEV`（`lint --mode ready` 0 P0）
```markdown
<!-- PROMPT_START: HERO-LOOKDEV -->
layer: hero
act: 00
title: 全片质感定调试拍帧
model: seedream-5.5
aspect_ratio: 9:16
resolution: 1K
refs: [ENT-LIN-FACE, ENT-TAXI-MASTER]
prompt: |
  真人实拍写实电影照片质感，35mm 彩色负片细颗粒，低饱和冷青暗部与暖橙雨夜路灯反光。图1提供林晚的面部骨相与深炭灰羊毛大衣，图2提供雨夜出租车后座右��车窗布局、旧仿皮座椅材质与冷暖光比。9:16 竖屏 50mm 眼平中近景，林晚坐居画面左三分之一，躯干微侧向右侧，三分之二侧脸低垂，双目垂落盯向膝前方向而非镜头，嘴唇自然轻闭，头顶与右侧车厢深暗角落留足呼吸空间。右侧车窗外雨滴折射暖橙路灯斜切发梢与侧颊，车厢后侧沉入真实深暗阴影，保留自然皮肤毛孔与被雨水微润的几缕额前碎发。
<!-- PROMPT_END -->
```

---

## 第二部分：阶段 1 分幕设计（`02_act01_storyboard.md` · `HERO-LOOKDEV` 过审后同步并跑 `lint --mode ready`）

> 提示：**先出一页式大白话视觉节拍表确认，再落提示词**；同组连拍镜标 `pack_group` 按整组合计 `≥4.0s`；依赖 `START` 的 `END` 槽在 `START` 过审后执行 `lint --mode ready`，且**同机位原位编辑尾帧禁止首句堆砌画风重画词**。

```markdown
<!-- VISUAL_ARC_START: 01 -->
- 起势 (S01)：50mm 前中后三层景深中近景 + 极缓推，冷青车厢与手机冷光建境
- 升温 (S02)：85mm 前景裂屏手机 → 窗外伞下人影动态移焦（开 start + end 双关键帧槽，合计 4.0s）
- 余韵 / 悬念卡点 (S03)：85mm 抬头盯后视镜反应特写，L-Cut 声景收束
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
resolution: 1K
refs: [ENT-LIN-FACE, ENT-TAXI-MASTER, ENT-PHONE-REF]
est_duration_sec: 4.0
shot_tier: hero
shot_function: dialogue
speaker_id: ACT-LIN
mouth_visible: true
dialogue_excerpt: 师傅，前面路口别停。
planned_camera_move: dolly-in
audio_bridge: none
cut_note: 视线垂落引出裂屏手机移焦特写
state_tags: {PRP-PHONE: S0}
motion_intent: 极缓推入近景，车窗雨滴滑过街灯光斑，林晚微垂下颌压低声线开口，视线从裂屏手机抬向后视镜方向
prompt: |
  真人实拍写实电影照片质感，35mm 彩色负片细颗粒，低饱和冷青暗部与暖橙雨夜路灯反光。图1提供林晚的面部骨相与深炭灰羊毛大衣，图2提供雨夜出租车后座空间与右侧车窗结构，图3提供裂屏旧手机外观与亮屏冷蓝微光。9:16 竖屏 50mm 眼平中近景，极右前景下缘带入一小角虚化的副驾深灰头枕边角，中景左三分之一清晰锐利落位林晚，躯干微侧向右侧、头部微低呈三分之二侧脸、双眼低垂盯向左手所握亮屏手机，嘴唇自然轻闭，画面右侧保留大块深暗车厢阴影。下方手机冷蓝屏光轻映下颌与指尖，右侧车窗外暖橙路灯斜切肩线与微湿额前碎发，车厢暗部保留自然阴影衰减。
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
resolution: 1K
refs: [ENT-TAXI-MASTER, ENT-PHONE-REF]
est_duration_sec: 2.5
shot_function: insert
planned_camera_move: rack-focus
audio_bridge: none
cut_note: 前景手机焦点移至窗外人影，衔接下一槽尾帧
state_tags: {PRP-PHONE: S0}
motion_intent: 焦点从前景锐利裂屏手机平滑移至后景雨夜车窗外打黑伞的人影（需首尾帧成对锁定移焦起止）
prompt: |
  真人实拍写实电影照片质感，35mm 彩色负片细颗粒，低饱和冷青暗部与暖橙雨夜路灯反光。图1提供雨夜出租车右侧车窗结构、挂满雨滴的玻璃与车厢暗冷光比，图2提供裂屏旧手机形态与亮屏微光。9:16 竖屏 85mm 浅景深局部特写，主体落在画面中上部、下方留出暗色座面留白：前景女性左手稳握裂屏亮屏旧手机处于唯一锐利焦平面，微弱冷蓝屏光映亮指尖与袖口暗纹；后景挂满雨滴的右侧车窗外，路灯旁撑黑伞站立的男性背影彻底退入柔和散景暗影与暖橙光斑。
<!-- PROMPT_END -->

<!-- PROMPT_START: ACT01-S02-END -->
layer: shot
act: 01
shot_id: ACT01-S02
shot_order: 2
keyframe_slot: end
in_place_edit: true
title: 裂屏手机移焦（后景焦平面）
model: seedream-5.5
aspect_ratio: 9:16
resolution: 1K
refs: [ACT01-S02-START]
est_duration_sec: 1.5
shot_function: insert
planned_camera_move: rack-focus
audio_bridge: l-cut
cut_note: 揭示窗外人影轮廓后以声桥切回林晚抬头反应
state_tags: {PRP-PHONE: S0}
motion_intent: 保持机位与手握手机位置完全静止，焦平面切换至窗外撑黑伞男性背影清晰呈现
prompt: |
  对图1进行同机位单轮焦点切换：严格保持图1的机位、构图、左手握手机位置、车窗雨滴排布、窗沿胶条与整体光影完全不变，仅将焦平面从前景手机平滑移至后景车窗玻璃外的雨夜路灯旁——前景握着手机的手与手机边缘退为极度虚化的暗冷前景遮挡，后景窗外撑黑伞站立的男性深色风衣背影与伞沿轮廓变得清晰锐利可辨。
<!-- PROMPT_END -->
```
