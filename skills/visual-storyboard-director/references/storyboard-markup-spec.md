# 分幕手册与资产文档机器可解析规范（`studio.py sync` 契约）

`studio.py sync <slug> --file <markdown>` 自动解析以下 3 类 HTML 注释块，**增量同步**进 `manifest.json`（保留已有 `versions`、`aux_inputs` 与历史血统；修改已过审上游时自动**全层递归标脏**下游衍生卡、分镜与尾帧；支持按幕清理本幕已移除的未过审废弃镜）。完整端到端样板见唯一事实源 [`reference-blueprint.md`](reference-blueprint.md)。

---

## 1. 实体登记块字段表（`ENTITY_START: <ID>` … `ENTITY_END` 注释块）

> **A/B 资产分级**：仅 **A 级强连戏核心资产**（主角、主舞台、关键状态道具）需要登记 `ENTITY_START` 并建底座；**B 级一次性氛围空间、过场群演与普通日常道具**免建档，直接在分镜提示词中克制描写即可。

| 字段 | 适用组别 | 必填 | 说明与规范 |
| :--- | :--- | :-: | :--- |
| `group` | 全部 | 是 | `actors` / `spaces` / `props` |
| `name` | 全部 | 是 | 中文显示名 |
| `asset_tier` | 全部 | 推荐 | `A`（默认，建底座）/ `B`（免建档） |
| `anchors` | `actors` | 推荐 | A 级角色洁净单人主锚及衍生单元 ID 列表（如 `[ENT-LIN-FACE]`；默认独立干净单人半身/正脸定妆照，按需单配全身服化卡，16:9 双视图降为可选；跨龄/换装以根底图作 `refs` 跑 `i2i` 衍生） |
| `tone_notes` | `actors` | 推荐 | 固定声线文字特征（音色/语速/停顿），在闸 2 锁入总账供阶段 4 继承 |
| `ref_audio_path` | `actors` | 可选 | 角色 3–5s 标准干声相对路径，归档在 `assets/audio/`（如 `assets/audio/ACT-LIN_ref.wav`） |
| `master_asset` | `spaces` | 推荐 | A 级主舞台全清晰主母板单元 ID（如 `ENT-TAXI-MASTER`） |
| `angle_plates` | `spaces` | 可选 | 仅确实需要反打切片时登记的衍生视角切片单元 ID 列表 |
| `anchor_asset` | `props` | 推荐 | A 级核心连戏道具纯灰底参考单元 ID（如 `ENT-PHONE-REF`） |
| `states` | `props` | 推荐 | 道具状态映射 `{S0: 起始态, S1: 变化态}`，支持跨幕继承与 `state_tags` 硬校验 |

---

## 2. 视觉弧线块与画面层衔接块
- **`VISUAL_ARC_START: 01` … `VISUAL_ARC_END`**：置于 `02_actXX_storyboard.md` 顶部，3–4 行描述本幕「起势 → 升温 → 爆点 → 余韵/悬念卡点」的景别、焦段与运镜梯度。
- **`ACT_HANDOFF_START: 02` … `ACT_HANDOFF_END`**（第 N≥2 幕按需）：承接闸 1 剧情层连戏账本，对照上一幕末镜定稿真图记录画面层站位、视线与妆容/光影余韵。

---

## 3. 提示词与镜头单元块字段表（核心 8 字段 + 高阶按需字段）

### A. 核心 8 字段（每条 `PROMPT_START: <UNIT_ID>` … `PROMPT_END` 必填）
| 字段 | 适用层 | 说明与规范 |
| :--- | :--- | :--- |
| `layer` | 全部 | `entity`（阶段 0 底座）/ `hero`（`HERO-LOOKDEV` 定调帧）/ `shot`（正片分镜关键帧） |
| `act` | 全部 | 底座与 `HERO-LOOKDEV` 写 `00`；分幕按集写 `01`、`02`…（支持 `--act 00` 试片幕独立解锁） |
| `title` | 全部 | 简短镜头/资产中文标题 |
| `model` | 全部 | 已激活生图模型 ID（如免费主力 `nano-banana-2.1` 或付费主力 `seedream-5.5`） |
| `aspect_ratio` / `resolution` | 全部 | 画幅跟随剧目配置（`9:16` / `16:9` / `2.39:1`）；**默认原生 `1K` 挑片**，定稿后按预算轨仅对选中版本按需升 `2K` |
| `refs` | 全部 | 绑定具体**资产单元 ID**（如 `[ENT-LIN-FACE, ENT-TAXI-MASTER]`），严禁填抽象实体 ID；同角色跨龄/换装须先过根底图再 `i2i` 衍生 |
| `shot_id` / `shot_order` / `keyframe_slot` | `shot` | 同镜头多关键帧共享 `shot_id`（如 `ACT01-S02`）与 `shot_order`；`keyframe_slot` 取 `start`（默认）/ `mid` / `end`；`entity` 层对应必填 `entity_group` + `entity_id` |
| `prompt`（英文模型必附 `prompt_cn`） | 全部 | 多行 `prompt: \|`；统一参考图占位写法（由执行器按目标模型自动转译，绝不混写通道语法）；**起手/新机位首句逐字对齐第 1 层底层成像锁，同机位原位编辑/尾帧禁止首句堆砌画风重画词**；严禁写百分比、UI 安全区/字幕区、教材外号与否定词；纯中文省略 `prompt_cn` |

