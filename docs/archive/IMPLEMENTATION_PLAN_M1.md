历史 M1 设计蓝图归档，当前架构请见 `docs/ARCHITECTURE.md`。

# AI 剧情短片工业化制片系统（V1.0 · Milestone 1）最终实施计划

> **设计总纲**：彻底脱离任何历史旧体系包袱，完全基于**电影工业视听规律 + 2026 各模型真实官方能力边界 + 第一性原理软件工程**从零构建。本文档为自包含（self-contained）编码规格书，可直接交由 Codex 或任意 AI 编码代理按计划实施并验收。

---

## 0. 给编码代理（Codex）的硬性工程红线

在动笔写任何代码前，必须严格遵守以下 6 条底线：

1. **零第三方依赖**：全部 Python 引擎与测试严格仅使用 **Python 3.10–3.13+ 标准库**（严禁引入 `PyYAML`、`Flask`、`FastAPI`、`Pillow`、`pytest` 等外部包；严禁使用 Python 3.13 已移除的 `cgi` 模块）。本地看板图片上传采用**原始二进制流 + HTTP Header / Query 元数据**直传，路径统一使用 `pathlib.Path`，天然跨平台兼容 macOS / Windows / Linux。
2. **Git 资产彻底隔离**：`.gitignore` 忽略整个 `projects/*`，仅保留 `!projects/.gitkeep`，确保系统工作流代码与创作者个人剧目资产 100% 物理隔离。
3. **零旧包袱与硬/软门禁严格解耦**：**严禁**编造死板字数硬卡、机械否定词计数、或强制生图模型直出透明底 PNG。脚本 **P0 硬阻断**仅拦截 100% 确定性的工程与契约错误（未锁本越权、引用资产不存在/未落盘、参考图数量超模型物理上限、含英文提示词但缺失中文对照、存在 `TODO`/`TBD`/`[待填]` 等占位符、状态声明硬冲突、阶段 4 存在未 `approved` 关键帧）；主观经验提醒全部归入 **P1 软告警（不阻断）**。
4. **双语可读铁律**：凡英文提示词（如 `nano-banana-2.1` 或英文版 `chatgpt-image`）必须配套中文对照译文块，缺失即由 `lint` 判定 **P0 阻断**。
5. **人类永不手改 JSON**：`manifest.json` 全部通过 `studio.py` CLI 或本地看板 HTTP API 读写，采用**原子写盘**（写 `.manifest.json.tmp` → `fsync` → `os.replace`），增量同步无损保留既有 `versions`、`approved_version`、`submit_id` 与版本血统。
6. **真·可插拔注册表**：新增模型或发行平台只需在 `registry/models/<id>/` 或 `registry/platforms/` 新增数据卡片（`guide.md` + `rules.json`），**严禁在引擎核心代码中硬编码模型清单或模型专属字数规则**。

---

## 1. 项目定位与 Milestone 1 目标

面向单人/小团队创作者，在 `LeoKingg/NB-AI-VEDIO` 中从零构建一套**轻量级 AI 剧情短片工业化制片工作区**，采用 **3 位核心专家 + 1 个独立底层执行层**，贯彻“审美归大脑、规则归脚本、模型规则可插拔、先锁本再开拍、控图先于视频、看真图再导戏、自动手动双通道、扣分必经人审、持续外采进化”。

### 核心生产栈与里程碑划分

- **生图**：`Seedream 5.5`（全场主力，官方支持最多 10 张参考图、1K/1.5K/2K、RGB 多轮一致单改，原生 RGBA 仅作后期贴片等按需可选项）+ `Nano Banana 2.1` / `ChatGPT Image`（复杂构图/精准文字/多视角救场备选，支持直用或桥接回 Seedream 5.5 统一光学肤质）
- **生视频与声画（M3）**：`Seedance 2.5` / `2.0` 默认原生音画直出路线，架构支持新视频模型即插即用
- **执行与收口**：即梦官方 CLI（`dreamina`，M2 接入）+ 手动通道（M1 完整交付）双通道无缝切换 + 剪映专业版终剪收口（M3）

本轮严格按分步推进策略完整交付 **Milestone 1**：
1. **前置共创与锁本闸门**（双入口：可选 `ffmpeg` 参考视频拆片 / 原创共创 → 《拍摄定稿剧本包》→ `lock-script`）
2. **阶段 0 审美定调与底座建档**（可选真实电影情绪板 `reference/moodboard/` + 反糖水 AI 味生活化肌理锚定 + **1 张 Hero Look-Dev 试拍定调帧** + 角色多锚/声线档案/道具中性底/单空间母板→多机位视角切片）
3. **阶段 1 电影级静态分镜与出图**（3–4 行全幕视觉弧线 `Visual Arc` + 五支柱电影语法[含动机运镜图谱与 M1 静态反向预埋、剪辑句法与 `J/L-Cut`] + 六大家族可扩展特殊场景库 + 可插拔模型双联卡）
4. **阶段 2 门禁审查**（P0 确定性工程硬门禁 / P1 软体检 + 独立隔离只读子 Agent 视觉语义与运镜预埋盲审）
5. **阶段 3 手动通道 + 电影暗房本地看板**（一键复制、双语对照、二进制流拖拽入账 `v1/v2` 与 30s 涂鸦挂载、并排安全区三态挑片[含跨模桥接 `bridge-to-seedream`]、**全幕故事板联排 + 一键 0 积分动态预演播放器 Animatic Player**）
6. **原则 7 定期外采进化基建**（权威信源白名单 + 审批制 `candidates.md` + 强制替换/淘汰条款防文档腐化 + 保鲜期巡检）

