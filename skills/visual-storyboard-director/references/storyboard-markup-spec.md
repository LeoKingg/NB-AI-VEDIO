# 分幕手册与资产文档机器可解析规范（`studio.py sync` 契约）

`studio.py sync <slug> --file <markdown>` 自动解析以下 3 类 HTML 注释块，**增量同步**进 `manifest.json`（保留已有 `versions`、`aux_inputs` 与历史血统；修改已过审上游 `entity`/`hero` 时自动将其直系下游标 `dirty: true` 并重置待复审；支持按幕滚动追加 `02_act01_storyboard.md`、`02_act02_storyboard.md` 而不影响已过审集数）。完整端到端样板见唯一事实源 [`reference-blueprint.md`](reference-blueprint.md)。

---

## 1. 实体登记块字段表（`ENTITY_START: <ID>` … `ENTITY_END` 注释块）

| 字段 | 适用组别 | 必填 | 说明与规范 |
| :--- | :--- | :-: | :--- |
| `group` | 全部 | 是 | `actors` / `spaces` / `props` |
| `name` | 全部 | 是 | 中文显示名 |
| `anchors` | `actors` | 推荐 | 角色洁净双视图根锚及衍生单元 ID 列表（如 `[ENT-LIN-FACE]`；先锁常态洁净根底图，跨龄/换装以根底图作 `refs` 跑 `i2i` 衍生，不焊死单集雨湿/伤痕） |
| `tone_notes` | `actors` | 推荐 | 固定声线文字特征（音色/语速/停顿），供阶段 4 继承 |
| `ref_audio_path` | `actors` | 可选 | 角色 3–5s 标准干声相对路径，统一归档在 `assets/audio/`（如 `assets/audio/ACT-LIN_ref.wav`） |
| `master_asset` | `spaces` | 推荐 | 空间 16:9 3/4 全清晰主母板单元 ID（如 `ENT-TAXI-MASTER`） |
| `angle_plates` | `spaces` | 可选 | 仅确实需要反打切片时登记的衍生视角切片单元 ID 列表 |
| `anchor_asset` | `props` | 推荐 | 核心道具纯灰底参考单元 ID（如 `ENT-PHONE-REF`） |
| `states` | `props` | 推荐 | 道具状态映射 `{S0: 起始态, S1: 变化态}`，供镜头 `state_tags` 硬校验 |

---

## 2. 视觉弧线块（`VISUAL_ARC_START: 01` … `VISUAL_ARC_END` 注释块）
置于 `02_actXX_storyboard.md` 顶部，3–4 行列表描述本幕「起势 → 升温 → 爆点 → 余韵/悬念卡点」的景别、焦段、光比与运镜梯度。

---

## 3. 提示词与镜头单元块字段表（`PROMPT_START: <UNIT_ID>` … `PROMPT_END` 注释块）

