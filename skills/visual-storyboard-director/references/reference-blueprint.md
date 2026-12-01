# 全流程标准对齐样板（Reference Blueprint：L1 极速通道 · 阶段 0 → 阶段 1）

> 本样板为**唯一端到端对齐事实源**（已纳入自动化测试 `tests/test_docs_and_registry_integrity.py` 实跑核验）：演示「Stage 0A 洁净根资产 + 空间主母板（`lint --mode plan` 0 P0）→ 过审后盯真图填 5 项几何卡（`00_geometry_fact_card.md`）→ Stage 0B 直出 `HERO-LOOKDEV`（`lint --mode ready` 0 P0）→ 第 1 幕含 `start + end` 双关键帧槽与 `speaker_id` 拆镜（`lint --mode ready` 0 P0）」。
>
> **画幅、双视图与跨龄血统说明**：
> - **画幅跟随成片**：`16:9` 横屏剧目（`cinema-16x9`）阶段 0A 人物设定图、道具参考卡与空间母板**统一采用 `16:9`**；人物设定图默认采用纯灰底「左侧高清正面脸部特写 + 右侧正面全身完整穿搭」双视图（适配 Seedance 2.5；仅回退 2.0 出现双胞胎分身时再拆独立头肩/全身）。
> - **反均码脸与跨龄 `i2i` 两步法**：写实真人禁用“鹅蛋脸/瓜子脸/清秀温和”均值词，须写清差异化骨相、生活微瑕与跨龄独家锚点；**同一角色若存在多个年龄段或跨阶段换装，严禁并发盲抽**，必须先审批通过 1 张根底图（如青年基准态），再以 `refs: [ENT-XXX-ROOT]` 图生图（`i2i`）衍生其余年龄段与阶段服化。
> - **单通道说明**：下方 `prompt` 采用网页手动通道纯净写法（`图1/图2`）；若走 CLI 自动提交，发送前统一替换为与 `--ref` 逐字一致的占位语法，**严禁在正文中混写两者**；若走 Google Flow（`gflow-cli` + Nano Banana 2.1）免费调度，则改按 `registry/models/nano-banana-2.1/recipes.md` 写英文摄影简报并附 `prompt_cn`。

---

## 第一部分：阶段 0 底座建档（`00_base_assets.md` · L1 极速通道）

### Stage 0A｜实体登记、洁净双视图根角色、道具卡与全清晰空间母板（先同步 `lint --mode plan` → 出图过审）
```markdown
<!-- ENTITY_START: ACT-LIN -->
group: actors
name: 林晚
anchors: [ENT-LIN-FACE]
tone_notes: 略低沉克制女声，语速偏缓，句尾轻收
ref_audio_path: assets/audio/ACT-LIN_ref.wav
<!-- ENTITY_END -->

<!-- ENTITY_START: SPC-TAXI -->
group: spaces
name: 夜雨出租车后座
master_asset: ENT-TAXI-MASTER
<!-- ENTITY_END -->

<!-- ENTITY_START: PRP-PHONE -->
group: props
name: 裂屏旧手机
anchor_asset: ENT-PHONE-REF
states: {S0: 亮屏显示未接来电, S1: 黑屏反扣座椅}
<!-- ENTITY_END -->

<!-- PROMPT_START: ENT-LIN-FACE -->
layer: entity
entity_group: actors
entity_id: ACT-LIN
act: 00
title: 林晚洁净双视图根角色卡（常态干发，跨集/跨龄衍生母锚）
model: seedream-5.5
aspect_ratio: 16:9
resolution: 2K
refs: []
prompt: |
  真人实拍写实电影选角定妆照质感，35mm 彩色负片细颗粒，自然偏暖亚洲真实肤色与毛孔肌理，纯中灰背景，柔和定向单侧光轻勾面部骨骼立体感，无环境色偏。16:9 横幅单人角色双视图设定图。画面左侧为30岁普通中国女性正面肩部以上高清脸部特写：微带方感下颌角的清瘦轮廓，略高颧骨，微圆杏仁眼下有极轻日常黑眼圈，细淡自然眉形，薄唇自然轻闭平直，左眉尾上方有一颗极淡小痣，自然干爽齐肩黑发带少量额前碎发，神情沉静中性；画面右侧为同一女性正面完整全身站姿，平肩普通人身材，穿洗旧深炭灰羊毛大衣内搭暗灰针织衫、深灰直筒长裤与低跟旧黑短靴，双臂自然垂放。整幅画面纯净平整，仅包含人物双视图与纯灰底色。
<!-- PROMPT_END -->

<!-- PROMPT_START: ENT-PHONE-REF -->
layer: entity
entity_group: props
entity_id: PRP-PHONE
act: 00
title: 裂屏旧手机道具卡（纯灰底 · 16:9）
model: seedream-5.5
aspect_ratio: 16:9
resolution: 2K
refs: []
prompt: |
  真人实拍写实照片质感，35mm 彩色负片细颗粒，低饱和真实材质。16:9 横幅单个核心道具纯灰底参考图，纯净无纹理的中深冷灰背景与柔和定向侧光。一部深灰边框的5.8寸旧智能手机斜置在画面中央，玻璃面板右上角有细密蛛网裂纹，金属中框边缘可见日常磨损划痕，屏幕呈低亮度冷蓝微光亮屏状态。整幅画面纯净平整，仅包含手机本体与纯灰底色。
<!-- PROMPT_END -->

<!-- PROMPT_START: ENT-TAXI-MASTER -->
layer: entity
entity_group: spaces
entity_id: SPC-TAXI
act: 00
title: 出租车后座空间母板（中国左舵 · 全清晰 16:9）
model: seedream-5.5
aspect_ratio: 16:9
resolution: 2K
refs: []
prompt: |
  真人实拍写实电影照片质感，35mm 彩色负片细颗粒，低饱和冷青暗部与暖橙雨夜路灯反光。16:9 横幅中国左舵老旧出租车后座空景，从后排左前侧约三分之二斜角望向后排座椅与右侧车门车窗，全画面从前景到车窗外雨滴皆清晰锐利可读。前景最右侧下缘带入右前副驾深灰塑料头枕与椅背边角，中景是略旧起褶的深灰仿皮后排座椅与右侧旧门板扶手，右侧车窗玻璃挂满细密雨滴并透出雨夜暗冷街道与零星暖橙路灯光点，车厢左后角与顶篷沉入深暗冷灰阴影。后排座位与车内空间此刻空置，只见车厢真实结构与日常磨损痕迹。
<!-- PROMPT_END -->
```