同时在双层总账数据模型与 `ChannelAdapter` 抽象层为 **Milestone 2（即梦 `dreamina` CLI 自动化通道）** 与 **Milestone 3（阶段 4–5 看图动态编导与剪映终剪收口）** 做好零重构接口预留。

---

## 2. 端到端架构与里程碑边界

```mermaid
flowchart TD
    subgraph Pre["前置阶段 · 专家1兼任 (未锁本严禁写分镜与出图词)"]
        EA["入口A: 参考视频改编 (可选ffmpeg拆接触表 / 文本截图)"] --> CO["共创收敛: 冲突节拍 / 人物减法 / 独立单空间"]
        EB["入口B: 原创创意共创"] --> CO
        CO --> SP["交付: 01_script_pack.md 《拍摄定稿剧本包》"]
        SP --> LOCK{"硬门禁: studio.py lock-script"}
    end

    subgraph M1["Milestone 1 · 电影级静态闭环与手动通道 (本轮完整交付)"]
        LOCK --> S0A["阶段0A: 视觉圣经 + 可选情绪板 reference/moodboard/ + 反AI味肌理声明"]
        S0A --> S0B["阶段0B: 实体资产 (角色多锚+声线 / 道具中性底 / 单空间母板→视角切片)"]
        S0B --> HERO{"阶段0C: Hero Look-Dev 试拍定调帧过眼确认"}
        HERO -- 质感不对味 --> S0A
        HERO -- 定调通过 --> S1["阶段1: 专家1 视觉分镜导演 (视觉弧线 + 拆镜 + 运镜反向预埋 + 剪辑/J-L Cut + 模型双联卡出词)"]
        REG[("可插拔注册表 registry/ (模型双联卡 / 平台预设 / 电影语法五支柱 + 六大特殊场景家族)")] -. 驱动 .-> S1
        S1 --> S2["阶段2: 专家3 门禁检查 (studio.py lint 工程硬校验 + 独立只读盲审 PASS/FAIL)"]
        S2 -- FAIL + 问题坐标 --> S1
        S2 -- PASS --> CHM["阶段3 通道B: 手动通道 (studio.py serve 一键复制 / 拖拽上传 / 涂鸦挂载 / inbox扫码)"]
        CHM --> LEDGER[("双层总账 manifest.json: entities + units[keyframe_slot] + 版本血统树")]
        LEDGER --> PICK{"强制断点: 暗房挑片 (单镜室 + 故事板联排 + ▶Animatic 0积分预演)"}
        PICK -- "revise 单轮精修" --> S1
        PICK -- "fallback 换法 (30s涂鸦 / NanoBanana / ChatGPT / bridge回流Seedream)" --> S1
        PICK -- "全幕 approved + 预演节奏满意" --> UNLOCK["解锁阶段4 动态编导闸门"]
    end

    subgraph M2["Milestone 2 · 即梦CLI通道 (预留同一契约)"]
        S2 -. "ChannelAdapter 抽象接口" .-> CHC["通道A: dreamina CLI (-h自省探针 + 余额预演锁 + submit_id异步轮询)"]
        CHC -. 同源入账 .-> LEDGER
    end

    subgraph M3["Milestone 3 · 看图动态编导与收口 (预留骨架)"]
        UNLOCK -. "输入真图 + 声线锚 + 计划运镜与J/L-Cut" .-> E2["阶段4: 专家2 看图动态编导 (Seedance 2.5 / 2.0 / 新模型)"]
        E2 -. "门禁 + 双通道视频 + 质检" .-> E3["阶段5: 专家3 视频质检与剪映专业版收口清单"]
    end

    subgraph EVO["原则7 · 外采持续进化 (本轮交付基建)"]
        SC["knowledge-scout 巡检"] --> CAND["evolution/candidates.md 待审池 (强制含淘汰/替换项)"]
        CAND -- 创作者明确批准 --> REG
    end
```

---

## 3. 目标仓库目录蓝图