| 字段 | 适用层 | 必填 | 合法值 / 格式说明 |
| :--- | :--- | :-: | :--- |
| `layer` | 全部 | 是 | `entity`（阶段 0 底座）/ `hero`（`HERO-LOOKDEV` 定调帧）/ `shot`（正片分镜关键帧） |
| `entity_group` | `entity` | **是** | `actors` / `spaces` / `props`（**漏写会导致空间底图禁虚化钩子与实体自动关联静默失效**） |
| `entity_id` | `entity` | **是** | 对应 `ENTITY_START` 登记的实体 ID（如 `ACT-LIN`、`SPC-TAXI`、`PRP-PHONE`） |
| `act` | 全部 | 是 | 底座与 `HERO-LOOKDEV` 写 `00`；分幕按集写 `01`、`02`…（支持 `--act 01` 独立解锁） |
| `shot_id` / `shot_order` | `shot` | 是 | 同镜头多关键帧共享 `shot_id`（如 `ACT01-S02`）与 `shot_order`（整数） |
| `keyframe_slot` | `shot` | 是 | `start`（默认）/ `mid` / `end`（双槽镜头供阶段 4 `--first-frame` + `--last-frame` 消费） |
| `title` / `model` / `aspect_ratio` / `resolution` | 全部 | 是 | 标题、已激活生图模型 ID、画幅（`16:9` 剧目阶段 0A 人物/道具/空间统一 `16:9`）、分辨率（Google Flow `gflow` 1K 出图挑定后升 2K） |
| `refs` | 全部 | 是 | 必须绑定具体**资产单元 ID**（如 `[ENT-LIN-FACE, ENT-TAXI-MASTER]`），**严禁填抽象实体 ID（如 `ACT-LIN`）或未建单元的悬空名**；同角色跨龄/跨阶段换装须分两轮先过根底图（`refs: []`），再以 `refs: [ENT-XXX-ROOT]` 同步并跑 `i2i` 衍生 |
| `est_duration_sec` | `shot` | 推荐 | 预估时长（秒）；单镜或双槽合计宜 `≥4.0` 以对齐 Seedance 时长下限 |
| `shot_function` | `shot` | 推荐 | `establishing` / `dialogue` / `reaction` / `insert` / `atmosphere` |
| `speaker_id` | `shot` | 有对白必填 | 说话人演员 ID（须已在 `entities.actors` 登记，如 `ACT-LIN`），供阶段 4 绑定对应声线与干声 |
| `dialogue_excerpt` | `shot` | 可选 | 本镜精炼台词原文 |
| `planned_camera_move` | `shot` | 推荐 | `locked` / `dolly-in` / `dolly-out` / `pan` / `track` / `follow` / `crane` / `arc` / `handheld` / `rack-focus` |
| `audio_bridge` | `shot` | 推荐 | `none` / `j-cut` / `l-cut`（`parser.py` 保留 `"none"` 为字面字符串） |
| `cut_note` / `motion_intent` | `shot` | 推荐 | 剪辑衔接意图 / 动态演进描述（供阶段 4 专家 2 继承） |
| `state_tags` | `shot` | 按需 | 道具当前终态校验 `{PRP-PHONE: S0}`（键与值均须已在 `entities.props` 登记；若前面镜头已改状态，后续无事件跳变或复位将被 `lint` 报 P0 拦截） |
| `state_transitions` | `shot` | 可选 | 道具本镜变更事件 `{PRP-PHONE: "S0->S1 \| A递给B并松手"}`（支持 `->` 或 `→`，值内勿用英文逗号；老剧目不填 100% 向后兼容） |
| `ref_excludes` | `hero` / `shot` | 可选 | 声明绑定参考**不继承项** `{ENT-LIN-FACE: "不继承定妆照背景与旧手持物"}`（道具状态变化后引用含旧道具的演员卡时建议填写或在正文写明排除） |
| `prompt` | 全部 | 是 | 多行 `prompt: \|`；单通道纯净写法（网页写 `图1/图2`，CLI 写占位符，绝不混写；严禁写入 UI 安全区/字幕区/否定尾缀） |
| `prompt_cn` | 英文模型 | 英文必填 | 多行 `prompt_cn: \|`；**纯中文提示词直接省略本字段，严禁在块内放占位说明文字** |

---

## 4. 最小合法骨架（纯中文省略 `prompt_cn`；英文模型示例如下）

```markdown
<!-- PROMPT_START: ACT01-S01-START -->
layer: shot
act: 01
shot_id: ACT01-S01
shot_order: 1
keyframe_slot: start
title: 示例镜头（首帧）
model: nano-banana-2.1
aspect_ratio: 9:16
resolution: 2K
refs: [ENT-LIN-FACE, ENT-TAXI-MASTER]
est_duration_sec: 4.0
shot_function: dialogue
speaker_id: ACT-LIN
dialogue_excerpt: 师傅，前面路口别停。
planned_camera_move: dolly-in
audio_bridge: none
cut_note: 视线垂落引出手机特写
motion_intent: 极缓推入中近景，车窗雨滴滑过光斑，林晚压低声线开口
prompt: |
  Live-action realistic film still, 35mm color negative fine grain, muted cool-cyan shadows with warm sodium streetlamp highlights. Image 1 supplies Lin Wan's facial structure and dark charcoal wool coat; Image 2 supplies the rainy taxi rear cabin and lighting ratio. 9:16 vertical 50mm eye-level medium close-up, Lin Wan seated in the left third with dark negative space on the right, torso angled right, two-thirds profile looking down toward her phone, lips softly closed in anticipation.
prompt_cn: |
  真人实拍写实电影照片质感，35mm 彩色负片细颗粒，低饱和冷青暗部与暖黄路灯高光。图1提供林晚的面部骨相与深炭灰羊毛大衣，图2提供雨夜出租车后座空间与光比。9:16 竖屏 50mm 眼平中近景，林晚坐居画面左三分之一、右侧留出深暗空间，躯干微侧向右，三分之二侧脸低垂看手中手机，双唇轻闭蓄势。
<!-- PROMPT_END -->
```