### B. 高阶按需字段（按场景填写，不填全兼容）
| 字段 | 适用场景 | 格式与作用 |
| :--- | :--- | :--- |
| `pack_group` | 多镜连拍装箱 | 如 `G01`；同组连拍镜按整组合计 `≥4.0s` 校验，只需为组首帧与关键转折点出静帧，避免拆镜强凑 4s 白画废图 |
| `est_duration_sec` | 全部 `shot` | 预估时长（秒）；单镜或同 `pack_group` / 双槽合计 `≥4.0s` |
| `shot_tier` / `lens_mm` / `shot_size` | 重点镜与焦段控制 | `shot_tier: hero` 标定二八重点表现力镜；`lens_mm`（如 `35mm`/`85mm`）与 `shot_size` 供暗房展示与单调检查 |
| `shot_function` / `planned_camera_move` | 叙事与运镜 | `establishing/dialogue/reaction/insert/atmosphere`；`locked/dolly-in/dolly-out/pan/track/follow/crane/arc/handheld/rack-focus` |
| `speaker_id` / `mouth_visible` / `dialogue_excerpt` | 有对白镜头 | 说话人演员 ID（如 `ACT-LIN`）、嘴部是否入画（`true/false`，防背身/极远景硬塞口型）与正字台词原文 |
| `audio_bridge` / `cut_note` / `motion_intent` | 阶段 4 承接 | `none` / `j-cut` / `l-cut`；剪辑衔接意图与动态演进描述（可前置注明首帧直驱或首尾帧锁定） |
| `state_tags` / `state_transitions` / `ref_excludes` | 道具状态与防串镜 | `{PRP-PHONE: S0}` 跨幕继承校验；`{PRP-PHONE: "S0->S1 \| 动作"}`；`{ENT-LIN-FACE: "不继承旧手持物"}` |
| `in_place_edit` | 原位编辑镜 | `true` 时显式声明同机位原位局部改图，门禁与盲审自动豁免首句第 1 层画风重画要求 |

---

## 4. 最小合法骨架（默认原生 `1K` · 英文模型示例）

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
resolution: 1K
refs: [ENT-LIN-FACE, ENT-TAXI-MASTER]
est_duration_sec: 4.0
shot_tier: hero
shot_function: dialogue
speaker_id: ACT-LIN
mouth_visible: true
dialogue_excerpt: 师傅，前面路口别停。
planned_camera_move: dolly-in
audio_bridge: none
cut_note: 视线垂落引出手机特写
motion_intent: 极缓推入中近景，车窗雨滴滑过光斑，林晚压低声线开口
prompt: |
  Live-action realistic film still, 35mm color negative fine grain, restrained low-saturation film color fidelity. Image 1 supplies Lin Wan's facial structure and dark charcoal wool coat; Image 2 supplies the rainy taxi rear cabin and lighting ratio. 9:16 vertical 50mm eye-level medium close-up, Lin Wan seated in the left third with dark negative space on the right, torso angled right, two-thirds profile looking down toward her phone, mouth softly closed and calm.
prompt_cn: |
  ��人实拍写实电影照片质感，35mm 彩色负片细颗粒，低饱和克制电影色彩还原。图1提供林晚的面部骨相与深炭灰羊毛大衣，图2提供雨夜出租车后座空间与光比。9:16 竖屏 50mm 眼平中近景，林晚坐居画面左三分之一、右侧留出深暗空间，躯干微侧向右，三分之二侧脸低垂看手中手机，嘴唇自然微闭神情沉静。
<!-- PROMPT_END -->
```