```text
NB-AI-VEDIO/
├── AGENTS.md                                   # 跨宿主总控宪章（3专家路由、锁本/Hero/挑片硬断点、双语铁律）
├── CLAUDE.md                                   # Claude Code / Codex 入口索引（指向 AGENTS.md 与核心命令）
├── README.md                                   # 系统定位、快速上手、双通道与各宿主挂载指南
├── .gitignore                                  # 彻底忽略 projects/*（仅保留 !projects/.gitkeep）及 Python/OS 缓存
├── studio.py                                   # 唯一 CLI 入口（纯 Python 3.10–3.13+ 标准库）
├── docs/
│   └── IMPLEMENTATION_PLAN_M1.md               # 本实施规格文档
├── skills/                                     # 3 核心专家 + 1 外采巡检技能（跨宿主标准结构，轻量高密度）
│   ├── visual-storyboard-director/
│   │   ├── SKILL.md                            # 专家1：前置共创 + 阶段0(情绪板/Hero试拍/实体) + 阶段1(弧线/拆镜/预埋/出词)
│   │   └── references/
│   │       ├── script-pack-template.md         # 《拍摄定稿剧本包》精简模板
│   │       └── storyboard-markup-spec.md       # 分幕文档机器可解析块与元数据规范
│   ├── motion-director/
│   │   └── SKILL.md                            # 专家2：M3 看图动态编导契约骨架（消费 approved 真图、声线锚与预埋运镜）
│   ├── gatekeeper-finisher/
│   │   ├── SKILL.md                            # 专家3：M1 门禁（lint + 独立只读盲审）+ M3 成片质检/剪映收口骨架
│   │   └── references/
│   │       └── semantic-audit-rubric.md        # 仅审脚本查不到的视觉语义、空间连戏、反AI味与运镜预埋一致性
│   └── knowledge-scout/
│       └── SKILL.md                            # 原则7：外采巡检、保鲜校验与防膨胀审批流
├── registry/                                   # 可插拔知识与能力注册表（新增卡片零引擎代码改动）
│   ├── models/
│   │   ├── seedream-5.5/
│   │   │   ├── guide.md                        # 2026-11 官方能力实战心法（连贯自然句/10图分工/RGB多轮单改/可选RGBA）
│   │   │   └── rules.json                      # 物理硬边界 + 轻量软提醒
│   │   ├── nano-banana-2.1/
│   │   │   ├── guide.md                        # 复杂构图/精准文字/多角度救场心法 + 强制英文双语对照
│   │   │   └── rules.json
│   │   ├── chatgpt-image/
│   │   │   ├── guide.md                        # 强空间布局/屏幕UI/多视角打底 + 桥接回 Seedream 光学统一写法
│   │   │   └── rules.json
│   │   ├── seedance-2.5/                       # [M3 占位骨架]
│   │   │   ├── guide.md
│   │   │   └── rules.json
│   │   └── seedance-2.0/                       # [M3 占位骨架]
│   │       ├── guide.md
│   │       └── rules.json
│   ├── platforms/
│   │   ├── douyin-9x16.json                    # 9:16 竖屏安全区百分比与推荐规格
│   │   ├── douyin-9x16.md                      # 竖屏纵深构图与视觉焦点要点
│   │   ├── cinema-16x9.json                    # 16:9 横屏安全区百分比与推荐规格
│   │   └── cinema-16x9.md                      # 横屏构图与字幕避让要点
│   └── cinematography/                         # 电影视觉语法五支柱 + 六大家族可扩展特殊场景库
│       ├── INDEX.md                            # 按需检索总导航
│       ├── 01_composition_and_optics.md        # 支柱1：景别减法、光学虚实三层配比、焦段心理、Lead Room、动态可演性
│       ├── 02_lighting_and_color.md            # 支柱2：动机光源、光比阶梯、反AI糖水肌理、情绪板提炼与服化色相避让
│       ├── 03_blocking_and_space.md            # 支柱3：导演360°拓扑→180°轴线→2D屏幕表达、单空间母板→视角切片、物理状态连续性
│       ├── 04_camera_movement_and_prestaging.md# 支柱4：电影动机运镜图谱（10类运镜动机/AI安全幅度）+ 反向M1静态底图预埋硬规则
│       ├── 05_editing_and_rhythm.md            # 支柱5：剪辑句法（动作/视线衔接）、听者反应与呼吸空镜、J/L-Cut预埋、全幕Visual Arc
│       └── special-scenarios/                  # 6大物理/光学正交家族（随时可横向加新文件）
│           ├── confined-spaces.md              # A. 密闭受限空间（车内/电梯/窄廊/楼梯井/小隔间）
│           ├── reflections-and-glass.md        # B. 反射折射透明介质（镜面/玻璃橱窗隔层/湿街水面）
│           ├── extreme-light-weather.md        # C. 极端光照与气象（夜雨/逆光剪影/霓虹混杂光/单点低照度/烟雾）
│           ├── screens-and-text.md             # D. 发光界面与文字交互（手机/电脑/监控屏光反打与精准短字）
│           ├── ensemble-and-contact.md         # E. 群像与复杂动作交互（多人围坐/道具传递/近身争执/涂鸦协同）
│           └── subjective-and-angles.md        # F. 非常规视角与主观叙事（POV/极俯仰权力视角/前景门缝窥视）
├── engine/                                     # 零依赖 Python 确定性核心
│   ├── __init__.py
│   ├── manifest.py                             # 双层总账、版本血统树、涂鸦槽、原子写盘、依赖标脏、阶段4闸门
│   ├── registry.py                             # 动态模型/平台卡加载器 + 保鲜度巡检
│   ├── parser.py                               # 分幕手册提示词块、影视标签、绑定引用、双语译文解析器
│   ├── linter.py                               # P0工程硬门禁 / P1软体检引擎 + 可选Hook扩展接口
│   ├── ingest.py                               # 拖拽直传 + inbox扫码自动 v1/v2 入账 + 涂鸦挂载 + SHA-256防重
│   ├── ref_intake.py                           # 可选 ffmpeg 参考视频转场抽帧 + 时间戳接触表拼图
│   ├── channels/
│   │   ├── __init__.py
│   │   ├── base.py                             # ChannelAdapter 统一抽象接口与 ArtifactRecord
│   │   ├── manual.py                           # M1 通道 B（手动通道）实现
│   │   └── dreamina_cli.py                     # M2 通道 A（即梦 CLI）契约骨架（-h自省、余额预演锁、submit_id轮询）
│   ├── ui_template.py                          # 本地暗房交互看板（出图台/挑片室/故事板联排+▶Animatic预演/总账）
│   └── server.py                               # 零依赖本地 HTTP 服务 + 静态离线 HTML 导出
├── evolution/                                  # 原则7 外采持续进化基建
│   ├── sources.json                            # 权威信源白名单 + 巡检周期
│   ├── candidates.md                           # 审批制候选池模板（含强制替换/淘汰字段）
│   └── CHANGELOG.md                            # 规则演进与废弃日志
├── projects/
│   └── .gitkeep                                # 空占位（projects/* 全部被 .gitignore 忽略）
└── tests/                                      # 零依赖 unittest 全链路自动化测试
    ├── test_manifest.py
    ├── test_registry_and_linter.py
    ├── test_ingest_and_lineage.py
    ├── test_server_and_animatic.py
    └── test_ref_intake_and_evolution.py
```