> **若剧目含同角色跨年龄段或跨阶段换装（Stage 0A 第 2 轮）**：须待上方根底图（如 `ENT-LIN-FACE`）获创作者 `approved` 后，再追加衍生单元并显式绑定 `refs: [ENT-LIN-FACE]`，在提示词中声明“以图1为同一人的面部骨相与独家锚点基准，自然推演至目标年龄/更换目标阶段服装”，严禁与根底图同期 `refs: []` 并发盲抽。

### 强制中转门禁｜盯 `ENT-TAXI-MASTER` 过审真图填写《空间既定几何事实卡》
```markdown
## 空间 SPC-TAXI（夜雨出租车后座）｜依据母板 ENT-TAXI-MASTER_v1（已 approved）
- 墙体与折角拓扑：中国左舵车厢，右侧车门与后排靠背呈直角相接，门内板为深灰硬塑配旧黑色手拉门把与窄金属拉手
- 门窗形制与窗格计数：右侧单扇主车窗加后侧三角小窗，窗沿底部为平直黑色胶条
- 固定大件锚点：右前副驾深灰头枕落在前景最右缘下方，安全带扣压在深灰仿皮座缝右侧
- 物理光源坐标与光比：主光为右侧车窗外射入的冷青天光与零星暖橙路灯，车厢左后角沉入自然深影
- 固定风格句与洁净基准锚：首句逐字锁死全片固定风格句；母板全清晰空置、无人物无文字水印
```

### Stage 0B｜L1 极速通道直出 `HERO-LOOKDEV`（Stage 0A 全部过审后同步并跑 `lint --mode ready`）
```markdown
<!-- PROMPT_START: HERO-LOOKDEV -->
layer: hero
act: 00
title: 全片质感定调试拍帧
model: seedream-5.5
aspect_ratio: 9:16
resolution: 2K
refs: [ENT-LIN-FACE, ENT-TAXI-MASTER]
prompt: |
  真人实拍写实电影照片质感，35mm 彩色负片细颗粒，低饱和冷青暗部与暖橙雨夜路灯反光。图1提供林晚的面部骨相与深炭灰羊毛大衣，图2提供雨夜出租车后座右侧车窗布局、旧仿皮座椅材质与冷暖光比。9:16 竖屏 50mm 眼平中近景，林晚坐居画面左三分之一，躯干微侧向右侧，三分之二侧脸低垂，双目垂落盯向膝前方向而非镜头，嘴唇轻闭蓄势，头顶与右侧车厢深暗角落留足呼吸空间。右侧车窗外雨滴折射暖橙路灯斜切发梢与侧颊，车厢后侧沉入真实深暗阴影，保留自然皮肤毛孔与被雨水微润的几缕额前碎发。
<!-- PROMPT_END -->
```

