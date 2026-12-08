# NB-AI-VEDIO 跨宿主总控契约（Agent Contract）

1. **三工位直译，严守权责边界（小白制片监制模式）**：
   - 专家 1 [`skills/visual-storyboard-director/SKILL.md`](skills/visual-storyboard-director/SKILL.md)：负责前置共创锁本、**Show, Don't Ask 视听样片盲选（2–3 套风格迥异方案定调）**、阶段 0 底座、**按幕二八分级配额拆镜（禁止全片退化为 `50mm locked` 固定中景）**与静态出图。
   - 专家 2 [`skills/motion-director/SKILL.md`](skills/motion-director/SKILL.md)：阶段 4 现役看图动态编导，优先 **`m2v` 场景连拍装箱（8–15s / 15–30s）+ 已定稿视频尾帧零成本续接**，消费 `manifest.json` 已 `approved` 关键帧、固定风格句与声线锚；正式项目默认 **720p 直出（0 积分静帧 ≥1280×720 免 2K 放大）**，全片输出纯净人声与实景音效，禁止调用付费 AI 音乐生成（配乐采用剪映会员免费曲库 + 可选本地免费音乐）。
   - 专家 3 [`skills/gatekeeper-finisher/SKILL.md`](skills/gatekeeper-finisher/SKILL.md)：负责静态与视频两道**先机械（`lint` / `lint-video`）后按扣费分档的独立只读语义盲审**，生图后客观硬核对（**情绪张力与镜头生命力优先于非关键背景像素洁癖**）、阶段 5 视觉质检（含 `ffmpeg` 数学硬检）、Tab 4 亲耳听审与**双交付**（直出完整电影 MP4 + 可编辑剪映专业版草稿 + 剪映会员配乐卡）。
   - 外部工具执行 [`skills/cli-runners/SKILL.md`](skills/cli-runners/SKILL.md)：收口内置薄执行器（`studio.py run-flow` / `run-dreamina` / `extract-tail` / `extract-voice` / `assemble`）、`doctor` / `qa-sheet` 与剪映草稿模板，**严禁每片手写一次性 Python 调度脚本**。
   - 外采巡检 [`skills/knowledge-scout/SKILL.md`](skills/knowledge-scout/SKILL.md)：**当前冻结独立扩展**（日常靠 `check-freshness` 与自动化单测守护）。
2. **监制模式 4 闸门禁（支持多集按幕独立解锁）**：
   - **闸 1（故事与轨距）**：`script_locked == false` 前严禁写任何分镜与生图提示词；锁本时同步定好「免费 vs 付费」预算轨；
   - **闸 2（视听样片盲选 + Stage 0 底座）**：通过 `save-treatments` 产出 2–3 套导演视听样片交创作者暗房盲选/混搭（`select-treatment`），并与根资产/`HERO-LOOKDEV` 一并 `approved` 后，才放行整幕 `layer: shot`（`lint --mode ready` 硬拦截，`--mode plan` 绝不写 `PASS`）；
   - **闸 3（按幕四宫格静帧 + 试片）**：目标幕全部所需底座与关键帧 `approved`、`lint == PASS`、`dirty == false` 且文件落盘，方解锁该幕阶段 4（试片幕 `--act 00` 独立解锁）；
   - **闸 4（成片听审与双交付）**：创作者在暗房 Tab 4 亲耳终审通过后，由 `studio.py assemble` 产出直出预览 MP4 与可编辑剪映草稿（含剪映会员配乐卡）。
3. **人类与 Agent 永不手改 `projects/*/manifest.json`**：所有初始化、锁本、提案/选型、实体登记、同步、入账、审片裁决一律通过 `studio.py` 或本地暗房 HTTP API 原子完成。
4. **独立只读上下文盲审（按单次生成是否扣费分档，静态 + 视频双覆盖）**：先过确定性门禁（`lint` / `lint-video`）：
   - **扣费生成**（付费生图、全部阶段 4 视频）：生成前派发独立只读子 Agent 对提示词盲审，仅输出 `PASS / FAIL` 与最小修正坐标；
   - **0 积分静帧**（如 Google Flow 免费档）：`lint --mode ready` P0=0 即直出（优先用 `run-flow --count 2..4` 单次多候选采样并在暗房四宫格 `1/2/3/4` 秒选），独立审查集中于出图后整批 Pixel QA，不作生成前空转审稿。
5. **双语可读 & 宏复用**：英文提示词须附忠实 `prompt_cn`；跨镜重复的风格句与人物外貌推荐使用 `parser.py` 无状态宏块（`<!-- MACRO: @STYLE -->`）消除漂移。
6. **创作者零命令行铁律**：严禁要求创作者敲命令行或看 JSON/堆栈。所有后台命令由对话 AI 代跑，日常协同以 `studio.py serve --open` 暗房白板（盲选样片 → 四宫格秒选 → Tab 4 听审 → 一键双交付）与自然中文沟通为主。
7. **上下文轻量化与只读看图隔离**：
   - 新会话优先执行 `python studio.py brief <slug> --role <director|motion|gatekeeper> --act <XX>` 获取 `<4k Token` 精简简报，避免全量重读规范与手抄云端 ID；
   - 主对话 0 历史图滞留：每批（≤1 幕）合并派 1 个只读看图子 Agent 核验 `qa-sheet`；Agent 自查 P0 硬伤只自主重抽 **1 轮**（或由多候选直接兜底），第 2 轮仍不稳交暗房由创作者拍板。
8. **内置 Runner、金丝雀与工具收口**：
   - 统一通过 `studio.py run-flow` / `run-dreamina` / `qa-sheet` / `doctor` / `assemble` 执行，严禁在剧目 `reference/` 复制一次性代理/并发/拼图脚本；
   - 720p 路线默认保留原生 1K（`1376×768`）免 2K 放大；高难镜与新工艺坚持 1 镜金丝雀先行；生成空间母板前先确认 2D 平面调度图并归档 `00_geometry_fact_card.md` 三分区。
9. **先例与经验强约束，禁止临场发明未验证土法**：
   - 遇到构图、连戏或画质问题时，必须先查 `evolution/observations.md`、模型卡 `guide.md/recipes.md` 与同库已过审先例定位病因，严禁绕过既定工艺临场自创未经验证的土法（如 3D 白模单抽空镜、或把空景底板直接塞进 `m2v` 充当组合首帧），严禁用空景底板顶替 `layer: shot` 首帧绕过闸门。

Use the existing checkout. Do not create a worktree unless the user explicitly requests one. Runtime code and tests must use Python 3.10–3.13+ standard library only.