---

## 4. 模块详细设计与数据结构契约

### 4.1 跨宿主总控与轻量 3 专家技能 (`AGENTS.md`, `CLAUDE.md`, `skills/`)

- **`AGENTS.md`**：精简控制在 1 页纸内，只规定 5 条不可妥协契约：
  1. 3 专家分工路由（谁在哪个阶段出场、绝不越权）；
  2. 硬门禁断点（`script_locked == false` 严禁写分镜与出图词；阶段 0 需经 `HERO-LOOKDEV` 试拍定调帧确认；存在未 `approved` 静态关键帧严禁解锁阶段 4）；
  3. 人类永不手改 `manifest.json`（所有状态流转走 `studio.py` 或本地暗房看板）；
  4. 专家 3 盲审物理隔离（优先派发独立只读子 Agent 或新上下文，只给 `PASS/FAIL` 与问题坐标，严禁代改专家 1 文风）；
  5. 英文提示词或英文镜头术语下方必附中文对照。
- **`skills/visual-storyboard-director/SKILL.md`（专家 1）**：
  - **态 A（前置共创 · 双入口）**：入口 A 拆原片节奏与结构（按需调 `studio.py intake-ref` 看接触表，或直接收文本/截图）；入口 B 碰撞原创冲突与动作化对白；主动做人物减法与独立单空间收敛；交付 `01_script_pack.md` 等待创作者口头「锁本」后跑 `studio.py lock-script <slug>`。
  - **态 B（阶段 0 审美定调与底座建档）**：如有 `reference/moodboard/` 真实电影参考图则先看图提炼色温/光比/不完美生活化肌理（反 AI 糖水味声明）；建立角色多锚图 + 声线档案、道具中性底参考图、单空间母板 → 2–4 个关键机位视角切片；**必过 1 张 `HERO-LOOKDEV` 试拍定调帧**（主角置入核心空间真实光影），创作者确认对味后再铺开全幕。
  - **态 C（阶段 1 视觉弧线 + 拆镜 + 静态出图词）**：本幕先写 3–4 行极简《全幕视觉弧线卡（Visual Arc）》；按 `registry/cinematography/` 五支柱与特殊场景库拆镜并规划 `est_duration_sec`、`dialogue_excerpt`、`shot_function`、`planned_camera_move`、`audio_bridge`、`cut_note` 以及按运镜预埋规则决定是否开启 `start + end` 双关键帧槽；按目标模型 `guide.md` 写词并跑 `studio.py sync`。
  - **态 D（增量三态返工）**：`revise` 仅针对单镜输出 1 条精准单轮微调词；`fallback` 响应 30s 涂鸦 / `nano-banana-2.1` / `chatgpt-image` / `bridge-to-seedream`（备选拿下构图再喂回 Seedream 5.5 统一光学肤质）。