---

## 第二部分：阶段 1 分幕设计（`02_act01_storyboard.md` · `HERO-LOOKDEV` 过审后同步并跑 `lint --mode ready`）

> 提示：**先讲戏、再落词**——起草本分幕手册与生图提示词前，须先向创作者输出「导演总调度思路（轴线/焦段景别弧线/光色演进）」与「逐镜导演视听调度（机位构图、光影色彩、运镜动作、声音与剪辑切点）」，确认有画面后再展开下方正式提示词；单镜或 `start + end` 双槽合计 `est_duration_sec` 保持 `≥4.0s`，与阶段 4 视频模型最小时长下限严丝合缝；依赖 `START` 的 `END` 槽在 `START` 过审后执行 `lint --mode ready`。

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
resolution: 2K
refs: [ENT-LIN-FACE, ENT-TAXI-MASTER, ENT-PHONE-REF]
est_duration_sec: 4.0
shot_function: dialogue
speaker_id: ACT-LIN
dialogue_excerpt: 师傅，前面路口别停。
planned_camera_move: dolly-in
audio_bridge: none
cut_note: 视线垂落引出裂屏手机移焦特写
state_tags: {PRP-PHONE: S0}
motion_intent: 极缓推入近景，车窗雨滴滑过街灯光斑，林晚微垂下颌压低声线开口，视线从裂屏手机抬向后视镜方向
prompt: |
  真人实拍写实电影照片质感，35mm 彩色负片细颗粒，低饱和冷青暗部与暖橙雨夜路灯反光。图1提供林晚的面部骨相与深炭灰羊毛大衣，图2提供雨夜出租车后座空间与右侧车窗结构，图3提供裂屏旧手机外观与亮屏冷蓝微光。9:16 竖屏 50mm 眼平中近景，极右前景下缘占画宽约10%带入虚化的副驾深灰头枕边角，中景左三分之一清晰锐利落位林晚，躯干微侧向右侧、头部微低呈三分之二侧脸、双眼低垂盯向左手所握亮屏手机，双唇轻闭蓄势，画面右侧保留大块深暗车厢阴影。下方手机冷蓝屏光轻映下颌与指尖，右侧车窗外暖橙路灯斜切肩线与微湿额前碎发，车厢暗部保留自然阴影衰减与胶片质感。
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
refs: [ENT-TAXI-MASTER, ENT-PHONE-REF]
est_duration_sec: 2.5
shot_function: insert
planned_camera_move: rack-focus
audio_bridge: none
cut_note: 前景手机焦点移至窗外人影，衔接下一槽尾帧
state_tags: {PRP-PHONE: S0}
motion_intent: 焦点从前景锐利裂屏手机平滑移至后景雨夜车窗外打黑伞的人影
prompt: |
  真人实拍写实电影照片质感，35mm 彩色负片细颗粒，低饱和冷青暗部与暖橙雨夜路灯反光。图1提供雨夜出租车右侧车窗结构、挂满雨滴的玻璃与车厢暗冷光比，图2提供裂屏旧手机形态与亮屏微光。9:16 竖屏 85mm 极浅景深局部特写，主体落在画面中上部、下方留出暗色座面留白：前景女性左手稳握裂屏亮屏旧手机处于唯一锐利焦平面，微弱冷蓝屏光映亮指尖与袖口暗纹；后景挂满雨滴的右侧车窗外，路灯旁撑黑伞站立的男性背影彻底退入柔和散景暗影与暖橙光斑。画面保留细微 35mm 胶��颗粒与自然光影衰减。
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
est_duration_sec: 1.5
shot_function: insert
planned_camera_move: rack-focus
audio_bridge: l-cut
cut_note: 揭示窗外人影轮廓后以声桥切回林晚抬头反应
state_tags: {PRP-PHONE: S0}
motion_intent: 保持机位与手握手机位置完全静止，焦平面切换至窗外撑黑伞男性背影清晰呈现
prompt: |
  真人实拍写实电影照片质感，35mm 彩色负片细颗粒，低饱和冷青暗部与暖橙雨夜路灯反光。对图1进行单轮焦点切换：严格保持图1的机位、构图、左手握手机位置、车窗雨滴排布与整体光影完全不变，仅将焦平面从前景手机平滑移至后景车窗玻璃外的雨夜路灯旁——前景握着手机的手与手机边缘退为极度虚化的暗冷前景遮挡，后景窗外撑黑伞站立的男性深色风衣背影与伞沿轮廓变得清晰锐利可辨。整体画面保留真实暗部衰减与 35mm 胶片细颗粒。
<!-- PROMPT_END -->
```