- **`skills/gatekeeper-finisher/SKILL.md`（专家 3）**：先跑 `studio.py lint`，机械过关后在独立只读上下文依据 `semantic-audit-rubric.md` 盲审 6 项真问题（空间几何与 180° 轴线、运镜反向预埋一致性、剪辑句法与呼吸感、反 AI 味与动机光源、平台安全区、英文双语忠实度），只判 `PASS / FAIL + 单元 ID + 最小修正坐标`。
- **`skills/motion-director/SKILL.md`（专家 2 · M3 骨架）**与 **`skills/knowledge-scout/SKILL.md`（外采巡检）**：固化 M1→M3 真图/声线/运镜交接契约，及原则 7 审批制合入与淘汰流程。

---

### 4.2 五支柱电影视觉语法库 + 六大家族特殊场景 (`registry/cinematography/`)

- `01_composition_and_optics.md`：景别减法、前中后三层光学虚实配比、焦段空间心理（24–28mm / 35–50mm / 85–135mm）、视线空间（Lead Room）与负空间权力表达、面向视频生成的动态可演性构图。
- `02_lighting_and_color.md`：物理动机光源体系、明暗光比层次、反 AI 糖水味生活化肌理清单、情绪板提炼方法与同框服化色相避让。
- `03_blocking_and_space.md`：导演层 360° 拓扑思考 → 180° 视线轴线 → 2D 屏幕空间与躯干/头部/视线朝向表达；单空间母板 → 多机位纯净视角切片策略；物理状态连续性追踪。
- **`04_camera_movement_and_prestaging.md`（电影动机运镜图谱 + 反向 M1 静态底图预埋硬规则）**：

| 运镜类型 | 核心情绪与叙事动机 | AI 视频安全幅度边界 | M1 静态底图反向预埋硬规则 |
| :--- | :--- | :--- | :--- |
| **静态凝视（`locked`）** | 冷静观察、压抑对峙、聚焦微表演 | 固定机位最稳，适合高密度台词与微表情 | 构图本身须有强张力（前景遮挡/不对称留白/光比层次），靠主体动作和光影打破死板 |
| **缓推（`dolly-in`）** | 心理逼近、秘密浮现、情绪升温 | 4–6s 内小中幅推进（约 15–30% 画幅收紧），忌猛冲 | 首帧目标面部须清晰、像素占比充足且不过度贴边；主体朝向留出呼吸空间，防推近融化 |
| **缓拉后撤（`dolly-out`）** | 孤立感、揭示环境真相、情绪抽离与余韵 | 需模型向外延展画面边缘，幅度过大易编造杂物 | **首帧主体绝不贴死边缘**，提前交代周边环境语境；若大幅后撤揭示新环境，**必开 `start + end` 双关键帧槽** |
| **水平摇镜（`pan`）** | 跟随视线、连接同空间内两人/物关系 | 单次 ≤45°–60° 较稳；90°+ 大横摇易透视扭曲 | 首帧留出摇向一侧的引导空间（Lead Room）；目标落点不在首帧内时**必开 `start + end` 双槽**并复用视角切片 |
| **横移/移轨（`track`）** | 伴随行走、制造前景视差与电影纵深 | 匀速中慢速平移，忌复杂多物体交叉穿模 | **首帧必须提前埋入虚化前景遮挡物**（门框/玻璃柱/肩背/杯盏），无前景层则无视差感 |
| **跟拍（`follow`）** | 沉浸代入、紧迫推进、穿越空间动线 | 前跟与背跟宜短距离直线 | 首帧明确人物行进方向与可通行通道；背跟需提前锁死背影服化与终点光影 |
| **升降（`crane`）** | 权力地位翻转、建立格局或落幕升华 | 小中幅垂直起落最稳 | 首帧交代垂直视觉引导线（楼梯/桌沿/立柱）；大跨度起落建议配 `start + end` 双槽 |
| **弧形环绕（`arc`）** | 情绪核爆、抉择瞬间、时空凝固仪式感 | AI 高危运镜！安全上限 **30°–60°**，忌 180°–360° | 首帧选 3/4 侧面而非正死脸，绕行侧背景压暗或大虚化减噪，并绑定清晰多角度角色锚 |
| **微弱手持（`handheld`）** | 纪实真实感、不安焦虑、冲突贴身压迫 | 仅限极轻呼吸级晃动，忌剧烈抖动致果冻 | 四周预留 8%–10% 边缘安全余量防晃动裁头或压字幕，配合近景/中近景与自然光 |
| **动态移焦（`rack-focus`）** | 0 剪辑完成“因果撞击”（前物证 → 后神情） | 前后景距离差必须明显，单次单向移焦最稳 | **首帧严禁全清晰深景深！** 必须同时存在清晰前景物证与明显虚化后景人物（或反之），强烈建议开 **`start + end` 双关键帧槽** |

- **`05_editing_and_rhythm.md`**：动作匹配切 / 视线落点承接 / 景别阶梯防跳剪 / 听者反应镜优先；每 3–4 镜穿插 0.8–2s 细节插入或氛围空镜；`J-Cut` / `L-Cut` 预埋规则；3–4 行全幕 Visual Arc 模板。
- **`special-scenarios/`（6 大正交家族）**：`confined-spaces.md`、`reflections-and-glass.md`、`extreme-light-weather.md`、`screens-and-text.md`、`ensemble-and-contact.md`、`subjective-and-angles.md`。

---

### 4.3 可插拔模型双联卡与平台预设 Schema (`registry/`)

#### `registry/models/<model_id>/rules.json` 标准结构（以 `seedream-5.5` 为例）

```json
{
  "id": "seedream-5.5",
  "name": "Seedream 5.5 (即梦主力生图)",
  "category": "image",
  "role": "primary",
  "status": "active",
  "last_verified": "2026-11-27",
  "stale_after_days": 45,
  "capabilities": {
    "languages": ["zh", "en"],
    "require_cn_translation_when_en": true,
    "max_refs": 10,
    "resolutions": ["1K", "1.5K", "2K"],
    "aspect_ratios": ["1:1", "3:4", "4:3", "9:16", "16:9", "2:3", "3:2", "21:9"],
    "supports_multi_turn_edit": true,
    "supports_optional_rgba": true
  },
  "advisory": {
    "soft_min_chars": 25,
    "soft_max_chars": 500,
    "check_ref_role_assignment": true
  },
  "hard_forbidden_patterns": [
    {
      "rule_id": "ENG-TODO",
      "pattern": "\\b(?:TODO|TBD|FIXME)\\b|\\[待填[^\\]]*\\]|\\{\\{[^}]+\\}\\}",
      "message": "提示词含未填充的草稿占位符"
    }
  ],
  "soft_warning_patterns": [
    {
      "rule_id": "ADV-MOTION-IN-STILL",
      "pattern": "缓慢推镜|慢推镜|推镜头|拉镜头|环绕拍摄|一镜到底|跟拍|甩镜头",
      "message": "静态底图提示词中出现视频运镜动词，建议改为静态焦段/机位视角描写（除非刻意表达动态模糊）"
    },
    {
      "rule_id": "ADV-BUZZWORD",
      "pattern": "\\b(?:8K|16K)\\b|masterpiece|best\\s*quality|ultra\\s*detailed",
      "message": "含低信息量画质空词，建议改为具体镜头焦段、实用光源与材质颗粒"
    }
  ],
  "hooks": []
}
```

- `nano-banana-2.1/rules.json`：`"languages": ["en"]`、`"require_cn_translation_when_en": true`（英文提示词缺中文译文块即 P0 阻断）、`"max_refs": 8`（或以官方安全上限为准）。
- `chatgpt-image/rules.json`：`"languages": ["en", "zh"]`、`"require_cn_translation_when_en": true`。
- `seedance-2.5` / `seedance-2.0`：`"category": "video"`、`"status": "stub_m3"`。
- `registry/platforms/douyin-9x16.json` & `cinema-16x9.json`：声明 `id`、`name`、`aspect_ratio`、`recommended_resolution`、`last_verified`、`stale_after_days` 与 `safe_zone_margins_pct`（`top`, `right`, `bottom`, `left`），直接驱动本地看板的透明安全区叠加线。

---

### 4.4 双层总账 Schema (`projects/<slug>/manifest.json` · v1.0)

```json
{
  "schema_version": "1.0",
  "project": {
    "slug": "rainy_taxi",
    "title": "夜雨出租车",
    "platform": "douyin-9x16",
    "default_image_model": "seedream-5.5",
    "default_video_model": "seedance-2.5",
    "created_at": "2026-11-27T14:30:00Z",
    "script_locked": false,
    "script_locked_at": null
  },
  "entities": {
    "actors": {
      "ACT-LIN": {
        "name": "林晚",
        "anchors": ["ENT-LIN-FACE", "ENT-LIN-FULL"],
        "voice_profile": {
          "tone_notes": "略低沉克制女声，语速偏缓，句尾轻收",
          "ref_audio_path": null
        }
      }
    },
    "spaces": {
      "SPC-TAXI": {
        "name": "夜雨出租车后座",
        "master_asset": "ENT-TAXI-MASTER",
        "angle_plates": ["ENT-TAXI-FRONT-REV", "ENT-TAXI-SIDE-WIN"]
      }
    },
    "props": {
      "PRP-PHONE": {
        "name": "裂屏旧手机",
        "anchor_asset": "ENT-PHONE-REF",
        "states": { "S0": "亮屏未接来电", "S1": "黑屏反扣座椅" }
      }
    }
  },
  "acts": {
    "01": {
      "title": "第一幕：雨夜未接来电",
      "visual_arc": [
        "起势(S01-S02): 中景压暗冷静建境 / 固定+微缓推 / 低饱和冷青",
        "升温(S03-S04): 收紧至近景特写 / 移焦+微弱手持 / 手机冷光割脸",
        "爆点与余韵(S05): 30°微弧切反应镜 → 后撤留白 / L-Cut 呼吸收尾"
      ]
    }
  },
  "units": {
    "HERO-LOOKDEV": {
      "id": "HERO-LOOKDEV",
      "layer": "hero",
      "act": "00",
      "kind": "image",
      "title": "全片质感定调试拍帧",
      "model": "seedream-5.5",
      "aspect_ratio": "9:16",
      "resolution": "2K",
      "refs": ["ENT-LIN-FACE", "ENT-TAXI-SIDE-WIN"],
      "aux_inputs": [],
      "prompt": "...",
      "prompt_cn": null,
      "notes": "核验真实皮肤毛孔、夜雨霓虹反光与反糖水颗粒质感",
      "depends_on": ["ENT-LIN-FACE", "ENT-TAXI-SIDE-WIN"],
      "dirty": false,
      "lint_status": "PASS",
      "review_status": "approved",
      "review_note": "",
      "fallback_route": null,
      "approved_version": "v1",
      "versions": []
    },
    "ACT01-S01-START": {
      "id": "ACT01-S01-START",
      "layer": "shot",
      "act": "01",
      "shot_id": "ACT01-S01",
      "shot_order": 1,
      "keyframe_slot": "start",
      "est_duration_sec": 4.0,
      "dialogue_excerpt": "师傅，前面路口别停。",
      "shot_function": "dialogue",
      "planned_camera_move": "dolly-in",
      "audio_bridge": "j-cut",
      "cut_note": "视线切入后视镜",
      "motion_intent": "缓推入近景，车窗雨滴划过霓虹光斑，林晚眼神从手机移向后视镜",
      "state_tags": { "PRP-PHONE": "S0" },
      "kind": "image",
      "title": "镜头1首帧：后座雨夜惊觉",
      "model": "seedream-5.5",
      "aspect_ratio": "9:16",
      "resolution": "2K",
      "refs": ["ENT-LIN-FACE", "ENT-TAXI-SIDE-WIN"],
      "aux_inputs": [],
      "prompt": "...",
      "prompt_cn": null,
      "depends_on": ["ENT-LIN-FACE", "ENT-TAXI-SIDE-WIN"],
      "dirty": false,
      "lint_status": "PASS",
      "review_status": "approved",
      "review_note": "",
      "fallback_route": null,
      "approved_version": "v2",
      "versions": [
        {
          "version": "v1",
          "parent_version": null,
          "file": "assets/generated/ACT01-S01-START_v1.png",
          "original_filename": "jimeng_001.png",
          "channel": "manual",
          "model": "seedream-5.5",
          "submit_id": null,
          "markup_file": null,
          "prompt_hash": "9f8e7d6c",
          "sha256": "...",
          "created_at": "2026-11-27T15:00:00Z"
        },
        {
          "version": "v2",
          "parent_version": "v1",
          "file": "assets/generated/ACT01-S01-START_v2.png",
          "original_filename": "jimeng_001_edit.png",
          "channel": "manual",
          "model": "seedream-5.5",
          "submit_id": null,
          "markup_file": "assets/markups/ACT01-S01-START_m1.png",
          "prompt_hash": "1a2b3c4d",
          "sha256": "...",
          "created_at": "2026-11-27T15:12:00Z"
        }
      ]
    }
  }
}
```

### 4.5 `studio.py` CLI 命令与本地看板 HTTP API 契约

#### CLI 子命令
- `python3 studio.py init <slug> --title "..." [--platform douyin-9x16] [--image-model seedream-5.5]`
- `python3 studio.py intake-ref <slug> <video_path> [--threshold 0.35] [--interval 2.0]`（可选 `ffmpeg` 拆转场帧 + 时间戳接触表；无 `ffmpeg` 时返回优雅提示不报错崩）
- `python3 studio.py lock-script <slug>`（检查 `01_script_pack.md` 非空后置 `script_locked = true`）
- `python3 studio.py sync <slug> --file <markdown_path>`（解析文档中 `<!-- PROMPT_START: UNIT_ID -->` 与头字段/中文翻译块/`Visual Arc` 增量同步进 `manifest.json`，保留已有版本与 `approved`；如底座实体改版则把下游 `depends_on` 单元自动标 `dirty: true`）
- `python3 studio.py lint <slug> [--file <markdown_path>] [--json]`
- `python3 studio.py ingest <slug>`（扫描 `projects/<slug>/inbox/` 按 `<UNIT_ID>*` 或子文件夹 `inbox/<UNIT_ID>/` 自动递增归档 `v1/v2` + SHA-256 防重）
- `python3 studio.py attach-markup <slug> <unit_id> <image_path>`（将 30s 涂鸦图复制到 `assets/markups/` 并挂入 `aux_inputs`）
- `python3 studio.py review <slug> <unit_id> --status approved|revise|fallback [--version v1] [--note "..."] [--fallback-route scribble|nano-banana-2.1|chatgpt-image|bridge-to-seedream]`
- `python3 studio.py serve <slug> [--port 8765]`
- `python3 studio.py export-html <slug>`（导出独立离线静态快照 `projects/<slug>/exports/workbench.html`）
- `python3 studio.py status <slug>`
- `python3 studio.py check-freshness`

#### 本地看板 HTTP API（`engine/server.py`，纯 `http.server`）
- `GET /`：返回暗房交互看板单页 HTML（零外部 CDN）
- `GET /api/state`：返回完整 `manifest`、平台安全区配置、各模型基础元信息、可解锁阶段 4 状态与故事板排序列表
- `GET /files/<relative_path>`：安全沙盒提供项目目录下图片与参考图（严格 `resolve()` 校验防止目录穿越）
- `POST /api/upload?unit_id=<ID>&parent_version=<v1>&model=<id>&markup_file=<rel>`：Body 为原始图片二进制流，`X-Filename` Header 传原文件名，自动写入 `assets/generated/<ID>_v<N>.<ext>` 并更新 `manifest.json`
- `POST /api/upload-markup?unit_id=<ID>`：Body 为涂鸦图原始二进制流，落盘 `assets/markups/` 并挂入 `aux_inputs`
- `POST /api/review`：JSON Body `{ unit_id, status, version, note, fallback_route }`，即时原子更新 `manifest.json`（若 `approved` 的是底座实体且存在下游依赖，自动标脏下游）

#### 本地暗房看板 4 大视图（`engine/ui_template.py`）
1. **Tab 1｜出图复制台**：按 Hero / 实体底座 / 分幕镜头分组，显示顺位参考图缩略图（含涂鸦图）、一键复制纯净提示词、英文自动展开中文对照、卡片内拖拽上传自动归档 `v1/v2`、快捷上传 30s 涂鸦图。
2. **Tab 2｜单镜挑片室**：并排对比 `v1/v2/v3` 大图 + 版本血统徽标 + 一键叠加平台安全区透明线框（9:16 / 16:9）+ 三态裁决按钮直写账本。
3. **Tab 3｜全幕故事板联排 + ▶ 动态预演播放器（Animatic Player）**：
   - 顶部常驻本幕 Visual Arc、总镜头数、估算总时长与**呼吸节奏体检**（连续 ≥3 镜为 `dialogue` 时给出温和提示）；
   - 横向卡片排开全部镜头定稿/最新候选图（`start → end` 成对呈现），下方展示秒数、功能徽章、计划运镜、`J/L-Cut` 标识与对白；
   - **▶ 一键预演本幕**：暗房影院弹窗严格按每镜 `est_duration_sec` 轮播静帧，叠显底部电影字幕、可选安全区线框、运镜与 `J/L-Cut` HUD，支持暂停、0.75x/1x/1.25x 倍速与前后步进。
4. **Tab 4｜总账与门禁总览**：实体复用依赖、脏依赖告警、最近 `lint` 状态、阶段 4 解锁进度、以及「一键复制本轮挑片/返工指令给 Agent」。

#### M2 通道抽象 (`engine/channels/`)
- `base.py`：`ChannelAdapter` 抽象基类（`probe_capabilities()`, `preflight()`, `submit()`, `poll()`, `download()`）+ `ArtifactRecord`；
- `manual.py`：M1 通道 B 实现；
- `dreamina_cli.py`：M2 通道 A 占位骨架，固化 `-h` 自省探针、余额预演确认锁、`submit_id` 同源入账、严禁碰本地登录凭证四大契约。

---

## 5. 验证与测试验收标准

全部自动化测试仅使用 Python 标准库 `unittest`，运行命令：

```bash
python3 -m unittest discover -s tests -v
```

必须全部通过以下 5 组测试：
1. **`tests/test_manifest.py`**：项目初始化、未锁本阻断、Hero 定调帧状态、增量无损 `sync`（含 `visual_arc`/`shot_function`/`planned_camera_move`/`audio_bridge`/`keyframe_slot` 且保留历史版本与 `approved`）、实体改版触发下游 `dirty`、阶段 4 解锁闸门。
2. **`tests/test_registry_and_linter.py`**：P0 硬门禁（占位符、未注册引用、参考图超上限、英文缺中文译文、未锁本）与 P1 软提醒（不误杀正常电影表达）；**可插拔实证测试**（动态新增临时模型目录 `mock-model-z/{guide.md,rules.json}`，零改引擎代码即自动发现并生效）。
3. **`tests/test_ingest_and_lineage.py`**：`inbox/` 扫码自动递增 `v1 → v2`、SHA-256 防重、版本血统 `parent_version`、涂鸦挂载 `attach-markup`、三态流转含 `bridge-to-seedream`。
4. **`tests/test_server_and_animatic.py`**：随机端口启动 `studio.py serve`，实测 `/api/state`、`/api/upload` 原始二进制流上传、`/api/upload-markup`、`/api/review`、路径穿越防护（403/404），以及 `export-html` 离线快照包含安全区与 Animatic 逻辑。
5. **`tests/test_ref_intake_and_evolution.py`**：无 `ffmpeg` 优雅降级、有 `ffmpeg` 时实跑合成测试视频抽帧接触表，以及 `check-freshness` 过期告警验证。
